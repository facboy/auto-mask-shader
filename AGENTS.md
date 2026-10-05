# AGENTS.md

Guidance for AI agents working in this repository: the index of rules every task needs. The reasoning
behind them lives in `docs/`, split by subject so a change loads only the part it touches; read that
pointer.

## What this project is

A standalone ReShade shader that **builds its own UI mask** by watching what holds still: a pixel the
game redraws in place frame after frame is HUD, a pixel the world animates is not. A menu's region
holds still and lands in the mask; closed, that region shows moving world and drops out. It replaces
hand-authored mask images — no coordinates to pick, no mask PNG to paint, no per-element configuration.
The mask answers one question per pixel: **is this HUD or not**.

Designed against Kaiser's `UIDetectMulti` pack, a *separate* project on disk (`/mnt/d/git/Reshade-Shaders`)
sharing no code; `docs/review.md` there holds the design history. Credit for the concept, the
store/restore pattern and the anti-bloom suppression belongs to Kaiser (UIDetectMulti) and Brussels1
(the original work). MIT (see `LICENSE`).

## Repository layout

| Path | Role |
| --- | --- |
| `Shaders/AutoMask.fx` | The shader: uniforms, render targets, pixel shaders, two techniques. |
| `Shaders/AutoMask.fxh` | The shared verdict arithmetic both accumulators call, and nothing else. A **code** header — see below. |
| `tools/verify_shaders.py` | Offline compile-and-cost check, and the prose-budget check for the docs. |
| `tools/pyproject.toml` | The `uv` project the check runs under. Deliberately inside `tools/` — this is a shader project, not a Python one. |
| `README.md` | End-user guide: placement order, how to tune, what it cannot do. |
| `LICENSE` | MIT, with the credit line for the concept, the store/restore pattern and the anti-bloom pass. |
| `docs/core-model.md` | How the mask is decided, in full: the verdict, the hold, the move memory, the clip exclusion, the arithmetic. |
| `docs/compute-path.md` | What `AutoMaskCompute=1` changes, in full: the compute passes, histogram, auto-deadband, drift channel, pass order. |
| `docs/verification.md` | The compile check's design, the toolchain, and the end-to-end scenarios that need a game. |
| `docs/editing-conventions.md` | The reasoning behind the prose-budget, annotation, target-FPS and reset-step rules below. |
| `docs/definitions.md` | Glossary of the vocabulary reused across the shader, the README and the docs. |
| `docs/review.md`, `docs/drift-snap-review.md`, `docs/optical-flow.md` | Recorded design history and closed investigations. |
| `docs/ui-isolation-options.md` | Options for reading interface as a region rather than per pixel, none of them scoped. What §6's instrument decides between. |
| `docs/refactor-candidates.md` | The folds that landed in the shader and the check, what was considered and left, and what is deliberately not a candidate. |
| `docs/performance.md` | Where the frame's cost sits, read off the compiled bytecode, the closing-loop, back-edge, centre-step, store-target and depth-only-ramp savings it justified, the anti-bloom pass that ships on by default and the isolation gate's test guarded behind its checkbox, and the openings left. |
| `docs/performance-openings.md` | The savings after `docs/performance.md`: the closing's dead out-of-radius taps, the folded depth store and the drift store's re-centring into half precision, all landed, plus the pixel-path drift channel held open for a D3D9/D3D10 title. |
| `docs/performance_compute.md` | What the two switches that ship off — compute and the depth check — cost when on: the depth block's per-pixel slots, the picture ramp depth-only mode now skips, `texAutoAccumA` narrowed on the compute path, and the measured step's guarded fetch. |
| `docs/performance_diagnostics.md` | What the `AutoMaskDiagnostics=1` build costs, treated as a shipped variant: the overlay's readings drawn in the restore with no pass or target of their own, and the extra sample those readings add. |

The one companion header is **`Shaders/AutoMask.fxh`, and it holds code and nothing else**: the shared
arithmetic both accumulators call, no uniform, `texture`, `sampler` or technique. A header of **authored
data** — pixel tables, coordinates, stored colours, or a tuning value a user edits and restarts — is what
this repo refuses, because every tuning value here is a live slider and configuration in a file would be
a usability regression. The code header is not that: including it changes nothing about the panel, the
targets or the bytecode, and it exists so the two accumulators cannot drift apart. It is included **after
this file's uniforms and targets**, because the dialect has no forward declaration, and the check copies
it into `tools/.work/` and holds it to the comment budget with the shader. **Both files must be dropped
into the ReShade folder together**, which `README.md` says.

