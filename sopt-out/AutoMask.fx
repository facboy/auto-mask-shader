// Optimized by SweetOpt (sopt-fx, easy mode): the changes marked "// sopt:" below are
// verified to give the same picture (or one within the stated accuracy) and to be faster.
//++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
//
// AutoMask
// License: MIT (see LICENSE)
// Concept, store/restore pattern and anti-bloom from UIDetectMulti by Kaiser,
// which builds on work by Brussels1. https://github.com/Kaiser-R/Reshade-Shaders
//
//++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++

//Requirements
#include "ReShadeUI.fxh"
#include "ReShade.fxh"

//Switches
#ifndef AutoMaskDiagnostics
	#define AutoMaskDiagnostics	0		// [0 or 1] 1 draws the diagnostics overlay over the frame
#endif

#ifndef AutoMaskAntiBloom
	#define AutoMaskAntiBloom		1		// [0 or 1] 1 blacks the masked pixels in the frame the other effects see
#endif

//Runs the accumulator and gate as compute, so the gate counts every pixel rather than sampling a
//16x16 grid with four taps. Needs D3D11+, OpenGL 4.3+, or Vulkan; defaults on where supported.
#ifndef AutoMaskCompute
	#if (__RENDERER__ >= 0xb000 && __RENDERER__ < 0x10000) || __RENDERER__ >= 0x14300
		#define AutoMaskCompute		1		// [0 or 1] 1 uses compute shaders: a more accurate mask, at some cost in speed and memory
	#else
		#define AutoMaskCompute		0		// [0 or 1] 1 uses compute shaders: a more accurate mask, at some cost in speed and memory
	#endif
#endif

//Frame rate the frame-count caps are sized for: each cap is a duration in seconds times this.
#ifndef AutoMaskTargetFPS
	#define AutoMaskTargetFPS		60	// [30 to 240] frame rate the frame-count caps are sized for
#endif

//Uses the depth buffer as the witness to the world being drawn. Defaults on and falls back to the
//picture when no depth buffer is bound; set to 0 to drop the depth target when depth is blocked.
#ifndef AutoMaskDepthMotion
	#define AutoMaskDepthMotion		1	// [0 or 1] 1 adds the depth buffer to the world-drawn reading; off, the picture alone
#endif

//Protects strong edges that hold still across frames. Owns the texAutoEdgeA/texAutoEdgeB ping-pong.
#ifndef AutoMaskEdgeHold
	#define AutoMaskEdgeHold		0	// [0 or 1] 1 protects strong edges that hold still across frames
#endif

//Uniforms
//Frames a pixel must hold still before it is taken for interface. A pixel seen moving repays its move
//memory first, so that countdown passes before this one starts.
uniform float AutoMaskRise <
	__UNIFORM_DRAG_FLOAT1
	ui_label = "Frames still before marked as interface";
	ui_tooltip = "Frames of stillness a pixel needs before it is added to the mask.\nRaise it if scenery is getting caught, lower it if a HUD that briefly holds still fails to appear.";
	ui_category = "Frame timing";
	ui_min = 1.0; ui_max = 10.0 * AutoMaskTargetFPS;
	ui_step = 1.0;
> = 0.5 * AutoMaskTargetFPS;

//Frames of change absorbed as a running balance before decay starts: a changing frame adds one, a
//still frame pays half of one back. Also absorbs the one full-screen change after a load, and is the
//window animation must fit inside to be bridged rather than banked.
uniform float AutoMaskForget <
	__UNIFORM_DRAG_FLOAT1
	ui_label = "Frames of change absorbed before a still pixel starts decaying out of the mask";
	ui_tooltip = "Frames of change absorbed before a still pixel starts decaying out of the mask, so a draining health bar or scrolling list keeps its mask.\nOnly relevant while the scene is in motion";
	ui_category = "Frame timing";
	ui_min = 0.0; ui_max = 5.0 * AutoMaskTargetFPS;
	ui_step = 1.0;
> = 0.5 * AutoMaskTargetFPS;

//Changing frames a pixel needs before it is dropped from the interface. Keep it at or under the
//rise, or the mask lingers over moving scenery; frames the RGB step calls still cost nothing.
uniform float AutoMaskFall <
	__UNIFORM_DRAG_FLOAT1
	ui_label = "Frames moving before unmarked as interface";
	ui_tooltip = "Frames of change before a pixel is dropped from the mask.\nLower takes regions back faster, higher makes the mask linger.";
	ui_category = "Frame timing";
	ui_min = 1.0; ui_max = AutoMaskTargetFPS;
	ui_step = 1.0;
> = 2.0;

//Frames a moving pixel stays penalized before it can earn protection again: one frame of countdown
//per changing frame, one paid back per still frame, repaid even while the world is stopped.
uniform float AutoMaskMoveMemory <
	__UNIFORM_DRAG_FLOAT1
	ui_label = "Frames a move is remembered";
	ui_tooltip = "Still frames after a move before the pixel is added to the mask again.\n0 forgets a move the frame after it happens";
	ui_category = "Frame timing";
	ui_min = 0.0; ui_max = 10.0 * AutoMaskTargetFPS;
	ui_step = 5.0;
> = 2.0 * AutoMaskTargetFPS;

//The premise: whether the world is being drawn, read either as the picture's share of the screen
//changing or as the depth buffer's distance change.
uniform float AutoMaskMotion <
	__UNIFORM_SLIDER_FLOAT1
	ui_label = "Motion needed to trust stillness (percent)";
	ui_tooltip = "How much of the screen must be changing before the world counts as being drawn and stillness can be taken for interface.";
	ui_category = "Is the scene in motion?";
	ui_min = 0.0; ui_max = 100.0;
	ui_step = 1.0;
> = 50.0;

#if AutoMaskDepthMotion == 1
	//The step as a distance the surface moved toward or away from the view in one frame. Linearized
	//depth is normalized by the far plane, so multiplying the change by that plane gives metres, the
	//same at any range.
	uniform float AutoMaskDepthEps <
		__UNIFORM_DRAG_FLOAT1
		ui_label = "Depth step counted as a change (metres)";
		ui_tooltip = "How far, in metres, a surface must move toward or away from you in one frame to count as the world being redrawn.\nA walk covers a fraction of a metre a frame, so this is small; it means the same thing near and far, and the far plane it is measured against comes from your ReShade depth settings.\nRaise it if depth noise keeps the world reading as drawn over a stopped scene, lower it if walking fails to.";
		ui_category = "Is the scene in motion?";
		ui_min = 0.001; ui_max = 2.0;
		ui_step = 0.001;
	> = 0.05;

	uniform bool AutoMaskHasDepth < source = "bufready_depth"; >;

	//Which witness the world-drawn reading is taken from: off, depth added to the picture; on, depth
	//alone, so a scene whose only motion is texture reads as stopped. Falls back to the picture when
	//no depth buffer is bound.
	uniform bool AutoMaskDepthOnly <
		__UNIFORM_SLIDER_BOOL1
		ui_label = "Depth only, not added to the picture";
		ui_tooltip = "On, the world-drawn reading comes from the depth buffer alone, so animating textures no longer count as the world moving.\nOff, the reading is depth added to the picture's own.\nFalls back to the picture automatically when no depth buffer is bound.";
		ui_category = "Is the scene in motion?";
	> = true;

	//The vertical field of view the surface orientation is reconstructed with. It only tilts that
	//reconstruction: a floor or ceiling reads as up-facing whatever it is set to.
	uniform float AutoMaskDepthFOV <
		__UNIFORM_SLIDER_FLOAT1
		ui_label = "Camera field of view (degrees)";
		ui_tooltip = "The camera's vertical field of view, used to work out which way each surface faces so a floor or ceiling is left out of the depth reading.\nA wrong value tilts that reading rather than changing which surfaces read as up-facing";
		ui_category = "Is the scene in motion?";
		ui_min = 20.0; ui_max = 120.0;
		ui_step = 1.0;
	> = 60.0;

	//Marty's Mods scale constants so a global _MARTYSMODS_TAAU_SCALE = DLSS_QUALITY expands cleanly.
	#define DLSS_QUALITY           0.66666666
	#define DLSS_BALANCED          0.58000000
	#define DLSS_PERFORMANCE       0.50000000
	#define DLSS_ULTRA_PERFORMANCE 0.33333333
	#define FSR_ULTRA_QUALITY      0.77000000
	#define FSR_QUALITY            0.66666666
	#define FSR_BALANCED           0.58823529
	#define FSR_PERFORMANCE        0.50000000

	//Upscaler render scale for depth jitter rejection and normal stepping. Auto reads
	//_MARTYSMODS_TAAU_SCALE when defined and falls back to Native (1.0).
	uniform int AutoMaskDepthUpscale <
		__UNIFORM_COMBO_INT1
		ui_label = "Depth upscaler preset";
		ui_tooltip = "Matches your temporal upscaler's render scale (DLSS, FSR, XeSS, TAAU) so sub-pixel camera jitter stops making depth shimmer.\nAuto reads _MARTYSMODS_TAAU_SCALE if set in Global Preprocessor Definitions, otherwise Native (1.0).";
		ui_category = "Is the scene in motion?";
		ui_items = "Auto (_MARTYSMODS_TAAU_SCALE / Native)\0Native / Off\0FSR Ultra Quality (0.77)\0DLSS / FSR Quality (0.67)\0DLSS / FSR Balanced (0.58)\0DLSS / FSR Performance (0.50)\0DLSS Ultra Performance (0.33)\0";
	> = 0;
#endif

#define AUTOMASK_DILATE_MAX 3
//The isolation gate's counts ride in texAutoDilate's 8-bit channels, so a whole number is scaled by
//this on the way in and back out, landing it on the same byte at either end.
#define AUTOMASK_COUNT_SCALE 255.0
//The isolation gate's line test: a line through a pixel must hold more than half its length, and the
//smallest window is 3 across, so 3 is its whole length and a two-pixel cluster still reads as a speck.
#define AUTOMASK_AXIS_MIN 3.0
//The alpha a pixel the closing merely grew into publishes, in the history's 8-bit alpha. It must sit
//above the 0.5 every reader thresholds at and at or below the 0.75 the fringe door seeds a hold on, and
//on a whole step of 255 so no rounding moves it: 0.5 is 127.5 and can round below its own line. 0.6 is
//153/255 exactly, 38 levels clear of both.
#define AUTOMASK_ALPHA_GROWTH 0.6
//Admission's seed rate: a pixel with no claimed neighbour earns this share of the usual rise, so a
//region starts only from a pixel that holds still twice as long. Named so both accumulators halve alike.
#define AUTOMASK_SEED_SHARE 0.5
//How up-facing a surface's normal must be before depth leaves it out even on a pitched camera: a floor
//faces straight up whatever the view is doing, so it never shows a walk moving it.
#define AUTOMASK_DEPTH_UPRIGHT 0.6
//How far across the walk a normal may lie before depth leaves the surface out. A floor, a ceiling and a
//wall you walk alongside all have no depth change going forward; the wall ahead points down the walk and
//stays in.
#define AUTOMASK_DEPTH_ALIGNED 0.6
uniform float AutoMaskDilate <
	__UNIFORM_SLIDER_FLOAT1
	ui_label = "Mask grow radius";
	ui_tooltip = "Grows the mask so anti-aliased edges and text are covered. 0 is a pass-through";
	ui_category = "AutoMask";
	ui_min = 0.0; ui_max = 3.0;
	ui_step = 1.0;
> = 1.0;

uniform float AutoMaskEdge <
	__UNIFORM_SLIDER_FLOAT1
	ui_label = "Luma step counted as a boundary";
	ui_tooltip = "Stops the grow radius at a real HUD contour instead of letting the mask spread into the scenery";
	ui_category = "AutoMask";
	ui_min = 0.0; ui_max = 255.0;
	ui_step = 1.0;
> = 40.0;

//Lets the grow radius cross the luma bound at a tap the mask itself claims, so an element's own
//anti-aliased rim fills out from the claim instead of stopping at it. The claim is the certification:
//a contour with no claimed pixel beside it -- thin interface over live world -- is not crossed. A
//crossed pixel is growth rather than a claim, so nothing downstream holds on it.
uniform bool AutoMaskContour <
	__UNIFORM_SLIDER_BOOL1
	ui_label = "Grow across an interface contour";
	ui_tooltip = "On, the mask grow radius may cross the luma bound above where the tap it grows into is itself claimed by the accumulator.\nThis fills an element's own anti-aliased edge out from the element instead of stopping at it, and the growth reaches any claimed pixel within the grow radius, so the added band can be up to that radius wide on each side.\nThe claim is what certifies the crossing, so interface with no claimed pixel beside it -- text over live world -- is still not crossed.\nA crossed pixel is growth, not a claim, so retention cannot rest on it";
	ui_category = "AutoMask";
> = false;

