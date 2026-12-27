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
| `Shaders/AutoMask.fxh` | The shared verdict arithmetic both accumulators call, and nothing else. A **code** header. |
| `tools/verify_shaders.py` | Offline compile-and-cost check, and the prose-budget check for the docs. |
| `tools/fxc_endpoint.py` | The remote compiler service: the same two operations, standard library only, argv reconstructed server-side. |
| `tools/tests/` | Offline `pytest` unit tests for `verify_shaders.py`, `fxc_endpoint.py` and the depth-normal math. |
| `tools/fxc.lock` | The pinned compiler identity the remote `--hashes` run compares against. |
| `tools/fxc-endpoint.example.toml` | The shape of the `.gitignore`d `tools/fxc-endpoint.toml` that both ends of the wire read: `url`, `fxc`, `host`, `port`, `token`. |
| `tools/pyproject.toml` | The `uv` project the check runs under, deliberately inside `tools/`. |
| `README.md` | End-user guide: placement order, how to tune, what it cannot do. |
| `LICENSE` | MIT, with the credit line for the concept, the store/restore pattern and the anti-bloom pass. |
| `docs/core-model.md` | How the mask is decided: the verdict, the hold, the move memory, the clip exclusion, admission, retention, the isolation gate, the contour crossing, the arithmetic. |
| `docs/compute-path.md` | What `AutoMaskCompute=1` changes: the compute passes, histogram, auto-deadband, drift channel, pass order. |
| `docs/verification.md` | The compile check's design, the toolchain, the prose budget, the scenarios that need a game, and the screenshot evidence path. |
| `docs/editing-conventions.md` | The reasoning behind the prose budget, the uniform annotations, the panel categories, the target-FPS definition and the reset step. |
| `docs/definitions.md` | Glossary of the vocabulary the shader, the README and the docs share. |
| `docs/review.md`, `docs/drift-snap-review.md`, `docs/optical-flow.md` | Recorded design history and closed investigations. |
| `docs/ui-isolation-options.md` | Options for reading interface as a region rather than per pixel, none of them scoped. |
| `docs/refactor-candidates.md` | The folds that landed in the shader and the check, and what is deliberately not a candidate. |
| `docs/performance.md` | Where the frame's cost sits, and each landed saving on the default path. |
| `docs/performance-openings.md` | The savings after `docs/performance.md`. |
| `docs/performance_compute.md` | What the two switches that ship off — compute and the depth check — cost when on. |
| `docs/performance_diagnostics.md` | What the `AutoMaskDiagnostics=1` build costs. |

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

## Core model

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

**Read `docs/core-model.md` before changing the verdict, the hold, the move memory, the clip exclusion,
admission, retention, the isolation gate, the contour crossing or the accumulator's arithmetic.** Its
load-bearing properties, each reasoned there in full:

- **Coverage, not magnitude**, is the statistic: the share of each block whose pixels changed at all.
- The frame sliders are **durations**. The verdict step is fixed at 0.5 and a frame count is converted
  into a step per frame, so a slider position is the duration it names. Keep `AutoMaskFall` at or under
  `AutoMaskRise`, or the mask lingers over moving scenery.
- **`AutoMaskMotion` is the premise, not a refinement.** Stillness is credited as interface only while
  the world moves, and the share is over the pixels that **could** change, not every pixel.
- **`AutoMaskEps` counts whole levels out of 255** and decides one thing only, whether a pixel moved;
  its minimum is 1 and the deadband is `max(ceil(AutoMaskEps), 1)`.
- **The comparison subtracts level counts, not quantized colours**, and the clip exclusion is checked
  after that on the same grid.
- **The hold is one-sided:** a stopped scene can only lose mask, and cannot gain it.
- **The move memory is a duration** and the floor the debt descends to one `AutoMaskFall` a frame, not a
  depth a single moving frame snaps to.
