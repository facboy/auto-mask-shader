# Performance

Where the frame's cost sits, measured off the compiled bytecode rather than the source, and the changes
that measurement justified. Every pass is a full-resolution read and write, so what the frame pays is
the bytes moved more than the instructions run; §18 is that ledger.

Every figure here is the pinned endpoint's `fxc`, through `tools/fxc_endpoint.py`. Where a section quotes
a before and after, the "after" is what the current shader compiles to; a figure that disagrees with the
report is stale, and `check --hashes --opcodes` is what settles it — the count is re-derived in the check
from the assembly the compiler returned, so it is the compiler's answer and not a note about one.

## 1. What the assembly shows

`uv run tools/verify_shaders.py check --opcodes` reports a static slot count per entry point, a
compile-time figure. The two closing passes compile to runtime loops, and a slot count hides both how far
the loop runs and which of its steps do any work. Read off `tools/.work/PS_Dilate*.asm` at the shipped
defaults, the samples a pixel actually costs:

| pass | samples/px, gate off | gate on |
| --- | --- | --- |
| `PS_DilateH` | 6 | 6 |
| `PS_DilateV` | 5 | 9 |
| closing, both passes | **11** | 15 |

`PS_DilateV`'s fifth tap is the held edge's back-edge, which §16 rides on that pass whatever the checkbox
says.

§16's held-edge test is a checkbox rather than a gate and ships off, so it is not in that table: with it
ticked `PS_DilateH` takes the history's centre luma, four neighbour lumas from each of the two frames, and
the counter's fetch — ten samples beside the six above, so the pass pays sixteen and the closing
twenty-one. `PS_DilateV` takes no extra tap: it already reads the counter it copies.

The closing is the heaviest part of the full-resolution chain at every shipped setting, against the
accumulator's 8 static samples, four of them `AutoMaskNeighbour`'s admission taps behind a branch that
ships off, so the default path issues four. The accumulator's static count is what moves under a switch —
151 under `AutoMaskDepthMotion` against 92 without — and its samples do not: the depth block takes no
back-buffer tap. §2's bound took the closing from a fixed seven-tap window (16 + 16 samples, 51 and 71
static) to 8 + 8, §5's skipped centre step to 6 + 6, and §6's luma hand-off to 6 + 3. §7's store fold
hands the vertical pass one more back-buffer tap — the frame §3's store pass read — taking the closing to
6 + 4, and §16's counter copy one more, to 6 + 5, in exchange for a whole full-resolution pass.

The one part of the shipped chain the per-pixel table cannot carry is the pixel path's own reduce.
`PS_Motion` (27 slots) reads four taps a coarse texel over a 16×16 grid and `PS_MotionAvg` (24) sums
256 of those in a 1×1 pass, so ~1,280 taps a frame stand in for every pixel — a figure of its own scale
rather than a per-pixel cost, and its two passes are the only sub-resolution ones at the defaults.
Compute removes the pair outright in place of `CS_Accum`'s in-pass tally and `CS_Finish`
(`docs/performance_compute.md` §1), so it is the shipped pixel default that pays it.

## 2. The taps neither radius wants

Both loops ran `AUTOMASK_DILATE_MAX` either side whatever the sliders say, so at the default **Mask grow
radius 1** and **Isolation radius 1** the loop took seven taps where three carry either term. A tap past
both radii feeds neither: `inRange` is false, so the closing term is zero, and the isolation count is
gated on `abs(i) <= reach`, so that term is zero too.

Bounding each loop by `min(max(r, reach), AUTOMASK_DILATE_MAX)` cuts the closing roughly in half with
identical output. It costs a handful of static instructions — the `max`, the `min` and the `ftoi` that
reads the bound — for 3 taps at the defaults against 7. The explicit `AUTOMASK_DILATE_MAX` term is not
redundant: both sliders cap at 3, so it never tightens the bound, and it is what keeps the loop tied to
the constant rather than to the sliders alone.

## 3. The store's second render target

`PS_Store` and `PS_StoreFrame` were two full-resolution passes reading the same `BackBuffer`, one
multiplying by the mask and one copying to the history target. `PS_Store` returns the masked pixels and
writes the untouched frame to `texAutoHistory` through a second `SV_Target1`, so the pass count drops by
one and a full-resolution back-buffer read with it. §7 then took the pass itself.

The offline check parses `RenderTarget1` for it, so a second target a later edit adds cannot hide from
the wiring cross-check.

## 4. Both back-edges, folded into the closing

