---
sessionId: session-261012-120605-18yg
---

# Requirements

### Overview & Goals

Commit `c0fd0c1` ("add a contour crossing and its yellow reading") shipped `AutoMaskContour` and its `UIDebugContour` reading, together with the documentation that owes them. Recompiling both trees against the pinned ReShade headers (`uv run tools/verify_shaders.py check --opcodes --hashes`) confirms the commit's central performance promise, but shows that four recorded claims do not match the code — and that the crossing's own compiled cost is larger than it needs to be, which this change recovers.

Throughout, `r` is the **grow radius**: the **Mask grow radius** slider (`AutoMaskDilate`), read as `floor(AutoMaskDilate + 0.5)` in both closing passes (`Shaders/AutoMask.fx:853`, `:989`), so `r` is 0–3 whole pixels. It is not the isolation radius, which is `reach` (`AutoMaskIsolation`). The committed prose spells the radius out rather than using the symbol, so no corrected sentence may rely on `r`.

1. **The luma bound is *exactly* inert over a convex claimed region, not "nearly vacuous".** With the box on and one isolated claim whose luma is a 255-level step from the world, the closing emits a perfect square: **1 px with the box off**, **9 / 25 / 49 px at grow radius 1 / 2 / 3** — a `(2r+1)²` dilation (0 mismatches against a square dilation at every radius). `docs/core-model.md` says "nearly vacuous where the HUD is solid".
2. **`docs/performance_diagnostics.md` misstates the view's tap count and omits the shape of its cost.** §1 says "ten taps behind its own toggle"; the compiled delta is **+8 sample opcodes at grow radius 1**, rising to **+24 at radius 3**, because the taps are a runtime `4 × clamp(floor(AutoMaskDilate + 0.5), 0, 3)` loop rather than a fixed set.
3. **The view's error runs both ways, and only one direction is written down.** Over 12 frames × r=1,2,3 the crossing added 3236 px; the view marked 7622 (**2.4×**), of which 4499 (**59 %**) were already in the plain luma-bounded mask and are not the crossing's growth at all. It also misses 113 added px diagonally. §9 and `docs/verification.md` name the diagonal blind spot; neither names the over-mark, which is the larger error.
4. **`README.md` gives no width for the crossing.** The user-facing text says the growth reaches "where the pixel it grows into is itself already in the mask"; the measured band is **2r px per axis** (4 / 8 / 12 px at r = 1 / 2 / 3), because the crossing is unconditional toward any in-radius claimed tap. `docs/verification.md` already states this correctly.

### Scope

**In scope**

- **Recover the closing's slots.** The crossing's two `if` blocks cost **+5/+6 slots** per closing pass on every variant. A hoisted `contourLift` and a folded `max` cuts that to **+2/+4**, measured, with byte-identical output: **−3/−4 in `PS_DilateH`, −2 in `PS_DilateV`, on all sixteen variants**.
- Correct the four documentation errors above, in the files that own them, in the existing voice and prose budget, and add the positive case for the feature (FR-1b).
- Record the before/after evidence as the accounted entry for this change: the closing and restore slot deltas, the unchanged sample counts, and the view-accuracy and luma-inertness measurements.
- Extend the uncommitted offline probe under `tools/.work/` so each corrected claim is re-runnable rather than a one-off reading.

**Out of scope**

- **The crossing's behaviour.** Its `(2r+1)²` reach, the `[loop]` shape of the view, and `AutoMaskEdge`'s reduced authority with the box on are all left as designed. Box-off output is untouched; the fold is a rewrite of the same predicate, not a new one. The narrower crossing is written up as a considered-and-not-taken alternative (see Technical Design / Key Decisions).
- **The view's own `+71–76` in `PS_Restore`.** It is diagnostics-only, ships off, and every cheaper shape I measured is worse (see the variants table).
- Any change to the uniform set, the panel, the targets or the sixteen variants.
- Committing `tools/.work/`.

### Functional Requirements

