# AutoMask

Builds a UI mask for ReShade by watching what holds still.

## What it does

You want to protect the interface — the health bar, the inventory, the map, the dialogue box — from
whatever your other effects are doing to the picture. Normally that means painting a mask image by
hand. This does it from one assumption: **most of the screen is the world.**

A pixel the game keeps drawing in the same place, frame after frame, only means interface while the
world around it is in motion. So the shader compares each frame against the one before it: hold still
for about half a second while the view moves and you are taken for interface; keep changing for about
as long and you fall away again. Open a menu and its region holds still while the world carries on
behind it, so it lands in the mask; close it and the world starts moving there again, so it drops out.

Movement is the stronger evidence, so a pixel seen moving has to hold still for a while before it can be
taken for interface, which stops a wall being added to the mask the moment you stop walking past it. The
awkward case is a menu opened over a world that has already stopped, a pause screen say: nothing is being
redrawn, so stillness proves nothing, and the shader will not add anything on that evidence. A stopped
scene can only lose mask, never gain it.

## Installation

Copy both files (`AutoMask.fx` and `AutoMask.fxh`) into your `reshade-shaders\Shaders` folder under the 
game dir. Then you have to enable it in the ReShade UI.

1. **AutoMask** — **first** in the effect list, above everything else, so it compares the game's
   untouched picture.
2. **AutoMask_Restore** — **last**, below everything else, so it puts the interface back on top once
   your other effects have finished with the frame.

## The settings

All of them live in the ReShade panel, and the defaults are meant to be usable as-is. The panel groups
them as **Frame timing**, **Is the scene in motion?**, **AutoMask**, **RGB step detection**,
**Isolated pixels**, **Retention** and **Diagnostics**. The tables below follow that order, and the
compile-time switches that add to it are explained after them.

Four switches are compile-time, so changing one recompiles the shader rather than taking effect
instantly, and each hides the settings only it can read: **anti-bloom** (on by default), the
**diagnostics overlay** (off), **Use Compute Shaders** (off) and the **depth check** (off). Everything
else takes effect live.

### Frame timing

The four durations that decide how quickly a pixel gets added to the mask, drops out of it, and keeps
it through brief animation.

| Setting | What it does |
| --- | --- |
| **Frames still before marked as interface** | How many frames a pixel holds still, while the world is being drawn, before it is added to the mask. Raise it if a backdrop that stops when you do keeps getting caught; lower it if a HUD that only briefly holds still fails to appear. |
| **Frames moving before unmarked as interface** | How many frames a pixel has to keep changing before it is dropped from the mask, on top of the frames **Frames of change absorbed before a still pixel starts decaying out of the mask** absorbs. Lower clears a region faster once the world moves over it again; higher makes the mask linger. |
| **Frames of change absorbed before a still pixel starts decaying out of the mask** | Keeps an element covered while it animates a little — a draining bar, a scrolling list, a blinking cursor — by absorbing this many frames of animation before the pixel starts to be dropped. Raise it when you get holes over exactly the parts of a HUD that move. |
| **Frames a move is remembered** | How long a pixel stays out of the mask after the frame shows it moving. Raise it to stop a wall you just walked past being added to the mask the moment you stop; `0` forgets a move the frame after it happens. |

### Is the scene in motion?

How much of the screen must be changing before the world counts as being in motion. It is a single
screen-wide reading, and nothing is marked as interface until it is crossed — because a pixel that
holds still in a scene that has stopped proves nothing.

The depth settings below need the **depth check** switch, explained further down.