#if AutoMaskCompute == 1
	//How long a colour lingers in the average the drift comparison reads, catching a shift too small
	//to cross a level between two frames. 0 turns it off.
	uniform float AutoMaskDrift <
		__UNIFORM_DRAG_FLOAT1
		ui_label = "Drift horizon (seconds)";
		ui_tooltip = "How long the slow colour average the drift comparison reads remembers.\nCatches scenery that shifts by less than one step of colour a frame -- a skybox panning slowly -- which the frame-to-frame comparison cannot see.\n0 turns it off.";
		ui_category = "AutoMask";
		ui_min = 0.0; ui_max = 10.0;
		ui_step = 0.25;
	> = 2.0;
#endif

//Admission, the spatial term upstream of the verdict: a pixel no claimed neighbour touches earns at
//half rate, so a region starts only from a pixel still for twice the rise and a lone speck cannot seed
//one.
uniform bool AutoMaskNeighbour <
	__UNIFORM_SLIDER_BOOL1
	ui_label = "Stop specks entering the mask";
	ui_tooltip = "On, a still pixel with no mask beside it takes twice as long to be added.\nA lone speck of noise is not protected; a solid element still appears normally.\nOff, every still pixel is added at the same pace";
	ui_category = "AutoMask";
> = false;

//Pure-black rail exclusion: on, flat 0 is treated as clipped rather than still and cannot enter the mask.
uniform bool AutoMaskClipBlack <
	__UNIFORM_SLIDER_BOOL1
	ui_label = "Ignore pure black (0)";
	ui_tooltip = "On, a pixel at all 0 is treated as clipped rather than still and cannot enter the mask.\nOff, pure black is judged like any other colour — turn off if the HUD draws solid pure-black elements.";
	ui_category = "AutoMask";
> = true;

//Pure-white rail exclusion: on, flat 255 is treated as clipped rather than still and cannot enter the mask.
uniform bool AutoMaskClipWhite <
	__UNIFORM_SLIDER_BOOL1
	ui_label = "Ignore pure white (255)";
	ui_tooltip = "On, a pixel at all 255 is treated as clipped rather than still and cannot enter the mask.\nOff, pure white is judged like any other colour — turn off if the HUD draws solid pure-white elements.";
	ui_category = "AutoMask";
> = true;

//RGB change deadband in whole levels out of 255, the smallest change counted as motion. It decides
//only whether a pixel moved; what moving costs is AutoMaskRise and AutoMaskFall's business. Declared
//last in "AutoMask" so its row sits above the section that measures it.
uniform float AutoMaskEps <
	__UNIFORM_SLIDER_FLOAT1
	ui_label = "RGB step counted as a change";
	ui_tooltip = "The smallest change in colour steps out of 255 that counts as motion.\n1 is the most sensitive: any change at all is motion; 2 ignores a one-step difference, and so on.";
	ui_category = "AutoMask";
	ui_min = 1.0; ui_max = 8.0;
	ui_step = 1.0;
> = 1.0;

#if AutoMaskCompute == 1
	//Gates the floor below, so it opens its own category: ReShade reads ui_category_toggle off the
	//variable that opens one, and unticking it would hide the rest of "AutoMask" if it lived there. On,
	//the step is the level the last frame's histogram found the scene's noise floor at; off,
	//AutoMaskEps applies.
	uniform bool AutoMaskAutoStep <
		__UNIFORM_SLIDER_BOOL1
		ui_label = "Auto-detect RGB step";
		ui_tooltip = "On, the RGB step is measured from the scene each frame rather than read from the slider.\nThe step is set where only a sliver of the screen still changes above it.";
		ui_category = "RGB step detection";
		ui_category_toggle = true;
	> = true;

	//The measured step is the smallest change size 1-8 at which no more than this share of the screen
	//is still changing by that much or more.
	uniform float AutoMaskNoiseFloor <
		__UNIFORM_SLIDER_FLOAT1
		ui_label = "Noise floor (percent)";
		ui_tooltip = "The measured step is the smallest change size 1-8 at which no more than this much of the screen is still changing by that much or more.\nLower forgives more: the step settles higher, so more small movement passes as still.\nHigher keeps the smaller movements, at the cost of admitting more noise as motion.";
		ui_category = "RGB step detection";
		ui_min = 0.0; ui_max = 5.0;
		ui_step = 0.05;
	> = 0.5;
#endif

//Keeps a masked pixel only while enough still pixels surround it, so a lone speck the comparison
//cannot tell from a HUD is not protected.
uniform bool AutoMaskIsolated <
	__UNIFORM_SLIDER_BOOL1
	ui_label = "Enable isolated pixel removal";
	ui_tooltip = "On, a pixel in the mask is kept only while enough of its neighbourhood is still too, itself counted, so a lone speck of noise or scenery is not protected as interface.\nThe neighbourhood is the isolation radius below, measured as the density below";
	ui_category = "Isolated pixels";
	ui_category_toggle = true;
> = false;

//Share of the neighbourhood that must be still, itself counted, for the gate above. A share rather
//than a count, so it means one thing at every isolation radius: a count would have to be capped at the
//smallest box's area.
uniform float AutoMaskDensity <
	__UNIFORM_DRAG_FLOAT1
	ui_label = "Still neighbourhood density (percent)";
	ui_tooltip = "What share of a masked pixel's neighbourhood must be still, itself counted, for the pixel to stay in the mask.\n0 keeps every pixel, 100 keeps only a fully solid neighbourhood.\nMeasured in steps of 1";
	ui_category = "Isolated pixels";
	ui_min = 0.0; ui_max = 100.0;
	ui_step = 1.0;
> = 33.0;

//How far the neighbourhood reaches, independent of the mask grow radius: shape and evidence are
//different questions. Rides the closing's loop, so it costs no pass or target of its own.
uniform float AutoMaskIsolation <
	__UNIFORM_SLIDER_FLOAT1
	ui_label = "Isolation radius in pixels";
	ui_tooltip = "How far the density above is measured, as a square 2 x this + 1 across.\nIndependent of the mask grow radius: the grow radius is how far the mask is grown, this is how much corroboration a pixel needs";
	ui_category = "Isolated pixels";
	ui_min = 0.0; ui_max = 3.0;
	ui_step = 1.0;
> = 1.0;

//Retention, the mirror of admission: a pixel the mask already claims keeps its place through a change
//while a claimed masked pixel sits beside it, and a hole the mask surrounds along a line is filled. It
//opens its own category so the settings below hide with it.
uniform bool AutoMaskEstablished <
	__UNIFORM_SLIDER_BOOL1
	ui_label = "Keep an already-claimed pixel through a move";
	ui_tooltip = "On, a pixel keeps its place through a change while a protected pixel sits beside it, and a hole the mask surrounds along a line is filled.\nHolds the animating parts of a bar or a spinner, whose protected neighbours outlast the animation\nA region the world has taken over clears as usual: its pixels leave together, leaving nothing to rest on\nOff, a changed pixel is dropped and regrown only through the move memory";
	ui_category = "Retention";
	ui_category_toggle = true;
> = false;

//How far retention walks for a claimed masked neighbour, and for the far side of a hole it fills. A
//changed part, or hole, wider than twice this falls back to the move memory.
uniform float AutoMaskEstablishReach <
	__UNIFORM_SLIDER_FLOAT1
	ui_label = "Retention reach in pixels";
	ui_tooltip = "How far a protected pixel can vouch for a changed one, as a distance in pixels.\nRaise it if a wide animating band still drops out, lower it if a revealed region lingers\nRead as 1 at the bottom, so retention cannot silently switch off";
	ui_category = "Retention";
	ui_min = 1.0; ui_max = 32.0;
	ui_step = 1.0;
> = 16.0;

//How different a neighbour's colour may be and still count as the same element, as a percentage of the
//chromaticity range. A translucent bar darkens its own pixels without shifting their hue, so this holds
//its dithered holes where the closing's luma step refuses them. Its own setting: the closing asks where
//the element's outer contour is, this asks whether a neighbour is the same element.
uniform float AutoMaskHue <
	__UNIFORM_DRAG_FLOAT1
	ui_label = "Colour difference counted as a different element (percent)";
	ui_tooltip = "How much a neighbour's colour may differ, ignoring brightness, and still be taken for the same element retention is holding.\nA translucent bar darkens its own pixels without changing their hue, so raising this holds its dithered parts; too high and a hold can rest across a real element boundary";
	ui_category = "Retention";
	ui_min = 0.0; ui_max = 100.0;
	ui_step = 1.0;
> = 25.0;

#if AutoMaskEdgeHold == 1
//How far the luma step across an edge may move between two frames and still read as the same edge, in
//whole levels. A thin stroke is partly transparent, so its step moves with the world behind it by that
//share of the world's own change: the slack has to clear that, or the very case this exists for fails.
uniform float AutoMaskEdgeHoldSlack <
	__UNIFORM_SLIDER_FLOAT1
	ui_label = "Edge step drift allowed (levels)";
	ui_tooltip = "How much the brightness step across an edge may change from one frame to the next and still count as the same edge in the same place.\nA thin edge is part see-through, so its step moves with the scenery behind it, and this has to be wide enough for that.\nRaise it if a label over scenery is not protected; lower it if scenery is protected";
	ui_category = "Held edges";
	ui_min = 0.0; ui_max = 128.0;
	ui_step = 1.0;
> = 48.0;

//How strong the step across an edge must be before it can be held at all, in whole levels. Drawn text is
//drawn at full contrast; the world's own texture edges are the faint ones, and a faint edge is what
//flickering light moves by a small absolute amount while it holds its direction, which the slack alone
//cannot refuse.
uniform float AutoMaskEdgeHoldStep <
	__UNIFORM_SLIDER_FLOAT1
	ui_label = "Brightness step needed to count (levels)";
	ui_tooltip = "How large the brightness step across an edge has to be before it can be protected this way.\nText is drawn at high contrast, so raising this rejects the scenery's own faint edges; too high and the label stops being protected";
	ui_category = "Held edges";
	ui_min = 0.0; ui_max = 255.0;
	ui_step = 1.0;
> = 96.0;

//Frames of a held edge's own witness before it is claimed. Its own pair rather than AutoMaskRise's: this
//witness passes on a share of frames rather than in an unbroken run, so what it needs is a rise long
//enough that an intermittent edge cannot bank it, against a fall long enough to bridge its own gaps.
uniform float AutoMaskEdgeRise <
	__UNIFORM_DRAG_FLOAT1
	ui_label = "Frames a held edge must stand before it counts";
	ui_tooltip = "Frames of the edge test's agreement a pixel needs before the edge it sits on is protected.\nA coincidence on one frame contributes one frame of credit instead of claiming at once.\nRaise it if scenery is still caught; lower it if a label over moving scenery fails to appear";
	ui_category = "Held edges";
	ui_min = 1.0; ui_max = 10.0 * AutoMaskTargetFPS;
	ui_step = 1.0;
> = 30.0;

//Frames a held edge takes to release. Deliberately longer than AutoMaskFall, whose 15 suits a witness that
//fails in runs: this one fails on single frames, so a slow release is what carries a stroke across its own
//gaps. It is also the crossfade back to the still witness when the camera settles, which claims the rim
//outright once nothing behind it changes.
uniform float AutoMaskEdgeFall <
	__UNIFORM_DRAG_FLOAT1
	ui_label = "Frames a held edge takes to release";
	ui_tooltip = "Frames the edge test has to disagree before the protection fades out.\nThe edge test passes and fails frame by frame, so this has to be long enough to bridge its own gaps.\nLonger keeps a stroke through a flickering edge; shorter releases scenery sooner";
	ui_category = "Held edges";
	ui_min = 1.0; ui_max = 10.0 * AutoMaskTargetFPS;
	ui_step = 1.0;
> = 60.0;
#endif

//Targets
//Accumulator ping-pong: .r=confidence/debt, .g=hold, .b=motion, .a=whether the verdict could speak,
//which the motion reduce divides the changed share by on the pixel path and the compute tally carries.
//A is read as .r/.g only and written as a render target alone: RG16F under compute. B keeps four wide.
#if AutoMaskCompute == 1
	texture texAutoAccumA { Width = BUFFER_WIDTH; Height = BUFFER_HEIGHT; Format = RG16F; };
#else
	texture texAutoAccumA { Width = BUFFER_WIDTH; Height = BUFFER_HEIGHT; Format = RGBA16F; };
#endif
texture texAutoAccumB { Width = BUFFER_WIDTH; Height = BUFFER_HEIGHT; Format = RGBA16F; };
sampler AutoAccumA { Texture = texAutoAccumA; MinFilter = POINT; MagFilter = POINT; MipFilter = POINT; };
sampler AutoAccumB { Texture = texAutoAccumB; MinFilter = POINT; MagFilter = POINT; MipFilter = POINT; };