- **The verdict carries no spatial term of its own.** Three terms add one: **admission** (upstream — a
  pixel with no claimed neighbour earns at half rate), **retention** (a claim the mask already holds is
  kept through a change via a walked reach on both axes), and **the isolation gate** (downstream — a
  masked pixel is kept only while enough still pixels surround it). Each owns no pass, shader or target,
  so each ships off as a live checkbox.
- **The contour crossing carries no verdict-level term**: `AutoMaskContour` lifts the closing's luma
  bound at a tap the mask itself claims, so an element's own rim fills out from the claim beside it, and
  the crossed pixel is growth rather than a claim. Bounded by the grow radius; off, nothing changes.

`docs/compute-path.md` holds what `AutoMaskCompute=1` swaps in: the exact motion count, the change-size
histogram and auto-deadband, the drift channel, and the pass order inside `AutoMask`. The pixel path
carries no drift channel.

## Editing conventions

- HLSL comments are **short and sparse** (`//UINr 13`): state what the code does now, no tutorial
  narration and no per-function attribution. The one exception is the ruled credit block at the top of
  `Shaders/AutoMask.fx` — title, licence, and the credit to Kaiser's `UIDetectMulti` and Brussels1.
- The same prose budget covers the HLSL comments, `tools/verify_shaders.py`, the README, the docs and
  this file: **state the fact and stop.** `docs/editing-conventions.md` holds the reasoning. Run
  `uv run tools/verify_shaders.py check-docs` after editing a doc or a source comment — it refuses the
  framing phrases, the stale forms of a design's history, and a comment block longer than
  `COMMENT_BLOCK_MAX` (4 lines). `--list` prints every entry; a line that genuinely needs the room
  carries `prose-ok`. The credit block's `////...` fence is exempt.
- LF line endings.
- A uniform annotation must match the declared type (`__UNIFORM_SLIDER_FLOAT1`/`_FLOAT3` for floats,
  `__UNIFORM_SLIDER_BOOL1` for bools), and the widget family is chosen by what the value means. A
  mismatch is a silent ReShade UI bug. See `docs/editing-conventions.md`.
- ReShade hides a setting only by **category**, via `ui_category_toggle` on the boolean that *opens*
  it, and it never hides that boolean itself. So a gated setting belongs in its own category with the
  gate first — never inside `AutoMask`; there is no per-uniform visibility annotation; and a category is
  a **contiguous run** of uniforms, so the same name used again draws a second heading. A category can
  also carry no gate, purely to name a group. See `docs/editing-conventions.md`.
- The **accumulator's state machine is written once**, in `Shaders/AutoMask.fxh`, so `PS_Accum` and
  `CS_Accum` cannot drift apart. Every helper takes what it needs already sampled, and the drift terms
  stay behind `AutoMaskCompute` in the `.fx`. See `docs/refactor-candidates.md`.
- `BUFFER_WIDTH`/`BUFFER_HEIGHT` are injected by ReShade at runtime. Anything buffer-relative stays
  correct across resolutions; absolute pixel numbers do not.
- Every pixel shader keeps `float4 pos : SV_Position` as its **first** parameter, even though no body
  reads it: it is what pushes the UV onto `v1`. See `docs/review.md` §2.1.
- Five structural switches are preprocessor definitions, not sliders: `AutoMaskAntiBloom`,
  `AutoMaskDiagnostics`, `AutoMaskCompute`, `AutoMaskDepthMotion` and `AutoMaskEdgeHold`. Each is
  `#ifndef`-guarded with `// [0 or 1]` annotations, and each guards everything the feature owns — its
  pass and technique entry, its shader, and any `texture`/`sampler` only it uses — because ReShade
  allocates every declared target. Values tuned by watching stay live sliders. `AutoMaskTargetFPS` is a
  further definition but not a structural switch; see `docs/editing-conventions.md`.
