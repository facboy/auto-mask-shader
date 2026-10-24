// Optimized by SweetOpt (sopt-fx, easy mode). Each SOPT_<file>_<line> switch is set to the
// recommended change (1); set it, or SOPT_ALL, to 0 for the original code.
#ifndef SOPT_ALL
#define SOPT_ALL 1
#endif
#ifndef SOPT_AutoMask_8
#define SOPT_AutoMask_8 SOPT_ALL // 0 = original, 1..1 = variants (larger = 1)
#endif
#ifndef SOPT_AutoMask_61
#define SOPT_AutoMask_61 SOPT_ALL // 0 = original, 1..1 = variants (larger = 1)
#endif
#ifndef SOPT_AutoMask_71
#define SOPT_AutoMask_71 SOPT_ALL // 0 = original, 1..1 = variants (larger = 1)
#endif
//Shared verdict arithmetic, written once for both accumulators: the helpers take what they need already
//sampled, because the pixel path reads with tex2D and the compute path with tex2Dlod, and a sampling
//helper would move one path's form onto the other's. The drift terms stay behind AutoMaskCompute.

//The RGB step in whole levels: the deadband the verdict reads, and the floor the auto-step walks from.
float AutoMaskDeadband()
{
#if SOPT_AutoMask_8 >= 1
	precise float __sopt_p8_1 = AutoMaskEps + 12582912.0 - 12582912.0 + saturate((AutoMaskEps - (AutoMaskEps + 12582912.0 - 12582912.0)) * 1e+38);
	return __sopt_p8_1; // sopt: bit-exact, cost 27 -> 21, performance mode 0 -> 0
#else
	return max(ceil(AutoMaskEps), 1.0);
#endif
}

//The premise: whether the share last frame's reduce published clears the setting.
bool AutoMaskDrawn(float share)
{
	return share * 100.0 > AutoMaskMotion;
}

//Pinned-colour count over the sampled pair: a colour held at 0 or 255 shows no difference, but that is
//saturation, not stillness, so it voids the still verdict. `all` keeps each term scalar, avoiding the
//X3206 truncation warning fxc emits for a vector form.
int AutoMaskClipped(float3 now, float3 before)
{
	return all(now == 0.0.xxx) + all(now == 1.0.xxx)
	     + all(before == 0.0.xxx) + all(before == 1.0.xxx);
}

#if AutoMaskDepthMotion == 1
//The premise's other witness: whether the surface behind the pixel moved toward or away from the view.
//Linearized depth is a distance divided by the far plane, so multiplying the change by that plane gives
//metres -- the same at any range, where a share of the distance vanishes behind the far field's
//quantisation. Footed at half.
float AutoMaskDepthMoved(float now, float before, float metres)
{
	float moved = abs(now - before) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE;
	return smoothstep(metres * 0.5, metres, moved);
}

//Camera-space position of a pixel from its depth and screen offset, so a surface's orientation can be
//read. Depth is a distance along the view axis, not along the ray, so the ray is scaled to unit length
//before the depth is applied.
float3 AutoMaskCamPos(float2 offset, float2 halfAngle, float depth)
{
	float3 ray = float3(offset * halfAngle, 1.0);
	return depth * ray / length(ray);
}

//Whether the surface here can never show a depth change to a walking camera, so its stillness is not
//evidence the world stopped and it is left out of the depth share. A normal across the walk covers the
//floor, ceiling and a wall walked alongside; the wall ahead points down the walk and stays in. A
//vertical normal holds that even when the camera is pitched.
bool AutoMaskDepthInvariant(float3 p, float3 px, float3 py)
{
	float3 n = abs(normalize(cross(px - p, py - p)));
	return n.z < AUTOMASK_DEPTH_ALIGNED || n.y > AUTOMASK_DEPTH_UPRIGHT;
}
#endif

//The sliders speak in frames; confidence is measured against the 0.5 verdict step, so a frame of credit
//is that step over the frame count -- 0.504, a hair above the exact share for half precision.
float AutoMaskRate(float frames)
{
#if SOPT_AutoMask_61 >= 1
	return 0.504 * rcp(frames); // sopt: within budget, faster on other GPUs (same on the chosen one), cost 27 -> 27
#else
	return 0.504 / max(frames, 1.0);
#endif
}

//One frame of the accumulator: the hold pays half a frame back while the pixel is still, the drawn
//world turns stillness into interface, a bridge absorbs brief animation, and past that the debt is
//banked, one frame's cost a frame, floored at the move memory rather than snapped to it. The bridge
//fills whatever the premise says; the gain stays gated, so a stopped world cannot gain mask.
float2 AutoMaskDecay(float conf, float held, bool stable, bool drawn, float earn, float cost)
{
	if (stable){
#if SOPT_AutoMask_71 >= 1
		held = mad(-0.5, saturate(held + held), held); // sopt: bit-exact, faster on other GPUs (same on the chosen one), cost 8 -> 9
#else
		held = max(held - 0.5, 0.0);
#endif
		if (drawn){
			if (conf < 0.0){
				conf = min(0.0, conf + cost);
			} else {
				conf = min(1.0, conf + earn);
			}
		}
	} else if (held < AutoMaskForget){
		held += 1.0;
	} else {
		conf = conf - cost * (1.0 - stable);
		if (AutoMaskMoveMemory > 0.0){
			//Floored, not snapped: the memory is how deep a *sustained* move banks, and a lone blip
			//that snapped to it banked the whole memory for a single frame, pinning every dithered
			//pixel below the claim line that retention needs.
			conf = max(conf, -cost * AutoMaskMoveMemory * (1.0 - stable));
		}
	}
	return float2(conf, held);
}