`PS_Copy` carried `texAutoAccumB` back to `texAutoAccumA` so next frame's accumulator reads the state this
frame produced, and `PS_CopyDrift` did the same for the drift pair. Neither can be **deleted** — the
accumulator must read one side while writing the other, and ReShade runs one fixed pass list per frame —
but both can be **merged** into `PS_DilateH`, the only full-resolution pass that already reads the
accumulator: it takes the centre tap of `texAutoAccumB` anyway, so writing that value to `texAutoAccumA`
as `SV_Target1` is the copy at no extra sample, and its read of `texAutoDriftB` for `SV_Target2` is the
drift copy, which costs one read — no other pass reads the drift channel — but no longer a pass or a
dispatch. Two full-resolution passes go with them.

The overlay in `PS_Restore` moved from `A` to `B` with the fold. The drift writer stays `texAutoDriftB`
and the reader `texAutoDriftA`, so the pair keeps its `A`-reads/`B`-writes convention. The drift fold is
behind `#if AutoMaskCompute == 1`, since the pixel path
has no drift channel: the shader has two `PS_DilateH` signatures under the guard, differing only by
`SV_Target2`.

The merge is only legal because the host samples a *different* texture than it writes: ReShade errors
`3020` on a pass that samples a texture it also uses as a render target, which is why the copies had to
be passes of their own and why they cannot fold into `PS_Store`, which already reads what they write.

**Why the merge is trusted to bind.** ReShade's `effect_parser_stmt.cpp` accepts
`RenderTarget0`..`RenderTarget7`, stores them by index in an 8-slot `render_target_names`, and
`runtime.cpp` binds each to an RTV and appends its format to the pipeline, so `RenderTarget1` and
`RenderTarget2` are honoured. Two constraints come with it: every target in a pass must share its
dimensions, which holds (`BUFFER_WIDTH × BUFFER_HEIGHT` throughout), and `SRGBWriteEnable` would require
*every* target to be `RGBA8`, so it must stay **off** on this pass, which writes float formats
(`docs/performance_compute.md` §3). ReShade defaults it to false and the shader never sets it.

## 5. The loop's own centre step

Each closing loop still ran an `i = 0` step after the bound above, and every one of its contributions was
already in the centre tap the pass takes before the loop: at zero offset the sampled luma *is*
`lumaCentre`, so `AutoMaskEdgeKeep` returns `1`, and the neighbour *is* `centre`. So `nearby`, `column`,
`diagDown` and `diagUp` seed from `centre` directly and the loop `continue`s on `i == 0`:

- `PS_DilateH`: `nearby = step(0.5, centre.r)` before the loop, `if (i == 0) continue;` inside it.
- `PS_DilateV`: `nearby = centre.g * AUTOMASK_COUNT_SCALE`, `column = diagDown = diagUp = centre.b`, and
  the same skip. `mask` needs no seed, since `centre.r * 1` cannot exceed `mask`.

The centre step was one of the three offsets the bound leaves at the defaults, so skipping it drops the
closing from 16 samples a pixel to **12** (gate off) and from 22 to **16** (gate on). The `continue` and
the four seeds are the only static cost — a handful of slots on each pass — and the branch is on the loop
index, so it is uniform across the wavefront rather than divergent.

## 6. The luma both closings compute

`PS_DilateH` published the centre verdict so the vertical pass can count a column and a diagonal off taps
it already takes, but published neither luma, so `PS_DilateV` computed both a second time from the
frame — a back-buffer read per tap plus one at the centre, for a bound the pass next door had just
derived. Nothing but `PS_DilateV` samples `texAutoDilate`, and its `.a` was written as a constant `1.0`
and read by nobody, so the channel carries the luma instead: the horizontal pass stores `lumaCentre`
there, and the vertical pass reads `centre.a` and the `.a` of the `tex2D(AutoDilate, uv)` tap it already
takes. The closing drops from 12 samples a pixel to **9** with the gate off and from 16 to **13** with it
on; `PS_DilateH` 51 → 50 slots and `PS_DilateV` 71 → 67, with every other entry point's bytecode
unchanged.

The catch is the grid, and it is why the `.a` is a luma and not the raw colour. `texAutoDilate` is
`RGBA8`, while `AutoMaskEdgeKeep` compares `abs(luma - lumaCentre) * 255` against the integer
`AutoMaskEdge`, so a tap whose edge lands within a level of that threshold can read on the other side of
it and the vertical pass's mask can differ from the closing it replaces at those taps — by one level of
the comparison, at a contour of the threshold's own width and no other. A closing exists to absorb soft
edges and its radius is stepped in whole pixels, so a one-pixel disagreement at one contour is inside the
feature's own resolution. Carrying the luma unquantized would remove even that, but needs a channel at
least as precise as the luma's own 1/255 scale, and none is free — `texAutoAccumB`'s `.a` is the
pinned-colour flag `PS_Motion` reads.