There is no build system and no CI beyond the offline check, by design. Never vendor ReShade's headers.

## Core model, in brief

The mask is one full-resolution HUD/non-HUD value per pixel, not one per element; per-element identity is
not attempted. Two techniques, and both placements are load-bearing:

1. `AutoMask` — must be **first** in the effect list, to see the untouched back buffer for the stability
   comparison and the frame it stores. Its last pass blacks the masked pixels in the live frame, so a
   bloom pass downstream has no UI to pick up.
2. `AutoMask_Restore` — must be **last**, putting the masked pixels back on top after the user's other
   effects have run. It is the only pass after which nothing else writes the frame, which is why the
   diagnostics corner marker is drawn there rather than in `AutoMask`.

This shader and `UIDetectMulti` are **alternatives, not companions**: both want those same two slots, so
loading both means one reads a frame the other has already written into. The user avoids that rather than
the shader policing it at runtime, and `README.md` covers it for them.

Every rule below follows from a decision reasoned in `docs/core-model.md`; read it before
changing the verdict, the hold, the move memory, the clip exclusion or the accumulator's arithmetic:

- **Coverage, not magnitude**, is the statistic: the share of each block whose pixels changed at all.
- **The frame sliders are durations.** The verdict step is fixed at 0.5 and the frame count is converted
  into a step per frame, so a slider position is the duration it names. The conversion keeps a hair above
  the exact share (0.504, not 0.5) so the half-precision accumulator crosses the step on the frame it
  should. Keep `AutoMaskFall`'s frames at or under `AutoMaskRise`'s, or the mask lingers over moving
  scenery.
- **`AutoMaskMotion` is the premise, not a refinement.** Stillness alone proves nothing, so a still pixel
  is taken for interface only while the world around it animates; its default is not 0. The share is over
  the pixels that **could** change, not every pixel: a pinned one is counted out, so a black or letterboxed
  region cannot hold the reading below the threshold however much is moving elsewhere. That covers pixels
  at a rail, not merely dark ones — a static black backdrop is not pinned and still counts, so a very dark
  view can still put the threshold out of reach.
- **`AutoMaskEps` counts whole levels out of 255** and decides one thing only: whether the frame moved a
  pixel. What a change *costs* is `AutoMaskFall` and `AutoMaskMoveMemory`'s business. Its minimum is 1;
  the deadband is `max(ceil(AutoMaskEps), 1)`.
- **The comparison subtracts level counts, not quantized colours** (`round(now * 255.0)` against
  `round(before * 255.0)`), and the clip exclusion is checked after that on the same grid.
- **The hold is one-sided:** while the world is not being drawn a still pixel is carried over untouched —
  no rise, no fall, no heal — while a moving pixel still falls once its bridge is full. A stopped scene
  can only lose mask, and cannot gain it.
- **The move memory is a duration** of still frames, negative in the accumulator's confidence, and 0
  restores the old behaviour exactly. It is the **floor** the debt descends to one `AutoMaskFall` at a
  time, not a depth a single moving frame snaps to: a lone blip costs one frame, `AutoMaskFall` is the
  slider its label says, and a sustained move walks down over `AutoMaskMoveMemory` frames.