//The untouched frame for stability comparison, and the published mask in its alpha: the closing stores
//the frame it was drawn over beside the mask it just settled, so the comparison and the restore both
//read one target.
texture texAutoHistory { Width = BUFFER_WIDTH; Height = BUFFER_HEIGHT; Format = RGBA8; };
sampler AutoHistory { Texture = texAutoHistory; MinFilter = POINT; MagFilter = POINT; MipFilter = POINT; };

//Intermediate target for separable dilation. .g carries the isolation gate's row count, .b the centre
//verdict and .a the centre luma, channels the closing radius leaves unused: the vertical pass counts a
//column and a diagonal off taps it already takes, bounds them by a luma it does not re-derive, and
//certifies a crossing off .b without a sample of its own.
texture texAutoDilate { Width = BUFFER_WIDTH; Height = BUFFER_HEIGHT; Format = RGBA8; };
sampler AutoDilate { Texture = texAutoDilate; MinFilter = POINT; MagFilter = POINT; MipFilter = POINT; };

#if AutoMaskEdgeHold == 1
//The held edge's counter, ping-ponged as the drift pair is: the closing reads last frame's value and
//writes this frame's, and a target cannot be read while it is written. The horizontal pass writes B, the
//vertical pass copies B to A, and next frame's horizontal pass reads A. Half precision, because the
//longest fall a slider allows asks for a step of a six-hundredth.
texture texAutoEdgeA { Width = BUFFER_WIDTH; Height = BUFFER_HEIGHT; Format = R16F; };
texture texAutoEdgeB { Width = BUFFER_WIDTH; Height = BUFFER_HEIGHT; Format = R16F; };
sampler AutoEdgeA { Texture = texAutoEdgeA; MinFilter = POINT; MagFilter = POINT; MipFilter = POINT; };
sampler AutoEdgeB { Texture = texAutoEdgeB; MinFilter = POINT; MagFilter = POINT; MipFilter = POINT; };
#endif

#if AutoMaskDepthMotion == 1
	//Last frame's linearized depth, for the change the depth check counts. Point-filtered so jitter
	//neighbourhood taps read stored depths instead of interpolating across silhouettes.
	texture texAutoDepth { Width = BUFFER_WIDTH; Height = BUFFER_HEIGHT; Format = R32F; };
	sampler AutoDepth { Texture = texAutoDepth; MinFilter = POINT; MagFilter = POINT; MipFilter = POINT; };
#endif

//The screen-motion gate as compute: a 1x1 integer counter every moved pixel adds to, handed to the
//1x1 float share the pixel passes sample. The accumulator writes as storage, read and written only
//through tex2Dfetch/tex2Dstore -- a bracket fails in ReShade with X3121.
#if AutoMaskCompute == 1
	//The last level the walk measures in, and the end of the AutoMaskEps slider with it.
	#define AUTOMASK_STEP_MAX 8
	texture texAutoMotionCount { Width = 1; Height = 1; Format = r32u; };
	storage2D<uint> AutoMotionCount { Texture = texAutoMotionCount; };
	//The pixels that could show a change at all. The share is taken over these rather than over the whole
	//buffer, because a black or clipped region can never move and every pixel of it lowers the ceiling:
	//at 44% of the screen inert, no camera movement can read above 56%.
	texture texAutoMotionActive { Width = 1; Height = 1; Format = r32u; };
	storage2D<uint> AutoMotionActive { Texture = texAutoMotionActive; };
	//The change-size histogram: one bin per level the walk speaks in, so the scene itself says where
	//its noise floor is. A pixel that did not change takes no bin at all.
	texture texAutoMotionHist { Width = AUTOMASK_STEP_MAX; Height = 1; Format = r32u; };
	storage2D<uint> AutoMotionHist { Texture = texAutoMotionHist; };
	texture texAutoStat { Width = 1; Height = 1; Format = r32f; };
	storage2D<float> AutoStatStore { Texture = texAutoStat; };
	sampler MotionStat { Texture = texAutoStat; MinFilter = POINT; MagFilter = POINT; MipFilter = POINT; };
	//The step measured off that histogram, one frame behind exactly as the share is: .r the committed
	//step, .g the answer it is being compared against and .b the frames that answer has stood for.
	texture texAutoStep { Width = 1; Height = 1; Format = RGBA32F; };
	storage2D<float4> AutoStepStore { Texture = texAutoStep; };
	sampler AutoStep { Texture = texAutoStep; MinFilter = POINT; MagFilter = POINT; MipFilter = POINT; };
	storage2D<float4> AutoAccumStore { Texture = texAutoAccumB; };
	//How far the average sits from the frame, in deadbands: the drift ramp's top and the bound the
	//average is held inside, so a lag the ramp cannot read is never stored.
	#define AUTOMASK_DRIFT_LAG 2.0
	//Frames a measured step must stand before it is committed. Named, not a slider: it bounds how long
	//a held reading lasts rather than naming a value anyone tunes.
	#define AUTOMASK_STEP_DWELL (1.0 * AutoMaskTargetFPS)
	//The drift ping-pong, holding the average's offset from the frame it was taken against rather than
	//the average: the offset sits inside AUTOMASK_DRIFT_LAG deadbands of zero, where half precision still
	//resolves the creep, and the pair is half the size for it.
	texture texAutoDriftA { Width = BUFFER_WIDTH; Height = BUFFER_HEIGHT; Format = RGBA16F; };
	texture texAutoDriftB { Width = BUFFER_WIDTH; Height = BUFFER_HEIGHT; Format = RGBA16F; };
	//Point filtered: the offset is data rather than a picture, so interpolating it would blend one
	//pixel's history into its neighbour's.
	sampler AutoDriftA { Texture = texAutoDriftA; MinFilter = POINT; MagFilter = POINT; MipFilter = POINT; };
	sampler AutoDriftB { Texture = texAutoDriftB; MinFilter = POINT; MagFilter = POINT; MipFilter = POINT; };
	//Ping-pong: the accumulator samples A and stores to B; the back-edge that brings B to A rides the
	//closing pass below, whose read of B serves it as well.
	storage2D<float4> AutoDriftStore { Texture = texAutoDriftB; };
	#if AutoMaskDiagnostics == 1
		//The frame's darkest and lightest level, whole-frame in 0/1 and outside the published mask in 2/3,
		//reduced in the accumulator's groups and handed to the readout by CS_Finish. The clip exclusion
		//tests the rails 0 and 255, so the pair says whether the game's own floor and ceiling sit there.
		texture texAutoLevelCount { Width = 4; Height = 1; Format = r32u; };
		storage2D<uint> AutoLevelCount { Texture = texAutoLevelCount; };
		texture texAutoLevel { Width = 1; Height = 1; Format = RGBA32F; };
		storage2D<float4> AutoLevelStore { Texture = texAutoLevel; };
		sampler AutoLevel { Texture = texAutoLevel; MinFilter = POINT; MagFilter = POINT; MipFilter = POINT; };
	#endif
#else
	//Motion reduction targets: coarse downscale and 1x1 global coverage statistic. The coarse target is
	//two readings, .r the share of the block that changed and .g the share that could have, so the
	//reduce below divides the sums rather than averaging a ratio of them.
	texture texMotionCoarse { Width = 16; Height = 16; Format = RGBA8; };
	sampler MotionCoarse { Texture = texMotionCoarse; MinFilter = POINT; MagFilter = POINT; MipFilter = POINT; };
	texture texMotionStat { Width = 1; Height = 1; Format = RGBA8; };
	sampler MotionStat { Texture = texMotionStat; MinFilter = POINT; MagFilter = POINT; MipFilter = POINT; };
#endif

//The shared verdict arithmetic, from `AutoMask.fxh`. Included here because the dialect has no forward
//declaration, so a call may only name what is already declared. Both files go into the ReShade folder
//together.
#include "AutoMask.fxh"