## 7. The store target, folded into the closing

`PS_Store` wrote the untouched frame to `texAutoHistory` and `frame.rgb * mask` to `texAutoFrame`, and
`PS_Restore` then did `lerp(live, stored, mask)`. The mask is binary, so at 1 that lerp returns `stored`
— which is `frame`, the multiply by one — and at 0 it returns `live` and `stored` is never read: the two
targets hold the same pixels. So the store target, and the map the closing published for it, both go:
`PS_DilateV` returns `float4(frame.rgb, mask)` into `texAutoHistory`, and the restore reads the frame back
off that alpha.

It has to be the vertical closing. Whichever pass writes the history must know the settled mask, and only
that pass does — so the frame and the mask go into one `float4` from one pass, rather than the frame from
`PS_DilateH`, which would leave the vertical pass sampling a target it writes (error `3020`). The
accumulator already read the history earlier in the frame, so it is safe to write there; only the rgb is
its comparison, and the alpha it now carries is why both accumulators read `.rgb`. `PS_Store` and its
dispatch are gone.

A full-resolution pass goes, and two full-resolution targets (`texAutoFrame`, `texAutoMap`) with it —
~29.4 MB of VRAM at 1440p — together with ~58.8 MB a frame of traffic. The restore also reads back one
target fewer, the frame and the mask arriving in a single fetch. The check parses every `RenderTarget`,
so a target a later edit adds to a pass cannot hide from the wiring cross-check.

## 8. The closing's dead out-of-radius taps

The horizontal loop spans `min(max(r, reach), AUTOMASK_DILATE_MAX)` and sampled the frame once per offset
for that tap's luma. Every offset past the grow radius is dead to that sample: `AutoMaskEdgeKeep` returns
zero for it whatever the luma reads. The sample is now inside an `if (inRange)` — `keep` is 0 elsewhere,
which is what the old `AutoMaskEdgeKeep` returned for those offsets anyway, so the mask is identical. The
branch is the loop index against a uniform radius, so the wavefront stays agreed.

What it pays depends on the settings, and there are none at the shipped defaults: with the two radii
equal every offset of the span is within the grow radius. It pays where the loop spans past `r` — **Mask
grow radius 0**, or isolation wider than growth — where the dead offsets' frame taps go. At grow 0 with
the default isolation the loop keeps its two accumulator taps and drops both frame taps, so
`PS_DilateH`'s loop goes from four samples a pixel to two, at a price of 3 static slots, 50 → 53. Only
`PS_DilateH`'s bytecode moves.

## 9. The depth store, folded into the closing

`PS_StoreDepth` was a full-resolution pass whose only job was to leave this frame's linearized depth for
the next frame's comparison, in a target of its own because the accumulator reads it earlier in the frame
and a pass cannot read what it writes. The closing already runs after that read, so the write is a second
render target on `PS_DilateV` under the same `AutoMaskDepthMotion` guard — the shape of §7. One
full-resolution pass and its dispatch go on the depth path; the target and its write stay, so nothing is
saved in bytes. It costs `PS_DilateV` four static slots (68 → 72) and moves nothing else: only
`PS_StoreDepth`'s removal and `PS_DilateV`'s bytecode change, across the eight variants that compile the
depth check in.

## 10. The drift store, re-centred into half precision

`texAutoDriftA`/`B` stored the long-baseline average outright, which forced `RGBA32F`: an average sits
wherever the pixel's colour sits, and the creep toward a one-level gap — 0.0083 levels a frame at the 2 s
default — is under an `RGBA16F` half-ulp above level 31 (0.0156 there, against 0.0078 in the band below),
so a half-precision average sat frozen rather than following the pixel. A frozen average failed both
ways: it could not accumulate a sub-level shift, so the channel did nothing on the bright half of a sky,
and it could not close on a static pixel either, so a pixel left a level away from it read as moving for
as long as it held (`docs/compute-path.md`).

The pair stores the average's **offset from the frame** instead — `drift - now` — and the average is
reconstructed by adding the frame back. Every stored value is then inside `AUTOMASK_DRIFT_LAG` deadbands
of zero, where the same half-ulp resolves the creep, so both targets are `RGBA16F` and the pair is half
the size: ~59 MB at 1440p against ~118 MB, and ~118 MB a frame of traffic against ~236 MB. No new data is
needed for the reconstruction: the base is the frame the offset was taken against, which is `now` in
`CS_Accum`, and the closing stores that same frame as the history's `.rgb`, so next frame's read takes it
from the `AutoHistory` tap it already makes. The closing's back-edge needs nothing: the offset it carries
from B to A is already taken against the frame it is storing into the history, so the copy stays verbatim.