**FR-0 — The closing recovers its static slots with no change in output.**
The shipped `if (AutoMaskContour && verdict > 0.5) keep = 1.0;` compiles to a compare, a select and an `or` **per tap, inside the loop**. Hoisting the flag (`float contourLift = AutoMaskContour ? 1.0 : 0.0;`) and folding it into the existing `max` — `keep = max(AutoMaskEdgeKeep(...), contourLift * verdict)` in `PS_DilateH`, `keep = max(AutoMaskEdgeKeep(row.a, lumaCentre, inRange), inRange ? contourLift * step(0.5, row.b) : 0.0)` in `PS_DilateV` — removes the inner branch and leaves one `mul` and one `max`. Measured: **`PS_DilateH` −3/−4 slots, `PS_DilateV` −2**, on all sixteen variants, taking the crossing's cost from `+5/+6` to `+2/+4`. The two forms agree on **200,000 random cases with 0 disagreements**, since a claimed tap already contributes `1.0` to the `max` through `neighbour * keep`. Bytecode hashes move; behaviour does not.

**FR-1 — The luma bound's inertness is stated exactly.**
`docs/core-model.md`'s contour-crossing section replaces "nearly vacuous where the HUD is solid" with the measured result: the bound is **exactly inert over a convex claimed region**, so the mask becomes the claimed set dilated by the grow radius, and `AutoMaskEdge` governs only taps with no claim within it. The evidence is the measured square — **9, 25 and 49 px around one isolated claim at grow radius 1, 2 and 3** against 1 px with the box off — and the authority drop from **59.5 % to 7.7 %** of masked pixels when `AutoMaskEdge` is swept 0→255. The committed sentence states those numbers; it does not carry the symbol `r`.

**FR-1b — The crossing and the grow radius split the domain at the bound, and that split is why the crossing is not redundant.**
The bound is a **cliff, not a falloff**, and the section must say so. Measured on an 11×11 claimed plate against dark world, varying only the plate's own edge step:

| plate's edge step | box off, grow radius 1 | box off, grow radius 3 | crossing adds |
| --- | ---: | ---: | ---: |
| 10, 30 or 40 levels | 13 px (1 px band) | 17 px (3 px band) | **0 px** |
| 41, 60, 120 or 255 levels | 11 px (no band) | **11 px (no band)** | **48 px** |

Two consequences the prose owes: **below `AutoMaskEdge` the grow radius already covers the contour and the crossing adds nothing** — raising the radius works there; **above it the grow radius reaches nothing at any radius** (11 px at 1 and at 3 alike), so the crossing is the only mechanism that fills such a rim and "raise the grow radius" is not a substitute. Box on at radius 1 against box off at radius 3 differ by 48 px on that hard edge, every one of them unclaimed scenery the plain closing leaves out. This is the strongest positive argument for the feature and appears nowhere in the current docs.

**FR-2 — The `AutoMaskContour` tooltip and the README row state the crossing's reach.**
Both say the growth may cross to a claimed tap within the grow radius, so the added band is **up to twice the grow radius wide per axis** and `AutoMaskEdge` stops the growth only where no claim lies within it.

**FR-3 — `docs/performance_diagnostics.md` carries the corrected cost.**
- §1's "ten taps" becomes the compiled figure: **+8 sample opcodes at grow radius 1**, rising to **+24 at 3**, off a runtime `4 × AutoMaskDilate` loop.
- §1 notes that its `samples` column and its ~29.5 MB traffic figure count a **static** instruction count and the tint's single fetch respectively; neither carries the view's own runtime taps, which is the caveat `docs/performance.md` §1 already applies to the closing.
- §9 records the view's measured accuracy: it **over-marks** (2.4× the crossing over random claims, 59 % of the surplus already in the plain luma-bounded mask) as well as missing the diagonal fringe.
- The accounted deltas are recorded: the closing's `PS_DilateH`/`PS_DilateV` cost falls to **+2/+4 slots each** after the FR-0 fold (from `+5/+6`), `PS_Restore` is **+71–76** in the diagnostics variants, and the mask path takes **no new sample and no new target**.

**FR-4 — `docs/verification.md` names the over-mark.**
The contour bullet states that the view marks the crossing's growth *plus* pixels the plain luma-bounded grow already covered, so it is an upper reading of the population rather than a count of the crossing — beside the diagonal limit it already names.