| Setting | What it does |
| --- | --- |
| **Motion needed to trust stillness (percent)** | How much of the screen has to be changing before a still pixel is taken for interface. Raise it if scenery keeps getting caught, lower it if a HUD fails to appear. A very dark view can put a high setting out of reach. |
| **Depth step counted as a change (metres)** | How far a surface must move toward or away from you in one frame to count as the world being redrawn, as a real distance in metres. Raise it if depth noise keeps the world reading as drawn over a stopped scene, lower it if walking fails to register. |
| **Depth only, not added to the picture** | On, the world-drawn reading comes from the depth buffer alone, so textures that animate no longer count as the world moving; off, it is depth added to the picture's own. It helps in the rare views where the picture is busy but the viewpoint is not, and it has a cost: an element arriving while the camera is still may not be added until the view moves, and with no depth buffer bound the world never reads as drawn — so give it a preset of its own rather than leaving it on. |
| **Camera field of view (degrees)** | The camera's vertical field of view, used to work out which way each surface faces so a floor or ceiling can be left out of the depth reading. A wrong value tilts that reading rather than changing which surfaces are left out. |
| **Depth upscaler preset** | Matches your temporal upscaler's render scale (DLSS, FSR, XeSS, TAAU) so sub-pixel camera jitter stops making depth shimmer. **Auto** (default) reads `_MARTYSMODS_TAAU_SCALE` if set in Global Preprocessor Definitions and falls back to Native (`1.0`). |

### AutoMask

The settings always in play.

| Setting | What it does |
| --- | --- |
| **Mask grow radius** | Grows the mask slightly so anti-aliased edges and thin text come out solid instead of speckled. `0` turns it off. |
| **Luma step counted as a boundary** | Stops that growth at a real edge in the picture, so the mask snaps to the HUD's outline instead of spilling out into the scenery. |
| **Grow across an interface contour** | Off by default. On, the growth may cross the boundary above where the pixel it grows into is itself already in the mask, so an element's own soft edge fills out from the element instead of stopping at it. The growth may reach any masked pixel within the **Mask grow radius**, so the added band can be as wide as that radius on each side, and the boundary then stops the growth only where no masked pixel lies that near. It only helps where the mask already reaches beside the edge, so thin text drawn over moving scenery with nothing masked nearby still goes unprotected. Off, the boundary stops the growth as before. |
| **Protect an edge that holds still** | Off by default. On, a pixel on a strong edge is protected while that same edge stood at the same pixel on the previous frame, which is what a piece of drawn text has and the scenery behind it does not: a letter's outline stays put while the world behind its see-through fringe changes, and a world edge moves as the camera or the light does. This is what covers text drawn straight over moving scenery, where nothing masked sits beside it to grow from. It has to be **earned** like anything else: one frame of agreement is credit, not a claim, so **Frames a held edge must stand before it counts** is how long the edge has to keep agreeing before it is protected — raise it to push caught scenery back out — and **Frames a held edge takes to release** is how long it then stays once the agreement stops. It only adds anything while the world is moving, so a stopped scene gains nothing from it — a settled camera hands the edge back to the ordinary stillness test, which claims it outright once nothing behind it changes. **Brightness step needed to count** sets how strong the edge must be, since text is drawn at high contrast and scenery's own edges are faint; **Edge step drift allowed** sets how much that step may change between frames and still count as the same edge. Raise the brightness step if scenery keeps being caught, and leave the drift allowance alone unless a label over scenery fails to appear. |
| **Drift horizon (seconds)** *(Use Compute Shaders only)* | How long the slow colour average the drift comparison reads remembers. It catches scenery that shifts by less than one step of colour a frame — a skybox panning slowly — which the frame-to-frame comparison cannot see. `0` turns the comparison off. |
| **Stop specks entering the mask** | Off by default. On, a still pixel with no protected pixel beside it takes twice as long to be added, so lone specks and scenery are not added to the mask; a solid element still appears normally. |
| **Ignore pure black (0)** | On by default. Treats pixels at pure black (`0`) as clipped rather than still so crushed shadows and letterbox bars never enter the mask. Turn it off if a game's HUD draws solid pure-black elements. |
| **Ignore pure white (255)** | On by default. Treats pixels at pure white (`255`) as clipped rather than still so blown-out skies and hard flashes never enter the mask. Turn it off if a game's HUD draws solid pure-white elements. |
| **RGB step counted as a change** | How much a pixel's colour may change between two frames before it counts as motion, as a number of colour steps out of 255. A colour is stored with 256 possible values, so `1` is the most sensitive: any change at all counts as motion. Raise it only if the overlay shows red over things genuinely not moving — noise, dithering, temporal anti-aliasing — at the cost of no longer seeing the smallest movements. It decides whether a pixel moved, never what moving costs. |