Only `CS_Accum`'s bytecode moves, and it costs 2 static slots — 194 → 196 without the depth check and
255 → 257 with it, across the four compute variants. The reconstruction inherits the history's `RGBA8`
half-level quantization, so a pixel sitting exactly on the drift ramp's foot can land on the other side
of it — the same order as §6's one-level move. That makes it arithmetic inside a feedback loop rather
than a format swap, so a game is what confirms the channel still reads as it did.

## 11. The depth-only mode's picture ramp

`AutoMaskDepthOnly` picked the world-drawn reading with a ternary inside the depth block:
`motion = AutoMaskDepthOnly ? AutoMaskDepthMoved(...) : max(motion, AutoMaskDepthMoved(...))`. fxc
flattens that small a body to a `movc` — it did so for a plain `if` as well — so the picture's own ramp
was built either way and discarded under the tick. Both accumulators now build it inside an explicit
`[branch] if (!AutoMaskDepthOnly)`, the one directive fxc honours as real flow control; the `.asm` shows
the ramp inside `if_z cb0[1].z`.

The cost is one static slot on each depth variant's accumulator, `PS_Accum` 150 → **151** and `CS_Accum`
257 → **258**, and the depth-off path is byte-identical: only the eight `*-depth` variants' two
accumulators move. What it buys is runtime, only while the tick is on: `PS_Accum` skips one `smoothstep`
and its `max` (7 instructions) and `CS_Accum` skips two `smoothstep` calls and two `max` (14), per pixel,
in the full-resolution pass that is already the heaviest on the compute path. With the tick off the
branch is taken and the ramp runs as before, trading the flattened `movc` for a branch — roughly neutral.
The condition is a uniform, so the whole wavefront takes one side. Nothing else in the block is
skippable: `maxDiff` and `maxDrift` still feed `stable`, the next frame's average and the histogram.

## 12. The measured step's fetch, branch-guarded

`deadband = AutoMaskAutoStep ? clamp(tex2Dlod(AutoStep, …).r, 1.0, 8.0) : AutoMaskDeadband()` selected
between the measured step and the slider, and fxc emitted the fetch ahead of the `movc` — so the 1×1
`texAutoStep` was sampled at every pixel of `CS_Accum` and thrown away whenever the toggle was off, which
is its default. It now builds `AutoMaskDeadband()` and refines it inside `[branch] if (AutoMaskAutoStep)`,
putting the fetch in `if_nz cb0[3].y` so the toggle-off path takes the `else` alone and issues no sample.

`CS_Accum` 195 → **197** and 256 → **258** with the depth check: two static slots for one fetch off every
pixel, the fetch being one of the six taps the accumulator took unconditionally. Re-measured by reverting
the branch to its ternary in `tools/.work/`: 195 and 256, so the pair above is the branch's own cost and
§17's 197/258 is what ships. Only the four compute variants' `CS_Accum` moves; the pixel path has no
`AutoStep` to fetch. It is the same shape as §11 and it is the last dead per-pixel tap on the compute
path.

## 13. The anti-bloom pass

`PS_AntiBloom` runs on the build every user compiles by default — `AutoMaskAntiBloom` defaults to `1`.
Read off `PS_AntiBloom.asm` it is seven static slots and two samples, the same order as `PS_Restore`'s 8
and 2 and a fraction of the closing's 266 and 79. What no table carries is its traffic: it binds no render
target — it reads `BackBuffer` and `AutoHistory` and writes the live back buffer — so the `texAuto*`
target tables miss it, and its two reads and one write move ~44 MB a frame at 1440p outside the frame's
per-target accounting.

It is accounted, not saved. **Folding it into the closing fails on placement**: the blacking must land
after the pass that reads the frame the history is stored from, and a pass that names render targets does
not write the back buffer, which every pass here that names one relies on
(`docs/performance-openings.md` §8). **Removing it fails on what it is for**: blacking the masked pixels
is what keeps a bloom pass downstream from picking the UI up, and the restore puts the real pixels back,
so the final picture is unchanged.

Re-read for a fold, it leaves none that is cheaper and lossless. Its seven slots are one `BackBuffer`
tap, one `AutoHistory` tap, the `step`/`movc` mask and the `mul`. Sourcing the frame from
`AutoHistory.rgb` instead drops the `BackBuffer` tap and one slot, 7 → 6, but the history is `RGBA8`, so
every pixel the pass leaves standing would reach the bloom pass a level coarser than the live frame it
replaced. Nothing else is hoistable: one texel of mask, one texel of frame, one multiply.