**FR-5 — The evidence is re-runnable.**
`tools/.work/contour_probe.py` gains the checks the corrected claims rest on: the `(2r+1)²` square dilation with the box on, the `AutoMaskEdge` sweep, and the view-versus-crossing population counts. It stays out of commits.

### Non-Functional Requirements

- The crossing keeps its behaviour: box-off output is byte-identical to `HEAD`'s, and box-on output is unchanged by the fold. Checked by the probe's random-input equivalence plus the 200,000-case form agreement, since the bytecode hashes **do** move.
- **The prose budget holds.** `uv run tools/verify_shaders.py check-docs` must pass; no line names a design the code no longer follows, and no comment block exceeds `COMMENT_BLOCK_MAX`.
- **Voice.** `README.md` stays conversational and non-programmer; `docs/` stays terse, stating each fact once.
- LF line endings, as everywhere in the repo.


# Technical Design

### Current Implementation

`AutoMaskContour` (a `__UNIFORM_SLIDER_BOOL1`, off by default, declared under `AutoMaskEdge`) lifts the closing's luma bound at a tap the mask itself claims:

- `PS_DilateH` (`Shaders/AutoMask.fx:889–897`) hoists `verdict` off the tap's own `tex2D(AutoAccumB, uv).r` and sets `keep = 1.0` where `AutoMaskContour && verdict > 0.5`.
- `PS_DilateV` (`Shaders/AutoMask.fx:1012–1016`) does the same off `row.b`, the claim the horizontal pass published in `texAutoDilate` this frame.

Both lifts sit **inside the tap loop**, so the uniform test and its `or` are re-emitted on every tap rather than once per pixel. Folding a hoisted flag into the `max` the loop already computes removes them (**FR-0**).

`UIDebugContour` (`Shaders/AutoMask.fx:1116–1124`) drives a block in `PS_Restore` (`Shaders/AutoMask.fx:1223–1245`) that loops `k` out to `clamp(floor(AutoMaskDilate + 0.5), 0, 3)` and tests four cross taps per step, marking flat yellow where an unclaimed pixel has a claimed, past-bound neighbour. The `d == 1 ? -k : (d == 2 ? …)` offset chain is fully unrolled inside that loop.

**Measured before → after** (`tools/verify_shaders.py check --opcodes --hashes`, both trees compiled against the pinned headers):

| entry point | slots before | after | delta | sample opcodes |
| --- | ---: | ---: | ---: | ---: |
| `PS_DilateH` (pixel) | 161 | 167 | +6 | 11 → 11 |
| `PS_DilateV` (pixel) | 73 | 79 | +6 | 5 → 5 |
| `PS_DilateH` (compute) | 165 | 170 | +5 | 12 → 12 |
| `PS_Restore`, `diagnostics` | 45 | 118 | +73 | 4 → 12 |
| `PS_Restore`, `diagnostics-compute` | 130 | 206 | +76 | 6 → 14 |
| `PS_Restore`, `diagnostics-depth` | 94 | 167 | +73 | 7 → 15 |
| `PS_Restore`, `diagnostics-compute-depth` | 180 | 251 | +71 | 9 → 17 |

Confirmed unchanged: four full-resolution targets; the sixteen variants and their pass lists (`--pass-list` diff empty); no new sample in `PS_DilateH`, `PS_DilateV` or `PS_Accum`. 64 of 96 hashes moved, all from the new uniform's constant-buffer offset shift — `PS_Accum` (92 slots), `CS_Accum` and `CS_Finish` differ **only** in `cb0` offsets, not opcode counts.

**FR-0's fold, measured** (`check --opcodes`, all sixteen variants): the hoisted `contourLift` and the folded `max` take **`PS_DilateH` −3 (compute) / −4 (pixel)** and **`PS_DilateV` −2**, leaving the crossing at **+2/+4 slots per closing pass against `HEAD~1`** instead of `+5/+6`. Sample counts are unchanged by it, no other entry point moves, and the two forms agree on 200,000 random cases with 0 disagreements.

