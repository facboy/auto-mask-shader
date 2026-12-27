# The core model

How the mask is decided. Read this when a change touches the per-pixel verdict, the one-sided hold, the
move memory, the clip exclusion, admission, the contour crossing, the isolation gate, or the arithmetic
the accumulator runs on. The rule index is `AGENTS.md`, and the compute path's own machinery is
`docs/compute-path.md`.

Two techniques, `AutoMask` first and `AutoMask_Restore` last, and this shader is an alternative to
`UIDetectMulti` rather than a companion — `AGENTS.md` carries both rules and the reason for each.

The mask is one full-resolution HUD/non-HUD value per pixel, not one per element. Conflating health with
inventory is accepted by design; per-element identity is not attempted.

The accumulator's verdict step is fixed at 0.5 and the frame sliders are converted into a step per
frame, so a slider position is the duration it names and nothing else is retuned with it. The move memory
is a count of still frames either way, and the debt it banks is `cost * AutoMaskMoveMemory`, whose depth
does not change how long repayment takes.

The one state machine this describes runs in `PS_Accum` and, on the compute path, `CS_Accum`. The parts
that do not sample anything — the premise, the decay step, the deadband, the pinned-colour count and the
frame rate — are shared helper functions in `Shaders/AutoMask.fxh`, each taking what it needs already
sampled because the two paths read their textures differently; `docs/refactor-candidates.md` records the
fold and how it was checked.

Above the per-pixel verdict sits **is the world being drawn at all?** — the premise, not a safety net
under it. Stillness alone proves nothing, since a wall holds still too, so a still pixel is taken for
interface only while the world around it animates. `AutoMaskMotion` is that share of the screen, and its
default is not 0: at 0 the map held on every frame and the mask never formed.

The share is taken over **the pixels that could change, not the whole buffer.** A pixel pinned at all 0 or
at all 255 can never show a difference — 'staying at all 0' is saturation, not stillness, as the clip
exclusion below says — so every such pixel permanently lowers the ceiling the share can reach. At 44% of
the frame inert no camera movement can read above 56%, so a threshold above that can never be crossed.
Dividing by the pixels that can move makes the premise mean *of the pixels that could change, how many
did*, and stops it depending on how much of the picture happens to be black. It is the same flag the
verdict already computes, so nothing new is measured.

**The statistic is coverage, not magnitude.** `PS_Motion` counts the share of each block whose pixels
changed at all, thresholding the graded magnitude just above zero (a still pixel scores exactly zero).
Averaging the magnitude instead let one small bright object in fast motion declare the whole view live.

**The depth buffer is a second witness to the premise, and only to the premise.** The overlay writes no
depth — a panel drawn over the scene takes the scene's own depth — so depth describes the world and never
the interface, and a per-pixel depth verdict would veto the whole mask whenever the camera moved. What
that absence buys is a reading a panel cannot hide: a panel removes most of the changed pixels from the
*picture*, so a large enough one pushes the share under `AutoMaskMotion` precisely while the panel is
open. So `AutoMaskDepthMotion` lets a pixel whose depth changed join the changed count the reduce
publishes, on its own step — `AutoMaskDepthEps` is a distance in *metres*, since the linearized depth is a
distance over the far plane ReShade supplies — and it can only *add* to that count: never remove, never
touch the verdict, never protect a pixel on its own. A metric step is uniform across the screen: a metre
is a metre at ten metres and at three hundred, where a *share* of the distance would fall off into the
far field's quantisation. Its ramp is footed at half that step, unlike the colour witness, which counts
any change at all: the far field is where the buffer's own noise matches the walk's change, and the floor
is what keeps that noise out while a near walk still clears it. A depth buffer that is not bound reads as
the same constant on both sides of the comparison, so the difference is zero and the switch degrades to
the pixel path rather than needing a separate fallback. What it does not fix: a panel over an
already-stopped world, where the depth is stopped too and there is no drawing to point at.

Temporal upscalers (DLSS, FSR, XeSS, TAAU) jitter the camera projection by up to half an internal pixel
each frame, so a stationary sloped surface or silhouette changes depth at the same display pixel from
frame to frame. `AutoMaskDepthUpscale` selects the internal render scale (**Auto**, index `0`, reads
`_MARTYSMODS_TAAU_SCALE` when defined in global preprocessor definitions and falls back to `1.0`): when
below native, the depth check compares `depthNow` against the `[min, max]` of `AutoDepth`'s 3×3
neighbourhood spaced by `max(floor(1 / scale), 1)` display pixels so 2D Halton jitter stays inside last frame's
range, and surface-normal reconstruction steps by `1 / scale` display pixels so adjacent taps land on
distinct internal texels. `AutoDepth` is point-filtered so those taps read stored depths instead of
interpolating across silhouettes.