The switch is a base axis of the check's crossing rather than a crossed one, so the pass is compiled into
eight of the sixteen variants and out of the other eight. The `antibloom-off` builds drop only this pass,
so it is the whole of what the switch buys and pays.

## 14. The isolation gate's test, skipped when its checkbox is off

The gate's per-offset taps were already conditional (§15), but its **test** was not: the box share
(`nearby < AutoMaskDensity * 0.01 * side * side`), the line count (`best`) and the `mask = 0.0` that
follows ran at every pixel of `PS_DilateV` even though `AutoMaskIsolated` ships at `0` and discards the
result. The `.asm` shows the whole test — thirteen opcodes, from the `side`/`floorLine` setup through the
`movc` — plus the `ine` that formed the gate's own predicate, sitting unconditional after the loop. It is
the same shape as §11 and §12: a live checkbox that selected rather than branched, because the condition
is a uniform and fxc flattened the `&&` into straight-line code. The test now sits inside
`[branch] if (AutoMaskIsolated)`, so the off path issues one `if_nz` and none of the arithmetic.

It costs `PS_DilateV` one static slot, 68 → **69** on the pixel path and 72 → **73** with the depth check,
and moves no other entry point: all sixteen changed hashes are `PS_DilateV`, the four base variants at
each of the four compute/depth settings. `rowCount`, the `side`/`floorLine` setup and the `best`/`nearby`
comparison move inside the branch with it, since their only reader is the test. What the off path keeps is
the `column`/`diagDown`/`diagUp` seeds, which are the centre tap's own channels and so already in hand.
The horizontal pass is not touched: its row count is a float add plus the count's own `step`, and forcing
it into a branch cost `PS_DilateH` +3 slots.

§14 is the third instance of the mistake the shipped-variant rule in `AGENTS.md` names — an off default
read as an exemption rather than a variant, so a branch inside a pass was left computing what the switch
discards. §11 and §12 are the first two; §14's is on the shipped default itself, which is why it went
unexamined for so long.

## 15. The retention walk, behind its checkbox

`AutoMaskEstablished` adds a walk of both axes in `PS_DilateH` to hold an element's animating parts while a
claimed masked pixel sits beside them, and to fill a hole the mask surrounds on an axis, plus the
claim/growth split in `PS_DilateV`'s alpha write that keeps the hold in place. It is a live checkbox with a
live reach (`AutoMaskEstablishReach`) and colour bound (`AutoMaskHue`), so none is a variant: the branch and
the bounds are compiled into every variant and the walk's cost is a runtime question.
`PS_DilateH` 53 → **161** on the pixel path and 56 → **165** with compute — the reach of 16 walked two ways
from the centre, one predicate each, plus the two `tex2Dlod` taps a step. `PS_DilateV` 69 → **73**, or 77
with the depth check: the alpha write and its claim test. The static rise is the unrolling the `[loop]`
directive suppresses at run time, not code that runs: the walk is gated on the checkbox, on the pixel having
dropped, and on one of its own history or a claimed neighbour being present, so the pixel path the checkbox
defaults to issues one `if_nz` and none of it. Nothing here is a variant's cost: with the box off the walk
and the claim split are both skipped and the published mask is byte-identical.

**The opener's rim taps are taken off the closing's own.** The outer branch holds `mask < 0.5`, so the block
is entered only for a pixel not already in the mask, and it is then opened by its own history or by a claim
beside it. That pre-test does not have to sample: the closing loop already reads `texAutoAccumB` at `i = ±1`
for the mask and the box count, and the verdict it derives there *is* the row's two sides. Capturing it in a
`rowNear` accumulator costs a `max` inside the loop, and drops the two `tex2Dlod` taps the older opener took
for the row. The column's two sides are not on that axis, so they are read with two `tex2Dlod` taps, and only
where both the row and the history left the walk shut — a bar's hole, whose claim is beside it on the row,
pays neither. A pixel that opens on its own history pays the history tap alone, exactly as before. The
reach's own `floor`/`ftoi` setup stays inside the walk branch, so a pixel that opens neither door pays
nothing for it. On an offline bar-with-holes scene the block's fixed opener falls from 5 samples a pixel
(one history tap and the four rim taps) to 1–3 — one where a row claim opens the walk, three where the
column has to be read — and over the whole frame the block falls 6.8 → 4.9 samples a pixel; the opener was
cross-checked against the shipped rule over 40,000 randomised grids with no disagreement. It is the same
class of dead per-pixel tap as §12 and §14, and the claim split in `PS_DilateV` is one `movc` rather than a
second early `return`, so the depth store and the frame write are emitted once instead of twice.