**Measured refactor variants of `PS_Restore`** (`diagnostics-compute-depth`, shipped 251):

| variant | slots | vs pre-change |
| --- | ---: | ---: |
| pre-change | 180 | — |
| shipped | 251 | +71 |
| four taps at 1 px, radius loop deleted | 237 | +57 |
| `static const int2 dir[4]` direction table | 248 | +68 |
| helper function per cross tap | 254 | +74 |
| `[unroll]` the reach, runtime loop removed | 329 | +149 |

The runtime loop is therefore the cheapest of the shapes; fully unrolling it is far worse. This is why **the view's `PS_Restore` cost is left alone** — it is the diagnostics-only branch, it ships off, and every alternative measured is worse. The closing is the shipped path and is where **FR-0** takes its saving.

**Measured behaviour** (offline probe mirroring both closing passes statement for statement):

- Box off reproduces the pre-change closing exactly — max `|off − pre-change| = 0` over 200 random frames × 12 settings.
- Reach is exactly the grow radius with nothing at radius + 1, at grow 1–3 × isolation 1–3; at grow 0 the box adds nothing.
- One isolated claim at a 255-luma step from the world: **1 px** box off, **9 / 25 / 49 px** box on at r = 1 / 2 / 3 — a `(2r+1)²` square dilation, 0 mismatches.
- Sweeping `AutoMaskEdge` 0→255 changes **59.5 %** of masked pixels box off, **7.7 %** box on.
- View vs crossing over 12 frames × 3 radii: added 3236, marked 7622, of the surplus 4499 already in the plain luma-bounded mask, 0 marked-but-neither, 113 added-but-unmarked (diagonal).

### Key Decisions

**D1 — The closing's fold lands; the crossing's behaviour and the view's shape stay.**
The user asked what would actually improve things, and the fold does: it is a rewrite of the same predicate that removes the per-tap uniform test and `or`, for **−3/−4 and −2 slots** on all sixteen variants with output unchanged. Larger code changes are rejected: the 4-tap form (saves 14–17 on the *view*) breaks the property §9 leans on — that the view's taps follow the grow radius and agree with the crossing at every radius — and fully unrolling the view's reach costs **+78**. The crossing's own rule is untouched, since the fold is a form change, not a behaviour change.

**D2 — The narrower crossing is recorded as considered, not taken.**
A 1 px crossing is the one narrowing with a real functional effect: it caps the halo at 9 px instead of 25 or 49 px and saves 14–17 slots, at the price of no longer sealing a soft edge to the tuned radius. Capping the luma step instead would disable the feature's motivating case (a ~180-level glyph edge against a 40 bound); requiring a rim claim changes almost nothing; requiring a *thin* contour is §5.2's own trust test, already recorded as measured out. `docs/performance_diagnostics.md` §9 gains one sentence noting the alternative and why it was not taken.

**D3 — The corrected claims are attributed to the variant that measured them.**
Each figure names its build (`diagnostics`, `diagnostics-compute`, …) and its source (`--opcodes` slot count, the `.asm`, or the offline probe), so a later reader can re-derive it rather than re-running the whole check blind.

**D4 — The evidence lives in `tools/.work/`, uncommitted.**
`AGENTS.md` requires `tools/.work/` to stay out of commits; the probe is the re-runnable half of the record while the numbers themselves are committed in `docs/`.

### Proposed Changes

`r` below is this plan's shorthand for the grow radius. **Committed prose never carries the symbol**: each sentence states the numerals instead — "9, 25 and 49 px at grow radius 1, 2 and 3", not "`(2r+1)²`"; "up to 4, 8 and 12 px per axis", not "`2r`". The probe under `tools/.work/` is code and may keep `r`.

**`Shaders/AutoMask.fx`**

