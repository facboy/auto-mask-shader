# Performance: the diagnostics build

What `AutoMaskDiagnostics=1` costs when it is on, read off the compiled bytecode. The switch ships at
`0`, but the on-build is a shipped variant rather than a retired one: ReShade exposes the definition in
the UI, so anyone can compile the overlay in, and that build pays for the readings every frame it runs.
`docs/performance.md` measures the default path, `docs/performance_compute.md` the compute and depth
paths, and neither tabulates the overlay.

Companions: `docs/performance.md` and `docs/performance_compute.md` (the other paths, and the bytecode
method), `docs/core-model.md` (the readings the views draw), `docs/verification.md` (the check, and the
scenarios that need a game). §6 is the provenance view, which draws why a pixel is in the mask, §7
the level readout, which measures the rails the clip exclusion tests, and §9 the contour view, the
reading the contour crossing was landed against.

## 1. Where the cost sits

`uv run tools/verify_shaders.py check --opcodes`, static slots and back-buffer taps per entry point, at
2560×1440. The overlay adds nothing to `AutoMask` — no pass and no target — and grows `PS_Restore`
alone:

| variant | entry point | slots | samples |
| --- | --- | ---: | ---: |
| `diagnostics` | `PS_Restore` | 116 (6 without) | 12 (2 without) |
| `diagnostics-compute` | `PS_Restore` | 204 (6 without) | 14 (2 without) |
| `diagnostics-depth` | `PS_Restore` | 193 (6 without) | 15 (2 without) |
| `diagnostics-compute-depth` | `PS_Restore` | 278 (6 without) | 17 (2 without) |

Two facts, both read from the report and the `.asm`:

- **The overlay owns no pass, and the pixel path owns no target.** It reads the accumulator and the 1×1
  `MotionStat` inside `PS_Restore`'s `#if AutoMaskDiagnostics` block, so the tint is drawn in the pass
  that already writes the frame. On the pixel path that is two extra taps — `AutoAccumB` and the 1×1
  `MotionStat`. The compute path's level readout (§7) is the one target the overlay adds, 1×1. The
  depth normals probe is the largest block, rising to 251 slots and seventeen taps where the depth
  switch, the compute path's step and level readouts (§5, §7) and the contour view (§9) are compiled in
  beside it. Every compute readout is one or two reads of a single texel — the committed step and the
  level pair — so neither grows with the frame.
- **The overlay adds taps to `PS_Restore`, and the view's are a loop.** `PS_Restore` is 8 slots and two taps
  (`BackBuffer`, `AutoHistory`) without the overlay, and 120 and twelve with it: the per-pixel tint's
  fetch of `texAutoAccumB`, the corner marker's read of `MotionStat`, which is one texel, and the contour
  view (§9), whose taps are a runtime `4 × AutoMaskDilate` loop out to the grow radius. **The `samples`
  column is a static count of that loop's body, not of what a pixel pays.** The view's compiled delta is
  eight sample opcodes — the four unrolled cross taps fetching the frame and the accumulator — but the
  loop around them runs out to the grow radius, so the same code issues **eight sample opcodes at grow
  radius 1 and twenty-four at radius 3**. The compute paths are the same shape, plus the step readout's
  fetch of `AutoStep` (§5) and the level readout's of `AutoLevel` (§7), each one texel and each behind
  its own toggle: a reading costs its slots only where the setting that fills it can be on. The
  provenance view (§6) adds a branch and no tap: it reads the published alpha `PS_Restore` already
  fetches for the restore.

The overlay's own frame, on the pixel path, is therefore ~29.5 MB of traffic the default path does not
move: the restore's read of `texAutoAccumB`, one full-resolution fetch a frame. The corner marker's read
is one texel. **That figure counts the tint's single fetch and the corner marker's texel, not the contour
view's own taps**, which are the runtime loop above and scale with the grow radius. Against a default
path of five full-resolution passes and four targets, the overlay is no pass and no target.

The contour crossing is not part of the overlay, but it lands in the closing both techniques share. With
the lift folded into the loop's own `max` so no branch sits inside the loop, it now costs **+2 slots in
`PS_DilateH` and +4 in `PS_DilateV` on every variant**, against +5 (compute) / +6 (pixel) and +6 the branch
form took. It takes **no new sample and no new target on the mask path**: the lift reuses the tap's own
claim, which both passes have already fetched.

## 2. The map pass, folded into the restore

`texAutoAccumB` is written by the accumulator, the first pass of the frame, and never rewritten — the
closing writes `texAutoAccumA`, the history, the drift pair, the depth and `texAutoDilate`, never `B`.
`MotionStat` is written by `CS_Finish` or `PS_MotionAvg`, both before the closing. And the depth buffer
is available to any pass. Every source the overlay reads is therefore still valid when `AutoMask_Restore`
runs, and `PS_Restore` binds no render target — it writes the back buffer — so it samples none of them
while writing.