**The walk steps outward, and skips the frame tap a claim would refuse.** Walking `k = 1..reach` from the
centre means a hole whose claim sits a pixel or two away — the case the fill exists for — breaks at the
first step rather than after the whole reach, while a hole wider than the reach still pays in full. Each
side is read only while it is still open, so a side already met is not fetched again, and the frame is read
only where the tap carries a claim: without one `AutoMaskHueStep` cannot pass, so the sample is dead — the
closing's §8 rule one scope in. On an offline bar-with-holes scene, averaged over every non-mask pixel, the
walk's verdict taps fall from ~56 to ~9 and its frame taps from ~53 to ~1, and the published mask is
identical; the new walk was cross-checked against the shipped rule over 40,000 randomised grids with no
disagreement.

**The fill's two-sided door is what bounds it.** An element's own edge has claim on one side only, so a
pixel there is held only if it carried the mask itself; a pixel the mask surrounds on the row or the
column is held whatever its own colour did. Without the two-sided requirement the fill would re-open the
creep the claim/growth split closes: a hole is a gap in a claimed region, so a one-sided door would let a
pixel just outside the element rest on the inner claim and walk the mask outward a pixel a frame. The
row witness the closing loop already carried is what makes the door cheap, and holding a pixel marks it
claim-worthy in `texAutoDilate`'s `.b`, so a fill only has to reach the hole's rim and the next frame
carries it in.

**The hold must not seed the closing.** A hold is written into the horizontal pass's output, so the vertical
closing grows it like anything else, and if the published alpha treated that growth as a claim too, the two
would feed each other: the growth seeds the hold, the hold seeds the growth, and the mask walks a band into
the world below a bar one pixel a frame, widening with the reach. The split in the alpha write is what stops
it — verdict-claimed and retention-held publish 1.0, closing-growth-only publishes `AUTOMASK_ALPHA_GROWTH`
(0.6) — and the growth value sits clear of the readers' own `step(0.5, ...)` line, where 0.5 could not,
since 0.5 is not representable in the alpha's 8 bits and the store could land it under the line and drop
the growth from the mask.