- **The verdict carries no spatial term of its own.** Two things add one. **Admission is the term upstream
  of the verdict:** a pixel no claimed neighbour touches earns at `AUTOMASK_SEED_SHARE` of the rise, so a
  region can only start from a pixel still for twice the rise and a lone speck cannot seed one — the
  cheapest spatial prior, four taps against the verdict the accumulator already holds. `AutoMaskNeighbour`
  gates it as a live checkbox inside `AutoMask`, because it owns no pass, shader or target; it is off by
  default, so the mask is the verdict exactly as before. **Retention is the term that holds a claim:** a
  pixel the mask already carries is still re-judged on its own colour alone, so an element whose parts
  animate — a refilling bar, a spinner — loses exactly those parts once the animation outlasts the hold.
  A pixel the mask already claims keeps its place while a claimed masked pixel sits beside it, so the
  animating parts ride on the claimed part around them. It has two doors, both a walked reach
  (`AutoMaskEstablishReach`, 1–32 px) on both axes in `PS_DilateH`, reading last frame's published mask and
  this frame's verdict, so a region the world has taken over flips whole and clears as usual. A pixel the
  mask **surrounds** on an axis — a claimed same-element pixel within the reach on both sides of the row or
  the column — is held though its own colour never claimed it; that door fills the hole an element's own
  animation punched in its middle, whose pixels never claimed in their own right. A pixel that carried the
  mask last frame is still held with claim on **one** side, the fringe behaviour. The both-sides door is
  what bounds it: an element's own edge has claim on one side only, so with nothing of its own the pixel is
  not held and the mask cannot creep past the element. Only the neighbour's **claim** is
  asked, not its motion: requiring stillness there refused a mask pixel that flickers by a couple of
  levels, which is the case the rule exists for. The neighbour is judged on **colour** (`AutoMaskHue`), not
  the closing's `AutoMaskEdge`: a translucent bar darkens its own pixels as it drains, and its dither steps
  50–80 levels, so the luma bound refused the dithered holes even with a claimed pixel one pixel away,
  while the colour's share of its own brightness is what a darkening preserves. It is its own slider
  because the closing asks where the element's contour is and this asks whether a neighbour is the same
  element; it reads as a percentage of the chromaticity range. The published alpha is
  claim-worthy (1.0) only where the verdict claimed the pixel or retention held it, and `AUTOMASK_ALPHA_GROWTH`
  (0.6) where the closing merely grew into it: without that split the growth seeds the hold and the hold
  seeds the growth, walking the mask off the element a pixel a frame. The growth byte is **squeezed from
  both sides** — it must clear the 0.5 every reader thresholds at and stay at or below the 0.75 the fringe
  door seeds on, so it belongs in bytes 128–191 — and must land on a whole step of 255: at the 0.5 line
  `127.5` truncates to `127/255 = 0.498` and the readers drop the pixel. 0.6 is `153/255` exactly, mid-window.
  `AutoMaskEstablished`
  opens the `Retention` category with the tick and hides the reach and the colour bound under it, off by
  default, by the same rule as admission. `AutoMaskColumnProbe`, beside them, gates retention's column read
  on a cheap "inside an element" row test — skipping the one sample the closing loop cannot hand over for a
  pixel of open scenery — and ships off, since it drops a hold whose only claims lie on the pixel's column
  (a thin vertical element, a glyph gap). It too owns no pass, target or shader, so it is a live checkbox
  and not a definition: a fifth `#if` would double the check to thirty-two variants and elides nothing.
  **The isolation gate is
  the term downstream:** a masked pixel is kept only while enough still pixels surround it, counted on the
  verdict rather than on colour, over its own isolation radius. It is the only thing that removes a pixel
  the verdict claimed, so it ships off too.

`docs/compute-path.md` holds what `AutoMaskCompute=1` swaps in — the exact motion count, the change-size
histogram and auto-deadband, the `RGBA16F` drift channel, and the pass order inside `AutoMask`. The drift
average is held within `AUTOMASK_DRIFT_LAG` deadbands of the frame — the reach divided onto the value's
own scale, since `now` is normalized and the bound is a level count — and the ramp that reads it runs from
the deadband to that same bound: a ramp can only say how far the frame has got from its average, so an
average allowed to creep further behind says nothing extra — while an unbounded one is left tens of levels
behind by a camera pan and takes a horizon to walk back, which is what keeps the whole screen reading as
being drawn after the view has stopped. The measured step is committed only after
`AUTOMASK_STEP_DWELL` frames answer the same level, because the walk is fed by motion measured against
that same step: a mover covering more than the floor holds it above the mover's own size, and the red
graded against it goes off screen-wide. The store holds the average's **offset from the frame** rather
than the average itself, so the pair is `RGBA16F`: the offset sits inside `AUTOMASK_DRIFT_LAG` deadbands
of zero, where half precision resolves the creep a whole-value store froze at this level, and the read
adds the same frame back. See `docs/performance.md` §10.

## Editing conventions

- HLSL comments are **short and sparse** (`//UINr 13`). Do not add tutorial narration to the shader. A
  comment states what the code does now, for a developer reading it — not what it did, not why in the
  form of a story. The one exception is the ruled credit block at the top of `Shaders/AutoMask.fx` —
  title, licence and the credit to Kaiser's `UIDetectMulti` and Brussels1 — which follows the companion
  pack's style. Do not add per-function attribution below it.