**`AutoMaskDepthOnly` is the other question asked of the same cue:** whether the premise should read
*viewpoint* change rather than *picture* change. The two controls split the three states — the switch off
is the picture alone, the switch on with this off is depth added to the picture, and the switch on with
this on is depth alone. With the checkbox on, `motion` becomes the depth term alone, so a depth-static
scene reads as stopped and only its geometry moving — a camera move, a scene change, an animated mesh —
marks the world drawn. It trades the colour share's failure for the depth share's: a textural-only scene
now withholds stillness from a genuine HUD, and with no bound depth the term is zero, so the world never
reads as drawn and the mask never forms. It owns no pass, shader or target, so it is a live checkbox
inside the depth guard, and `README.md` states both. `docs/ui-isolation-options.md` §5.10 is the option it
measures — the case it serves turns up in very few views in a game, which is what makes the selector the
whole of the answer.

`AutoMaskEps` counts whole levels out of 255 — the only unit an 8-bit history has — so a fractional value
is a position that cannot exist, and its minimum is 1: one level is the smallest movement there is and so
the most sensitive position. It decides one thing only, whether the frame moved a pixel; what a change
*costs* is `AutoMaskFall` and `AutoMaskMoveMemory`'s business, and the overlay reading must not be
conflated with the cost banked against the verdict. The two verdicts are complements of one number rather
than two tests that meet: the deadband is `max(ceil(AutoMaskEps), 1)`, a pixel still below it and moving
at or above it, and the ramp spans a fixed three levels footed one under the deadband
(`smoothstep(deadband - 1, deadband + 2, maxDiff)`). The foot sits a full level under so the smallest
setting sees any change at all, and the span is fixed rather than scaled with the deadband so the integer
levels around the deadband stay the boundary at every position.

On the still side the reading becomes a **hold**, one-sided: while the world is not being drawn a still
pixel is carried over untouched — no rise, no fall, no heal — so a stopped scene can only lose mask, since
a stopped world cannot tell a held HUD from its own backdrop. A **moving** pixel still pays once the bridge
is full: the bridge fills on a changing frame whatever the premise (below), and past `AutoMaskForget`
frames of it the change banks its debt as it does while drawn. The cost is a panel that opens into an
already-paused scene, caught only if its arrival lifts the reading over `AutoMaskMotion`. Holding rather
than adding also means the heal is part of crediting stillness and stops with it: a stopped world repays
the debt nothing, so a pixel already in debt stays there until the world is drawn again.

One further exclusion follows from what the channels can tell the comparison: a frame pinned at all 0 or
all 255 is never read as a hold. A wholly clipped colour is saturated rather than proved motionless — the
frame that ran it against the rail pushed it there, so the difference reads zero whatever the game does
underneath — so 'staying at all 0' is not 'staying still', while moves onto and off a rail are read as
usual. A single pinned channel does not void the verdict: the visible channels still carry the evidence,
and voiding on any channel would mis-punish the one-level move off a rail the deadband exists to forgive.
The cost is a frame presented as flat 0 or flat 255 — a letterbox bar, a hard fade, a sky at the top of
the range — earning nothing while it holds; that is the side to be wrong on, because a clipped backdrop
filling the mask is the failure the verdict exists to prevent. In a stopped scene the exclusion is also a
one-way door: a pinned frame takes the moving branch, so the letterboxed region keeps losing mask until
the colour un-pins. Two live checkboxes, `AutoMaskClipBlack` and `AutoMaskClipWhite` (both on by
default), toggle the `0` and `255` rails independently for games whose HUD renders at flat `0` or
flat `255`.

Stillness is only a hint — the world holds still too — and motion is proof, so the per-pixel signal is
trusted asymmetrically. A change that lasts longer than the hold is **remembered** as what re-rendering
from a new viewpoint looks like, and no panel is drawn that way. The memory lives in the sign of the
accumulator's confidence, **floored** at the deepest a sustained move can reach, and a still frame pays
back one frame's worth — so the two ends run on their own timescales: `AutoMaskRise` still frames to
protect (fast, or a HUD is never captured) against `AutoMaskMoveMemory` still frames to recover from a
move (slow, so it outlasts a camera movement). `AutoMaskMoveMemory` is a duration rather than a confidence
budget, and 0 restores the old behaviour exactly. Movement inside the hold is bridged and never banked,
which keeps a draining bar or a scrolling list protected; past the hold it costs the element its
protection until the debt clears. The graded magnitude survives only in the overlay.

**A moving frame descends one `AutoMaskFall`; the memory is the floor, not the depth a frame snaps to.**
The debt is `max(conf − cost, −cost × AutoMaskMoveMemory)`: a lone blip costs a single frame of fall and a
sustained move walks down to the memory over `AutoMaskMoveMemory` frames. The memory is therefore a real
bound and `AutoMaskFall` is the slider its label says: at 1, 2, 5 and 10 frames the pixel falls below the
line on frames 1, 2, 5 and 10. The trade is that a scene cut is not unmarked in one frame; it takes that
many frames of sustained change, so a pan clears less abruptly, and a short blip costs its own length,
which is what lets a bar's dither stay claimed. `AutoMaskMoveMemory = 0` still bypasses the bound entirely.