**What is left, and one opening measured out.** The block is down to one `AutoHistory` tap plus the two
column taps on a pixel the closing did not mask — ~2.25 samples a pixel of the screen at **Mask grow radius
3**, against the horizontal pass's own 6. The one sample the closing loop cannot hand over is the
**column**: the row's two sides ride the loop's own `texAutoAccumB` taps, the column's are off its axis.
An **inside-an-element probe** — skip the column unless the pixel has a claim a couple of pixels out along
its row, true through a wide element and false in open scenery — was built and then **measured out**: it is
worth ~1.5 samples a pixel of the screen, but that is ~5% of the full-resolution chain (the closing's 11
samples dwarf retention's 2.25) and, at the reported ~0.2 ms, a saving inside the run-to-run noise. Against
that it drops a real hold — one whose only claims lie on the pixel's column, a thin vertical or horizontal
element or a glyph gap — and its row captures cannot be gated cheaper than they cost. Not worth the
behaviour, so the column read stays unconditional and no uniform was added.

**The column read also cannot ride the closing, which is why the tap remains.** `PS_DilateV`'s own loop
samples `texAutoDilate` down the column, but that target carries the horizontal pass's *closed* mask, its
count and its claim, not the raw verdict the walk tests, so the loop's taps cannot serve it; retention would
have to bind `texAutoAccumB` in the vertical pass and take the taps anyway, and moving the block there would
land it after the closing that grows a hold down the column, changing the mask. It relocates the free axis
rather than removing it, so it saves no sample. The `rowNear` capture the door does use costs three opcodes
in the closing loop's body (`ge`, `and`, `max`) for **every** build, retention on or off; gating them was
tried and measures **dearer** than the work it drops (`PS_DilateH` 161 → 167 static, and more executed a
tap), so it stays unconditional — the §14 shape arrived at the opposite conclusion, where the branch is the
dearer side.

## 16. The held-edge test and its counter, behind a checkbox

`AutoMaskEdgeHold` adds one block to `PS_DilateH`: this pixel's luma, its previous frame's luma from the
history, four neighbour lumas from each frame for `AutoMaskEdgesHeld`'s eight comparisons, one fetch of the
counter, and one store. It is a live checkbox with live bounds and a live rise/fall pair, so the block is
compiled into every variant and its cost is a runtime question.

`check --opcodes`, static slots per entry point, before and after:

| entry point | variant | before | after |
| --- | --- | ---: | ---: |
| `PS_DilateH` | default | 163 | **266** |
| `PS_DilateH` | compute | 167 | **269** |
| `PS_DilateH` | depth | 163 | **264** |
| `PS_DilateV` | default | 77 | **79** |
| `PS_DilateV` | depth | 81 | **83** |

The closing is now the heaviest pass on **both** paths: 266 against `CS_Accum`'s 197 on the compute path,
where `docs/performance_compute.md` §1 previously gave that title to the accumulator. The 103 slots are the
eight luma samples, the four `AutoMaskEdgeHeld` bodies inlined four times by `AutoMaskEdgesHeld`'s `max`
nest, and the counter's fetch, arithmetic and store. Almost all of it is **static** rather than executed:
with the box clear the branch is not entered, so an off build pays the code size and none of the samples.

**The branch is on uniform state alone, which is the design constraint rather than a tidy-up.** The setting
and the premise are both frame-wide, so the guard is a branch on a constant buffer value and a build with
the checkbox off skips all eight taps and the counter fetch. Adding `mask < 0.5` to the same condition was
rejected on the same grounds §14 measured: the extra predicate buys nothing when the term is off and costs a
test per pixel when it is on. The test also cannot move to `PS_DilateV`: that pass writes `texAutoHistory`,
so reading it there is a read-write hazard. The counter itself must ping-pong for the same reason the drift
pair does, which is why it rides as an extra render target on both closing passes rather than as a store in
one.

**Why it is worth the taps.** It is the only term that protects thin interface over live world, where no
pixel of the element is ever stable and so no other rule in the shader can act: growth stops at the luma
bound, the crossing needs a claim beside the stroke, and the gate needs a claim to count. Eight samples, one
fetch and one full-resolution `R16F` pair, behind a checkbox that ships off, is the price of that case
existing at all.

**The pair is allocated whether or not the box is ticked**, which is 2 bytes a pixel each — 7.4 MB apiece at
2560×1440, 14.7 MB for the two. That is the standing cost of the live-checkbox choice, and it is the one
place this term breaks the "a feature with a target of its own gets a definition" rule. It is deliberate: the
counter has no channel to live in on either path, and a definition would double the compile check's variant
count for a term that ships off. The alternative — folding the counter into the accumulator — does not work,
because `PS_DilateH` writes the accumulator's whole `float4` back through `carry` every frame, so none of its
four channels is free.

## 17. Openings left

- **The isolation gate's four taps a loop step — measured, and left.** The four counts are runs of
  `2·reach + 1` pixels *through* the pixel, so a 3×3 gather holds only the `reach = 1` case: at
  **Isolation radius 2** or `3` each run is 5 or 7 pixels long, so it would be **wrong** rather than
  merely unprofitable. The current form already reads each line once (the row tap doubles as the column
  tap). The gate's own addition is the two diagonal taps, taken only while its checkbox is ticked: at the
  defaults, `PS_DilateV` 5 → 9 samples a pixel when the gate is switched on. What the four runs already
  get for free is the box share and the column count, both read out of the one `texAutoDilate` tap per
  offset.
- **The accumulator's static footprint — arithmetic, not an opening.** `PS_Accum` (92, or 151 with the
  depth check) and `CS_Accum` (197, or 258) carry the pinned-colour count's four `eq` groups of three
  `and`s each. The count feeds `stable` and the changed/active tally, so it is computed on both paths
  whatever else changes; there is no cheaper form to fold into. `AutoMaskClipped` returning `int` rather
  than `float` is a separate, smaller pin with no cost either way —
  `docs/refactor-candidates.md` records it as a bytecode-stability choice made during a fold, not a
  performance decision.
- **The move-memory clamp's uniform test — measured, and left.** `AutoMaskMoveMemory > 0.0` guards the
  banked-debt clamp inside `AutoMaskDecay`, and fxc flattens it to a predicate and a `movc` rather than a
  branch: `PS_Accum.asm:249-253` is `lt r3.w, l(0), cb0[0].w`, a `mul` and a `max` inside a one-line
  `[branch] if`, then the `movc` that selects the clamped value. It is the same shape as §11, §12 and
  §14, but not the same conclusion: the branch's slot is paid at every setting, while the `mul` and
  `max` it skips per pixel are wanted at the default — `AutoMaskMoveMemory` ships at
  `2.0 × AutoMaskTargetFPS`, so the clamp runs almost every frame a pixel is falling, and only `0` turns
  it dead. Adding `[branch] if` costs one static slot on each accumulator (92 → 93, 197 → 198; the depth
  variants 151 → 152, 258 → 259) to speed up `0`, the low end whose own tooltip is "forgets a move the
  frame after it happens". Measured and left, on the trade rather than the arithmetic — the same
  wrong-way-round trade `docs/performance_compute.md` §5 refuses for the drift channel.