### RGB step detection

*(Use Compute Shaders only)*

| Setting | What it does |
| --- | --- |
| **Auto-detect RGB step** | On, the RGB step is measured from the scene each frame rather than read from the slider, so the picture's own noise is forgiven automatically. Start here if you have ever found yourself nudging that slider. |
| **Noise floor (percent)** | How strict that measurement is, as a share of the screen. Lower forgives more; higher keeps the smallest movements at the cost of admitting more noise as motion. Shown only while auto-detect is on. |

### Isolated pixels

The filter below ships off, so the mask is unchanged out of the box.

| Setting | What it does |
| --- | --- |
| **Enable isolated pixel removal** | On, a masked pixel is kept only while enough of its neighbourhood is still, or a line through it is still along most of its length, so lone specks and scenery are not protected. Off, nothing extra is removed: the mask is exactly what the grow radius produces. |
| **Still neighbourhood density (percent)** | What share of the neighbourhood must be still — the pixel itself counted — for a masked pixel to stay. Raise it to drop sparser specks, lower it if something solid comes back with holes. |
| **Isolation radius in pixels** | How far that neighbourhood reaches, as a square `2 × this + 1` across. It is separate from the mask grow radius: a wider box is stricter against thin strokes. |

### Retention

Holds the parts of an element that animate — a health or stamina bar refilling, a spinner, a scrolling
list — while the protected part of the element around them keeps the mask, and fills a hole the mask
surrounds. It ships off, so the mask is unchanged out of the box.

| Setting | What it does |
| --- | --- |
| **Keep an already-claimed pixel through a move** | On, a pixel already in the mask keeps its place through a change while a protected pixel sits beside it, and a pixel with protected pixels of the same element on both sides of a line is filled in. The neighbour only has to be protected, not perfectly still, so one that still flickers a little can vouch. A region the world has taken over still clears as usual, since every pixel there leaves at once and there is nothing to rest on. |
| **Retention reach in pixels** | How far a protected pixel can vouch for a changed one, left and right and up and down, and how far the mask looks for claim on the other side of a hole. Raise it if a wide animating band still drops out; lower it if a revealed region lingers. Shown only while the switch above is on. |
| **Colour difference counted as a different element (percent)** | How much a neighbour's colour may differ, ignoring brightness, and still be treated as the same element. A see-through bar darkens its own pixels without changing their hue, so raising this holds its dithered parts; too high and a hold can rest across a genuine element boundary. Shown only while the switch above is on. |

### Anti-bloom

A bloom or glare effect will find the bright edges of your HUD and smear them out over the scene.
Anti-bloom blacks the interface out in the frame your other effects see, so there is nothing bright for
bloom to pick up; `AutoMask_Restore` puts the real pixels back, so the final picture is unchanged. It is
a compile-time switch and on by default.

### Diagnostics

*(needs the diagnostics overlay switch)*

On, the overlay draws one reading over the picture, and the toggles below pick which. Each tints only
the pixels it names and leaves the rest exactly as the game drew it. Compare it against the game
underneath: that is the only way to tell a genuine mistake from something the shader can never get
right. The **motion view**, with the **motion gain** that belongs to it, is the one to use; the views
below it are development readings.

