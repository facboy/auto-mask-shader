---
sessionId: session-261008-012508-54x5
---

# Requirements

### Overview & Goals

The grow radius is the one rule allowed to claim a pixel the verdict missed, and the luma bound (`AutoMaskEdge`) is what refuses it at the HUD's *own* edge: a white glyph on dark ground is a ~180-level step, so `AutoMaskEdgeKeep` returns zero and the closing cannot cross it. What the closing covers today it covers by walking *along* a stroke whose luma is uniform, which is why `Mask grow radius 3` reaches the text and `1` does not.

This change lets the closing **cross** the luma bound at a tap the mask itself already claims. A claim is not a colour reading: `texAutoAccumB.r` crosses 0.5 only after a pixel has held still for `AutoMaskRise` frames, so the tap has repeated in place for the accumulator's whole window — which is this repo's own description of a trusted contour (`docs/ui-isolation-options.md` §5.2, *"the same place and luma step for several frames"*). The certification therefore costs one predicate at a tap the closing loop already takes.

### Scope

#### In Scope
- A per-pixel **reading** of the certified set, drawn as a new toggle on the diagnostics overlay, with the mask untouched.
- A live checkbox that lets the closing cross the luma bound at a claimed tap, in both closing passes.
- The `README.md`, `docs/core-model.md`, `docs/ui-isolation-options.md`, `docs/definitions.md`, `docs/performance_diagnostics.md` and `docs/verification.md` text the two changes owe.