- Hoist `float contourLift = AutoMaskContour ? 1.0 : 0.0;` above the tap loop in `PS_DilateH` (beside `rgbCentre`) and in `PS_DilateV` (beside `lumaCentre`).
- Fold the lift into the `max` each loop already computes: `keep = max(AutoMaskEdgeKeep(...), contourLift * verdict)` in `PS_DilateH`, and `keep = max(AutoMaskEdgeKeep(row.a, lumaCentre, inRange), inRange ? contourLift * step(0.5, row.b) : 0.0)` in `PS_DilateV`. This is `FR-0`: **−3/−4 and −2 slots** on all sixteen variants, output unchanged.
- Keep both `//` comments that state the claim is the certification and that the grow radius still bounds the crossing; they are the lines `docs/core-model.md` points at, and `check-docs` holds them to four lines.

**`docs/performance_diagnostics.md`**

- §1 table: keep the recompiled `slots`/`samples` pairs, which already match (118/12, 206/14, 167/15, 251/17).
- §1 bullet: replace "its four cross neighbours, ten taps behind its own toggle" with the measured delta and its radius dependence — the view is a runtime `4 × AutoMaskDilate` loop, **+8 sample opcodes at grow radius 1 and +24 at 3**, so the `samples` column understates it above radius 1 exactly as it does the closing.
- §1: record the closing's post-fold cost — `PS_DilateH`/`PS_DilateV` at **+2/+4 slots** (was `+5/+6`) — beside the view's `+71–76`, and note that the ~29.5 MB figure counts the tint's single fetch, not the view's own taps.
- §9: add the view's accuracy — the over-mark (2.4×, 59 % of it already in the plain luma-bounded mask) beside the diagonal blind spot it already records; add the measured square in numerals (**9 / 25 / 49 px at grow radius 1 / 2 / 3**); add one sentence on the 1 px alternative and why it was not taken.

**`docs/core-model.md`**

- The contour-crossing section: replace "nearly vacuous where the HUD is solid" with the measured statement — the bound is **exactly inert over a convex claimed region**, so the mask is the claimed set dilated by the grow radius.
- Same section: state the cliff split (**FR-1b**) — below the bound the grow radius already covers the contour and the crossing adds nothing; above it the grow radius reaches nothing at any radius, and the crossing is the only mechanism that fills the rim.
- Same section: state the effective band in the user's terms — the growth reaches toward any claimed pixel within the radius, so a contour gains up to **4, 8 or 12 px per axis at grow radius 1, 2 and 3** and `AutoMaskEdge` stops only taps with no claim within it.

**`README.md`**

- The **Grow across an interface contour** row (line 80): add the width — the added band can be up to twice the grow radius per axis, and the boundary stops the growth only where no masked pixel lies within that radius.
- The **Diagnostics: contour view** row (line 140): add that it marks the crossing's growth *plus* pixels the plain growth already covered, so read it as an upper bound on the population.
- *What it can't do* (lines 184–188): leave the "text over live world" limit as is — it is already correct — and do not duplicate the width, which belongs with the setting.

**`docs/verification.md`**

- The contour bullet: add the over-mark and its size (2.4× over random claims, 59 % already in the plain mask) beside the diagonal limit, and state that a square around an isolated claim is the expected reading with the box on — 9, 25 and 49 px at grow radius 1, 2 and 3 — so a future reader does not file it as a bug.

**`docs/definitions.md`**

- The contour-crossing entries: align the wording with the corrected core-model statement (exact inertness, and the band as "up to 4, 8 or 12 px per axis at grow radius 1, 2 and 3") — no new term, no new row, and no `r` in the glossary.

**`tools/.work/contour_probe.py`** (uncommitted)

- Add the square-dilation assertion for the box on, the `AutoMaskEdge` sweep, and the view-versus-crossing population counts, on top of the four checks §5 already carries. The probe is code, so `r` is fine there.

### File Structure

No files are added, moved or renamed. One shader source, six prose files and one uncommitted probe are touched:

| file | change |
| --- | --- |
| `Shaders/AutoMask.fx` | FR-0: the hoisted `contourLift` and the folded `max` in both closing passes; two comment lines |
| `docs/performance_diagnostics.md` | §1 tap count and cost caveats; §9 accuracy, square, alternative |
| `docs/core-model.md` | exact inertness; the band in numerals (4 / 8 / 12 px); the cliff split (FR-1b) |
| `README.md` | setting row width; diagnostics row over-mark |
| `docs/verification.md` | over-mark scenario and the expected square |
| `docs/definitions.md` | align two entries with the corrected statement |
| `tools/.work/contour_probe.py` | three added checks (not committed) |