| Setting | What it draws |
| --- | --- |
| **Diagnostics: motion view** | Red where the frame sees a change, nothing where it does not. This is the view to watch while setting the RGB step: no red over something you can see moving means the setting is above it. |
| **Diagnostics: motion gain** | Brightens the red motion reading, so a change too small to see becomes visible. |
| **Diagnostics: confidence view** | Two flat colours rather than a grade: **cyan** where the mask already includes the pixel, **magenta** where it is part-way there but has not made it yet. Magenta over dim scenery, with no interface there, is the shader part-way to protecting the world. |
| **Diagnostics: provenance view** | Why each masked pixel is masked. **Green**: the accumulator claims it in its own right. **Magenta**: retention is holding it. **Blue**: only the mask grow radius reached it. Nothing where the mask does not cover the pixel. Reach for this when a region you expected to be held is not, or one you expected to clear lingers: it says which of the three is doing it. |
| **Diagnostics: contour view** | Every pixel **Grow across an interface contour** adds, in yellow. Only drawn while that setting is on. An unclaimed pixel beside a masked one whose colour step is past the boundary is what the growth crosses to, reached out to the **Mask grow radius**. Read it as an upper bound rather than a count: it also lights up pixels the ordinary growth already covered, so some yellow is not the setting's doing, and it misses part of what it does add. Yellow rather than orange, which a firelit scene already looks like. |
| **Diagnostics: depth normals** *(depth check only)* | White where the surface faces up or down — the floor and ceiling, which depth motion cannot see on a walk — and black where it faces the way you walk. |
| **Diagnostics: levels outside the mask** *(compute only)* | On, the darkest and lightest levels in the bottom-right corner come only from pixels the mask does not cover, so a HUD or a letterbox bar cannot set them. Off, they are the whole frame's, which is the pair the saturation test looks at. |

The small block in the bottom-left corner is always drawn, and its colour tells you what the whole
screen is doing: **magenta** while the world is being drawn, so what you are looking at is a live
judgement, and **yellow** while it is not, so the mask is frozen and can only shrink.

With **Use Compute Shaders** on, the bottom-right corner can show two things, each as small numerals:

- With **Auto-detect RGB step** on, one digit: the RGB step the measurement has settled on, from 1 to 8.
  Higher means the shader is currently forgiving more small movement as noise.
- A stacked pair of three-digit numbers, in a block whose right edge lines up with the step digit's,
  **darkest on top, lightest below** — the frame's own darkest and lightest colours, in steps out of 255.
  The shader treats a pixel that sits entirely at 0 or 255 as saturated and gains no protection from it,
  so this is the pair to watch when the mask refuses a region you think is solid: if the game's own black
  is not 0, or its white is not 255, the shader is looking for the wrong rail. **Diagnostics: levels
  outside the mask** restricts the numbers to pixels the mask does not cover, so your own HUD cannot set
  them.

### The depth check

Depth can help decide when the world is being drawn, the question the whole mask waits on, because
the UI writes no depth: a panel drawn over the scene takes the scene's own depth, so depth sees
the world and never the interface.

It is off by default for two reasons. Depth buffer access is not always there — online games often block
it. It also needs ReShade's Depth Buffer settings to be correct. Generally, if available it is probably
more accurate and should be used alone (i.e. Depth only enabled).

### Use Compute Shaders

On, the mask is more accurate: it picks up smaller and more local movement, so less scenery is wrongly
protected and fine detail is caught more reliably. It also adds settings that do some tuning for you —
measuring the picture's own noise automatically, and watching for scenery that drifts slowly.

It is off by default because it costs a little more GPU time and roughly 45 MB more memory at 1440p.
It also needs a Direct3D 11 or newer game, or Vulkan — on Direct3D 9 or 10 leave it off, as the effect
will not build with it on. Turn it on if your card and frame rate can spare it.

## What it can't do

These aren't settings you haven't found yet — they're limits of the idea, and knowing about them saves
time:

- **Semi-transparent interface is never protected.** If the world shows through an element, those pixels
  keep changing and never look still. This is the one case where a hand-painted mask does better.
- **Text over live world with nothing masked beside it.** **Grow across an interface contour** fills an
  element's own edge out from the mask beside it, so a glyph drawn straight over moving scenery — with no
  still, masked pixel near the stroke — still goes unprotected. It closes the edge of an element that has
  any bit-stable part, and does nothing where the whole thing moves. **Protect an edge that holds still**
  is the answer for that gap, since it needs no masked pixel beside the stroke, but it needs the world to be
  moving to act at all, and it will catch any scenery whose own edges happen to sit still: a wall sliding
  exactly along its own contours, a lit surface whose edges barely move. Raising **Brightness step needed to
  count** is the setting that pushes that scenery back out.