- **The held edge's counter copy — measured, and left.** `PS_DilateV` reads `texAutoEdgeB` and writes it to
  `texAutoEdgeA` every frame whatever the checkbox says, so a build with the box clear still moves 14.75 MB
  a frame for a counter nothing reads. Guarding the read — `edgeCopy = 0.0` then `[branch] if
  (AutoMaskEdgeHold)` — is behaviour-identical, since the horizontal pass already stores 0 while the box is
  off, so the first toggle-on frame starts from 0 either way. It measures **4 static slots, 79 → 83**
  (`PS_DilateV` becomes the same 83 the depth variant is, which is not a coincidence: that variant's extra
  slots are this target's). Four slots on the closing's vertical half for 7.4 MB of 450 — 1.6% of the frame,
  against the ~5% §15 measured out. It is the §14 shape again, where the branch is the dearer side.

All four are instruction-level and closed. The one opening left is the pixel-path drift question, a
full-resolution pass rather than an instruction, which `docs/performance-openings.md` §6 collects.

## 18. The frame's bytes

`check --opcodes` counts instructions; the cost sits in the bytes moved. At 2560×1440 a full-resolution
target is 14.75 MB at `RGBA8`, 29.49 MB at `RGBA16F` and 7.37 MB at `R16F`. Each fetch below is one per
pixel of the frame, at the shipped defaults with every checkbox clear:

| pass | fetches | writes | MB a frame |
| --- | --- | --- | ---: |
| `PS_Accum` | `BackBuffer`, `AutoHistory`, `AutoAccumA` | `AccumB` 29.49 | 88.5 |
| `PS_Motion`, `PS_MotionAvg` | 1,280 scattered texels | 1 KB | — |
| `PS_DilateH` | `AutoAccumB` ×3, `BackBuffer` ×3 | `Dilate` 14.75, `AccumA` 29.49, `EdgeB` 7.37 | 184.3 |
| `PS_DilateV` | `AutoDilate` ×3, `BackBuffer`, `EdgeB` | `History` 14.75, `EdgeA` 7.37 | 88.5 |
| `PS_AntiBloom` | `BackBuffer`, `AutoHistory` | back buffer | 44.3 |
| `PS_Restore` | `BackBuffer`, `AutoHistory` | back buffer | 44.3 |

**~450 MB a frame, ~27 GB/s at 60 fps.** That is a ceiling rather than a DRAM figure: the closing's `±1`
taps and the held edge's 3×3 window read cache lines the centre fetch already pulled, so what reaches
memory sits between it and the ≥300 MB floor `docs/performance-openings.md` §1 carries.

Two facts the slot counts cannot show. **The closing is 273 of the 450** — 61% of the frame's traffic in
its two passes, against the accumulator's 88.5. And **the accumulator's ping-pong alone is 59 MB of its
88.5**: `AccumA` is read and `AccumB` written once a frame each, 16 of its 24 bytes a pixel, which is the
floor any accumulator on this design pays.

VRAM at the defaults is **103 MB** across six full-resolution targets (`AccumA` 29.49, `AccumB` 29.49,
`History` 14.75, `Dilate` 14.75, `EdgeA` and `EdgeB` 7.37 each). `AutoMaskCompute=1` narrows `AccumA` to
`RG16F` (−14.75) and adds the drift pair (+58.98), for 147 MB; `AutoMaskDepthMotion=1` adds a
full-resolution `R32F`, for 162 MB with both on. No target in the first figure is droppable — §2–§10 took
the ones that were.

The one cost the table cannot carry is what a *ticked* box adds. §16's held edge puts ten more fetches
in `PS_DilateH`, four of the frame and six of a target, so a frame with it on moves ~140 MB more through
the pass that is already the heaviest.

## 19. The level count the history already holds

The comparison rounds both samples onto the eight-bit grid, and only one of them needs it. `texAutoHistory`
is `RGBA8`, so its sample is a whole level: multiplying it by 255 lands back on that level exactly, so the
round on it is a no-op. Both accumulators take the history's count that way and keep the round on the live
sample, whose depth is the game's back buffer. `PS_Restore`'s `lerp(live, stored.rgb, step(0.5,
stored.a))` is a select, its weight being 0 or 1: the ternary yields `stored.rgb` itself where the lerp
yields `live + (stored.rgb - live)`, so it is the more accurate of the two; what lands in an eight-bit
back buffer is the same byte either way.

The bytecode moves on `PS_Accum`, `CS_Accum` and `PS_Restore`, so the slot counts quoted elsewhere in this
file and in `docs/performance_compute.md` are one change out of date; `check --hashes --opcodes` is the
command that re-takes them.