//Pixel shaders
#if AutoMaskCompute == 1
	//Per-group tallies, so the counter and the histogram take a handful of adds per group rather than
	//one per pixel. Every group zeroes them before any of them counts.
	groupshared uint groupChanged;
	groupshared uint groupActive;
	groupshared uint groupHist[AUTOMASK_STEP_MAX];
	#if AutoMaskDiagnostics == 1
		//The level readout's two pairs, in the same zero-then-add shape as the tallies.
		groupshared uint groupLevelMin;
		groupshared uint groupLevelMax;
		groupshared uint groupLevelMinUnmasked;
		groupshared uint groupLevelMaxUnmasked;
	#endif

	//The accumulator as compute, plus the moved-pixel count the gate reads. The bounds guard is a
	//predicate rather than an early return, since a barrier must sit in uniform flow control; and compute
	//has no implicit derivatives, so every sample names its level.
	[numthreads(16, 16, 1)]
	void CS_Accum(uint3 tid : SV_DispatchThreadID, uint gi : SV_GroupIndex)
	{
		//The dispatch rounds up, so the last group can cover pixels outside the frame.
		bool live = (tid.x < BUFFER_WIDTH && tid.y < BUFFER_HEIGHT);
		int2 pixel = int2(tid.xy);
		float2 texcoord = (float2(tid.xy) + 0.5) * float2(BUFFER_RCP_WIDTH, BUFFER_RCP_HEIGHT);

		float3 now = tex2Dfetch(ReShade::BackBuffer, pixel).rgb;
		//The history carries the mask in its alpha, so only the rgb is the frame the comparison wants.
		#if AutoMaskDiagnostics == 1
			//The level readout needs that alpha as well, so it takes the whole read.
			float4 historyRead = tex2Dfetch(AutoHistory, pixel);
			float3 before = historyRead.rgb;
		#else
			float3 before = tex2Dfetch(AutoHistory, pixel).rgb;
		#endif
		//The stored offset against the frame it was taken from, which is `before`: adding it back gives
		//the average the ramp reads.
		float3 drift = tex2Dfetch(AutoDriftA, pixel).rgb + before;
		//The comparison subtracts the level counts, not the quantized colours: those differ by a float
		//residue -- 0.9999999 for most adjacent pairs -- which the deadband would forgive. The history
		//is 8-bit, so only the live sample is quantized onto that grid.
		float3 nowLevels = round(now * 255.0);
		float3 beforeLevels = before * 255.0;
		now = nowLevels / 255.0;
		//A pinned colour voids stillness on either side of the pair: saturation, not stillness, plus the
		//drift average's own two rails.
		float clipped = AutoMaskClipped(now, before)
		              + (AutoMaskClipBlack && all(drift == 0.0.xxx))
		              + (AutoMaskClipWhite && all(drift == 1.0.xxx));
		float3 diff = abs(nowLevels - beforeLevels);
		//The long-baseline reading against the same deadband: how far the frame has got from where
		//its colour has been. Either comparison calling it motion is motion. Its ramp is footed at the
		//deadband and tops out at AUTOMASK_DRIFT_LAG deadbands, the bound the average is held in below.
		float maxDiff = max(diff.r, max(diff.g, diff.b));
		float maxDrift = 255.0 * max(abs(now - drift).x, max(abs(now - drift).y, abs(now - drift).z)); // sopt: bit-exact, cost 38 -> 30, dxbc 8 -> 8
		//The step is tuned (AutoMaskEps) or measured (last frame's histogram); the clamp keeps an
		//unwritten target off the slider's own scale. The measured fetch sits inside the branch, so the
		//toggle off does not sample the 1x1 target to discard it.
		float deadband = ceil(AutoMaskEps); // sopt: bit-exact, cost 27 -> 23, performance mode 0 -> 0, dxbc 4 -> 3
		[branch]
		if (AutoMaskAutoStep)
			deadband = max(tex2Dfetch(AutoStep, int2(0, 0)).x, 1.0); // sopt: bit-exact, cost 8 -> 4, tail 8 -> 4, dxbc 4 -> 3
		//Whether this pixel sits on a floor or ceiling, which the depth reading leaves out.
		bool upright = false;
		#if AutoMaskDepthMotion == 1
			float motion = 0.0;
			[branch]
			if (AutoMaskHasDepth){
				//The world being drawn, measured on depth: the overlay writes no depth, so a panel cannot
				//hide the drawing as it hides it in the picture. Under an upscaler, widen the comparison to
				//the 3x3 neighbourhood of last frame's depth at internal-texel stride to absorb Halton jitter.
				float depthNow = ReShade::GetLinearizedDepth(texcoord);
				float depthBefore = tex2Dfetch(AutoDepth, pixel).r;
				float depthScale = AutoMaskDepthUpscale == 2u ? 0.77 : (AutoMaskDepthUpscale == 3u ? 0.6666667 : (AutoMaskDepthUpscale == 4u ? 0.58 : (AutoMaskDepthUpscale == 5u ? 0.5 : (AutoMaskDepthUpscale == 6u ? 0.33333334 : 1.0)))); // sopt: bit-exact, cost 48 -> 40, performance mode 0 -> 0, dxbc 16 -> 14
				float depthMin = depthBefore;
				float depthMax = depthBefore;
				[branch]
				if (depthScale < 0.999 && abs(depthNow - depthBefore) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE > AutoMaskDepthEps * 0.5){
					float2 jitterStep = max(floor(1.0 / depthScale), 1.0) * float2(BUFFER_RCP_WIDTH, BUFFER_RCP_HEIGHT);
					[unroll]
					for (int dy = -1; dy <= 1; dy++){
						[unroll]
						for (int dx = -1; dx <= 1; dx++){
							if (dx == 0 && dy == 0)
								continue;
							float d = tex2Dlod(AutoDepth, float4(texcoord + float2(dx, dy) * jitterStep, 0.0, 0.0)).r;
							depthMin = min(depthMin, d);
							depthMax = max(depthMax, d);
						}
					}
				}
				motion = AutoMaskDepthMoved(depthNow, depthMin, depthMax, AutoMaskDepthEps);
				//A floor or ceiling faces up, so a walk across it changes no pixel's depth there. Guard on
				//interior depth and skip when already moving or clipped, where upright is unused.
				[branch]
				if (clipped == 0.0 && motion < 0.001 && depthNow > 1e-5 && depthNow < 0.999){
					float2 halfFOV = tan(radians(AutoMaskDepthFOV) * 0.5) * float2(BUFFER_ASPECT_RATIO, 1.0);
					float2 depthDx = float2(BUFFER_RCP_WIDTH / depthScale, 0.0);
					float2 depthDy = float2(0.0, BUFFER_RCP_HEIGHT / depthScale);
					float3 camP = AutoMaskCamPos(texcoord * 2.0 - 1.0, halfFOV, depthNow);
					float3 camPx = AutoMaskCamPos((texcoord + depthDx) * 2.0 - 1.0, halfFOV, ReShade::GetLinearizedDepth(texcoord + depthDx));
					float3 camPy = AutoMaskCamPos((texcoord + depthDy) * 2.0 - 1.0, halfFOV, ReShade::GetLinearizedDepth(texcoord + depthDy));
					upright = AutoMaskDepthInvariant(camP, camPx, camPy);
				}
			}
			[branch]
			if (!(AutoMaskDepthOnly && AutoMaskHasDepth))
				motion = max(max(smoothstep(deadband - 1.0, deadband + 2.0, maxDiff),
				                 smoothstep(deadband, deadband * AUTOMASK_DRIFT_LAG, maxDrift)),
				             motion);
		#else
			float motion = max(smoothstep(deadband - 1.0, deadband + 2.0, maxDiff),
			                   smoothstep(deadband, deadband * AUTOMASK_DRIFT_LAG, maxDrift));
		#endif
		float stable = (maxDiff < deadband && maxDrift < deadband && clipped == 0.0) ? 1.0 : 0.0;

		//The average follows the frame a horizon's worth a frame, and snaps to it where the frame is a
		//new picture. The reset is keyed to a wide change rather than the deadband, so the max keeps
		//the two thresholds from collapsing into one.
		float horizon = max(AutoMaskDrift * AutoMaskTargetFPS, 1.0);
		float3 next = maxDiff < max(deadband, 8.0) ? mad(1.0 - 1.0 / horizon, drift, mad(now, -(1.0 - 1.0 / horizon), now)) : now; // sopt: within budget, faster on other GPUs (same on the chosen one), cost 70 -> 71, performance mode 46 -> 46, dxbc 13 -> 13
		//Held inside that reach: a sustained move otherwise leaves the average a rate x horizon levels
		//behind and the screen reading as drawn for a horizon after the view stops. The reach is in level
		//counts and `now` is normalized, so it is divided back onto that scale.
		float3 reach = deadband * AUTOMASK_DRIFT_LAG / 255.0;
		next = max(now - reach, min(now + reach, next));

		float gain = 0.504 * rcp(AutoMaskRise); // sopt: within budget, faster on other GPUs (same on the chosen one), cost 27 -> 27, performance mode 0 -> 0, dxbc 4 -> 4
		float cost = 0.504 * rcp(AutoMaskFall); // sopt: within budget, faster on other GPUs (same on the chosen one), cost 27 -> 27, performance mode 0 -> 0, dxbc 4 -> 4

		float4 prev = tex2Dfetch(AutoAccumA, pixel);
		float conf = prev.r;
		float held = prev.g;

		//Admission: a pixel no claimed neighbour touches earns at half rate, so a region starts only
		//from a pixel that holds still for twice the rise.
		float earn = gain;
		if (AutoMaskNeighbour){
			float2 texel = float2(BUFFER_RCP_WIDTH, BUFFER_RCP_HEIGHT);
			float support = step(0.5, tex2Dlod(AutoAccumA, float4(texcoord + float2(texel.x, 0.0), 0.0, 0.0)).r)
			              + step(0.5, tex2Dlod(AutoAccumA, float4(texcoord - float2(texel.x, 0.0), 0.0, 0.0)).r)
			              + step(0.5, tex2Dlod(AutoAccumA, float4(texcoord + float2(0.0, texel.y), 0.0, 0.0)).r)
			              + step(0.5, tex2Dlod(AutoAccumA, float4(texcoord - float2(0.0, texel.y), 0.0, 0.0)).r);
			if (support < 0.5)
				earn = gain * AUTOMASK_SEED_SHARE;
		}

		float live_share = tex2Dfetch(MotionStat, int2(0, 0)).r;
		bool drawn = AutoMaskDrawn(live_share);

		float2 state = AutoMaskDecay(conf, held, stable > 0.5, drawn, earn, cost);
		conf = state.x;
		held = state.y;

		//Count first, then reduce, so a group agrees on the tallies once every thread has added to
		//them. Both are tallied in groupshared, so the screen costs a handful of adds per group
		//rather than one per pixel.
		bool changed = live && step(0.001, motion) > 0.5;
		//One bin per whole level of frame-to-frame difference, so the next frame can be told where
		//this scene's noise ends. The index truncates, so bin level-1 is exactly the difference the
		//verdict calls motion at deadband level, and the walk's top level shares the top bin. A pixel
		//that did not change takes no bin, and the index is read only when there is a bin.
		bool binned = live && AutoMaskAutoStep && maxDiff >= 1.0;
		int bin = min(int(maxDiff), AUTOMASK_STEP_MAX) - 1;
		if (gi == 0){
			groupChanged = 0u;
			groupActive = 0u;
			#if AutoMaskDiagnostics == 1
				groupLevelMin = 255u;
				groupLevelMax = 0u;
				groupLevelMinUnmasked = 255u;
				groupLevelMaxUnmasked = 0u;
			#endif
		}
		if (gi < AUTOMASK_STEP_MAX)
			groupHist[gi] = 0u;
		barrier();
		if (changed)
			atomicAdd(groupChanged, 1u);
		//`live` gates this one too: the dispatch rounds up, and an out-of-frame thread's samples are
		//undefined, so counting them as active would dilute the share. A floor or ceiling is gated the
		//same way as clipped: dropped when still, kept when it actually moved.
		if (live && ((clipped == 0.0 && !upright) || changed))
			atomicAdd(groupActive, 1u);
		if (binned)
			atomicAdd(groupHist[bin], 1u);
		#if AutoMaskDiagnostics == 1
			//The frame's own extremes off the level grid the comparison already speaks, and the same pair
			//counted only where the published mask is clear. Both pairs are measured, so the readout's
			//toggle is free to flip. `live` gates undefined out-of-frame samples.
			if (live){
				uint lo = uint(min(nowLevels.r, min(nowLevels.g, nowLevels.b)));
				uint hi = uint(max(nowLevels.r, max(nowLevels.g, nowLevels.b)));
				atomicMin(groupLevelMin, lo);
				atomicMax(groupLevelMax, hi);
				if (historyRead.a < 0.5){
					atomicMin(groupLevelMinUnmasked, lo);
					atomicMax(groupLevelMaxUnmasked, hi);
				}
			}
		#endif
		barrier();
		//One thread hands both tallies over, the flush gated on the toggle so the off path does no
		//histogram work. The bins are read with constant indices, so the reads stay in bounds, and a bin
		//no pixel reached is skipped.
		if (gi == 0){
			atomicAdd(AutoMotionCount, int2(0, 0), groupChanged);
			atomicAdd(AutoMotionActive, int2(0, 0), groupActive);
			if (AutoMaskAutoStep)
				for (int i = 0; i < AUTOMASK_STEP_MAX; i++)
					if (groupHist[i] > 0u)
						atomicAdd(AutoMotionHist, int2(i, 0), groupHist[i]);
			#if AutoMaskDiagnostics == 1
				atomicMin(AutoLevelCount, int2(0, 0), groupLevelMin);
				atomicMax(AutoLevelCount, int2(1, 0), groupLevelMax);
				atomicMin(AutoLevelCount, int2(2, 0), groupLevelMinUnmasked);
				atomicMax(AutoLevelCount, int2(3, 0), groupLevelMaxUnmasked);
			#endif
		}

		if (live){
			tex2Dstore(AutoAccumStore, int2(tid.xy), float4(max(conf, -cost * AutoMaskMoveMemory), held, motion, 1.0)); // sopt: bit-exact, cost 14 -> 10, dxbc 9 -> 8
			//The offset, not the average: `now` is this frame's colour, which the closing stores as
			//`before`, and next frame's read adds it back. Half precision then keeps the creep the channel
			//exists for.
			tex2Dstore(AutoDriftStore, int2(tid.xy), float4(next - now, 1.0));
		}
	}

	//Turns the frame's count into the share the next frame's gate reads, measures the step off the
	//histogram, and clears both for the next frame.
	[numthreads(1, 1, 1)]
	void CS_Finish(uint3 tid : SV_DispatchThreadID)
	{
		//Over the pixels that can move, not the whole buffer. A black or clipped region is evidence
		//neither way, and counting it holds the share below the threshold on a screen with enough of it,
		//so the premise never sees the world drawn however hard the camera moves.
		uint changedCount = tex2Dfetch(AutoMotionCount, int2(0, 0));
		uint activeCount = tex2Dfetch(AutoMotionActive, int2(0, 0));
		tex2Dstore(AutoMotionCount, int2(0, 0), 0u);
		tex2Dstore(AutoMotionActive, int2(0, 0), 0u);
		float share = float(changedCount) / max(float(activeCount), 1.0);
		tex2Dstore(AutoStatStore, int2(0, 0), share);

		#if AutoMaskDiagnostics == 1
			//Both level pairs into the float target the readout samples, then cleared for the next frame
			//as the counters above are: 255 and 0 are the neutral seed a min and a max start from.
			uint minAll = tex2Dfetch(AutoLevelCount, int2(0, 0));
			uint maxAll = tex2Dfetch(AutoLevelCount, int2(1, 0));
			uint minFree = tex2Dfetch(AutoLevelCount, int2(2, 0));
			uint maxFree = tex2Dfetch(AutoLevelCount, int2(3, 0));
			tex2Dstore(AutoLevelCount, int2(0, 0), 255u);
			tex2Dstore(AutoLevelCount, int2(1, 0), 0u);
			tex2Dstore(AutoLevelCount, int2(2, 0), 255u);
			tex2Dstore(AutoLevelCount, int2(3, 0), 0u);
			tex2Dstore(AutoLevelStore, int2(0, 0),
				float4(float(minAll), float(maxAll), float(minFree), float(maxFree)));
		#endif

		//A pixel that did not change has no bin, so the bins sum to the count changing at the first level
		//and each level's bin is what the level below subtracts: at the test for level L, `above` is
		//exactly what the verdict calls motion at deadband L. The step is the smallest level 1-8 leaving
		//no more than AutoMaskNoiseFloor percent of the pixels that could move above it, else the value stands.
		if (AutoMaskAutoStep){
			float floorCount = AutoMaskNoiseFloor * 0.01 * max(float(activeCount), 1.0);
			float step = ceil(AutoMaskEps); // sopt: bit-exact, cost 27 -> 23, performance mode 0 -> 0, dxbc 4 -> 3
			uint above = 0u;
			for (int i = 0; i < AUTOMASK_STEP_MAX; i++)
				above += tex2Dfetch(AutoMotionHist, int2(i, 0));
			for (int level = 1; level <= AUTOMASK_STEP_MAX; level++){
				if (float(above) <= floorCount){
					step = float(level);
					break;
				}
				above -= tex2Dfetch(AutoMotionHist, int2(level - 1, 0));
			}
			//A step is committed only once AUTOMASK_STEP_DWELL frames have answered the same level: the
			//walk is fed by motion measured against the step it sets, so a mover larger than the floor
			//would hold the step above itself and turn the red screen-wide.
			float4 prevStep = tex2Dfetch(AutoStepStore, int2(0, 0));
			float committed = prevStep.r;
			float candidate = prevStep.g;
			float held = prevStep.b;
			if (committed < 1.0){
				committed = step; candidate = step; held = 0.0;
			} else if (step == committed){
				candidate = step; held = 0.0;
			} else if (step == candidate){
				held += 1.0;
				if (held >= AUTOMASK_STEP_DWELL){ committed = step; held = 0.0; }
			} else {
				candidate = step; held = 1.0;
			}
			tex2Dstore(AutoStepStore, int2(0, 0), float4(committed, candidate, held, 1.0));
		}

		//Cleared whether or not the step is being measured, so the bins start every frame empty and
		//the toggle can be flipped without stale counts.
		for (int i = 0; i < AUTOMASK_STEP_MAX; i++)
			tex2Dstore(AutoMotionHist, int2(i, 0), 0u);
	}