That is what the inline uses. The readings are built in the restore's `#if AutoMaskDiagnostics` block
rather than packed into a target by a pass of its own, so for every diagnostics-on frame the map pass and
its target are gone:

| pixel-path build | before | after |
| --- | --- | --- |
| full-resolution passes | `PS_DebugMap` | none |
| `texAutoDebug` | allocated, 14.7 MB, written and read | gone |
| traffic | ~59 MB/frame | ~29.5 MB |
| taps across map + restore | 6 | 4 |

The restore's tap count does not rise above what the map plus restore took: the map's two fetches of its
own target are replaced by one fetch of `texAutoAccumB` and one of `MotionStat`, which is what the map
read for the tint and for the marker.

Two behaviour deltas came with the fold and need eyes on a game rather than the check:

- **The readings stop passing through `RGBA8`.** `changed` and `confidence` were quantized to eight bits
  between the map and the restore, and inlined they are full precision. `changed` feeds a `0.7` blend, so
  the difference is sub-visible, but it is a real output change.
- **The override order had to survive the move.** The normals probe replaces the picture rather than
  tinting it, so it stays last; the inline keeps that order, which is why the diagnostics block was
  rewritten rather than copied. (The tile view that once sat above the confidence grade was removed with
  the map — §3.)

## 3. The tile map, removed

The overlay had a third, compute-only view: `CS_Tile` read the picture as a fixed 16×16 grid and reduced
it to region readings — the mask's component count and largest share, the enclosed share, and the count
and area of contiguous wide-change patches — which the tile view drew as a per-cell class with five bars.
It was built as the instrument for `docs/ui-isolation-options.md` §5.2's fill, §5.4's arrivals and §5.8's
ratio, all three since closed as measured out, and it was kept afterwards as the tuning instrument for
the two spatial rules that shipped.

**That claim did not hold, so the pass and its targets are gone.** The isolation gate works at a radius
of 1–3 px — a 7×7 box — while a grid cell is 160×90 px at 1440p, so a view 20× coarser than the rule
cannot show what the rule does. Its own view was mostly duplicated per pixel and better: a green cell is
the verdict view at cell resolution, a red one is the motion view at cell resolution *minus* the premise
gate, and a black one is the plain picture. Its one unique contribution was region shape — the published
mask's components and its holes — for a gate that ships off, and that is available exactly from a
per-pixel read of the history alpha if it is ever wanted. What went with the pass:

| item | cost removed |
| --- | --- |
| `CS_Tile` pass | one thread group, 236 slots, ~768 taps a cell group |
| three relaxations | `G²` = 256 rounds each, two barriers a round |
| `texAutoTileKind` | 16×16 `RGBA8`, 1 KB |
| `texAutoTileStat` | 2×1 `RGBA32F`, 32 B |
| six `groupshared` arrays | 6 KB of workgroup state |
| `UIDebugTile` | one uniform, and the class/bar branches in `PS_Restore` |

It was free in the eight variants that do not cross compute with diagnostics, since the pass and its
targets were behind both guards — this is a saving to the four on-builds that ran it, not to the default
path. `docs/ui-isolation-options.md` §6 records the removal with the reasoning.

## 4. Smaller items

- **`changed` is computed under every view.** `saturate(accum.b * UIDebugGain)` fills the motion view's
  red at every pixel, but red is read only by that view; the verdict, confidence and normals views
  ignore it. One `mul_sat` a pixel, and a `[branch]` on the view uniform would cost more than it saves.
  Left.
- **The normals probe.** Three depth fetches and three position reconstructions, already behind
  `if (UIDebugDepthNormal)`, a uniform branch that is false in the shipped view. It costs nothing until
  the checkbox is ticked and then reads the surface it names. Left.

## 5. The step readout

The auto-deadband settles on a level the rest of the overlay cannot show — `docs/verification.md` records
that the step's own value was drawn nowhere, so the only witness was the red it produces. It is now drawn:
the bottom-right corner shows the committed step as a **digit**, 1–8, read from the 1×1
`texAutoStep.r` `CS_Finish` already commits for the next frame's `CS_Accum`. A digit rather than a bar
because it names a number, and it leads the mask by one frame exactly as the corner marker leads the
premise.