The frame sliders are whole frames, not confidence per frame: "X frames still before marked" is the fixed
verdict step divided by X, and the conversion keeps a hair above the exact share (0.504 rather than 0.5) so
the half-precision accumulator crosses the step on the frame it should and not one either way. Keep
`AutoMaskFall`'s frames at or under `AutoMaskRise`'s, or the mask lingers over moving scenery.

The heal is one frame of the unmarking countdown per still frame, part of the same credit as the rise, so
it happens while the world is drawn and stops while it is not. `AutoMaskForget` protects a
briefly-animating element from being banked at all and runs as a balance rather than an unbroken run: a
changing frame adds one to the bridge and a still frame pays half of one back, so the bridge banks while
the animation outweighs its pauses; it and `AutoMaskMoveMemory` are tuned against each other. An unbroken
run let a pixel that animates with still gaps inside every window hold its mask indefinitely while
visibly animating.

**The bridge fills whatever the premise says, because a change is what it measures.** Gated on `drawn`
as well, a stopped scene would send every blip straight to the debt floor — `max(conf − cost, −cost ×
AutoMaskMoveMemory)` — which one changing frame reaches almost in full, and then freeze it there, since the
recovery out of negative confidence is behind the same `drawn` gate. A pixel that flickers every half
second while the world is stopped reached −30 and stayed; the bridge holds it at 0 instead. The gain is
still gated on `drawn`, so a stopped world cannot turn stillness into interface — the one-sided hold is
untouched — and a still pixel in a stopped scene changes nothing, since the gain and the bridge are
different branches.

The comparison is quantized onto whole levels and the **level counts** are what it subtracts, not the
quantized colours: the live sample is rounded onto that grid (`round(now * 255.0)`), while the history's
sample is already on it, so its count is the stored colour times 255. Subtracting the stored colours rather
than their levels makes most one-level changes read a hair under a level (`0.9999999` on 247 of the 255
adjacent pairs), which `maxDiff < deadband` forgives at `AutoMaskEps = 1`: the most sensitive setting
caught 8 of the 255 one-level changes, and comparing the counts makes it 255 of 255. The clip exclusion is
checked after the quantization, on the grid the comparison itself speaks.

### Admission, the spatial term upstream of the verdict

The verdict is per pixel, so a lone still pixel is credited on the same evidence as a panel: a stuck
pixel, a flat patch between two dithering regions, one lone sample in a noisy gradient. The isolation
gate below removes such a pixel *after* the fact; admission stops most of it from being claimed at all.
A pixel no claimed neighbour touches earns at `AUTOMASK_SEED_SHARE` of the usual rate, so a region can
only start from a pixel that holds still for twice `AutoMaskRise`, and a lone speck has nothing to grow
from. It is the cheapest spatial prior there is — four taps against the verdict the accumulator already
holds, no pass and no target.

The neighbour is read off the verdict channel, not colour, exactly as the gate counts it, so a HUD's own
high-contrast interior still supports its pixels. Its failure mode is a genuinely new element with no mask
region anywhere near it: the seed rate reaches it, only twice as late. That is why the rate is a share of
the rise rather than a refusal. It is a live checkbox (`AutoMaskNeighbour`) inside `AutoMask`, off by
default, because it owns no pass, shader or target.

### Retention, the spatial term that holds a claim

Admission gates entry; nothing held a claim. A pixel the mask already carries is still re-judged every
frame on its own colour alone, so an element whose parts animate — a health or stamina bar refilling, a
spinner, a scrolling list — loses exactly those parts once the animation outlasts the hold, and the move
memory then keeps them out for its whole duration. The premise is screen-wide, so nothing downstream
knows the changed pixels are a minority inside a still element.

Retention is the mirror of admission: a pixel **the mask already claims** keeps its place while a claimed
masked pixel sits beside it, so an element's animating parts ride on the claimed part around them. It has
two doors, and the reach below is walked on **both axes** — the row and the column — reading this frame's
verdict channel in `texAutoAccumB`, bounded by its own colour step so a closed region cannot rest on a
different element that happens to sit within the reach. A pixel the mask **surrounds** on an axis — a
claimed same-element pixel within the reach on *both* sides of the row or of the column — is held even
though its own colour never claimed it: this is the door that fills a hole an element's own animation
punched in its middle, and those pixels are exactly the ones whose own colour never became still, so the
one-sided door cannot reach them. A pixel that **itself** carried the mask last frame is held with a
claimed same-element pixel on *one* side: that is the fringe of a moving part holding its place,
the one-sided hold. **Only the neighbour's claim is asked, not its motion**: a mask pixel
that flickers by a couple of levels — dither, temporal anti-aliasing, alpha bleed — fails a stillness test
while still being mask, and a patch of such pixels then has nothing to rest on. **The both-sides door is
what bounds the rule:** a pixel at the element's own edge has claim on one side only, so with nothing of
its own it is not held, and the rule cannot extend the mask past the element it fills. A pixel with
neither door open is not retained, which is what leaves the rule behaving after the element is gone: a
region the world has taken over flips whole, so no claimed pixel remains inside it, the reach finds
nothing to rest on, and the region clears at the fall rate as it does without retention.
Retention therefore cannot extend how long a menu lingers — the case the move memory handles too bluntly —
while it does hold a wide animating chunk, because the chunk is only ever a part of the element. In a
stopped scene it still holds an element's animating part, since the element around it stays claimed; that
keeps a pixel the mask already carried and adds none, so the mask still cannot gain a pixel where the
world has stopped.