#else
//Accumulates confidence from stillness while the world is drawn; a stopped world can only lose it.
float4 PS_Accum(float4 pos : SV_Position, float2 texcoord : TEXCOORD) : SV_Target
{
	float3 now = tex2D(ReShade::BackBuffer, texcoord).rgb;
	//The history carries this frame's mask in its alpha, so the comparison reads only the rgb.
	float3 before = tex2D(AutoHistory, texcoord).rgb;
	//The history is 8-bit, so its sample is already a level; the live sample is quantized onto that
	//grid, so a sub-half-level change reads as exactly zero instead of a fraction.
	float3 nowLevels = round(now * 255.0);
	float3 beforeLevels = before * 255.0;
	now = nowLevels / 255.0;
	//A pinned colour shows no difference while it stays there, but that is saturation, not stillness,
	//so a wholly clipped colour voids the still verdict.
	float clipped = AutoMaskClipped(now, before);
	float3 diff = abs(nowLevels - beforeLevels);
	float maxDiff = max(diff.r, max(diff.g, diff.b));
	//The deadband is a level count: a change of that many levels or more is motion, anything less is
	//still. The ramp spans a fixed three levels, footed one under, so its own level reads a quarter.
	float deadband = AutoMaskDeadband();
	//Whether this pixel sits on a floor or ceiling, which the depth reading leaves out.
	bool upright = false;
	#if AutoMaskDepthMotion == 1
		float motion = 0.0;
		[branch]
		if (AutoMaskHasDepth){
			//The depth reading joins the motion the reduce counts, not the verdict. Under an upscaler,
			//widen the comparison to the 3x3 neighbourhood of last frame's depth at internal-texel stride.
			float depthNow = ReShade::GetLinearizedDepth(texcoord);
			float depthBefore = tex2Dlod(AutoDepth, float4(texcoord, 0.0, 0.0)).r;
			float depthScale = AutoMaskDepthScale();
			float depthMin = depthBefore;
			float depthMax = depthBefore;
			[branch]
			if (depthScale < 0.999 && abs(depthNow - depthBefore) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE > AutoMaskDepthEps * 0.5){
				float2 jitterStep = max(floor(1.0 / depthScale), 1.0) * float2(BUFFER_RCP_WIDTH, BUFFER_RCP_HEIGHT);
				[unroll]
				for (int dy = -1; dy <= 1; dy++){
					[unroll]
					for (int dx = -1; dx <= 1; dx++){
						if (dx == 0 && dy == 0)
							continue;
						float d = tex2Dlod(AutoDepth, float4(texcoord + float2(dx, dy) * jitterStep, 0.0, 0.0)).r;
						depthMin = min(depthMin, d);
						depthMax = max(depthMax, d);
					}
				}
			}
			motion = AutoMaskDepthMoved(depthNow, depthMin, depthMax, AutoMaskDepthEps);
			//A floor or ceiling faces up, so a walk across it changes no pixel's depth there. Guard on
			//interior depth and skip when already moving or clipped, where upright is unused.
			[branch]
			if (clipped == 0.0 && motion < 0.001 && depthNow > 1e-5 && depthNow < 0.999){
				float2 halfFOV = tan(radians(AutoMaskDepthFOV) * 0.5) * float2(BUFFER_ASPECT_RATIO, 1.0);
				float2 depthDx = float2(BUFFER_RCP_WIDTH / depthScale, 0.0);
				float2 depthDy = float2(0.0, BUFFER_RCP_HEIGHT / depthScale);
				float3 camP = AutoMaskCamPos(texcoord * 2.0 - 1.0, halfFOV, depthNow);
				float3 camPx = AutoMaskCamPos((texcoord + depthDx) * 2.0 - 1.0, halfFOV, ReShade::GetLinearizedDepth(texcoord + depthDx));
				float3 camPy = AutoMaskCamPos((texcoord + depthDy) * 2.0 - 1.0, halfFOV, ReShade::GetLinearizedDepth(texcoord + depthDy));
				upright = AutoMaskDepthInvariant(camP, camPx, camPy);
			}
		}
		[branch]
		if (!(AutoMaskDepthOnly && AutoMaskHasDepth))
			motion = max(smoothstep(deadband - 1.0, deadband + 2.0, maxDiff), motion);
	#else
		float motion = smoothstep(deadband - 1.0, deadband + 2.0, maxDiff);
	#endif
	float stable = (maxDiff < deadband && clipped == 0.0) ? 1.0 : 0.0;

	float gain = AutoMaskRate(AutoMaskRise);
	float cost = AutoMaskRate(AutoMaskFall);

	float4 prev = tex2D(AutoAccumA, texcoord);
	float conf = prev.r;
	float held = prev.g;

	//Admission, the same test as the compute path's: a pixel no claimed neighbour touches earns at the
	//seed rate, so a region starts only from a pixel that holds still for twice the rise.
	float earn = gain;
	if (AutoMaskNeighbour){
		float2 texel = BUFFER_PIXEL_SIZE;
		float support = step(0.5, tex2D(AutoAccumA, texcoord + float2(texel.x, 0.0)).r)
		              + step(0.5, tex2D(AutoAccumA, texcoord - float2(texel.x, 0.0)).r)
		              + step(0.5, tex2D(AutoAccumA, texcoord + float2(0.0, texel.y)).r)
		              + step(0.5, tex2D(AutoAccumA, texcoord - float2(0.0, texel.y)).r);
		if (support < 0.5)
			earn = gain * AUTOMASK_SEED_SHARE;
	}

	//Whether the world is being drawn, measured on the previous frame.
	float live = tex2D(MotionStat, float2(0.5, 0.5)).r;
	bool drawn = AutoMaskDrawn(live);

	float2 state = AutoMaskDecay(conf, held, stable > 0.5, drawn, earn, cost);
	conf = state.x;
	held = state.y;

	//.a drops still upright pixels from the denominator; real motion is kept so PS_Motion matches CS_Accum.
	return float4(clamp(conf, -cost * AutoMaskMoveMemory, 1.0), held, motion,
		(clipped == 0.0 && !upright) ? 1.0 : 0.0);
}

//Downsamples motion flags into coarse block coverage: .r the changed share, .g the share that could
//change, which the reduce below divides.
float4 PS_Motion(float4 pos : SV_Position, float2 texcoord : TEXCOORD) : SV_Target
{
	float blockStep = 1.0 / 16.0;
	float sum = 0.0;
	float eligible = 0.0;
	for (int y = 0; y < 2; y++){
		for (int x = 0; x < 2; x++){
			float2 uv = texcoord + (float2(x, y) - 0.5) * blockStep * 0.5;
			float4 accum = tex2D(AutoAccumB, uv);
			float changed = step(0.001, accum.b);
			sum += changed;
			eligible += max(accum.a, changed);
		}
	}
	return float4(sum * 0.25, eligible * 0.25, 0.0, 1.0);
}

//Reduces coarse blocks to global screen motion coverage (1x1): the changed share over the share that
//could change, the sums taken first so the ratio is of the screen rather than of an average of ratios.
float4 PS_MotionAvg(float4 pos : SV_Position, float2 texcoord : TEXCOORD) : SV_Target
{
	float sum = 0.0;
	float eligible = 0.0;
	for (int y = 0; y < 16; y++){
		for (int x = 0; x < 16; x++){
			float2 uv = (float2(x, y) + 0.5) / 16.0;
			float2 block = tex2D(MotionCoarse, uv).rg;
			sum += block.r;
			eligible += block.g;
		}
	}
	return float4((sum / max(eligible, 1e-5)).xxx, 1.0);
}
#endif

//The closing's luma and the luma bound on a tap, through one copy: the horizontal pass is the only
//reader of the frame. `inRange` is passed in rather than recomputed, so the loop index stays at the call site.
float AutoMaskLuma(float3 rgb)
{
	return dot(rgb, float3(0.299, 0.587, 0.114));
}

float AutoMaskEdgeKeep(float luma, float lumaCentre, bool inRange)
{
	float edge = abs(luma - lumaCentre) * 255.0;
	return (inRange && edge <= AutoMaskEdge) ? 1.0 : 0.0;
}

#if AutoMaskEdgeHold == 1
//Whether the edge here stood at this same pixel on the last frame too: strong enough both times, turned
//the same way, and no more than AutoMaskEdgeHoldSlack levels apart. A stroke is drawn at full contrast,
//so its step holds to a level or two; a lit world edge changes by as much as its own lighting does.
float AutoMaskEdgeHeld(float lumaNow, float lumaBefore, float lumaNowTap, float lumaBeforeTap)
{
	float now = lumaNow - lumaNowTap;
	float before = lumaBefore - lumaBeforeTap;
	return (min(abs(now), abs(before)) * 255.0 >= AutoMaskEdgeHoldStep
	     && now * before > 0.0
	     && abs(now - before) * 255.0 <= AutoMaskEdgeHoldSlack) ? 1.0 : 0.0;
}

//The same test on the four immediate taps, left, right, up and down, so a stroke is held whichever way
//its own edge runs. Both frames' tap lumas arrive sampled, so no path samples here.
float AutoMaskEdgesHeld(float lumaNow, float lumaBefore, float4 nowTaps, float4 beforeTaps)
{
	return max(max(AutoMaskEdgeHeld(lumaNow, lumaBefore, nowTaps.x, beforeTaps.x),
	               AutoMaskEdgeHeld(lumaNow, lumaBefore, nowTaps.y, beforeTaps.y)),
	           max(AutoMaskEdgeHeld(lumaNow, lumaBefore, nowTaps.z, beforeTaps.z),
	               AutoMaskEdgeHeld(lumaNow, lumaBefore, nowTaps.w, beforeTaps.w)));
}

//One frame of the held edge's counter: the witness pays a rise's worth while the world is drawn and takes
//a fall's worth back while it disagrees. Its own pair, because this witness fails on single frames rather
//than on runs, so a fall rate is what bridges its gaps. A stopped scene cannot gain one, the rule every
//claim follows.
float AutoMaskEdgeStep(float prev, float witness, bool drawn)
{
	if (witness > 0.5)
		return drawn ? min(1.0, prev + AutoMaskRate(AutoMaskEdgeRise)) : prev;
	return max(0.0, prev - AutoMaskRate(AutoMaskEdgeFall));
}
#endif

//The colour's chromaticity, its share of the pixel's own brightness, so a darkened pixel of the same
//colour keeps the same value; the largest channel difference between the pair, as a percentage. Bounded
//by `AutoMaskHue`, not the closing's luma step: a translucent bar darkens its pixels without shifting
//their colour, so the luma step refuses a neighbour the colour test accepts.
float AutoMaskHueStep(float3 a, float3 b)
{
	float3 ha = a / max(a.r + a.g + a.b, 1e-3);
	float3 hb = b / max(b.r + b.g + b.b, 1e-3);
	return max(abs(ha.r - hb.r), max(abs(ha.g - hb.g), abs(ha.b - hb.b))) * 100.0;
}

//Horizontal closing bounded by luma edge, plus the row's still count for the isolation gate and the
//centre verdict the vertical pass reads its column and diagonals off. It also carries both ping-pong
//back-edges: the accumulator's and, on the compute path, the drift pair's, and the held edge's counter.
#if AutoMaskCompute == 1 && AutoMaskEdgeHold == 1
float4 PS_DilateH(float4 pos : SV_Position, float2 texcoord : TEXCOORD,
	out float4 carry : SV_Target1, out float4 driftCarry : SV_Target2,
	out float edgeStore : SV_Target3) : SV_Target
#elif AutoMaskCompute == 1
#if __RENDERER__ >= 0xa000 // sopt: pixel shader math to the vertex shader sopt_VS_PS_DilateH (2 flat (uniforms only); calls F__PostProcessVS of ReShade.fxh:119)
void sopt_VS_PS_DilateH(in uint id : SV_VertexID, out float4 pos : SV_Position, out float2 texcoord : TEXCOORD, nointerpolation out float4 sopt_f0 : TEXCOORD1)
{
	PostProcessVS(id, pos, texcoord);
	sopt_f0 = 0.0;
	sopt_f0.x = floor(AutoMaskDilate + 0.5);
	sopt_f0.y = 0.0 != float(AutoMaskIsolated) ? max(floor(AutoMaskIsolation + 0.5), 1.0) : 0.0;
}