### Risks

- **FR-0 must not change what the mask does.** A compile diff proves nothing here — the hashes *will* move. The proof is the probe: box-off output identical to `HEAD~1`'s, and the folded form and the branch form agreeing on random inputs. The failure mode is a `max` that drops the plain bound's tap when the lift is on, which would silently widen the crossing to `keep = 1.0` on *every* tap; the 200,000-case agreement is what rules it out.
- **The prose budget rejects framing.** `check-docs` refuses the stale forms that name a design the code no longer follows — exactly the failure mode here — so the corrected sentences must state the fact, not narrate the correction.
- **The isolated-claim square is a synthetic worst case.** It is exact for a convex claimed region with a hard luma step — 9, 25 and 49 px at grow radius 1, 2 and 3; a real HUD edge is not always that, so the docs must present it as the measured bound, not as the typical halo.
- **The probe is uncommitted by rule.** Its numbers are only reproducible while `tools/.work/` survives locally; the committed docs therefore carry each figure with the variant and the method that produced it.


# Verification Approach

### Validation Approach

The change now has two halves that validate differently: **the closing's fold, which moves the bytecode and must be shown behaviour-neutral**, and **the prose, which must not move anything else**. Every corrected figure must also re-derive from the committed check output or the probe.

1. **The fold is behaviour-neutral.** Capture `check --hashes --opcodes` for `HEAD~1`, `HEAD` and the folded tree. The fold's tree must match `HEAD~1`'s **opcode histogram** for `PS_DilateH`/`PS_DilateV` except for the slot count, and its output must match the probe's branch form over random inputs. Hash equality is *not* the test here — the source changed on purpose.
2. **Nothing outside the closing moves.** Every entry point other than `PS_DilateH`/`PS_DilateV` must keep `HEAD`'s instruction count: `PS_Accum` 92, `CS_Accum`/`CS_Finish` unchanged in opcodes, and the four targets and sixteen variants intact (`--pass-list` diff empty).
3. **The build still passes.** `uv run tools/verify_shaders.py check` must end `PASS — every entry point compiled, with bytecode and a matching histogram`, with no `WARN` and no `X3595` outside the harness's known exception.
4. **The prose budget holds.** `uv run tools/verify_shaders.py check-docs` must pass over all 16 prose files.
5. **Every corrected number re-derives.** Re-run the probe for the behaviour figures and re-read the check's `--opcodes` for the slot/sample figures; each must reproduce the figure written into the doc.

### Key Scenarios

- **S1 — The mask path is unchanged.** `PS_Accum`, `CS_Accum` and `CS_Finish` show the same instruction counts as `HEAD`, and `PS_Accum`'s opcode count is still 92. `PS_DilateH`/`PS_DilateV` are the only entries the fold touches.
- **S2 — The crossing costs what the doc says.** After the fold, `PS_DilateH`/`PS_DilateV` are **+2/+4** slots against `HEAD~1` (was `+5/+6`), and the fold's saving is **−3/−4 and −2** against `HEAD`; `PS_Restore` in the four diagnostics variants is `+73/+76/+73/+71`; the sample-opcode delta is `+8` at grow radius 1 and `+24` at 3.
- **S3 — The luma bound's inertness reproduces.** One isolated claim, 255-luma step, box on: 9 / 25 / 49 px at grow radius 1 / 2 / 3, equal to a square dilation, 0 mismatches; box off: 1 px.
- **S4 — The view's over-mark reproduces.** Over random claims and 4-level luma the view marks materially more than the crossing adds, with the surplus already covered by the plain luma-bounded grow, and a non-zero diagonal miss.
- **S5 — The sixteen variants and pass lists are unchanged.** `--pass-list` diffs empty against `HEAD`.

### Edge Cases