**The neighbour is judged on colour, not the closing's luma step** (`AutoMaskHue`). A translucent bar — a
stamina or health fill over the world — darkens its own pixels as it drains, and its dither leaves
adjacent pixels 50–80 levels apart, all above the closing's `AutoMaskEdge` default of 40. Keyed on luma the
walk refuses the dithered holes even where a claimed pixel sits one pixel away; keyed on the colour's
**chromaticity** — its share of its own brightness, which a darkening preserves — those neighbours read as
the same element. Measured on a stamina bar, the luma bound holds 542 of 5,258 holes while a colour bound of
25% holds 1,988; and of bar-to-scene pairs, while 70% fall under a 40-level luma step only 27% fall under
a 40-level chromaticity step, so the colour test is far less likely to bridge a genuine element boundary.
It is its own slider rather than `AutoMaskEdge` because it answers a different question — the closing asks
where the element's outer contour is, this asks whether a neighbour is the same element — and because the
right value depends on the element's own contrast. It reads as a percentage of the chromaticity range, a
drag rather than a stepped track so the value sweeps easily.

**The claim is narrower than the published mask, and that is what keeps the hold on the element.** The
alpha publishes 1.0 only where the verdict claimed the pixel or retention held it; a pixel the closing
merely **grew into** — the one-pixel spread its radius makes over an edge — publishes `AUTOMASK_ALPHA_GROWTH`
(0.6). Only the retention doors distinguish the two; the drawn mask, the restore and the anti-bloom all read
the same value. Without that split the closing's own growth seeds the one-sided hold, the
hold rides the pass the vertical closing then grows, and each of the world's rows below a bar becomes the
next bar in turn — a band that walks off the element a pixel a frame and widens with the reach. The
horizontal pass marks a hold by raising `texAutoDilate`'s `.b`, which it writes back as the same 1.0, so a
genuine hold is claim-worthy next frame while growth-only is not. The both-sides door is bounded by its own
shape rather than by that alpha, so it needs no claim of the pixel's own and cannot extend the mask.

**The growth value is squeezed from both sides.** The history is `RGBA8`, so the marker is a byte, and it is
read against a threshold on each side. Every reader — the restore, the anti-bloom, the provenance view's
`inMask` — thresholds at `step(0.5, ...)`, so the byte must be **at or above 0.5**. The fringe door seeds a
hold on `> 0.75`, so it must stay **at or below 0.75**. That leaves bytes **128–191** (0.502–0.749), and the
marker must also avoid either edge: `0.5 × 255 = 127.5` is not a whole byte, so at the line the store's
rounding direction — not the mask — decides whether the pixel stays covered. That was the shipped bug: with
retention off the alpha is the exact mask (0.0/1.0) and the closing's fill reads blue; with retention on
every grown pixel published 0.5, the `RGBA8` store truncated it to `127/255 = 0.498`, and the readers
dropped it, so the whole grown ring went plain. `0.6` is the round decimal that lands on a byte
(`153/255`, exactly) in the middle of the window, 38 levels clear of the reader and 38 of the seed.

The reach is a live slider (`AutoMaskEstablishReach`, 1–32 px), separate from the grow and isolation
radii: it is how far the claimed part that vouches for a pixel may lie, and how far the walk goes looking
for claim on the far side. Beyond it the pixel falls back to the move memory. It is floored at 1 so the
feature cannot silently switch off, and it is a slider rather than a constant because it is the lever on
the case it exists for — a wider animating band or hole needs a wider reach. The checkbox
`AutoMaskEstablished` opens the `Retention` category and hides the reach under it, off by default, by the
rule admission and the isolation gate follow: the feature owns no pass, shader or target, taking its
samples in the horizontal closing the mask already runs.

### The isolation gate, the spatial term that removes

The verdict carries no spatial term, so a still pixel with no still pixel near it is protected on the
same evidence as a panel. Admission turns that into a delay for the pixel with no neighbour; the gate is
what still removes one. The missing test is regional, and it belongs on the verdict rather than on colour
— a neighbour counts toward a pixel only when the comparison itself calls it still. Colour similarity is
the closing radius's own question, since a HUD's edges are high-contrast while a speck's neighbourhood is
whatever the scene happens to be.