float4 PS_DilateH(float4 pos : SV_Position, float2 texcoord : TEXCOORD,
	out float4 carry : SV_Target1, out float4 driftCarry : SV_Target2, nointerpolation float4 sopt_f0 : TEXCOORD1) : SV_Target
#else
float4 PS_DilateH(float4 pos : SV_Position, float2 texcoord : TEXCOORD,
	out float4 carry : SV_Target1, out float4 driftCarry : SV_Target2) : SV_Target
#endif
#elif AutoMaskEdgeHold == 1
float4 PS_DilateH(float4 pos : SV_Position, float2 texcoord : TEXCOORD,
	out float4 carry : SV_Target1, out float edgeStore : SV_Target2) : SV_Target
#else
float4 PS_DilateH(float4 pos : SV_Position, float2 texcoord : TEXCOORD,
	out float4 carry : SV_Target1) : SV_Target
#endif
{
	float2 texel = BUFFER_PIXEL_SIZE;
#if __RENDERER__ >= 0xa000 && !__RESHADE_PERFORMANCE_MODE__ // sopt: pixel shader math to the vertex shader sopt_VS_PS_DilateH (2 flat (uniforms only); calls F__PostProcessVS of ReShade.fxh:119)
	float r = sopt_f0.x;
#else
	float r = floor(AutoMaskDilate + 0.5);
#endif
	//The box has its own radius when the gate is on; off, zero keeps the loop from walking past grow.
#if __RENDERER__ >= 0xa000 && !__RESHADE_PERFORMANCE_MODE__ // sopt: pixel shader math to the vertex shader sopt_VS_PS_DilateH (2 flat (uniforms only); calls F__PostProcessVS of ReShade.fxh:119)
	float reach = sopt_f0.y;
#else
	float reach = AutoMaskIsolated ? max(floor(AutoMaskIsolation + 0.5), 1.0) : 0.0;
#endif
	//The live side: this frame's verdict, which the accumulator wrote to B. Writing it back to A here
	//is the back-edge, so next frame's accumulator reads this frame.
	float4 centre = tex2D(AutoAccumB, texcoord);
	float mask = centre.r;
	//A pixel the verdict itself claims, carried to .b so the vertical pass counts a column off it. A
	//retention hold raises it too, so the hold is published claim-worthy and not as closing growth.
	float claimed = step(0.5, centre.r);
	#if AutoMaskCompute == 1
		//The drift pair's own back-edge: this frame's offset, which the accumulator stored to B, is
		//carried back to A here. It is already taken against the frame this pass stores as `before`,
		//so the copy is verbatim and the target is RGBA16F.
		float4 drift = tex2D(AutoDriftB, texcoord);
	#endif
	//Hoisted once for the whole loop: the lift is then one multiply and one max a tap, no branch.
	float contourLift = float(AutoMaskContour); // sopt: bit-exact, cost 3 -> 0, performance mode 0 -> 0, dxbc 4 -> 3
	float3 rgbCentre = tex2D(ReShade::BackBuffer, texcoord).rgb;
	float lumaCentre = AutoMaskLuma(rgbCentre);
	//The centre pixel's own claim is added once after the held-edge block so a dual claim is not doubled.
	float nearby = 0.0;
	//Retention's row pre-test rides the closing's own +-1 taps, which it takes for the mask anyway: a
	//fill must be beside a claim, and the row's two sides are in hand here for free. The column's are
	//not, so they are read only where the row cannot open the walk.
	float rowNear = 0.0;
	//A tap past every active term feeds nothing; retention still needs i = +-1 for rowNear.
	float span = max(reach, max(r, float(AutoMaskEstablished))); // sopt: bit-exact, cost 15 -> 8, performance mode 0 -> 0, dxbc 7 -> 4
	#if AutoMaskEdgeHold == 1
		float lumaLeft = 0.0;
		float lumaRight = 0.0;
	#endif

	for (int i = -int(span); i <= int(span); i++){
		if (i == 0)
			continue;
		float2 uv = texcoord + float2(i * texel.x, 0.0);
		bool inRange = abs(float(i)) <= r;
		//A tap past the grow radius is dead to the luma bound however it reads, so the frame is not
		//sampled for it. The branch is on the loop index against a uniform radius, so the wavefront stays
		//agreed.
		float neighbour = tex2D(AutoAccumB, uv).r;
		float verdict = step(0.5, neighbour);
		//A claimed tap is a contour the mask itself holds, so the grow radius may cross to it.
		float keep = 0.0;
		if (inRange){
			float tapLuma = AutoMaskLuma(tex2D(ReShade::BackBuffer, uv).rgb);
			#if AutoMaskEdgeHold == 1
				if (i == -1) lumaLeft = tapLuma;
				if (i == 1) lumaRight = tapLuma;
			#endif
			keep = max(AutoMaskEdgeKeep(tapLuma, lumaCentre, true), contourLift * verdict);
		}
		//The count is the verdict, unbounded by luma: a contour inside a HUD must not cost it support.
		nearby += abs(float(i)) <= reach ? verdict : 0.0;
		//Retention's row witness, off the tap already in hand: its two sides sit at i = +-1 and need no
		//sample of their own. It is two opcodes a tap, so it stays unconditional: a branch to skip it in a
		//retention-off build costs a predicate and an `if_nz` to save a fused `max`, and measures dearer
		//than the work it drops. The column is not on this axis, so it is read in the block below.
		rowNear = max(rowNear, abs(float(i)) <= 1.0 ? verdict : 0.0);
		mask = max(mask, neighbour * keep);
	}
	//Retention: a pixel the mask already claims keeps its place while a claimed pixel this frame
	//sits beside it on either axis; a pixel the mask surrounds on an axis is held too, even though
	//its own colour never claimed it. Enclosure asks both sides, so the rule fills a hole and cannot
	//extend the mask past its own edge: a hold is claim-worthy in .b, the closing's growth is not.
	[branch]
	if (AutoMaskEstablished && mask < 0.5){
		//A pixel that itself carried the mask last frame is held with a claim on one side -- the fringe
		//of a moving part. Its own history tap answers the fringe door alone, and a pixel it opens needs
		//no rim read: the closing loop has already paid the row, and the column is read only where both
		//that and the history left the walk shut.
		bool own = tex2Dlod(AutoHistory, float4(texcoord, 0.0, 0.0)).a > 0.75;
		bool near = rowNear > 0.5;
		[branch]
		if (!own && !near)
			near = tex2Dlod(AutoAccumB, float4(texcoord + float2(0.0, texel.y), 0.0, 0.0)).r > 0.5
			    || tex2Dlod(AutoAccumB, float4(texcoord - float2(0.0, texel.y), 0.0, 0.0)).r > 0.5;
		float rest = 0.0;
		[branch]
		if (own || near){
			//One pixel wide at least, so retention cannot silently switch off; integral, since a
			//fractional bound would just round. Read inside the walk, so a pixel that opens neither
			//door pays nothing for it.
			int retReach = int(max(floor(AutoMaskEstablishReach + 0.5), 1.0));
			[loop]
			for (int d = 0; d < 2; d++){
				float2 dir = (d == 0) ? float2(texel.x, 0.0) : float2(0.0, texel.y);
				float pos = 0.0;
				float neg = 0.0;
				//Walked outward from the centre so a hole the mask surrounds on both sides -- the case
				//the fill exists for, its claim a pixel or two away -- breaks at the first step rather
				//than after the whole reach. The sides resolve independently, so a fringe hold stops
				//once either is met.
				[loop]
				for (int k = 1; k <= retReach; k++){
					float2 uvP = texcoord + dir * float(k);
					float2 uvN = texcoord - dir * float(k);
					//The same element, judged on hue rather than the closing's luma step: a translucent
					//bar darkens its own pixels without shifting their hue, so the luma step refuses the
					//dithered holes this holds. The frame is fetched only where the tap carries a claim
					//and its side is still open: otherwise the hue test cannot pass.
					if (pos < 0.5 && tex2Dlod(AutoAccumB, float4(uvP, 0.0, 0.0)).r > 0.5)
						pos = step(AutoMaskHueStep(tex2Dlod(ReShade::BackBuffer, float4(uvP, 0.0, 0.0)).rgb, rgbCentre), AutoMaskHue);
					if (neg < 0.5 && tex2Dlod(AutoAccumB, float4(uvN, 0.0, 0.0)).r > 0.5)
						neg = step(AutoMaskHueStep(tex2Dlod(ReShade::BackBuffer, float4(uvN, 0.0, 0.0)).rgb, rgbCentre), AutoMaskHue);
					//Both sides satisfy the fill; either side satisfies the fringe hold a pixel's own
					//history opens.
					if ((pos > 0.5 && neg > 0.5) || (own && (pos > 0.5 || neg > 0.5)))
						break;
				}
				if ((pos > 0.5 && neg > 0.5) || (own && (pos > 0.5 || neg > 0.5))){
					rest = 1.0;
					break;
				}
			}
		}
		if (rest > 0.5){
			mask = 1.0;
			claimed = 1.0;	//A hold is a claim: next frame it may hold, and it rides the alpha above 0.75
		}
	}
	#if AutoMaskEdgeHold == 1
	//A contour that stood here last frame is a claim a stroke over live world can make for itself.
	float4 beforeCentre = tex2D(AutoHistory, texcoord);
	float lumaBefore = AutoMaskLuma(beforeCentre.rgb);
	[branch]
	if (r < 1.0){
		lumaLeft = AutoMaskLuma(tex2D(ReShade::BackBuffer, texcoord + float2(-texel.x, 0.0)).rgb);
		lumaRight = AutoMaskLuma(tex2D(ReShade::BackBuffer, texcoord + float2(texel.x, 0.0)).rgb);
	}
	float4 nowTaps = float4(lumaLeft, lumaRight,
	                        AutoMaskLuma(tex2D(ReShade::BackBuffer, texcoord + float2(0.0, -texel.y)).rgb),
	                        AutoMaskLuma(tex2D(ReShade::BackBuffer, texcoord + float2(0.0, texel.y)).rgb));
	float4 beforeTaps = float4(AutoMaskLuma(tex2D(AutoHistory, texcoord + float2(-texel.x, 0.0)).rgb),
	                           AutoMaskLuma(tex2D(AutoHistory, texcoord + float2(texel.x, 0.0)).rgb),
	                           AutoMaskLuma(tex2D(AutoHistory, texcoord + float2(0.0, -texel.y)).rgb),
	                           AutoMaskLuma(tex2D(AutoHistory, texcoord + float2(0.0, texel.y)).rgb));
	float witness = AutoMaskEdgesHeld(lumaCentre, lumaBefore, nowTaps, beforeTaps);
	//Range check doubles as the first-frame NaN guard before the target has been written.
	float prevEdge = tex2D(AutoEdgeA, texcoord).r;
	float edge = AutoMaskEdgeStep((prevEdge >= 0.0 && prevEdge <= 1.0) ? prevEdge : 0.0, witness,
	                              AutoMaskDrawn(tex2D(MotionStat, float2(0.5, 0.5)).r));
	if (edge >= 0.5){
		mask = 1.0;
		claimed = 1.0;
	}
	nearby += max(step(0.5, centre.r), step(0.5, edge));
	edgeStore = edge;
	#else
	nearby += step(0.5, centre.r);
	#endif
	//.b is the centre's own verdict, which the vertical pass needs to count a column or a diagonal:
	//those runs cross this pass rather than lying along it, so a row count cannot supply them. It is
	//raised for a retention hold too, so the vertical pass publishes that hold as a claim. .a is the
	//centre luma, which that pass would otherwise recompute at every tap.
	carry = centre;
	#if AutoMaskCompute == 1
		driftCarry = float4(drift.rgb, 1.0);
	#endif
	return float4(mask, nearby / AUTOMASK_COUNT_SCALE, claimed, lumaCentre);
}

//Vertical closing bounded by luma edge, plus the box's still count and the isolation gate's line test.
//It also carries next frame's history -- the frame it was drawn over with the settled mask in the alpha
//-- the held edge's back-edge -- and, with the depth check in, this frame's linearized depth.
#if AutoMaskDepthMotion == 1 && AutoMaskEdgeHold == 1
float4 PS_DilateV(float4 pos : SV_Position, float2 texcoord : TEXCOORD,
	out float4 depthStore : SV_Target1, out float edgeCopy : SV_Target2) : SV_Target