- The same prose budget covers the HLSL comments, the comments and docstrings in `tools/verify_shaders.py`,
  and the docs here; `docs/editing-conventions.md` holds its reasoning and the worked example.
  `uv run tools/verify_shaders.py check-docs` refuses the framing phrases, the stale forms of a design's
  history (`has since been`, `first version`, `previously stated`), and a comment block longer than
  `COMMENT_BLOCK_MAX` (4 lines) anywhere a source or doc carries one; `--list` prints every entry; a line
  or block that genuinely needs the room carries `prose-ok`. Naming a retired design to weigh the shipped
  one against it is left alone — as is a record of an investigation (`docs/review.md`,
  `docs/drift-snap-review.md`, `docs/optical-flow.md`, `docs/ui-isolation-options.md`), whose argument is
  the thing being kept. The credit block's `////...` fence is exempt.
- LF line endings.
- A uniform annotation must match the declared type: `__UNIFORM_SLIDER_FLOAT1`/`_FLOAT3` for floats,
  `__UNIFORM_SLIDER_BOOL1` for bools. A mismatch is a silent ReShade UI bug. The widget family is chosen
  by what the value means: the duration settings (`AutoMaskRise`, `AutoMaskFall`, `AutoMaskForget`,
  `AutoMaskMoveMemory`, and the compute path's `AutoMaskDrift`) use `__UNIFORM_DRAG_FLOAT1`; a share uses
  the typed field `__UNIFORM_INPUT_FLOAT1` (`AutoMaskDensity`, which is `ui_step = 1.0` so it stays whole);
  a percentage swept against the overlay (`AutoMaskHue`, in percent) is a drag too, since a stepped track
  is awkward to sweep; everything else is a slider. See `docs/editing-conventions.md`.
- ReShade can only hide a whole **category** of settings at a time, via `ui_category_toggle` on the
  boolean that *opens* it, and it never hides that boolean itself. So a gated setting belongs in its own
  category with the gate first — never inside `AutoMask`, where unticking would hide every other slider.
  There is no per-uniform visibility annotation, and a category is a **contiguous run** of uniforms: the
  same name used again further down the list draws a second heading. A category can also carry no gate at
  all, purely to name a group — `Frame timing` does that for the four frame-count durations, and `Is the
  world being drawn?` for the motion threshold and the depth readings under it, none of which is ever
  hidden. See `docs/editing-conventions.md`.
- The **accumulator's state machine is written once**, in `Shaders/AutoMask.fxh`. `PS_Accum` and
  `CS_Accum` differ only in how a texture is sampled and in the drift channel the compute path alone
  carries, so the parts that sample nothing — the premise, the decay step and the values they read
  (the deadband, the pinned-colour count, the frame rate) — are those shared
  functions. Every helper takes what it needs **already sampled**, or the two paths' sampling forms
  would move onto each other's, and the drift terms stay behind `AutoMaskCompute` in the `.fx`. The
  include sits after the uniforms and targets the helpers read, since the dialect has no forward
  declaration. See `docs/refactor-candidates.md`.
- `BUFFER_WIDTH`/`BUFFER_HEIGHT` are injected by ReShade at runtime, not defined here. Anything
  buffer-relative stays correct across resolutions; absolute pixel numbers do not.
- Every pixel shader keeps `float4 pos : SV_Position` as its **first** parameter, even though no body
  reads it. `PostProcessVS` emits the position at `v0` and the UV at `v1`, and a pixel shader's `TEXCOORD`
  inputs are numbered from `v0` in declaration order — so the position is what pushes the UV onto `v1`.
  Drop it and the UV slides into the position's register; the debug layer reports a mismatched input and
  the draw still runs with the input undefined, so every pass samples one texel and the mask fills
  uniformly. `PS_MotionAvg` is the trap: its body has no `dcl_input_ps` at all and the parameter is still
  required, because linkage follows the *declared* signature.
- Four structural switches are preprocessor definitions, not sliders: `AutoMaskAntiBloom`,
  `AutoMaskDiagnostics`, `AutoMaskCompute` and `AutoMaskDepthMotion`. Each is `#ifndef`-guarded with
  `// [0 or 1]` annotation comments, as the pack does it, and each guards everything that feature owns —
  its **pass and technique entry, its shader, and any `texture`/`sampler` only it uses** — because ReShade
  allocates every declared target, so a target left outside its guard is memory paid for a feature that is
  compiled out. Values tuned by watching stay live sliders; adding a definition for one of those would
  cost a recompile per adjustment for no elision worth having. `AutoMaskTargetFPS` is a further
  definition but not a structural switch — it elides nothing, and is named below.
- **Every switch setting is a shipped variant, and off is a default rather than an exemption.** ReShade
  exposes each definition in the UI, so a user can compile any of the sixteen combinations, and a feature
  that exists only in an on-build still costs that build's frame. So a `#if` is read as **removing the
  feature from that variant's compile, not as retiring it**: a change is weighed and reviewed against the
  variant it lands in, and "off by default so the collapse buys nothing" is not a reason to leave an
  on-build's pass, target or per-pixel tap unexamined. This is what the check's sixteen-variant crossing
  is for — every combination is compiled because every combination can load — and `docs/performance_diagnostics.md`
  is the first account written on that basis, for the overlay's build. **The inverse mistake is weighing
  only what differs from the default**: `AutoMaskAntiBloom` ships at `1` and its pass is the one the
  default user pays for every frame, so a doc framed as "what the switch adds" leaves it unmeasured
  entirely — `docs/performance.md` §13 is the account that closes that gap.
- **`texAutoAccumA` is `RG16F` under `AutoMaskCompute == 1`**, and `RGBA16F` on the pixel path. It is
  written only as a render target and read as `.r`/`.g` alone, so the two dead channels cost bytes for
  nothing. `texAutoAccumB` **cannot** follow: it is written through `tex2Dstore`, whose overloads are only
  `int`/`int4`/`uint`/`uint4`/`float`/`float4` — there is no `float2` form — so a narrowed store is not
  expressible and ReShade rejects it at load with X3004, which the offline check cannot catch. Not a tidy:
  the pair is deliberately two formats now. See `docs/performance_compute.md` §3.
- **`AutoMaskDepthMotion` is the depth check, not a depth mask.** The overlay writes no depth — it takes
  the scene's — so depth describes the world and never the interface, and a per-pixel depth verdict would
  veto the whole HUD whenever the camera moved. What depth *does* give is the world-drawn premise, the one
  reading a large open panel hides from itself, and that is all this switch feeds: a pixel whose depth
  changed joins the changed count the reduce publishes, on its own step (`AutoMaskDepthEps`, a distance in
  metres — the linearized depth is a distance over the far plane, which ReShade supplies, so the change
  converts back to metres and is uniform across the screen). It can only *add* to that share, never remove.
  A depth buffer
  that is not bound reads as a constant on both sides of the comparison, so the difference is zero and the
  premise is the picture's own exactly — which is why the online-game case degrades to the old behaviour
  rather than needing a fallback path. It owns one `R32F` target, written as a second render target on the
  closing pass rather than a pass of its own — that pass runs after the accumulator's read of it, so no
  pass reads what it writes, and it is not the ping-pong the accumulator itself needs. `AutoMaskDepthOnly`, a
  live checkbox beside it inside the guard, is the measurement §5.10 of `docs/ui-isolation-options.md`
  asks for: it takes the world-drawn reading from the depth term alone rather than from depth added to the
  picture, so the premise reads viewpoint change instead of picture change. Together with the switch it
  draws the three states the two controls reach — picture alone (the switch off), both (on, this off) and
  depth alone (on, this on) — as a labelled choice rather than one the reader has to infer. It owns no
  pass, shader or target — one `max` in each accumulator — so it is a checkbox and not a definition, and
  with it on a depth-static scene reads as stopped, while no bound depth leaves the world never reading as
  drawn. See `docs/core-model.md` and `docs/verification.md`.
- The **isolation gate is gated by a live checkbox, not a fourth definition.** It owns no pass, shader or
  target of its own — it is a count and a branch inside the two closing passes — so a `#if` would buy a
  handful of instructions in one entry point while costing a recompile per toggle. `AutoMaskIsolated`
  instead opens `Isolated pixels` with `ui_category_toggle`, which is what makes the two settings below it
  live and hideable at once. A feature with a pass, a shader or a target to its name still gets a
  definition; a branch inside an existing pass does not.
- The **tile map instrument was removed, and it is not a candidate to restore.** `CS_Tile` read the
  picture as a fixed 16×16 grid and reduced it to a component count, an enclosed share and the
  wide-change patches, behind the compute and diagnostics guards together; it was built to decide
  `docs/ui-isolation-options.md` §5.2, §5.4 and §5.8, all three since measured out, and was then kept to
  tune the two spatial rules that shipped. That reason failed: those rules work per pixel at 1–3 px, a
  region 20× below a 160×90 cell, and the map's own view was mostly the verdict and motion views at cell
  resolution — its one unique reading, region shape, answers a gate that ships off. Its pass, its two
  targets and its `groupshared` arrays are gone. The design reasoning, including the four things each got
  wrong once, is kept in `docs/ui-isolation-options.md` §6; `docs/performance_diagnostics.md` §3 is the
  removal's account.
- The **confidence view is a per-pixel instrument, not a map.**
  `UIDebugConfidence` reads the accumulator's own confidence instead of deciding it, so the mass sitting
  just under the 0.5 line — what §5.5 of `docs/ui-isolation-options.md` would have weighed rather than
  counted — is visible. It owns no pass, target or definition and rides the channel the pixel path
  already carried the verdict in, so it draws on **both** paths, unlike the removed tile view: it answers a
  per-pixel question, which no map does, and §5.5 rides no map for the same reason. It draws **two flat
  colours rather than a ramp** — cyan already claimed, magenta earning but short of the line — and leaves
  everything at or below zero plain, since a move's debt is not evidence; a grade would ask shades to be
  compared, which is the read that went wrong. Read in a game it found a thin band over UI interiors and
  a much larger one over dim scenery, which **closed §5.5.1**: charge over dim world is corroboration a
  weighted gate would keep *more* of, and it comes from the comparison crediting scenery that drifts too
  slowly to change a pixel between two frames — sub-resolution drift, not a forgiving deadband. The same
  finding closed §5.5.2, which would charge exactly those bit-still pixels faster, so both halves are shut.
- The **provenance view says why a pixel is masked, not just that it is.** `UIDebugProvenance`, a
  checkbox beside the other diagnostics views, draws four flat colours: green where the verdict claims the
  pixel, magenta where retention holds it, blue where only the grow radius reached it, and nothing where
  the mask does not cover it. Three hues far apart, because green against yellow was too hard to
  separate at a glance. It exists because the **confidence view reads the accumulator, which is
  upstream of retention** — a retained pixel shows black there, so a hole in an element looked like no
  evidence when it was a hold. It owns no pass, target or definition: green is the accumulator value the
  tint already fetched, and magenta against blue is the published alpha `PS_Restore` already fetches,
  split at the 0.75 retention seeds on. Read it whenever a region expected to be held is not, or one
  expected to clear lingers. See `docs/performance_diagnostics.md` §6.
- The **step readout is a second corner marker, not a view.** `AutoMask_Restore` draws the committed
  auto-detected step as a seven-segment numeral in the bottom-right, read from the 1×1 `texAutoStep.r` the
  walk commits. It is guarded by `AutoMaskCompute` *and* `AutoMaskAutoStep`, so the pixel path and the
  toggle-off build are untouched — the measured step does not exist on the pixel path, and the value is
  read by nothing else when the toggle is off. It leads the mask by one frame like the bottom-left marker,
  and the glyph is drawn from UV-space segments in a square box, because ReShade has no text renderer and a
  non-square segment box smears the bars together. See `docs/verification.md`.
- **The isolation gate follows admission's rule** rather than getting a definition of its own: it owns
  no pass, shader or target, its counts riding in the two channels `texAutoDilate` carries for it on the
  two closing passes. `AutoMaskIsolated` opens `Isolated pixels` with `ui_category_toggle`, and the test it
  gates is a share of the box (`AutoMaskDensity`), the pixel itself counted, so one number means the same
  thing at every radius — **or** one line through the pixel (`max(reach + 1, AUTOMASK_AXIS_MIN)`), which is
  what keeps a one-pixel stroke the box share would erode. The line count is the horizontal pass's `.g` and
  the centre verdict it publishes in `.b`, read down the column and the two diagonals: the column and the
  box share ride the vertical taps the closing already takes, while the two diagonals are its own samples,
  so the door costs no pass, target or uniform and is both taken and sampled only while the gate is on.
  Both doors sit on the verdict, not on colour. The box share stays a first door, so the gate can only
  rescue a pixel it would have dropped and never newly drops one.
- **The vertical closing reads the luma the horizontal one measured.** `PS_DilateH` bounds each of its
  taps by that tap's luma against its centre's, so it holds both; `PS_DilateV` bounds its taps the same
  way and would otherwise re-read the back buffer for every one of them. Instead the horizontal pass
  stores the centre luma in `texAutoDilate`'s `.a` — a channel nothing else reads — and the vertical pass
  takes both boundary lumas from the `texAutoDilate` tap it already samples. It is a luma rather than the
  raw colour because the target is `RGBA8` and `AutoMaskEdge` is a level count out of 255, so storing the
  luma perturbs that same scale by at most one level instead of folding in the Rec.601 weights as well. A
  tap within one level of the threshold can therefore land on the other side of it, which moves the
  closing's boundary by at most a pixel where a contour's own step is that wide — the same order as
  `AutoMaskDilate`'s own step. See `docs/performance.md` §6 and `docs/core-model.md`.
- **The horizontal closing does not sample the frame where its own radius excludes the tap.** `PS_DilateH`
  bounds each tap by its luma, so a tap past **Mask grow radius** contributes nothing whatever the luma
  reads; the frame sample is therefore taken only while `inRange`, and `keep` is 0 otherwise — which is
  exactly what `AutoMaskEdgeKeep` returned for those offsets, so the mask is unchanged. The accumulator
  read stays unconditional, since the isolation count reads it across the wider radius. The branch is the
  loop index against a uniform radius, so it is uniform across the wavefront; it saves nothing at the
  shipped defaults and drops the dead frame taps wherever growth is narrower than isolation. See
  `docs/performance.md` §8.
- **The depth store rides the closing too.** `PS_DilateV` writes next frame's `texAutoDepth` as a second
  render target under the depth guard, instead of a `PS_StoreDepth` pass of its own: the closing runs
  after the accumulator's read of that target, so nothing samples what it writes, and the guard compiles
  the target and the write out together when the switch is off. It is a pass saved and no bytes. See
  `docs/performance.md` §9.
- **The closing writes next frame's history, and the mask rides in its alpha.** `PS_DilateV` returns the
  frame it was drawn over with the settled mask in the alpha into `texAutoHistory` — the accumulator read
  that target earlier in the frame, so nothing samples what this writes — and the restore reads the frame
  back off the same channel. There is no store pass and no map target: the store target held the pixels
  the history already held, because `lerp(live, stored, mask)` is `frame` at 1 and `live` at 0, so the
  multiply and the second target were both redundant (the redundancy `docs/review.md` §2.2 flagged). It has
  to be the vertical pass, and the frame and the mask have to go into it together: whichever pass writes
  the history must know the settled mask, and were the mask published in a target of its own the frame's
  write would have no pass left able to host it without sampling what it writes. Both accumulators
  therefore read the history's `.rgb`, and the published mask rides its `.a` for the restore. See
  `docs/performance.md` §7 and `docs/performance-openings.md` §2–§3.
- The **isolation radius is its own setting** (`AutoMaskIsolation`), not the closing radius: shape and
  evidence are different questions, and tying them would move what `AutoMaskDensity` means whenever the
  closing is retuned. The density is a share rather than a count, so it means one thing at every radius; a
  count would need a cap at the smallest box's area. The radius rides the closing's own loop, so it adds
  no pass or target and caps at `AUTOMASK_DILATE_MAX` with it — though its width does set how far that
  loop runs; read as 1 at the bottom, so the gate cannot silently switch off. `AutoMaskDensity` is an
  `__UNIFORM_INPUT_FLOAT1` — a typed field rather than a track, because it names a share. `AutoMaskDepthEps`
  names a distance in metres, small enough that a walk's fraction of a metre a frame sits mid-range and the
  far field's noise sits under the foot; it is also a `__UNIFORM_DRAG_FLOAT1`, since a stepped track cannot
  cover 0.001 to 2 and be usable at either end.
- `AutoMaskTargetFPS` is the one further definition, a setup number rather than a tuning one: it multiplies
  seconds into frames for the `ui_max` caps and for the drift horizon. See `docs/editing-conventions.md`.
- The reset's wide step is `max(deadband, 8.0)` rather than a bare literal, so it can never collapse back
  into the verdict deadband if either cap is ever raised; it is deliberately not a slider. See
  `docs/editing-conventions.md`.
- Update `README.md` in the same conversational, non-programmer voice whenever a user-facing behaviour
  changes.

## Verification

Nothing here is automatically testable, so verification is a review pass plus an offline compile check.
`docs/verification.md` is the full account; the essentials:

- `uv run tools/verify_shaders.py init` fetches the pinned ReShade headers, then
  `uv run tools/verify_shaders.py check` preprocesses and compiles every shader with `fxc` and reports
  instruction counts and opcode histograms. `--pass-list` prints the wiring, `--opcodes` the histogram
  per shader, `--hashes` the bytecode sha256 of each entry point. Keep the `tools/.work/` output out of
  commits. `pyproject.toml` lives in `tools/` so `uv run` finds it from the repo root.
- The check compiles sixteen variants — `AutoMaskAntiBloom` and `AutoMaskDiagnostics` each at 0 and 1,
  crossed with `AutoMaskCompute` and `AutoMaskDepthMotion` at 0 and 1 — because a `#if` guard can drop a
  pass from a technique body, and only compiling every combination shows that it did.
- **A warning is a failure, not a note.** ReShade prints every warning its compile emits into the log the
  user reads at load, so `check` reports one as `WARN` and exits non-zero on it. The single filtered
  exception is `X3579`, the harness's own artefact.
- **It must fail loudly on missing data.** Ten cases must keep exiting non-zero — an empty `Shaders/`,
  an unfindable technique pass list, a technique binding a missing shader, broken shader syntax, a
  compute pass missing a `DispatchSize`, two variants under one name, a call to an intrinsic `fxc` has
  but ReShade does not, an identifier ReShade's lexer reserves though HLSL does not, the header
  `AutoMask.fx` includes deleted from `Shaders/`, and a render target a pass declares that the pass
  reading does not carry.
  `docs/verification.md` names each and the construct that exercises it.
- **Some spellings cannot be checked by compiling**, because the tool rewrites them before `fxc` sees
  them: the storage keywords, the `tex2Dfetch`/`tex2Dstore` intrinsics, and the bracket form they
  translate to. Those are pinned by the tool instead, and `fmod` is refused outright. Do not "tidy" any
  of these guards back. The same blind spot covers a dialect construct the tool does *not* rewrite but
  `fxc` accepts anyway — a `groupshared` array indexed dynamically, say — so a new one is verified
  against ReShade's own parser and codegen rather than inferred from a passing compile.
  `docs/verification.md` is the full list.
- **Real end-to-end testing means loading both techniques in ReShade in a game**, which an agent cannot
  do. State that clearly instead of claiming the change is verified, and name the scenarios that need
  eyes on them — `docs/verification.md` lists them per feature.
- **A screenshot a user offers is a Steam screenshot, not a repo file.** The overlay cannot capture
  anything itself, so the evidence for a change in a real game arrives through Steam's store, at
  `...\Steam\userdata\<account>\760\remote\<app>\screenshots\` on Windows and the same tree below `/mnt/c/`
  under WSL. `760` is the screenshot store and `<app>` names the game; the filenames are timestamps, so the
  latest sorts last. **This machine's concrete path is in `AGENTS.local.md`**, kept out of version control
  because it carries a personal account id — read it there. Read the image file directly, do not ask the
  user to paste it, and prefer the mask or diagnostics views, since a plain frame cannot show what the mask
  decided.

## What this shader cannot do

These are inherent to the signal rather than tuning problems, and they belong in `README.md`:

- Semi-transparent UI is never protected.
- A quiet interior with no ambient animation can accumulate.
- A still patch of world beside a large animating one is credited as interface: the premise is a single
  screen-wide share, so any region large enough to clear `AutoMaskMotion` marks the world drawn and every
  still pixel is then claimed, including world that never moved (`docs/ui-isolation-options.md` §5.10).
- Scenery that drifts too slowly to change a pixel between two frames is credited as interface, in the
  dim regions where the same movement changes a level least.
- Something animating in a stopped scene is given up once it outlasts `AutoMaskForget`, which the bridge
  fills even there; a brief burst is held.
- Bloom can still find an edge at the HUD contour.
- A HUD that flickers without moving is given up by the drift channel.
- HUD that animates more than briefly needs the hold to bridge it, which makes `AutoMaskForget` the most
  important slider.
- Interface thinner than the isolation filter's neighbourhood is dropped by that filter, which is why it
  ships off.

The full reasoning for each — including why the move memory and the drift channel cannot help with the
quiet interior, and why the slow-drift case defeats both the premise and the move memory until the memory
is long enough to outlast the drift's level crossings — is in `docs/core-model.md`.

## Repository rules

- Do not start work that adds or modifies files while `git status` shows uncommitted changes; stop and
  report the dirty state instead.
- Do not commit unless the user asks for it. When committing, append the co-author trailer:
  `--trailer "Co-authored-by: Junie <junie@jetbrains.com>"`.
- Write commit subjects in the imperative mood, lowercase after the prefix, matching the convention used
  in the companion repo (e.g. `add rise and hold timing to the accumulator`).