- **Grow radius 0 with the box on** adds nothing — the lift is inside `inRange` — so the doc must not imply the crossing acts at radius 0.
- **Box off is byte-identical to the pre-change mask** (probe §1, max diff 0), so the "off, nothing changes" claim in `AGENTS.md` and `core-model.md` stays true and must not be weakened by the new wording.
- **Reach is exactly the radius**, nothing at radius + 1, at every grow × isolation pairing — the band claim must be phrased as "up to", not "exactly twice", since isolation can extend the closing's own walk independently.
- **A claim with no luma step** crosses under the existing bound anyway, so the crossing's added set is the *difference* against the box-off mask, never the whole band — the wording must not imply the yellow equals all newly-masked pixels in general.
- **`docs/verification.md`'s "a bug to look for" sentence** about a one-pixel view must not be left reading as if the shipped view were broken: it follows the radius, and the residual mismatch is the diagonal and the over-mark, which the edit must name as instrument limits.

### Test Changes

- **`tools/.work/contour_probe.py`** (uncommitted): add the square-dilation assertion, the `AutoMaskEdge` sweep, and the view-versus-crossing counts. Its existing four checks are kept as they are.
- **The closing's fold is proven by output, not by hashes.** Its edit is deliberate, so `--hashes` moves; the proof is the probe's box-off equivalence against `HEAD~1` plus a branch-form-versus-folded-form agreement check. The rest of the change is prose and must move nothing.
- **No committed test is added or changed.** `tools/verify_shaders.py` is the repo's only check and it needs no change. The acceptance criteria are that the fold's opcode delta lands where predicted, that nothing outside the closing moves, and that `check-docs` passes.


# Delivery Steps

### ✓ Step 1: Extend the offline probe with the checks the corrected claims rest on
Every corrected figure in the docs is re-runnable from `tools/.work/contour_probe.py` rather than a one-off reading.