The gate rides in the two closing passes, in the channels they leave unused. `PS_DilateH` counts the still
pixels in each output pixel's row and writes the count into `.g` of `texAutoDilate` scaled by
`AUTOMASK_COUNT_SCALE`, writes the centre's own verdict into `.b`, and writes the centre luma into `.a`,
which is what the vertical pass bounds its own taps by instead of reading the frame a second time;
`PS_DilateV` sums those rows into the box's still total and reads `.b` down the column and the two
diagonals for the line test, bounding its taps off the same target's `.a`. The box is the isolation radius
(`AutoMaskIsolation`), not the closing's: the closing is how far the mask is grown, which is about shape,
while the box is how much corroboration a pixel needs, which is about evidence. It is read as one pixel at
the bottom so the setting cannot silently switch the filter off, and it is applied to every masked pixel
rather than only the ones the verdict claimed, so what the closing grew around a speck goes with it. Only
the growth keeps the luma bound: a contour inside a HUD must not cost the pixel support.

The test is a **share** of that box, not a count of pixels: `AutoMaskDensity` percent of its area, the
pixel itself counted. A count would be capped by the smallest box's area, so the same slider value would
mean a solid box at one radius and a sparse one at another — 100% at a 3×3 and 18% at 7×7. A line of width
`n` fills only `n / side` of the box, so a wider isolation radius erodes thin strokes at a fixed density.

**A second door answers that consequence: one line through the pixel is enough.** Along one of the four
lines through a masked pixel — its row, its column, its two diagonals, each within the same isolation
radius — a stroke holds its whole length, where the box asks it to fill a share of an area it is too thin
to fill. The pixel is kept while its box clears the density *or* its best line clears
`max(reach + 1, AUTOMASK_AXIS_MIN)`: `reach + 1` is more than half the 2·reach+1 line, and
`AUTOMASK_AXIS_MIN` is 3, the whole of the smallest line, so a lone pixel, an adjacent pair and a short
run stay specks. The row count is `PS_DilateH`'s own `.g`; the column and the two diagonals come off the
centre verdict `.b` that pass publishes, read at the taps `PS_DilateV` already takes, so the door costs no
new pass, no new target and no extra uniform, and is taken only while the gate is ticked. It is on the
verdict, not on colour. And because the box share stays as a first door rather than being replaced, the
gate can only **rescue** a pixel the box dropped and never newly drops one, so with the checkbox clear the
mask is byte-identical to the closing alone. One interaction: the line test reads the same `.b` retention
raises for a hold, so with both features on a held pixel counts as claimed down the column and its
diagonals — it is in the mask, so that reads true, and the box share is unchanged.

What the door reaches: a horizontal, vertical or either diagonal one-pixel stroke lies along one of the
four lines, so it is rescued at every radius — the box share alone drops *every* one-pixel stroke from
radius 2 up. A stroke between those slopes lies along no single line, and is rescued only while the pixels
it lays in a row or a column clear the floor; where that lapses depends on its slope and on the radius,
which raises the floor with it. At the default radius 2 the one slope still dropped is 2 px across per
1 px down; by radius 3 the floor is 4, so the run-2 and run-3 slopes lapse too.

**The closing radius sets how much there is left to rescue.** The gate runs on the mask the closing
produced, and the luma bound stops the closing growing *across* a contour but not *along* it: a one-pixel
hairline is thickened along its own length into a band the closing's width, and that band is wide enough
for the box share to clear on its own. Measured on flat-luma-free scenery, a 1-px hairline against a
180-level step is kept by the box share alone at closing radius `1` and up, and only dropped when the
closing is `0`. So the door earns its keep where a stroke stays thinner than the closing made it: with the
closing at `0` a 1-px hairline goes from 0% kept to 100%, and at any closing the 2-px bar and a solid
block's interior are rescued at isolation `3`. Tuning the door therefore means setting the closing low
enough that the gate has a thin stroke to judge. It is a live checkbox (`AutoMaskIsolated`), by the same
rule as admission: it owns no pass, shader or target, riding in the two the closing already has.

### The contour crossing, the luma bound's certified exception

The closing's luma bound is what stops the grow radius at the HUD's own edge, and the HUD's edge is often
exactly where the mask should reach: a white glyph on dark ground is a ~180-level step, so
`AutoMaskEdgeKeep` refuses it and the closing covers only what it can reach by walking *along* a stroke
whose luma is uniform. `AutoMaskContour` lets the growth **cross** that bound at a tap the mask itself
claims.

**The claim is the certification, and it is not a colour reading.** `texAutoAccumB.r` crosses 0.5 only
after a pixel has held still for `AutoMaskRise` frames, so the tap has repeated in place for the
accumulator's whole window — the persistence test `docs/ui-isolation-options.md` §5.2 names. Both closing
passes already hold that value: `PS_DilateH` reads the tap's own verdict, and `PS_DilateV` reads the claim
the horizontal pass published in `texAutoDilate`'s `.b`, this frame, so the two axes cannot skew. **The
lift is bounded by `inRange` in both passes**, so the grow radius still sets how far the crossing reaches
and at **Mask grow radius 0** nothing is added.