- **A feature with a pass, a shader or a target of its own gets a definition; a branch inside an
  existing pass gets a live checkbox** carrying `ui_category_toggle`. Admission, retention, the
  isolation gate and the contour crossing are checkboxes on this rule.
- **Every switch setting is a shipped variant, and off is a default rather than an exemption.** ReShade
  exposes each definition in the UI, so all sixteen combinations can load, and a feature that exists
  only in an on-build still costs that build's frame. Weigh a change against the variant it lands in,
  on-by-default features included.
- `texAutoAccumA` is `RG16F` under `AutoMaskCompute == 1` and `RGBA16F` on the pixel path;
  `texAutoAccumB` cannot follow, because `tex2Dstore` has no `float2` overload. The pair is deliberately
  two formats. See `docs/performance_compute.md` §3.
- **`AutoMaskDepthMotion` is the depth check, not a depth mask**: depth describes the world, so it only
  feeds the world-drawn premise. See `docs/core-model.md`.
- The **isolation gate is a live checkbox, not a definition**, and its radius is its own setting
  (`AutoMaskIsolation`) rather than the closing radius: shape and evidence are different questions.
  See `docs/core-model.md` and `docs/editing-conventions.md`.
- The **contour crossing is a live checkbox, not a definition** (`AutoMaskContour`), a branch inside the
  two closing passes that lifts the luma bound only at a claimed tap, so a crossed pixel stays growth.
  See `docs/core-model.md`.
- The **held edge is a structural definition (`AutoMaskEdgeHold`)**, the one *temporal* term: a
  contour whose luma step stood at the same pixel last frame. It is the only protection for thin
  interface over live world. Its witness is one frame's agreement and it **earns** like everything else, off
  its own `AutoMaskEdgeRise`/`AutoMaskEdgeFall` counter rather than the accumulator's pair, because the
  shapes differ: this witness fails on single frames, not runs, and a shared pair's `rise / (rise + fall)`
  threshold never fires at the shares it actually reaches. Fall over rise is correct here and the
  `AutoMaskFall` rule does not apply. The rise is a **duration that runs the inverse way** — a longer rise is
  harder to enter, and it is what refuses an intermittent world edge while a steady label still ramps in.
  Its counter is the `texAutoEdgeA`/`texAutoEdgeB` ping-pong, guarded by `AutoMaskEdgeHold` and ridden as
  an extra render target on the closing. See `docs/core-model.md`.
- The **tile map instrument was removed, and it is not a candidate to restore.** See
  `docs/ui-isolation-options.md` §6 and `docs/performance_diagnostics.md` §3.
- The **confidence view**, the **provenance view** and the **contour view** are per-pixel instruments
  that own no pass, target or definition; the **step readout** is a corner marker guarded by
  `AutoMaskCompute`, `AutoMaskDiagnostics` and `AutoMaskAutoStep`, and the **level readout** by
  `AutoMaskCompute` and `AutoMaskDiagnostics`. See `docs/performance_diagnostics.md` §5–§7 and §9, and
  `docs/ui-isolation-options.md` §5.5.1.
- The frame's cost and each landed saving are accounted in `docs/performance.md`,
  `docs/performance-openings.md`, `docs/performance_compute.md` and `docs/performance_diagnostics.md`.
  Read the relevant entry before reopening a fold; the ones that shape code include the closing's luma
  sharing and dead out-of-radius taps, the frame-and-mask history write, the depth store on the closing,
  and the drift store's re-centring into half precision.
- `AutoMaskTargetFPS` multiplies seconds into frames for the `ui_max` caps and the drift horizon; the
  reset's wide step is `max(deadband, 8.0)`, deliberately not a slider. See
  `docs/editing-conventions.md`.
- Update `README.md` in the same conversational, non-programmer voice whenever a user-facing behaviour
  changes.

## Verification

Nothing here is automatically testable, so verification is a review pass plus an offline compile check;
`docs/verification.md` is the full account.