- Add a "square dilation with the box on" check: one isolated claim whose luma is a 255-level step from the world, box off vs box on, asserting the box-on mask equals the claim dilated by a `(2r+1)` square, and printing 1 / 9 / 25 / 49 px at grow radius 0 / 1 / 2 / 3. The probe is code, so `r` is fine there.
- Add an `AutoMaskEdge` sweep: compare the closing at edge 0 and edge 255 and report the share of masked pixels that change, box off vs box on (measured 59.5 % vs 7.7 %).
- Add a view-versus-crossing population count: over random claims and a 4-level luma, report pixels added by the crossing, pixels marked by the view, the surplus that is already in the plain luma-bounded mask, marked-but-neither, and the diagonal miss.
- Keep the four checks the probe already carries (box-off equivalence, exact reach, grow 0 adds nothing, the added set's width) and run the whole file to confirm every check passes.
- Confirm `tools/.work/` stays out of git and that the repo's tracked files remain clean.

### ✓ Step 2: Fold the crossing's lift into the closing's own max
The closing recovers the slots the crossing's inner branches cost, with output unchanged.

- In `PS_DilateH`, hoist `float contourLift = AutoMaskContour ? 1.0 : 0.0;` above the tap loop (beside `rgbCentre`) and replace the `if (inRange){ ... }` block with a single `keep = max(AutoMaskEdgeKeep(...), contourLift * verdict);`.
- In `PS_DilateV`, hoist the same flag beside `lumaCentre` and replace the second `if` with `keep = max(AutoMaskEdgeKeep(row.a, lumaCentre, inRange), inRange ? contourLift * step(0.5, row.b) : 0.0);`.
- Keep the two comment lines that state why the claim certifies the crossing and that the radius still bounds it; they are the ones `docs/core-model.md` points at.
- Run `uv run tools/verify_shaders.py check --opcodes`: expect **`PS_DilateH` −3 (compute) / −4 (pixel)** and **`PS_DilateV` −2** against `HEAD` on all sixteen variants, the crossing landing at `+2/+4` against `HEAD~1`.
- Prove the output did not move: the probe's box-off equivalence (identical to `HEAD~1`) plus a branch-form-versus-folded-form agreement check over random inputs, since the hashes move by design here.
- Confirm no entry point outside `PS_DilateH`/`PS_DilateV` changes count.

### ✓ Step 3: Correct the measured cost in docs/performance_diagnostics.md
§1 and §9 carry the view's real cost, including the shape the slot column hides.

- §1 bullet: replace "its four cross neighbours, ten taps behind its own toggle" with the compiled delta and its radius dependence — the view is a runtime `4 × AutoMaskDilate` loop, `+8` sample opcodes at grow radius 1 rising to `+24` at grow radius 3.
- §1: state that the `samples` column is a static instruction count and that the ~29.5 MB traffic figure counts the tint's single fetch and not the view's own taps — the same caveat `docs/performance.md` §1 applies to the closing.
- §1: record that the mask path takes no new sample and no new target, and that after Step 2 the crossing costs `PS_DilateH`/`PS_DilateV` **+2/+4 slots** (from `+5/+6`) while `PS_Restore` is `+71–76` in the four diagnostics variants.
- §9: add the view's over-mark (about 2.4× the crossing over random claims, with 59 % of the surplus already covered by the plain luma-bounded grow) beside the diagonal blind spot it already records.
- §9: add the measured square for an isolated claim as numerals (9 / 25 / 49 px at grow radius 1 / 2 / 3), and one sentence on the 1 px crossing as considered-and-not-taken with its 14–17 slot saving and its cost to the view/crossing agreement.
- Attribute each figure to the variant and method that produced it (the `--opcodes` count, the `.asm`, or the probe), so it can be re-derived.
- Spell the radius out in every committed sentence — "the grow radius", not `r` — since the docs never define the symbol; `r` stays this plan's own table shorthand.

### ✓ Step 4: State the crossing's real reach in core-model.md, the README and the tooltip
The mask's own behaviour is described as measured, in the user's terms where the README owns the text.

- `docs/core-model.md`, contour-crossing section: replace "nearly vacuous where the HUD is solid" with the measured statement that the luma bound is exactly inert over a convex claimed region, so the mask is the claimed set dilated by the grow radius and `AutoMaskEdge` governs only taps with no claim within it.
- Same section: state the effective band — the growth reaches toward any claimed pixel within the radius, so a contour gains up to 4, 8 or 12 px per axis at grow radius 1, 2 and 3.
- `README.md`, the **Grow across an interface contour** row: add the width and the consequence, in the existing non-programmer voice — the added band can be up to twice the grow radius per axis, and the boundary stops the growth only where no masked pixel lies within that radius.
- `README.md`, the **Diagnostics: contour view** row: add that it marks the crossing's growth plus pixels the plain growth already covered, so it reads as an upper bound on the population rather than a count of the crossing.
- `Shaders/AutoMask.fx`, the `AutoMaskContour` tooltip: align it with the row — the same reach, no new claim about the mechanism.
- Leave *What it can't do*'s "text over live world" bullet as it is; it is already correct, and do not restate the width there.

### ✓ Step 5: Name the view's limits in verification.md and definitions.md, then confirm nothing outside the closing moved
The verification scenarios and the glossary agree with the corrected statement, and the closing's fold is confirmed behaviour-neutral.

- `docs/verification.md`, the contour bullet: add the over-mark and its measured size (about 2.4× over random claims, 59 % already in the plain luma-bounded mask) beside the diagonal limit it already names.
- Same bullet: state that a square around an isolated claim is the expected reading with the box on — 9, 25 and 49 px at grow radius 1, 2 and 3 — so a future reader does not file it as a bug; reword the "a view drawn only at one pixel is the bug to look for" sentence so it does not read as if the shipped view follows only one pixel.
- `docs/definitions.md`: align the contour-crossing entries with the corrected core-model wording — exact inertness and the band in numerals — with no new term and no new row.
- Run `uv run tools/verify_shaders.py check-docs` and fix every hit before finishing.
- Run `uv run tools/verify_shaders.py check --hashes` for `HEAD~1`, `HEAD` and the working tree, and compare the **histograms**: `PS_DilateH`/`PS_DilateV` keep their `HEAD~1` opcode shape modulo the fold, and every other entry point still matches `HEAD`'s instruction count. Hash equality is not the test, because Step 2 changed the source on purpose.
- Run `uv run tools/verify_shaders.py check` and confirm the run ends `PASS` with no `WARN`; confirm `git status` shows only the intended edits.