A crossed pixel is **growth, not a claim**: it publishes `AUTOMASK_ALPHA_GROWTH` (0.6), so it reads blue in
the provenance view, stays under the 0.75 the retention fringe door seeds on, and cannot seed a hold. The
crossing is a branch inside the two closing passes, so it owns no pass, target or definition and ships as
a live checkbox — the rule admission, retention and the isolation gate follow.

The luma bound therefore governs only **unclaimed** taps once the box is on, and where a claim is inside
the radius it governs nothing at all: an element's own anti-aliased rim fills out from the claim beside it,
and the mask becomes **the claimed set dilated by the grow radius** — exactly, where the world beside the
claim is a hard luma step. One isolated claim at a 255-level step masks 9, 25 and 49 px at grow radius 1, 2
and 3, a square whose side is twice the radius plus one, against 1 px with the box off and no mismatch
against a square dilation at any radius; a world whose own luma comes within `AutoMaskEdge` of the claim
leaves that square's corners out. Sweeping `AutoMaskEdge` from 0 to 255 then moves 59.5 % of masked pixels
with the box off and only 7.7 % with it on, which is the same statement from the other side: the bound has
lost its authority wherever a claim sits within the radius.

**Which is a cliff, not a falloff, and that is why the crossing is not the grow radius by another name.**
Below `AutoMaskEdge` the plain grow radius already covers the contour and the crossing adds nothing —
raising the radius is the whole answer there. Above it the plain grow radius reaches nothing at **any**
radius: the same 11×11 claimed plate against dark world stays 11 px wide at grow radius 1 and at grow
radius 3 alike, while the box on at radius 1 differs from the box off at radius 3 by 48 px. The two
mechanisms split the domain, and only the crossing crosses. Its reach is the grow radius a side at most —
2, 4 and 6 px per axis at grow radius 1, 2 and 3 — since only the horizontal pass crosses to a tap on its
own axis, while the vertical pass crosses to a published claim and never to that growth.

What it cannot do is certify a contour with no claim beside it: a glyph drawn over live world is never
claimed, so nothing near its stroke certifies a crossing and it goes unprotected as before — that is
`README.md`'s *What it can't do*.

### The held edge, a contour that certifies itself

The crossing above certifies an edge **spatially**, off a claim beside it. That leaves thin interface over
live world with nothing to certify it, and it is the case the accumulator cannot supply: a rim pixel is
`a · glyph + (1 − a) · world`, so it changes by `(1 − a)` times whatever the background does — always above
zero while the world moves, and the deadband tops out at 8 levels. The evidence a stroke does have is
**temporal**, and `AutoMaskEdgeHold` reads it: **the luma step across the edge was at least
`AutoMaskEdgeHoldStep` and turned the same way at this same pixel on the last frame, and no more than
`AutoMaskEdgeHoldSlack` levels different in size.**

Two frames of a pixel's four neighbours is the whole statistic. A drawn stroke's edge is at a fixed place,
and a world edge under a moving view lands on a different pixel; that is the direction-and-position test.

**Two bounds, and the second one is not a refinement.** The **slack** is the tolerance on the step's size,
and a thin stroke makes it wide rather than narrow: a rim pixel is partly transparent, so its step moves
with the world behind it by that share of the world's own change — a `48`-level default against the level
or two a fully opaque edge would need. That is the same arithmetic §5.8 measured, read at the edge instead
of at the pixel. The **step floor** (`AutoMaskEdgeHoldStep`, 96 levels) refuses a *faint* edge: flickering
light moves a low-contrast world edge by a small absolute amount while leaving its direction alone, so it
passes the direction test and, at a slack wide enough for a translucent rim, can pass that too. Drawn text
is at full contrast — a white glyph on dark ground is a ~180-level step — so a floor above the world's own
texture edges separates them where the slack alone cannot.

The two settings trade against each other, which is why both are live: a slack too tight loses the
translucent rim this exists for, a floor too low admits the scenery's faint edges, and a floor too high
drops the label. Neither is a literal, for the same reason `AutoMaskEdge` is not.

**The witness earns its place; it is not a snap.** One frame of agreement is not evidence — on a
byte-identical frame every strong edge in the picture satisfies the test, so the witness alone fires on
4.4 % of the frame at the preset's bounds and 0.7 % at the defaults, and what it finds is "next to a strong
edge", which is every edge there is. So it feeds a **counter** with its own pair, `AutoMaskEdgeRise` (30
frames) and `AutoMaskEdgeFall` (60), and only a counter past the verdict step is a claim. One frame of
agreement is credit toward thirty, not a claim.