#elif AutoMaskDepthMotion == 1
#if __RENDERER__ >= 0xa000 // sopt: pixel shader math to the vertex shader sopt_VS_PS_DilateV (2 flat (uniforms only); calls F__PostProcessVS of ReShade.fxh:119)
void sopt_VS_PS_DilateV(in uint id : SV_VertexID, out float4 pos : SV_Position, out float2 texcoord : TEXCOORD, nointerpolation out float4 sopt_f0 : TEXCOORD1)
{
	PostProcessVS(id, pos, texcoord);
	sopt_f0 = 0.0;
	sopt_f0.x = floor(AutoMaskDilate + 0.5);
	sopt_f0.y = 0.0 != float(AutoMaskIsolated) ? max(floor(AutoMaskIsolation + 0.5), 1.0) : 0.0;
}

float4 PS_DilateV(float4 pos : SV_Position, float2 texcoord : TEXCOORD,
	out float4 depthStore : SV_Target1, nointerpolation float4 sopt_f0 : TEXCOORD1) : SV_Target
#else
float4 PS_DilateV(float4 pos : SV_Position, float2 texcoord : TEXCOORD,
	out float4 depthStore : SV_Target1) : SV_Target
#endif
#elif AutoMaskEdgeHold == 1
float4 PS_DilateV(float4 pos : SV_Position, float2 texcoord : TEXCOORD,
	out float edgeCopy : SV_Target1) : SV_Target
#else
float4 PS_DilateV(float4 pos : SV_Position, float2 texcoord : TEXCOORD) : SV_Target
#endif
{
	float2 texel = BUFFER_PIXEL_SIZE;
#if __RENDERER__ >= 0xa000 && !__RESHADE_PERFORMANCE_MODE__ // sopt: pixel shader math to the vertex shader sopt_VS_PS_DilateV (2 flat (uniforms only); calls F__PostProcessVS of ReShade.fxh:119)
	float r = sopt_f0.x;
#else
	float r = floor(AutoMaskDilate + 0.5);
#endif
#if __RENDERER__ >= 0xa000 && !__RESHADE_PERFORMANCE_MODE__ // sopt: pixel shader math to the vertex shader sopt_VS_PS_DilateV (2 flat (uniforms only); calls F__PostProcessVS of ReShade.fxh:119)
	float reach = sopt_f0.y;
#else
	float reach = AutoMaskIsolated ? max(floor(AutoMaskIsolation + 0.5), 1.0) : 0.0;
#endif
	float4 centre = tex2D(AutoDilate, texcoord);
	float mask = centre.r;
	float lumaCentre = centre.a;
	//Hoisted as in the horizontal pass: one multiply and one max a tap, no second branch.
	float contourLift = float(AutoMaskContour); // sopt: bit-exact, cost 3 -> 0, performance mode 0 -> 0, dxbc 4 -> 3
	//The four runs through this pixel: its column, and its two diagonals. Its row is the centre's own
	//count, already in .g, and the diagonals read the centre verdict .b so a contour inside a HUD
	//cannot cost them, exactly as the row count is unbounded by luma.
	float nearby = centre.g * AUTOMASK_COUNT_SCALE;
	float column = centre.b;
	float diagDown = centre.b;
	float diagUp = centre.b;
	//As the horizontal pass: the loop spans the larger of the two radii, and its centre step is the four
	//taps above, so it is skipped. The luma it bounds each tap by rides in the tap's own .a, so the frame
	//is not read for it again.
	float span = max(r, reach); // sopt: bit-exact, cost 8 -> 4, performance mode 0 -> 0, dxbc 4 -> 3

	for (int i = -int(span); i <= int(span); i++){
		if (i == 0)
			continue;
		float2 uv = texcoord + float2(0.0, i * texel.y);
		bool inRange = abs(float(i)) <= r;
		float4 row = tex2D(AutoDilate, uv);
		//row.b is the horizontal pass's claim flag for this tap, this frame; the grow radius still bounds
		//the crossing, so a tap past it stays dead to the luma bound however claimed it is.
		float keep = max(AutoMaskEdgeKeep(row.a, lumaCentre, inRange),
		                 inRange ? contourLift * step(0.5, row.b) : 0.0);
		//The gate's extra taps sit behind its own checkbox, which ships off, so the default path does
		//not take them: the column and the diagonals cost nothing while nothing reads them.
		if (AutoMaskIsolated && abs(float(i)) <= reach){
			nearby += row.g * AUTOMASK_COUNT_SCALE;
			column += row.b;
			//A diagonal leaves the column by i: the tap one column over at that row offset is its
			//pixel. An off-frame tap clamps, and reads the same verdict a pixel on the edge would.
			diagDown += tex2D(AutoDilate, uv + float2(i * texel.x, 0.0)).b;
			diagUp += tex2D(AutoDilate, uv - float2(i * texel.x, 0.0)).b;
		}
		mask = max(mask, row.r * keep);
	}

	//Every masked pixel is tested, not only the ones the verdict claimed: what the closing radius grew
	//around a speck has that speck's thin neighbourhood and goes with it. A line through the pixel is
	//the second door: a stroke holds more than half of its own length along one axis where the box
	//share would ask it to fill a box it is too thin to fill. The gate's own test, so off it is skipped.
	[branch]
	if (AutoMaskIsolated){
		float rowCount = centre.g * AUTOMASK_COUNT_SCALE;
		float side = 2.0 * reach + 1.0;
		float floorLine = max(reach + 1.0, AUTOMASK_AXIS_MIN);
		float best = max(rowCount, max(column, max(diagDown, diagUp)));
		if (nearby < AutoMaskDensity * 0.01 * side * side && best < floorLine)
			mask = 0.0;
	}

	//Next frame's history: the frame drawn over, with the settled mask in the alpha the restore reads.
	//With retention on, 1.0 means claim-worthy (verdict or a hold) and AUTOMASK_ALPHA_GROWTH a pixel the
	//closing merely grew into, so growth cannot seed a hold.
	#if AutoMaskDepthMotion == 1
		//This frame's depth, for the next frame's comparison. Skip the fetch when no depth buffer is bound.
		depthStore = 0.0.xxxx;
		[branch]
		if (AutoMaskHasDepth)
			depthStore = ReShade::GetLinearizedDepth(texcoord).xxxx;
	#endif
	#if AutoMaskEdgeHold == 1
		//The held edge's back-edge: copy the counter measured by PS_DilateH for next frame's read.
		edgeCopy = tex2D(AutoEdgeB, texcoord).r;
	#endif
	float3 frame = tex2D(ReShade::BackBuffer, texcoord).rgb;
	//centre.b is the horizontal pass's claim flag: the verdict, or a retention hold it raised.
	float alpha = AutoMaskEstablished
		? (mask > 0.5 ? (centre.b > 0.5 ? 1.0 : AUTOMASK_ALPHA_GROWTH) : 0.0)
		: mask;
	return float4(frame, alpha);
}

#if AutoMaskAntiBloom == 1
	//Applied to a live frame the anti-bloom pass has taken no history read for: the mask comes off the
	//history's alpha. `PS_Restore` takes the alpha from a fetch it already makes.
	float AutoMaskPublished(float2 uv)
	{
		return step(0.5, tex2D(AutoHistory, uv).a);
	}

	//Blacks masked UI pixels in back buffer to suppress bloom bleeding.
	float4 PS_AntiBloom(float4 pos : SV_Position, float2 texcoord : TEXCOORD) : SV_Target
	{
		float3 frame = tex2D(ReShade::BackBuffer, texcoord).rgb;
		float mask = AutoMaskPublished(texcoord);
		return float4(frame * (1.0 - mask), 1.0);
	}
#endif

#if AutoMaskDiagnostics == 1
	//Diagnostics view toggles. Each reading tints only the pixels it names.
	uniform bool UIDebugMotion <
		__UNIFORM_SLIDER_BOOL1
		ui_label = "Diagnostics: motion view";
		ui_tooltip = "On, the overlay shows red where the frame sees a change.\nOff, it shows green where a pixel has made it into the mask, without the mask grow radius.\nThe corner marker shows in both";
		ui_category = "Diagnostics";
	> = true;

	//Motion visualization gain for diagnostics overlay.
	uniform float UIDebugGain <
		__UNIFORM_SLIDER_FLOAT1
		ui_label = "Diagnostics: motion gain";
		ui_tooltip = "Brightens the red motion reading in the overlay,\nso a change too small to see becomes visible";
		ui_category = "Diagnostics";
		ui_min = 1.0; ui_max = 64.0;
		ui_step = 1.0;
	> = 8.0;

	//Confidence view: the accumulator's confidence split at the protection line, so the pixels just under
	//it -- the mass a count of crossings throws away -- can be seen.
	uniform bool UIDebugConfidence <
		__UNIFORM_SLIDER_BOOL1
		ui_label = "Diagnostics: confidence view";
		ui_tooltip = "On, the overlay draws each pixel in one of two flat colours instead of grading it: cyan where the mask already includes it, magenta where it is on its way in but not there yet.\nNothing at all below zero, so a pixel still recovering from a move shows as the plain picture";
		ui_category = "Diagnostics";
	> = false;

	//Provenance view: why a masked pixel is in the mask, in three hues far enough apart to tell at a
	//glance: green the verdict claims it, magenta retention holds it, blue only the grow radius reached
	//it, plain where the mask does not. Green against yellow was too hard to separate. The verdict is the
	//accumulator's; the rest of the mask is told apart by the published alpha, 1.0 claim and 0.6 growth.
	uniform bool UIDebugProvenance <
		__UNIFORM_SLIDER_BOOL1
		ui_label = "Diagnostics: provenance view";
		ui_tooltip = "On, the overlay shows why each masked pixel is masked.\nGreen: the accumulator claims it in its own right. Cyan: a held edge claims it. Magenta: retention holds it. Blue: only the mask grow radius reached it.\nPlain picture where the mask does not cover the pixel";
		ui_category = "Diagnostics";
	> = false;

	//Contour view: the pixels the crossing adds while Grow across an interface contour is on, drawn in one
	//flat hue with the mask untouched. Its taps follow the grow radius the crossing is bounded by, so the
	//view and the crossing agree at every radius.
	uniform bool UIDebugContour <
		__UNIFORM_SLIDER_BOOL1
		ui_label = "Diagnostics: contour view";
		ui_tooltip = "On with Grow across an interface contour, the overlay shows every pixel that setting adds: unclaimed in its own right, with a claimed cross neighbour within the Mask grow radius whose luma step is past the boundary.\nOff, or with that setting off, it draws nothing, and the mask is never changed by this view";
		ui_category = "Diagnostics";
	> = false;

	#if AutoMaskCompute == 1
		//The level readout's other pair: on, the corner shows the extremes outside the mask, so a HUD or
		//a letterbox bar cannot set the frame's own floor and ceiling. Both pairs are measured, so the
		//toggle only picks which is drawn and costs nothing to flip.
		uniform bool UIDebugLevelsUnmasked <
			__UNIFORM_SLIDER_BOOL1
			ui_label = "Diagnostics: levels outside the mask";
			ui_tooltip = "On, the darkest and lightest levels in the bottom-right corner come only from pixels the mask does not cover, so a HUD or a letterbox bar cannot set them.\nOff, they are the whole frame's, which is the pair the clip exclusion tests";
			ui_category = "Diagnostics";
		> = false;
	#endif

	#if AutoMaskDepthMotion == 1
		//The depth buffer's own orientation, so the pixels a walking camera can never move -- the floor and
		//ceiling, whose normal points up -- can be seen against the scene.
		uniform bool UIDebugDepthNormal <
			__UNIFORM_SLIDER_BOOL1
			ui_label = "Diagnostics: depth normals";
			ui_tooltip = "On, the overlay grades each pixel by how much the surface there faces up or down: white for the floor and ceiling, black for walls that face the way you walk.\nThose white pixels are the ones depth motion cannot see on a walk, so they are what a filter would discard.\nNeeds the depth motion switch, which is the only thing that can read depth";
			ui_category = "Diagnostics";
		> = false;
	#endif

#endif

#if AutoMaskCompute == 1 && AutoMaskDiagnostics == 1
//The 0-9 numerals as 3x5 bitmaps, two digits to one constant, the even digit low and the odd high. Bit 0
//is the top-left pixel and the bit index runs x + 3y, so a digit is one select, one shift and one
//masked test. Both fields stay under 2^15, so each constant fits an unsigned int.
#define AUTOMASK_GLYPHS_01 0x3A4D7B6Fu
#define AUTOMASK_GLYPHS_23 0x3CF3F3E7u
#define AUTOMASK_GLYPHS_45 0x3CE7C9EDu
#define AUTOMASK_GLYPHS_67 0x2493FBCFu
#define AUTOMASK_GLYPHS_89 0x3CF7FBEFu