- **A quiet interior with nothing moving.** Nothing in view animates, so a wall that never moves is
  indistinguishable from a HUD. The shader adds nothing to the mask while the world is stopped,
  so a stopped scene can only keep what it already had, or lose it.
- **A still patch of world beside an animating one.** The motion reading is one number for the whole
  screen, so a waterfall or fire covering enough of the view makes the shader protect every still patch,
  including a wall or the backdrop behind a menu. Raising **Motion needed to trust stillness** helps only
  while the animating part is small.
- **Scenery drifting too slowly to change a pixel between two frames.** Colour creeping by less than half
  of one step out of 255 in a frame rounds to no change at all, and no change is what the shader calls
  interface. Dim, smoothly shaded regions are where this bites. **Frames a move is remembered** helps.
- **A panel opening over a scene that has already stopped.** It is caught only by its own opening
  movement, so a small or slow one may not be.
- **Something that moves while the world is stopped falls out of the mask.** A spinner, a flashing icon,
  a looping background: those pixels keep changing and drop out. Brief movement is absorbed by **Frames of
  change absorbed before a still pixel starts decaying out of the mask** even while the world is stopped,
  but animation that outlasts that window falls out. This is the trade that keeps a stopped scene from
  filling in. **Keep an already-claimed pixel through a move** is the exception for the parts of an element
  that were already in the mask, since a protected pixel beside them still vouches for them.
- **A frame that is fully black or fully white never counts as still** while **Ignore pure black (0)**
  and **Ignore pure white (255)** are on (both default to on), since a colour at the top or bottom of
  its range may be saturated rather than motionless. Turn off either checkbox if a game's HUD draws
  solid pure-black or pure-white elements, at the risk of masking crushed shadows, letterbox bars or a
  blown-out sky.
- **Interface that animates for a long stretch loses its protection.** Raise **Frames of change absorbed
  before a still pixel starts decaying out of the mask**, or turn on **Keep an already-claimed pixel
  through a move** so the animating parts are held by the protected part of the element around them.
- **An animating part wider than twice the retention reach may still drop out.** Retention holds a
  changed pixel only while a protected pixel is close enough to vouch for it, or when protected pixels of
  the same element sit on both sides within the reach, so a moving band or hole wider than twice the reach
  is left to the move memory and the fall timing. Raise **Retention reach in pixels** for one.
- **A player character tethered to the camera in third-person games.** Running forward, the camera moves
  with you, so your character's back stays locked at the same screen position — identical to a HUD
  element as far as the comparison can tell.
- **A HUD that flickers without moving, when Compute Shaders are on.** Dithering and temporal
  anti-aliasing make a still pixel wander a step or two of colour, which the drift horizon reads as
  movement, so the element is left out of the mask. No setting avoids it: shortening the drift horizon
  gives up the slowest drift it was catching, and raising the RGB step gives up the same small movements.
- **Very thin interface can be dropped by the isolated-pixel filter**, off by default: its line test
  keeps a straight one-pixel stroke — across, down or either diagonal — while a stroke at an angle or a
  curve is only partly covered.
- **Bloom can still find an edge at the HUD contour.** Suppression removes the interface as a bloom
  source, but a hard black step against a bright scene is itself contrast, so a faint edge can remain.
- **A wrong mask shows the whole time.** A hand-painted mask toggles an effect at the wrong moment;
  this one is continuously visible if it is wrong. If in doubt, tune toward more **Frames of change absorbed
  before a still pixel starts decaying out of the mask** and a smaller mask grow radius.
- **It is expensive.** Several full-screen passes every frame and several full-resolution buffers while
  it's loaded. If your frame rate is tight, this is not the shader to add.

## Credit

The idea of building a UI mask from what holds still, the store-the-pixels-first /
restore-them-last arrangement, and the anti-bloom trick all come from Kaiser's `UIDetectMulti`, which
builds on work by Brussels1. This shader shares no code with that project — see `LICENSE`.