- `uv run --directory tools pytest` runs the offline unit tests in `tools/tests/` for the check's guards,
  the endpoint's validation and the depth-normal math. `pytest` is a dev-only dependency; the runtime
  tools remain standard-library only. `tools/tests/` stays outside `PROSE_SOURCES` so banned-phrase test
  fixtures do not trip `check-docs`.
- `uv run tools/verify_shaders.py init` fetches the pinned ReShade headers, then
  `uv run tools/verify_shaders.py check` preprocesses and compiles every shader with `fxc`. `--pass-list`
  prints the wiring, `--opcodes` the histogram per shader, `--hashes` the bytecode sha256 of each entry
  point. Keep `tools/.work/` out of commits; `pyproject.toml` lives in `tools/` so `uv run` finds it from
  the repo root.
- **The check runs either transport, and local is the default in the code.** Local runs this host's
  `fxc.exe`; `AUTOMASK_FXC_URL` (with `AUTOMASK_FXC_TOKEN`) or `--remote URL` sends the same two
  operations to `tools/fxc_endpoint.py` instead. The `.gitignore`d `tools/fxc-endpoint.toml` supplies
  `url`/`token` and also `fxc`/`host`/`port` for the service, which reads the same file; the environment
  wins over it on both sides. Remote never falls back to local, and every transport failure is a `FAIL --`
  line.
- **On this machine there is no local `fxc`, so every run goes through the endpoint.** That is a property
  of the host, not of the tool: keep the local path working for the checkout that has an SDK, and do not
  treat "it compiled here" as a second opinion against a remote figure — there is only one compiler here.
  See `docs/verification.md`.
- **The remote transport's compiler is pinned** in `tools/fxc.lock`, and `check --hashes` through it
  exits non-zero on a mismatch rather than warning — the recorded hashes are bytecode identity, so a
  different compiler would stale `docs/performance*.md` silently. That pin is what keeps a hash meaningful
  now that the endpoint is the only compiler this checkout uses. The local path is deliberately not
  pinned. See `docs/verification.md`.
- The check compiles **thirty-two variants** — `AutoMaskAntiBloom`, `AutoMaskDiagnostics`,
  `AutoMaskCompute`, `AutoMaskDepthMotion` and `AutoMaskEdgeHold` each at 0 and 1 — because a `#if`
  guard can drop a pass or target binding from a technique body.
- **A warning is a failure, not a note**, and **the check must fail loudly on missing data** (ten named
  cases). Some spellings cannot be checked by compiling because the tool rewrites them before `fxc` sees
  them; those are pinned by the tool instead. Do not "tidy" any of these guards back. See
  `docs/verification.md`.
- **Real end-to-end testing means loading both techniques in ReShade in a game**, which an agent cannot
  do. State that instead of claiming a change is verified, and name the scenarios that need eyes —
  `docs/verification.md` lists them per feature.
- A **screenshot** a user offers is a Steam screenshot; the overlay cannot capture one. Read the image
  file directly and prefer the mask or diagnostics views. This machine's path is in `AGENTS.local.md`,
  and the layout is in `docs/verification.md`.

## What this shader cannot do

The shader's inherent limits — semi-transparent UI, a quiet interior, a still patch beside an animating
one, sub-resolution drift, animation in a stopped scene, bloom at the HUD contour, a flickering HUD,
thin interface under the isolation filter — are user-facing and belong in `README.md` *What it can't
do*, with the full reasoning in `docs/core-model.md` *What the signal cannot do*. Keep both lists
current when a limit changes.

## Repository rules

- Do not start work that adds or modifies files while `git status` shows uncommitted changes; stop and
  report the dirty state instead.
- Do not commit unless the user asks for it. When committing, append the co-author trailer:
  `--trailer "Co-authored-by: Junie <junie@jetbrains.com>"`.
- Write commit subjects in the imperative mood, lowercase after the prefix, matching the convention used
  in the companion repo (e.g. `add rise and hold timing to the accumulator`).