#### Out of Scope
- **Any verdict-level term.** The crossed pixels publish `AUTOMASK_ALPHA_GROWTH` (0.6), not 1.0, so they read **blue** in the provenance view and cannot seed a retention hold (`> 0.75`). The mask does not gain a claim it did not have.
- **Any extra reach.** The crossing stays inside `inRange` (`abs(i) <= floor(AutoMaskDilate + 0.5)`), so the grow radius still bounds it. At grow radius `0` the crossing does nothing.
- **A new target, pass or structural switch.** `texAutoAccumB` is read at the same tap the closing loop already samples, so there is no fifth target and the offline check keeps compiling sixteen variants, not thirty-two.
- **Filling interiors** (§5.2's fill) and **component area** (§5.1) — both measured out.

### User Stories
- As a player, I want text and icon rims sitting on a solid HUD element to fill out from that element instead of going speckled, so a plate's own anti-aliased edge is closed without raising **Mask grow radius** to `3`.
- As the shader's author, I want to see *which* pixels the crossing would add before any of them are crossed, off a view that changes no mask.
- As the shader's author, I want the checkbox clear to give back exactly today's mask, so the feature is a choice and not a retune.

### Functional Requirements

**The reading.** A new `UIDebugContour` bool in the `Diagnostics` category draws, in one flat hue, every pixel the crossing would add: a pixel **not** itself claimed, with a claimed four-neighbour, whose luma step to that neighbour exceeds `AutoMaskEdge`. It must leave the mask, the final picture and every entry point outside `AutoMaskDiagnostics=1`'s `PS_Restore` byte-identical.

**The crossing.** A new `AutoMaskContour` bool, off by default, drawn as a single row of `AutoMask` directly after `AutoMaskEdge`. With it clear nothing changes; with it on, a tap within `inRange` whose own verdict is a claim is crossed regardless of the luma step.

#### Acceptance criteria
1. Checkbox clear: the mask is byte-identical to the pre-change one, on both accumulator paths.
2. Checkbox on: a claimed pixel's own anti-aliased rim fills out to the grow radius, and **no pixel further than the grow radius from a claim** is added.
3. Provenance: every pixel the crossing adds reads **blue**, never green or magenta — even with `Enable isolated pixel removal` and `Keep an already-claimed pixel through a move` both ticked.
4. The setting survives the closing being retuned: sweeping **Mask grow radius** `0`–`3` with the box on adds nothing at `0` and widens the crossing with the radius.

### Non-Functional Requirements
- **No new target and no new switch**, so variant count (16) and the full-resolution target count (four) are unchanged.
- **The closing takes no new sample.** Both predicates read a value already in hand (`.r` of `texAutoAccumB` in the horizontal pass, `.b` of `texAutoDilate` in the vertical), so the sample-per-pixel table in `docs/performance.md` §1 does not move. The diagnostics view does add taps, and they land in `PS_Restore` behind its own toggle.
- **No warning may be introduced**, and `uv run tools/verify_shaders.py check` must stay silent across all sixteen variants.

### Known limit, stated up front
Certification needs a claim **adjacent to the contour being crossed**. A glyph drawn over live world — `Heal`, `Estus Flask +1` in the 15:45 shot — is an anti-aliased blend of glyph and moving scene, so it is never claimed, and a neighbouring claim only appears where the element has a bit-stable part. Where nothing near the stroke is claimed, this change adds nothing; that stays `README.md`'s *Semi-transparent interface is never protected* and belongs beside it.

# Technical Design

### Current Implementation

`PS_DilateH` (line 833) and `PS_DilateV` (line 966) are the separable closing. Each runs one loop bounded by `min(max(r, reach), AUTOMASK_DILATE_MAX)` (`span`, lines 867 and 988) and takes a max of a tap's confidence against the centre's:

- `PS_DilateH` line 869–890: per tap, `keep = AutoMaskEdgeKeep(AutoMaskLuma(tex2D(ReShade::BackBuffer, uv).rgb), lumaCentre, true)` when `inRange` (the frame tap is already gated on `inRange` by `docs/performance-openings.md` §4), then `float neighbour = tex2D(AutoAccumB, uv).r;` (line 880), `float verdict = step(0.5, neighbour);` (line 882) and `mask = max(mask, neighbour * keep);` (line 889).
- `PS_DilateV` line 990–1008: `keep = AutoMaskEdgeKeep(row.a, lumaCentre, inRange)` (line 996) off the luma the horizontal pass stored in `texAutoDilate.a`, then `mask = max(mask, row.r * keep);` (line 1007).
- `AutoMaskEdgeKeep` (line 812) is `(inRange && edge <= AutoMaskEdge) ? 1.0 : 0.0`, and that is the whole bound.

The claim is already in hand in both passes: `verdict` in the horizontal loop (line 882), and `texAutoDilate.b` — the horizontal pass's `claimed`, which is `step(0.5, centre.r)` raised for a retention hold (lines 850, 948, 959) — carried into the vertical loop as `row.b`.

The overlay is `PS_Restore`'s `#if AutoMaskDiagnostics` block (line 1162), which already samples `texAutoAccumB` (line 1167) and the back buffer, and owns no pass or target. `UIDebugProvenance` (line 1089, drawn at 1186) is the view this one sits beside.

### Key Decisions

1. **What certifies a contour: the tap's own accumulated claim.** `texAutoAccumB` crosses 0.5 only after `AutoMaskRise` still frames, so the tap has repeated in place across the accumulator's window — the persistence test §5.2 names, already computed and already sampled at the crossing site. Chosen over a per-pixel step-persistence store: that store costs a target, a fifth structural switch (32 compiled variants) and a read/write split across the two passes, because a pass may not sample what it writes.
2. **The reading lands first, the crossing second.** Stage 1 ships the view with the mask untouched; stage 2 ships the crossing behind an off-by-default checkbox. The repo's method (`docs/ui-isolation-options.md` §6, `docs/verification.md`) is that a claim is read on the overlay before it is mechanised.
3. **Certification lifts the luma bound only, never a claim.** The crossed pixel publishes `AUTOMASK_ALPHA_GROWTH` (0.6, `#define` at line 145), so it reads blue and stays below the `> 0.75` the retention fringe door seeds on. Making it claim-worthy would be a verdict-level change that moves every variant's mask.
4. **No new target, switch, pass or slider.** The crossing is a branch inside both closing passes and ships as a live checkbox — the rule `AutoMaskNeighbour`, `AutoMaskIsolated` and `AutoMaskEstablished` follow. It adds no second setting, so it is one row of `AutoMask`, not a gated category.

### Proposed Changes

**The crossing.** Both lifts sit on a value already sampled, and both are bounded by `inRange`, so the grow radius still sets how far the crossing reaches.

- `PS_DilateH`: the luma bound is dropped for a tap that is itself claimed. Because `mask = max(mask, neighbour * keep)`, a claimed tap already contributes `neighbour = 1.0`, so the lift adds exactly the tap's own claim to the max. `verdict` is hoisted above the `keep` computation (or the lift applied after it) — the two are adjacent statements today.
- `PS_DilateV`: the same lift off `row.b`, the tap's verdict as the horizontal pass published it. The tap's `.b` is this frame's value, not last frame's, so there is no one-frame skew between the axes.
- `AutoMaskContour`, a `__UNIFORM_SLIDER_BOOL1` with no second setting, is declared directly after `AutoMaskEdge` so the row sits under the bound it modifies. Label: **Grow across an interface contour**; off by default.
- The published alpha (line 1034) is untouched.
- The comment on `texAutoDilate` (lines 321–325) learns that `.b` now also certifies a tap for the crossing.

**The reading.** `UIDebugContour`, a `__UNIFORM_SLIDER_BOOL1` in `Diagnostics` after `UIDebugProvenance`, draws the certified set in one flat hue. It reads `texAutoAccumB` and `ReShade::BackBuffer` at the pixel and at its four cross neighbours — the proxy the repo already accepts for a per-pixel reading ("its floor is structural", §6) — and marks a pixel that is unclaimed in its own right, has a claimed neighbour, and whose luma step to that neighbour exceeds `AutoMaskEdge`. It draws through the same `lerp(color, mark, tint * 0.7)` the other views use and is unreachable with `UIDebugMotion` on.

### Data Models / Contracts

```hlsl
// PS_DilateH, inside the existing inRange branch
if (inRange){
    float tapLuma = AutoMaskLuma(tex2D(ReShade::BackBuffer, uv).rgb);
    float tapVerdict = step(0.5, tex2D(AutoAccumB, uv).r);
    keep = AutoMaskEdgeKeep(tapLuma, lumaCentre, true);
    // A claimed tap is a contour the mask itself holds: cross it.
    if (AutoMaskContour && tapVerdict > 0.5)
        keep = 1.0;
}

// PS_DilateV, inside the existing loop
float keep = AutoMaskEdgeKeep(row.a, lumaCentre, inRange);
// row.b is the horizontal pass's claim flag for this tap, this frame.
if (AutoMaskContour && row.b > 0.5)
    keep = 1.0;
```

```hlsl
// PS_Restore, AutoMaskDiagnostics block, after the provenance view
if (!UIDebugMotion && UIDebugContour){
    // Proxy set: the closing crosses along one axis at the grow radius, this tests the four cross
    // neighbours. The sets differ only past radius 1 or on a diagonal.
    bool self = step(0.5, accum.r) > 0.5;
    bool crossed = false;
    [unroll] for (int d = 0; d < 4; d++){
        float2 uv = texcoord + (d == 0 ? float2(texel.x, 0) : d == 1 ? -float2(texel.x, 0)
                                  : d == 2 ? float2(0, texel.y) : -float2(0, texel.y));
        float stepLuma = abs(AutoMaskLuma(tex2D(ReShade::BackBuffer, uv).rgb) - ownLuma) * 255.0;
        crossed = crossed || step(0.5, tex2D(AutoAccumB, uv).r) * step(AutoMaskEdge, stepLuma) > 0.5;
    }
    mark = float3(1.0, 0.5, 0.0);   // orange: what the crossing would add
    tint = (!self && crossed) ? 1.0 : 0.0;
}
```

### File Structure

| Path | Change |
| --- | --- |
| `Shaders/AutoMask.fx` | The only source file: `AutoMaskContour` + `UIDebugContour` uniforms, the two `keep` lifts, the overlay view, the `texAutoDilate` channel comment. |
| `README.md` | The tuning table row, the diagnostics table row, and the limit in *What it can't do*. |
| `docs/core-model.md` | A subsection on the crossing, beside admission, retention and the isolation gate. |
| `docs/ui-isolation-options.md` | The record of the build in §5.2's family, plus the §1 standing summary and the §8 table. |
| `docs/definitions.md` | The term, the uniform row, the closing entry. |
| `docs/performance_diagnostics.md` | The view's `PS_Restore` row. |
| `docs/verification.md` | The scenarios the crossing needs a game for. |

No new file, no new header, no change to `tools/verify_shaders.py`.

### Architecture Diagram

```mermaid
 graph TD
    BB[BackBuffer] --> DH[PS_DilateH]
    AB[texAutoAccumB claim] --> DH
    DH -->|mask, row count, claim, luma| AD[texAutoDilate]
    AD --> DV[PS_DilateV]
    BB --> DV
    DV --> H[texAutoHistory mask + frame]
    AB --> PR[PS_Restore overlay]
    BB --> PR
    H --> PR
```

The crossing is the two edges into `PS_DilateH` and `PS_DilateV`; the reading is the three into `PS_Restore`. No target is added, and the accumulator, both reduce paths and `PS_AntiBloom` are untouched.

### Risks

- **The luma bound becomes nearly vacuous where the HUD is solid.** With the box on, the growth is unconditional toward any claimed pixel, and the claimed set *is* the mask's core — so the mask becomes roughly the claimed set dilated by `r`, and `AutoMaskEdge` governs only taps that earn confidence without crossing 0.5. This is the mechanism working as specified; what it means for tuning has to be in the tooltip and `docs/core-model.md`, not discovered.
- **A rim of false mask around every claimed element over scenery** is the failure to watch. Pixels beside a claimed HUD edge join the mask unconditionally, publish 0.6, and the restore puts the *stored* frame back over them — the visible form is the faint untonemapped outline `docs/ui-isolation-options.md` §5.8 witnessed for the removed coverage door. It is growth and not a claim, so retention cannot spread it; the blast radius is one `r`-wide ring, not a walk.
- **A broken authored line certifies as readily as an intact one** (§5.2's own hole). A dashes-only HUD border whose dashes are claimed is a set of claimed taps, so the crossing bridges the gaps between them exactly as it bridges a stroke's rim.
- **Certification is only available where a claim exists.** A stroke over live world with no claimed pixel near it gains nothing, so a re-shoot of the 15:45 scene must not be read as the crossing having failed — the limit is stated in Requirements.
- **The view is a four-neighbour proxy for a separable, radius-bounded rule.** The two sets agree at the default radius 1 and diverge past it and on diagonals; the view is for judging the population, not for counting it, exactly as §6's hole reading is.

# Testing

### Validation Approach

This repo has no automated behavioural test: verification is a review pass plus the offline compile check (`docs/verification.md`). The split here follows it — the two predicates are checkable off-GPU by mirroring the closing passes in a scratch probe, and whether the crossing picks the HUD's own edge or the scenery beside it needs a game and a screenshot.

### Key Scenarios

**Off-GPU, before the crossing is wired (`tools/.work/`, not committed)** — a probe mirroring `PS_DilateH`/`PS_DilateV` statement for statement:

1. **Checkbox off reproduces the old mask.** Over random masks and random claimed sets, the lift absent must give a mask identical to the pre-change passes — the property the live-checkbox rule asks for.
2. **The reach is exactly the grow radius.** From a single claimed pixel, the crossing adds a pixel at every offset out to `r` on each axis and **nothing at `r + 1`**, at `r` = 1, 2, 3, with the isolation radius swept independently over 1–3.
3. **Grow radius 0 does nothing.** The lift is inside `inRange`, so at `Dilate = 0` the mask must equal the closing-with-no-growth mask it produces today.
4. **The reach is measured, not assumed.** Take the shape of the added set around a claimed *region* — a plate, a 1-px stroke, a bar — and record its width per axis. This is the number `README.md` and the docs have to state honestly; the drift channel's and the flow probe's cost claims both had to be corrected once already (`docs/ui-isolation-options.md` §7).

**Off-GPU, the compile check:**

5. `uv run tools/verify_shaders.py check` silent across all sixteen variants; `--pass-list` unchanged (no new target, no new pass).
6. `check --hashes --opcodes` before and after: with the view added, only the four `-diagnostics` variants' `PS_Restore` may move; with the crossing added, only `PS_DilateH` and `PS_DilateV` may move. **No other entry point of the 82 may change**, and no instruction count may rise in `CS_Accum`/`PS_Accum`.
7. `uv run tools/verify_shaders.py check-docs` after the doc edits, with every hit fixed.

### Edge Cases

- **A retention-held tap certifies too.** `texAutoDilate.b` is raised for a hold (line 948), so with **Keep an already-claimed pixel through a move** on, a held pixel is a crossing site. That reads true — it is in the mask — and the acceptance criterion to watch is that the added pixels still publish 0.6, so a hold cannot be seeded from a crossing.
- **Provenance must stay blue.** In a game, with the box on and a plate's own rim filling out, the filled pixels must read blue with **Diagnostics: provenance view**; any magenta means the crossing became claim-worthy and the alpha has moved.
- **No claim anywhere on screen.** The crossing must add nothing, and the new view must draw nothing, over scenery with the mask empty — the negative control.
- **The closing's two-pass luma hand-off** (`docs/verification.md`, "the closing's two passes share one luma plane") still holds with the crossing on: the vertical pass's lift keys on `row.b` and not on the quantized luma, so a tap within one level of `AutoMaskEdge` cannot make the two axes disagree about whether the tap was claimed.

### Test Changes

- Nothing to add to `tools/verify_shaders.py`: no new entry point, no new dialect spelling, no new target for the wiring cross-check to read.
- The scratch probe lives in `tools/.work/`, which is kept out of commits; its findings go into `docs/performance.md`/`README.md` rather than being committed as a test, which is how the admission seed's `neighbour_probe.py` was handled (`docs/verification.md`).
- New scenarios for `docs/verification.md`: the box on over text **on a plate** (the rim must fill from the claim) and over text **on live world** (nothing must change — the documented limit); the provenence hue of the added pixels; and the ring around a claimed element over scenery, read for a rim of false mask.

# Delivery Steps

###   Step 1: Add the certified-contour reading and its diagnostics view
The overlay can draw, in one flat hue, every pixel the crossing would add, with the mask untouched.

- Add `UIDebugContour` to the `Diagnostics` category in `Shaders/AutoMask.fx` (a `__UNIFORM_SLIDER_BOOL1`, after `UIDebugProvenance`), behind the existing `AutoMaskDiagnostics` switch.
- Draw the certified set in `PS_Restore`'s diagnostics block: a pixel not itself claimed in `texAutoAccumB`, with a claimed four-neighbour, whose luma step to that neighbour exceeds `AutoMaskEdge` — through the same `lerp(color, mark, tint * 0.7)` the other views use, unreachable while `UIDebugMotion` is on.
- Write the comment that states the four-neighbour test is a proxy for the closing's separable, radius-bounded rule.
- Own no pass, no target and no definition: the mask, the final picture and every entry point outside the four diagnostics variants stay as they are.
- Check off-GPU: `uv run tools/verify_shaders.py check` silent on all sixteen variants; `check --hashes --opcodes` moves `PS_Restore` in the four `-diagnostics` variants only.
- Docs landing with it: a `PS_Restore` row in `docs/performance_diagnostics.md` §1–§2, the view in `docs/definitions.md`'s overlay vocabulary, a row in `README.md`'s diagnostics table, and a scenario in `docs/verification.md`.

###   Step 2: Cross the luma bound at a claimed tap in both closing passes
With the new checkbox on, the closing grows across a luma step at a tap the mask itself claims; with it off the mask is byte-identical to today's.

- Declare `AutoMaskContour` (a `__UNIFORM_SLIDER_BOOL1`, off by default) directly after `AutoMaskEdge` in `AutoMask`, so its row sits under the bound it modifies — a single row of `AutoMask`, since it owns no second setting to hide.
- `PS_DilateH`: inside the existing `inRange` branch, lift `keep` to 1.0 when the tap's own verdict is a claim; hoist the tap's `verdict` (`step(0.5, tex2D(AutoAccumB, uv).r)`) above the bound so the two adjacent statements read in the order they act.
- `PS_DilateV`: the same lift off `row.b`, the tap's verdict as the horizontal pass published it this frame, so the two axes cannot skew by a frame.
- Keep the lift inside `inRange`, so the grow radius still bounds the crossing and at `Mask grow radius 0` nothing is added.
- Leave the published alpha alone: a crossed pixel still publishes `AUTOMASK_ALPHA_GROWTH` (0.6), reads blue in the provenance view, and stays under the 0.75 the retention fringe door seeds on.
- Update the `texAutoDilate` declaration comment to say `.b` also certifies a tap for the crossing, and write the checkbox's comment and tooltip — including that the claim is the certification, so a contour between the HUD and the world is not crossed.
- Check off-GPU with a scratch probe in `tools/.work/` that mirrors both passes statement for statement: the box off reproduces the pre-change mask over random inputs; the added set reaches exactly the grow radius and nothing at the radius plus one, at grow 1–3 against isolation 1–3; and grow 0 adds nothing. Record the added set's width around a claimed region as the reach the docs have to state.
- Check the compile: only `PS_DilateH` and `PS_DilateV` move, no instruction count rises in either accumulator, and no warning appears.
- Docs landing with it: a subsection in `docs/core-model.md` beside admission, retention and the isolation gate (what certifies, what it may do, that the reach is the grow radius, and that the luma bound now governs only unclaimed taps); the `AutoMaskContour` row in `docs/definitions.md`; and a note in `docs/performance.md` §1 only if the closing's sample count actually moves, which it should not, since both predicates read a value already in hand.

###   Step 3: Record the build for users and for the option record
Two things are true at once, and both are written down: what the crossing reaches, and what the reading showed.

- `README.md`: the **Grow across an interface contour** row in the tuning table, in the same non-programmer voice as its neighbours; the diagnostics view row for the new toggle; and, in *What it can't do*, the limit that certification needs a claim beside the contour, so text over live world with nothing claimed near it still goes unprotected.
- `docs/ui-isolation-options.md`: a section in §5.2's family recording the crossing as built and what was watched in a game, folded in beside §5.2's fill and §5.8's door rather than left as a second story; the §1 standing summary and the §8 table updated with the outcome.
- `docs/definitions.md`: the term for the crossing, the uniform row, the closing entry (the luma bound now has a certified exception), and the overlay view — moving anything that did not survive to *Signals considered and rejected* instead of leaving it beside the shipped text.
- `docs/verification.md`: the scenarios the crossing needs eyes for — text on a plate filling from its claim, text on live world unchanged, the added pixels reading blue, and the ring around a claimed element over scenery read for a rim of false mask.
- Run `uv run tools/verify_shaders.py check-docs` and fix every hit, then re-run `check` so the sixteen variants and the sixteen-variant pass list are confirmed unchanged.