//One numeral: the pixel's bit is picked from the digit's bitmap. `uv` is the numeral's box, 0..1 across
//and down; outside it nothing draws, which is the gutter that keeps neighbouring numerals apart.
float AutoMaskDigit(float2 uv, int d)
{
	if (any(uv < 0.0) || any(uv > 1.0)) return 0.0;
	float2 px = floor(uv * float2(3.0, 5.0));
	uint glyphs = (d < 2) ? AUTOMASK_GLYPHS_01 : ((d < 4) ? AUTOMASK_GLYPHS_23
		: ((d < 6) ? AUTOMASK_GLYPHS_45 : ((d < 8) ? AUTOMASK_GLYPHS_67 : AUTOMASK_GLYPHS_89)));
	uint glyph = (glyphs >> ((d & 1) * 15)) & 0x7FFFu;
	return ((glyph >> uint(px.x + 3.0 * px.y)) & 1u) != 0u ? 1.0 : 0.0;
}

//One numeral drawn in its cell on a darkened box: the numeral takes 0.72 of the cell and the rest is a
//gutter, so neighbouring numerals never meet. `local` is the position inside the cell, 0..1 across and
//down.
float3 AutoMaskCellDigit(float3 color, float2 local, float3 tint, int digit)
{
	color = lerp(color, float3(0.0, 0.0, 0.0), 0.8);
	return lerp(color, tint, AutoMaskDigit((local - 0.14) * (1.0 / 0.72), digit));
}
#endif

//Restores stored UI pixels over processed frame.
float4 PS_Restore(float4 pos : SV_Position, float2 texcoord : TEXCOORD) : SV_Target
{
	float3 live = tex2D(ReShade::BackBuffer, texcoord).rgb;
	//The frame the closing stored, with the mask in the alpha: one target serves the pixels to put back
	//and the reading of where to put them.
	float4 stored = tex2D(AutoHistory, texcoord);
	float3 color = stored.a >= 0.5 ? stored.rgb : live;

	#if AutoMaskDiagnostics == 1
		//Tint over the restore, drawn after it so it sits on top of the stored UI: red where the motion
		//view sees a change, green where the verdict view sees protection, and the confidence view's two
		//flat colours. The readings come off the accumulator and the statistic directly, so the overlay
		//needs no map pass or target of its own.
		float4 accum = tex2D(AutoAccumB, texcoord);
		float verdict = step(0.5, accum.r);
		float changed = saturate(accum.b * UIDebugGain);
		//The accumulator's charge, clamped only so a recovery reads as nothing: the confidence view splits
		//it at the 0.5 verdict step, stored raw so the threshold and the verdict stay the same number.
		float confidence = saturate(accum.r);
		float tint = UIDebugMotion ? changed : verdict;
		float3 mark = UIDebugMotion ? float3(1.0, 0.0, 0.0) : float3(0.0, 1.0, 0.0);
		//The confidence view draws two flat colours rather than a brightness ramp: cyan where the verdict
		//would already claim the pixel, magenta where it is earning but has not crossed, and nothing below
		//zero.
		if (!UIDebugMotion && UIDebugConfidence){
			mark = confidence >= 0.5 ? float3(0.0, 1.0, 1.0) : float3(1.0, 0.0, 1.0);
			tint = confidence > 0.0 ? 1.0 : 0.0;
		}
		//Provenance view: green where the verdict claims the pixel, magenta where retention holds it, blue
		//where only the grow radius reached it, nothing where the mask does not. Three hues far apart so
		//they separate at a glance. The verdict is the accumulator's; the rest of the mask is told apart by
		//the published alpha, 1.0 a claim and 0.6 the closing's growth.
		if (!UIDebugMotion && UIDebugProvenance){
			float inMask = step(0.5, stored.a);
			float held = (AutoMaskEstablished && step(0.75, stored.a) > 0.5) ? 1.0 : 0.0;
			#if AutoMaskEdgeHold == 1
				float edgeClaim = step(0.5, tex2D(AutoEdgeA, texcoord).r);
				mark = verdict >= 0.5 ? float3(0.0, 1.0, 0.0)
				     : (edgeClaim > 0.5 ? float3(0.0, 1.0, 1.0)
				     : (held > 0.5 ? float3(1.0, 0.0, 1.0) : float3(0.25, 0.5, 1.0)));
			#else
				mark = verdict >= 0.5 ? float3(0.0, 1.0, 0.0)
				     : (held > 0.5 ? float3(1.0, 0.0, 1.0) : float3(0.25, 0.5, 1.0));
			#endif
			tint = inMask;
		}
		//Contour view: the pixels the crossing adds, reading AutoHistory so anti-bloom and downstream
		//effects cannot corrupt the luma step. Inequality matches AutoMaskEdgeKeep (<=).
		if (!UIDebugMotion && UIDebugContour && AutoMaskContour){
			bool crossed = false;
			[branch]
			if (verdict < 0.5){
				float2 texel = BUFFER_PIXEL_SIZE;
				float ownLuma = AutoMaskLuma(stored.rgb);
				int contourReach = int(floor(AutoMaskDilate + 0.5));
				[loop]
				for (int k = 1; k <= contourReach && !crossed; k++){
					[unroll]
					for (int d = 0; d < 4; d++){
						int ox = (d == 0) ? k : ((d == 1) ? -k : 0);
						int oy = (d == 2) ? k : ((d == 3) ? -k : 0);
						float2 uv = texcoord + float2(ox, oy) * texel;
						if (step(0.5, tex2Dlod(AutoAccumB, float4(uv, 0.0, 0.0)).r) > 0.5){
							float stepLuma = abs(AutoMaskLuma(tex2Dlod(AutoHistory, float4(uv, 0.0, 0.0)).rgb) - ownLuma) * 255.0;
							if (stepLuma > AutoMaskEdge)
								crossed = true;
						}
					}
				}
			}
			mark = float3(1.0, 1.0, 0.0);   //yellow: what the crossing would add
			tint = crossed ? 1.0 : 0.0;
		}
		color = lerp(color, mark, tint * 0.7);

		#if AutoMaskDepthMotion == 1
			//The normals probe replaces the picture rather than tinting it: it is a field, not a mark, and
			//only the shade carries the reading. Reconstructs each pixel's camera-space position and its
			//right and lower neighbours, crosses their differences for the surface's normal, and draws how
			//much of it faces up or down: white the floor and ceiling, black a wall facing the walk.
			if (UIDebugDepthNormal){
				float depthScale = AutoMaskDepthScale();
				float2 halfAngle = tan(radians(AutoMaskDepthFOV) * 0.5) * float2(BUFFER_ASPECT_RATIO, 1.0);
				float2 dx = float2(BUFFER_RCP_WIDTH / depthScale, 0.0);
				float2 dy = float2(0.0, BUFFER_RCP_HEIGHT / depthScale);
				float3 p = AutoMaskCamPos(texcoord * 2.0 - 1.0, halfAngle, ReShade::GetLinearizedDepth(texcoord));
				float3 px = AutoMaskCamPos((texcoord + dx) * 2.0 - 1.0, halfAngle, ReShade::GetLinearizedDepth(texcoord + dx));
				float3 py = AutoMaskCamPos((texcoord + dy) * 2.0 - 1.0, halfAngle, ReShade::GetLinearizedDepth(texcoord + dy));
				//The normal's sign depends on the winding, so only its magnitude means anything here.
				color = saturate(AutoMaskDepthNormal(p, px, py).y).xxx;
			}
		#endif

		//Bottom-left diagnostic state marker: magenta=live, yellow=stopped. Reads the same statistic the
		//gate reads, so the corner reports the gate rather than a second copy of its verdict.
		if (texcoord.x < 0.01 && texcoord.y > 0.98){
			if (AutoMaskDrawn(tex2D(MotionStat, float2(0.5, 0.5)).r)){
				return float4(1.0, 0.0, 1.0, 1.0);
			}
			return float4(1.0, 1.0, 0.0, 1.0);
		}
	#endif

	#if AutoMaskCompute == 1 && AutoMaskDiagnostics == 1
		//Bottom-right readouts on one 3x5 glyph grid behind AutoMaskDiagnostics; the step box also tracks AutoMaskAutoStep.
		float2 cellSize = float2(0.01, 0.01 * (5.0 / 3.0) * BUFFER_ASPECT_RATIO);
		float2 cellMin = 1.0 - cellSize;
		if (AutoMaskAutoStep && all(texcoord > cellMin)){
			int step = clamp(int(tex2D(AutoStep, float2(0.5, 0.0)).r + 0.5), 1, 8);
			color = AutoMaskCellDigit(color, (texcoord - cellMin) / cellSize, float3(1.0, 0.0, 0.0), step);
		}
		//Levels: darkest on top, lightest below, three cells each, flush right above the step cell.
		float2 levelMin = cellMin - float2(2.0 * cellSize.x, 2.0 * cellSize.y);
		if (all(texcoord > levelMin) && texcoord.x < 1.0 && texcoord.y < cellMin.y){
			float4 level = tex2D(AutoLevel, float2(0.5, 0.0));
			float2 cell = (texcoord - levelMin) / cellSize;
			float darkest = UIDebugLevelsUnmasked ? level.b : level.r;
			float lightest = UIDebugLevelsUnmasked ? level.a : level.g;
			uint shown = uint(cell.y < 1.0 ? darkest : lightest);
			uint slot = uint(cell.x);
			uint hundreds = shown / 100u;
			uint tens = (shown - hundreds * 100u) / 10u;
			int digit = int(slot == 0u ? hundreds : (slot == 1u ? tens : shown - hundreds * 100u - tens * 10u));
			color = AutoMaskCellDigit(color, float2(frac(cell.x), frac(cell.y)), float3(0.2, 1.0, 0.2), digit);
		}
	#endif

	return float4(color, 1.0);
}

//Techniques
technique AutoMask
{
	#if AutoMaskCompute == 1
		//Counts every moved pixel, and does the accumulator's own work in the same dispatch.
		pass {
			ComputeShader = CS_Accum;
			DispatchSizeX = (BUFFER_WIDTH + 15) / 16;
			DispatchSizeY = (BUFFER_HEIGHT + 15) / 16;
		}
	#else
		pass {
			VertexShader = PostProcessVS;
			PixelShader = PS_Accum;
			RenderTarget = texAutoAccumB;
		}
	#endif
	#if AutoMaskCompute == 1
		//Hands the count over as the share the next frame's gate reads, and clears it.
		pass {
			ComputeShader = CS_Finish;
			DispatchSizeX = 1;
			DispatchSizeY = 1;
		}
	#else
		pass {
			VertexShader = PostProcessVS;
			PixelShader = PS_Motion;
			RenderTarget = texMotionCoarse;
		}
		pass {
			VertexShader = PostProcessVS;
			PixelShader = PS_MotionAvg;
			RenderTarget = texMotionStat;
		}
	#endif
	pass {
#if __RENDERER__ >= 0xa000 // sopt: pixel shader math to the vertex shader sopt_VS_PS_DilateH (2 flat (uniforms only); calls F__PostProcessVS of ReShade.fxh:119)
		VertexShader = sopt_VS_PS_DilateH;
#else
		VertexShader = PostProcessVS;
#endif
		PixelShader = PS_DilateH;
		RenderTarget = texAutoDilate;
		RenderTarget1 = texAutoAccumA;
		#if AutoMaskCompute == 1
			//The drift back-edge's target, only on the path that carries the drift pair.
			RenderTarget2 = texAutoDriftA;
			#if AutoMaskEdgeHold == 1
				//The held edge's counter, measured here and read here next frame.
				RenderTarget3 = texAutoEdgeB;
			#endif
		#elif AutoMaskEdgeHold == 1
			RenderTarget2 = texAutoEdgeB;
		#endif
	}
	pass {
#if __RENDERER__ >= 0xa000 // sopt: pixel shader math to the vertex shader sopt_VS_PS_DilateV (2 flat (uniforms only); calls F__PostProcessVS of ReShade.fxh:119)
		VertexShader = sopt_VS_PS_DilateV;
#else
		VertexShader = PostProcessVS;
#endif
		PixelShader = PS_DilateV;
		RenderTarget = texAutoHistory;
		#if AutoMaskDepthMotion == 1
			//The depth store rides here: this pass runs after the accumulator's read of the depth target,
			//so nothing samples what this writes.
			RenderTarget1 = texAutoDepth;
			#if AutoMaskEdgeHold == 1
				//The held edge's back-edge, one slot further along for the depth store's sake.
				RenderTarget2 = texAutoEdgeA;
			#endif
		#elif AutoMaskEdgeHold == 1
			RenderTarget1 = texAutoEdgeA;
		#endif
	}

	#if AutoMaskAntiBloom == 1
		pass {
			VertexShader = PostProcessVS;
			PixelShader = PS_AntiBloom;
		}
	#endif
}

technique AutoMask_Restore
{
	pass {
		VertexShader = PostProcessVS;
		PixelShader = PS_Restore;
	}
}