**The rise is the term's whole discriminator, and it is a duration, not a threshold.** A witness that passes
on a share `p` of frames banks `p · 0.504/rise` a frame and pays `(1 − p) · 0.504/fall` back, so it claims only
where `p / (1 − p) > rise / fall` — which rearranges to `p > rise / (rise + fall)`. At 30/60 that is 0.33, and
the point of the high rise is that a *steady* witness still gets there while an *intermittent* one does not
sustain it: a label's rim passes on nearly every frame and ramps in over 30 frames, where a lit world edge
whose step only sometimes holds never banks the run. Lowering the rise makes the term easier to enter, not
harder, and the label says so.

The pair is its own because the shapes differ. The accumulator's rise and fall are tuned for a witness that
passes in unbroken runs, and they claim only when a witness passes on a share `rise / (rise + fall)` of
frames — 0.67 at the preset's 30/15, so a shared pair would need the edge witness to pass two frames in
three, which no rim over live world does. The counter has no hold and no move memory either: those exist
because the colour measurement flips on brief animation, whereas this witness fails on single frames, so a
fall rate is the whole of what bridges its gaps. The rule that the fall stays at or under the rise does not
apply here, and deliberately: the long fall is the crossfade back to the still witness when the camera
settles, not a linger over moving scenery, which the bounds above refuse on the way in.

**The premise gates the gain, not the hold.** A stopped scene cannot gain a new held edge, which is the rule
every other gaining term follows, but a counter already past the verdict step keeps decaying at the fall
rate rather than flipping. That is deliberate and it is what the accumulator does everywhere else: a claim
survives a stop and only shrinks, while a *new* claim needs the world drawn. Gating the term outright on the
premise — the first form — made the letters disappear the moment the camera settled, which is a mask that
flickers with the view rather than one that holds.

**It publishes as a claim, and the isolation gate is why.** That gate removes a masked pixel whose
neighbourhood is too thin, and a one-pixel glyph rim is exactly the shape it removes: at `AutoMaskDensity`
33 and radius 1 the box share over a 3×3 box asks for 3 of 9 and a stroke supplies 1 or 2. The gate's
second door is the line test, which counts **claims** along a row, column and both diagonals — so a stroke
that publishes as growth is handed to the gate with nothing to stand on, and a stroke that publishes as a
claim gives the line test the run it is looking for. The pixel is therefore claim-worthy in
`texAutoDilate.b`, which is what the vertical pass's line door reads and what the published alpha carries.

A pixel past the counter's verdict step publishes `1.0`, so it reads **magenta** in the provenance view with
retention on — the hue that means "claim-worthy, not the verdict" — because the view keys its green on the
accumulator's confidence, which this counter does not write. With retention off it reads blue, since the view
keys the claim/growth split on `AutoMaskEstablished`. Retention may rest on it, because the fringe door reads
the published alpha above 0.75; a held edge is an interface edge, so a hold resting on it is the hold any
claimed pixel earns, and the reach is bounded by the retention radius and the hue bound — the risk retention
already carries.

The test and the counter both run in `PS_DilateH`, which is where the frame and the previous frame's history
are both readable — `PS_DilateV` writes that history, so a read there would be a hazard. The counter is a
ping-pong pair, `texAutoEdgeA`/`texAutoEdgeB`, because this pass reads last frame's value and writes this
frame's: the same shape, and the same reason, as the drift pair. It rides as an extra render target on the
two closing passes. The term is a branch behind a live checkbox, and the store is written whether or not the
box is ticked, so a toggle cannot leave the pair stale.

**What it does not answer**: a stroke thick enough to have a bit-stable core already claims through the
accumulator, and this adds nothing there. It is for the case where no pixel of the element is stable, which
is thin text over live world.

## The `.fx` constraints that shape the design

- **A render target cannot be read while it is written.** So the accumulator has to **ping-pong**: read
  `A`, write `B`, then a write back brings `B` to `A`. Both back-edges — the accumulator's and, on the
  compute path, the drift pair's — ride as second and third render targets on `PS_DilateH`, because a
  pass may sample a texture it does *not* write, and that pass reads both live sides anyway. The same
  rule shapes the store: the closing writes next frame's history, since it is the pass that settles the
  mask the history carries — the accumulator read that target earlier in the frame, so nothing samples
  what this writes, and the frame and the mask go into one target because a pass publishing the mask
  separately would leave the write with no pass that could legally host it.
- **There are no shared textures.** `ReShade.fxh` declares only `BackBufferTex` and `DepthBufferTex`, so
  another effect's stored frame is unreachable. This shader needs its own history target; it cannot borrow
  `UIDetectMulti`'s `texColorBeforeMulti`.

The compute dialect's own constraints — no implicit derivatives, a barrier in uniform flow control,
file-scope `groupshared`, and storage objects that cannot be indexed — are in `docs/compute-path.md`.

## What the signal cannot do

These are inherent to the signal, not tuning problems, and belong in the README:

- **Semi-transparent UI is never protected.** Where the world shows through, the pixel is not stable and
  never accumulates. Those elements stay with `UIDetectMulti`, which uses authored masks.