It is guarded three ways, so the pixel path, non-diagnostics builds and the toggle-off build pay
nothing in `PS_Restore`: `texAutoStep` and its sampler exist only under `AutoMaskCompute`, the glyph
helpers and draw sit behind `AutoMaskDiagnostics`, and the draw is gated on `AutoMaskAutoStep` — the
value is only read when auto-detect is on. The glyph is a 3×5 bitmap numeral, drawn from UV space, not a font; the box
stays aspect-corrected so the bitmap pixels are square. It is drawn bright red on a darkened box.
`AutoMaskDigit` collects the digit's lit pixels as a 15-bit bitmap, two digits packed to one `#define` and
five `#define`s across the set, so it is one select, one shift and one masked test rather than a branch per
digit. The numeral is inset inside its box:
the level readout (§7) puts three of those boxes side by side on the same grid, so the inset is the gutter
that keeps neighbouring numerals apart. The inset and the darkened box are `AutoMaskCellDigit`, one helper
both readouts call so neither carries its own copy.

The step draw alone takes the compute paths' `PS_Restore` from 45 to 83 slots and 4 to 5 taps, the extra
texel being that one fetch; with the level block (§7) beside it the two together are 130 slots and 6 taps.
The arithmetic sits inside the corner branch, so a pixel outside the corner pays only the predicate.

## 6. The provenance view

The overlay could say whether a pixel was *in* the mask but not *why*. The confidence view reads the
accumulator, which is upstream of retention, so a retained pixel still shows black there — the one reading
that would explain a hole in an element looked like no evidence at all. The provenance view draws the three
ways a pixel enters the mask, off values `PS_Restore` already holds:

- **green** — the verdict claims it in its own right (`step(0.5, AutoAccumB.r)`).
- **magenta** — retention holds it (only with `AutoMaskEstablished`).
- **blue** — only the closing's grow radius reached it.
- **plain** — the mask does not cover the pixel.

**It reads the channels already in hand, so it owns no pass, target or definition and adds no tap.** Green
is the accumulator value the tint already fetched; magenta and blue are the published alpha `PS_Restore`
already fetches for the restore, split at the 0.75 the retention seed uses — 1.0 is claim-worthy, 0.6 is
growth-only. With retention off the alpha is the mask alone, so no pixel reads magenta. The three hues are
far apart on purpose: green against yellow was too close to separate at a glance. It is a fourth view
beside the motion, confidence and normals views, so it is a `UIDebugProvenance` checkbox and not a slider or
a definition, by the same rule the other checkboxes follow.

## 7. The level readout

The clip exclusion tests the rails 0 and 255: a pixel pinned at all 0 or all 255 is saturated rather than
still and earns no protection (`docs/core-model.md`). Whether a game's own black and white sit on those
rails was drawn nowhere — the failure was silent, a region the mask refused with nothing to say why — so
the bottom-right corner now stacks two three-digit readings, **darkest on top, lightest below**, in whole
levels out of 255, in a three-cell block flush with the frame's right edge. Both are the per-pixel
`min(r, g, b)` / `max(r, g, b)` the clip test itself speaks in, taken over the frame (`CS_Accum`), and
they lead the mask by one frame exactly as the step and the corner marker do.

**Both pairs are measured, and a checkbox picks which is drawn**, so whole-frame against outside-mask can
be compared without a recompile: the whole-frame pair is the quantity the clip test acts on, and the
gated pair — pixels the published mask does not cover — is what it acts on once the HUD is subtracted, so
a letterbox bar or a bright HUD cannot set the frame's own extremes. The gate reads the alpha of the
history fetch `CS_Accum` already makes for its `rgb`, so it adds a `step` and a compare, no tap.

**It owns no pass, no new definition and no full-resolution target.** The two `atomicMin`/`atomicMax`
pairs ride `CS_Accum`'s existing `groupshared` zero-then-add shape and are handed over by `CS_Finish` into
one 1×1 `RGBA32F` target — 4×1 `r32u` of tallies beside it — under `AutoMaskCompute && AutoMaskDiagnostics`,
the tightest guard the reading has. That is the rule the structural switches follow: nothing outside the
four compute-diagnostics variants allocates the target or runs the reduction, so every one of the
seventy-four entry points outside those four is byte-identical, and inside them only `CS_Accum`,
`CS_Finish` and `PS_Restore` gain code — `PS_DilateH` and `PS_DilateV` sit in those variants but read
nothing new. What it costs is the compute paths' `PS_Restore`: 83 → 130 slots and 5 → 6 taps, the extra
texel being that one fetch. The digit glyph is shared with the step readout (`AutoMaskDigit`, its 3×5
bitmap set), drawn once per cell on the same grid and inset so neighbouring numerals keep a gutter. The three
level cells and the step box are one cell size, 25.6 by 42.7 px at 1440p, which is one digit's own aspect,
and the block's right edge is the frame's, so the last level column stands directly above the step cell.
The reading is an instrument and not a knob: it changes no verdict, so the mask and the final picture must
be identical with it drawn and not.

