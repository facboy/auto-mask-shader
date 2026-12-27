//Shared verdict arithmetic, written once for both accumulators: the helpers take what they need already
//sampled, because the pixel path reads with tex2D and the compute path with tex2Dlod, and a sampling
//helper would move one path's form onto the other's. The drift terms stay behind AutoMaskCompute.

//The RGB step in whole levels: the deadband the verdict reads, and the floor the auto-step walks from.
float AutoMaskDeadband()
{
	return max(ceil(AutoMaskEps), 1.0);
}

//The premise: whether the share last frame's reduce published clears the setting.
bool AutoMaskDrawn(float share)
{
	return share * 100.0 > AutoMaskMotion;
}

//Pinned-colour count over the sampled pair, with each rail gated by AutoMaskClipBlack/AutoMaskClipWhite.
//`all` keeps each term scalar, avoiding the X3206 truncation warning fxc emits for a vector form.
int AutoMaskClipped(float3 now, float3 before)
{
	int c = 0;
	if (AutoMaskClipBlack)
		c += all(now == 0.0.xxx) + all(before == 0.0.xxx);
	if (AutoMaskClipWhite)
		c += all(now == 1.0.xxx) + all(before == 1.0.xxx);
	return c;
}

#if AutoMaskDepthMotion == 1
//Render scale for AutoMaskDepthUpscale; index 0 (Auto) reads _MARTYSMODS_TAAU_SCALE when defined.
float AutoMaskDepthScale()
{
	if (AutoMaskDepthUpscale == 1) return 1.0;
	if (AutoMaskDepthUpscale == 2) return 0.77;
	if (AutoMaskDepthUpscale == 3) return 0.66666666;
	if (AutoMaskDepthUpscale == 4) return 0.58;
	if (AutoMaskDepthUpscale == 5) return 0.50;
	if (AutoMaskDepthUpscale == 6) return 0.33333333;
	#ifdef _MARTYSMODS_TAAU_SCALE
		float scale = float(_MARTYSMODS_TAAU_SCALE);
		return (scale > 0.0 && scale < 0.999) ? scale : 1.0;
	#else
		return 1.0;
	#endif
}

//The premise's other witness: whether the surface behind the pixel moved past last frame's local
//depth range [beforeMin, beforeMax]. Linearized depth times the far plane gives metres, footed at half.
float AutoMaskDepthMoved(float now, float beforeMin, float beforeMax, float metres)
{
	float moved = max(max(beforeMin - now, now - beforeMax), 0.0) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE;
	return smoothstep(metres * 0.5, metres, moved);
}

//Camera-space position of a pixel from its depth and screen offset, so a surface's orientation can be
//read. Depth is a distance along the view axis, not along the ray, so the ray is scaled to unit length
//before the depth is applied.
float3 AutoMaskCamPos(float2 offset, float2 halfAngle, float depth)
{
	float3 ray = float3(offset * halfAngle, 1.0);
	return depth * ray * rsqrt(dot(ray, ray));
}

//Absolute unit normal from three camera-space taps; normalizes the tangents before crossing so the
//cross-product length stays O(1) at any depth and resolution.
float3 AutoMaskDepthNormal(float3 p, float3 px, float3 py)
{
	float3 a = px - p;
	float3 b = py - p;
	float la = dot(a, a);
	float lb = dot(b, b);
	if (la <= 1e-20 || lb <= 1e-20)
		return 0.0.xxx;
	float3 cr = cross(a * rsqrt(la), b * rsqrt(lb));
	float lenSq = dot(cr, cr);
	return lenSq > 1e-12 ? abs(cr * rsqrt(lenSq)) : 0.0.xxx;
}

//Whether the surface here can never show a depth change to a walking camera, so its stillness is not
//evidence the world stopped and it is left out of the depth share. A normal across the walk covers the
//floor, ceiling and a wall walked alongside; the wall ahead points down the walk and stays in. A
//vertical normal holds that even when the camera is pitched.
bool AutoMaskDepthInvariant(float3 p, float3 px, float3 py)
{
	float3 n = AutoMaskDepthNormal(p, px, py);
	if (dot(n, n) < 0.5)
		return false;
	return n.z < AUTOMASK_DEPTH_ALIGNED || n.y > AUTOMASK_DEPTH_UPRIGHT;
}
#endif

//The sliders speak in frames; confidence is measured against the 0.5 verdict step, so a frame of credit
//is that step over the frame count -- 0.504, a hair above the exact share for half precision.
float AutoMaskRate(float frames)
{
	return 0.504 / max(frames, 1.0);
}

//One frame of the accumulator: the hold pays half a frame back while the pixel is still, the drawn
//world turns stillness into interface, a bridge absorbs brief animation, and past that the debt is
//banked, one frame's cost a frame, floored at the move memory rather than snapped to it. The bridge
//fills whatever the premise says; the gain stays gated, so a stopped world cannot gain mask.
float2 AutoMaskDecay(float conf, float held, bool stable, bool drawn, float earn, float cost)
{
	if (stable){
		held = max(held - 0.5, 0.0);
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