- **Thin interface over live world is never protected, even with the contour crossing.** A glyph drawn
  straight over moving scenery is never claimed — it is an anti-aliased blend of glyph and scene — so
  nothing beside its stroke certifies a crossing and it gains nothing. The crossing closes an element's
  own edge only where the element has a bit-stable part to grow out from.
- **A quiet interior with no ambient animation can accumulate.** Standing still facing a wall or a closed
  door, nothing in frame moving, means the wall holds still. The world-drawn premise closes this rather
  than bounding it: a scene that never goes live never hands out a rise, and since stillness cannot repay
  move debt while the world is stopped, a stopped scene is a one-way door — whatever it held when it
  stopped, it keeps or loses. What remains is the deliberate cost: a panel that opens over an
  already-paused world, caught only if its opening lifts the reading over `AutoMaskMotion`. Neither the
  move memory nor the drift channel helps, and for the same reason: a wall the player has been facing
  throughout never moved in the picture and never changes, so there is nothing to remember and no drift
  away from its own average. The move memory does catch the wall that was *walked past* and then stopped
  in front of, which is the common case.
- **A still patch of world beside a large animating one can accumulate too.** The premise is one
  screen-wide share, so it answers "is anything being drawn", not "which part". A river, a waterfall or
  fire covering enough of the view clears `AutoMaskMotion`, the world reads as drawn, and stillness is
  then credited everywhere — including a wall, a closed door or the backdrop behind a menu, none of which
  moved. The quiet interior above is the same failure with *nothing* animating; this is the form where the
  world is not stopped, only the patch that gets taken, and it is the commoner one. Depth does not close
  it: water changes depth too, so `AutoMaskDepthMotion` holds the premise up rather than down. What
  distinguishes the two cases is whether the *viewpoint* changed, not whether pixels changed — which is
  what `AutoMaskDepthOnly` reads, off depth alone, and the case is real but turns up in very few views.
- **Scenery that drifts too slowly to change a pixel between two frames.** The comparison's baseline is
  one frame and its unit is one whole level, so scenery sliding across the screen at a fraction of a
  level a frame reads as *exactly* no change — and no change is the whole of the evidence the verdict
  asks for. This is not the quiet interior and is not closed by the premise: the world genuinely is being
  drawn, so the crediting follows the shader's own rules. Dim, smoothly shaded regions are where it bites,
  because the same movement changes a level far less there than on bright detail. The move memory reaches
  it only where the memory outlasts the interval between the drift's level crossings — each crossing knocks
  the pixels back, and the memory sets whether they heal before the next one, which is why sweeping it from
  `120` to `600` frames removes the credit outright. The drift channel is the reading built for movement
  this slow, since its baseline is long enough for the drift to accumulate into whole levels; but it also
  feeds the world-drawn count, and on the scene measured a longer horizon made the credit *worse*, because
  catching the drifting sky held the premise up. §5.5.1 of `docs/ui-isolation-options.md` carries the
  readings.
- **Something animating in a stopped scene is given up.** A spinner, a flashing icon, a background loop:
  while the world is not being drawn those pixels are still changing, so they read as moving and fall out
  of the mask even though they may genuinely be interface. Brief bursts are bridged by `AutoMaskForget`
  even there, since the bridge fills whatever the premise says; animation that outlasts it is given up.
  That is the price of the hold being one-sided, and the right side to be wrong on.
- **Bloom can still find an edge at the HUD contour.** Suppression removes the UI as a bloom source, but a
  hard black step against a bright scene is itself contrast. Neither this shader nor `UIDetectMulti` blurs
  that step: the pack's blend is `lerp(colorOrig, color, maskChan)`, exactly proportional to the mask,
  over unfiltered samplers and masks that were hard-edged in practice. The softness comes from the mask
  (there) or from the map (here, via `AutoMaskDilate` and the luma stop); nothing is added by the
  anti-bloom pass itself.
- **A HUD that flickers without moving is given up by the drift channel.** Dithering and temporal
  anti-aliasing make a static pixel wander a level or two frame to frame, and a working average reads that
  as drift: measured on the compute path, an element that oscillates by two levels at 60 fps loses its
  mask at the 2 s default. There is no setting that escapes it: a shorter horizon trades away the *slowest*
  drift it was catching, and a higher RGB step forgives the flicker but raises the drift comparison's own
  deadband by the same amount, since the drift reading is compared against that same number. A one-level
  flicker is safe at every horizon because the short comparison forgives it first; a two-level flicker and
  drift at 0.05 levels a frame cannot both be had, and the motion view is where to see how much drift each
  slider position still catches.
- **HUD that animates more than briefly** needs the hold to bridge it, which makes `AutoMaskForget` the
  most important slider rather than a nicety — and it is a hard boundary rather than a matter of degree:
  animation that fits inside the hold is bridged and never banked, while animation that outlasts it is
  taken for the world and costs the element its protection until `AutoMaskMoveMemory` still frames have
  passed. `AutoMaskForget` must exceed the longest animation any real element performs.