## 8. How to verify a change here

`uv run tools/verify_shaders.py check --hashes --opcodes`, before and after, exactly as on the other
paths:

- A change under the diagnostics guard moves only the diagnostics variants' `PS_Restore`; every
  non-diagnostics variant — the eight with the overlay off — must stay byte-identical.
- **The contour crossing is the exception to that first rule, because it is not an overlay change.** It
  lands in the closing both techniques share, so its `PS_DilateH`/`PS_DilateV` delta appears in the
  non-diagnostics variants too; what holds it to the overlay's own standard is that it takes no new sample
  and no new target, so the mask path's **tap** count does not move even where its slot count does.
- The quantization delta and the moved read change **what the views look like**, not what the mask
  decides: neither reads anything the verdict reads, so the mask and the final picture must be identical
  with the overlay on and off. That is the property to check, and it needs the overlay on a game —
  `docs/verification.md` lists the views' scenarios, and an agent cannot run one.
- A change that reaches outside the guard is a change to another path and needs that path's own entry;
  the eight non-diagnostics variants in the report are the evidence it did not.


## 9. The contour view

The contour crossing (`AutoMaskContour`, `docs/core-model.md`) lets the grow radius cross the luma bound
at a tap the mask itself claims. `UIDebugContour` draws **flat yellow** for every pixel the crossing adds,
so it is **gated on `AutoMaskContour`**: the yellow appears only while the crossing is on, and nothing
while it is off. A marked pixel is one not itself claimed, with a claimed cross neighbour whose luma step
to it exceeds `AutoMaskEdge`. Yellow, not orange: the crossing is usually wanted over a warmly lit scene,
where gold in the picture and orange in the view are one colour on screen.

It reads `texAutoAccumB` and `AutoHistory` at the pixel and at its four cross neighbours out to the grow
radius, and it draws through the same `lerp(color, mark, tint * 0.7)` the other views use, unreachable
with `UIDebugMotion` on. Already-claimed pixels (`verdict >= 0.5`) skip the loop, the outer loop exits as
soon as `crossed` turns true, and `AutoHistory` is fetched only where `AutoAccumB` holds a claim. **Its
taps follow the grow radius**, the bound the crossing itself runs under, so the view and the crossing agree
at every radius: a hardcoded one-pixel cross was the first form and it under-drew the crossing at 2 and 3,
which is the bug to look for if the view ever goes quiet at a raised `AutoMaskDilate`.

**It is an upper reading of the population, and it is diagonally blind.** The view tests a pixel's four
cross neighbours; the crossing is the closing's own separable walk, which carries growth diagonally and
propagates through the mask — so a pixel the closing reaches two steps from any claim is no pixel the view
can see. Measured over random claims and a four-level luma, twelve frames at grow radius 1, 2 and 3: the
crossing added 3236 px, the view marked 7622 — **2.4×** — of which 4499 were **already in the plain
luma-bounded mask** and are not the crossing's growth at all, while 113 added px went unmarked on the
diagonal. So the yellow is a bound on what the crossing adds, not a count of it: pixels the plain grow
already covered are drawn as if they were new, and the diagonal fringe is missed. An exact count would
need the closing's own two-pass mask beside the crossing's, which the overlay has no target for.

**A square is the expected reading, not a bug.** With the box on, the luma bound is inert wherever a claim
lies inside the radius, so an isolated claim whose luma is a hard step from the world grows into a
square whose side is twice the radius plus one: measured **9, 25 and 49 px at grow radius 1, 2 and 3**,
against 1 px with the box off, and no mismatch against a square dilation at any radius. Reading a square
yellow block around a lone bright element is that rule and not a fault in the view or the mask.

**A one-pixel crossing was considered and not taken.** Capping the crossing at a single pixel is the one
narrowing with a real functional effect: it would hold the halo at 9 px instead of the square and
save 14–17 slots in this pass, but it would also stop sealing a soft edge out to the tuned radius, and it
would break the property above — that the view's taps follow the grow radius and agree with the crossing at
every radius. Capping the luma step instead would refuse the case the crossing exists for, a glyph edge far
past the bound; requiring a claim on the rim changes almost nothing; requiring a thin contour is
`docs/ui-isolation-options.md` §5.2's own trust test, already recorded there as measured out.

**It owns no pass, target or definition**, and the mask itself is untouched by it: it reads values
`PS_Restore` already fetches or fetches its own behind its own toggle. On the pixel path it takes the
restore from 8 slots and two taps to 120 and twelve; the mask, the final picture and every entry point
outside the four diagnostics variants are unchanged. That is the property to check — `docs/verification.md`
names the scenarios the crossing itself needs a game for.
