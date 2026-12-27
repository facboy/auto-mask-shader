# sopt: faster forms found

Every faster form sopt-fx found, next to the original. Inputs are as the shader reads them; their ranges are
what sopt-fx knew. Before a form goes into SweetOpt's rewrite library (library/rewrites.txt), generalize it
and check it there with `sopt --check-library`.

## ReShade.fxh:105 (GetLinearizedDepth): cost 36 → 13, within budget, more accurate

```hlsl
(exp(depth * log(1.01)) - 1.0) / 0.01
```

→

```hlsl
mad(depth, 0.990099 + depth * 0.009950321, depth) * 0.49998704
```

| input | type | range |
|---|---|---|
| `depth` | float | [0, 1] |

DXBC 6 → 5 · max abs error 1.88e-05 · vs exact 8.68e-07 (original 1.81e-05)

## AutoMask.fx:564 (CS_Accum): cost 81 → 12, bit-exact

```hlsl
round(now * 255.0)
```

→

```hlsl
now * 255.0
```

| input | type | range |
|---|---|---|
| `now` | float3 | [0, 1] |

DXBC 5 → 4 · max abs error 0 · vs exact 0 (original 0)

## AutoMask.fx:576-578 (CS_Accum): cost 38 → 30, bit-exact

```hlsl
max((abs(now - drift) * 255.0).x, max((abs(now - drift) * 255.0).y, (abs(now - drift) * 255.0).z))
```

→

```hlsl
255.0 * max(abs(now - drift).x, max(abs(now - drift).y, abs(now - drift).z))
```

| input | type | range |
|---|---|---|
| `now` | float3 | [0, 1] |
| `drift` | float3 | [-0.063, 1.063] |

DXBC 8 → 8 · max abs error 0

## AutoMask.fx:582 (CS_Accum): cost 27 → 23, bit-exact

```hlsl
max(ceil(AutoMaskEps), 1.0)
```

→

```hlsl
ceil(AutoMaskEps)
```

| input | type | range |
|---|---|---|
| `AutoMaskEps` | float | [1, 8] |

DXBC 4 → 3 · max abs error 0

## AutoMask.fx:585 (CS_Accum): cost 8 → 4, bit-exact

```hlsl
clamp(tex2Dfetch(AutoStep, int2(0, 0)).x, 1.0, 8.0)
```

→

```hlsl
max(tex2Dfetch(AutoStep, int2(0, 0)).x, 1.0)
```

| input | type | range |
|---|---|---|
| `tex2Dfetch(AutoStep, int2(0, 0)).x` | float | [0, 8] |

DXBC 4 → 3 · max abs error 0

## AutoMask.fx:597 (CS_Accum): cost 48 → 40, bit-exact

```hlsl
AutoMaskDepthUpscale == 1u ? 1.0 : (AutoMaskDepthUpscale == 2u ? 0.77 : (AutoMaskDepthUpscale == 3u ? 0.6666667 : (AutoMaskDepthUpscale == 4u ? 0.58 : (AutoMaskDepthUpscale == 5u ? 0.5 : (AutoMaskDepthUpscale == 6u ? 0.33333334 : 1.0)))))
```

→

```hlsl
AutoMaskDepthUpscale == 2u ? 0.77 : (AutoMaskDepthUpscale == 3u ? 0.6666667 : (AutoMaskDepthUpscale == 4u ? 0.58 : (AutoMaskDepthUpscale == 5u ? 0.5 : (AutoMaskDepthUpscale == 6u ? 0.33333334 : 1.0))))
```

| input | type | range |
|---|---|---|
| `AutoMaskDepthUpscale` | uint | [0, 6] |

DXBC 16 → 14 · max abs error 0

## AutoMask.fx:615 (CS_Accum): cost 68 → 65, within budget

```hlsl
smoothstep(AutoMaskDepthEps * 0.5, AutoMaskDepthEps, max(max(depthMin - depthNow, depthNow - depthMax), 0.0) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE)
```

→

```hlsl
smoothstep(AutoMaskDepthEps * 0.5, AutoMaskDepthEps, saturate(max(depthMin - depthNow, depthNow - depthMax)) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE)
```

| input | type | range |
|---|---|---|
| `AutoMaskDepthEps` | float | [0.00100000005, 2] |
| `depthMin` | float | [0, 1] |
| `depthNow` | float | [0, 1] |
| `depthMax` | float | [0, 1] |
| `RESHADE_DEPTH_LINEARIZATION_FAR_PLANE` | float | [0, 2000] |

DXBC 12 → 11 · max abs error 0

## AutoMask.fx:631 (CS_Accum): cost 108 → 100, within budget

```hlsl
max(max(smoothstep(deadband - 1.0, deadband + 2.0, maxDiff), smoothstep(deadband, deadband * 2.0, maxDrift)), motion)
```

→

```hlsl
max(max(smoothstep(deadband - 1.0, deadband + 2.0, maxDiff), saturate((maxDrift - deadband) / deadband) * (saturate((maxDrift - deadband) / deadband) * mad(saturate((maxDrift - deadband) / deadband), -2.0, 3.0))), motion)
```

| input | type | range |
|---|---|---|
| `deadband` | float | [1, 8] |
| `maxDiff` | float | [0, 255] |
| `maxDrift` | float | [0, 271.065] |
| `motion` | float | [0, 1] |

DXBC 16 → 15 · max abs error 0 · vs exact 2.33e-07 (original 2.33e-07)

## AutoMask.fx:644 (CS_Accum): cost 70 → 71, within budget, faster on other GPUs (same on the chosen one)

```hlsl
maxDiff < max(deadband, 8.0) ? lerp(now, drift, 1.0 - 1.0 / horizon) : now
```

→

```hlsl
maxDiff < max(deadband, 8.0) ? mad(1.0 - 1.0 / horizon, drift, mad(now, -(1.0 - 1.0 / horizon), now)) : now
```

| input | type | range |
|---|---|---|
| `maxDiff` | float | [0, 255] |
| `deadband` | float | [1, 8] |
| `now` | float3 | [0, 1] |
| `drift` | float3 | [-0.063, 1.063] |
| `horizon` | float | [1, 600] |

DXBC 13 → 13 · max abs error 1.27e-07 · vs exact 1.47e-07 (original 1.3e-07)

## AutoMask.fx:651 (CS_Accum): cost 27 → 27, within budget, faster on other GPUs (same on the chosen one)

```hlsl
0.504 / max(AutoMaskRise, 1.0)
```

→

```hlsl
0.504 * rcp(AutoMaskRise)
```

| input | type | range |
|---|---|---|
| `AutoMaskRise` | float | [1, 600] |

DXBC 4 → 4 · max abs error 2.98e-08 · vs exact 5.96e-08 (original 5.96e-08) · proven (V3)

## AutoMask.fx:652 (CS_Accum): cost 27 → 27, within budget, faster on other GPUs (same on the chosen one)

```hlsl
0.504 / max(AutoMaskFall, 1.0)
```

→

```hlsl
0.504 * rcp(AutoMaskFall)
```

| input | type | range |
|---|---|---|
| `AutoMaskFall` | float | [1, 60] |

DXBC 4 → 4 · max abs error 5.96e-08 · vs exact 6.92e-08 (original 6.92e-08) · proven (V3)

## AutoMask.fx:745 (CS_Accum): cost 14 → 10, bit-exact

```hlsl
float4(clamp(conf, -cost * AutoMaskMoveMemory, 1.0), held, motion, 1.0)
```

→

```hlsl
float4(max(conf, -cost * AutoMaskMoveMemory), held, motion, 1.0)
```

| input | type | range |
|---|---|---|
| `conf` | float | [-1211, 1] |
| `cost` | float | [0.000840000014, 0.504000008] |
| `AutoMaskMoveMemory` | float | [0, 600] |
| `held` | float | [0, 1201] |
| `motion` | float | [0, 1] |

DXBC 9 → 8 · max abs error 0 · vs exact 1.52e-05 (original 1.52e-05)

## AutoMask.fx:1044 (PS_DilateH): cost 27 → 25, bit-exact

```hlsl
floor(AutoMaskDilate + 0.5)
```

→

```hlsl
float(uint(AutoMaskDilate + 0.5))
```

| input | type | range |
|---|---|---|
| `AutoMaskDilate` | float | [0, 3] |

DXBC 4 → 5 · max abs error 0

## AutoMask.fx:1046 (PS_DilateH): cost 39 → 31, bit-exact

```hlsl
0.0 != float(AutoMaskIsolated) ? max(floor(AutoMaskIsolation + 0.5), 1.0) : 0.0
```

→

```hlsl
floor(max(float(AutoMaskIsolated), mad(float(AutoMaskIsolated), AutoMaskIsolation, 0.5)))
```

| input | type | range |
|---|---|---|
| `float(AutoMaskIsolated)` | float | [0, 1] |
| `AutoMaskIsolation` | float | [0, 3] |

DXBC 7 → 5 · max abs error 0

## AutoMask.fx:1061 (PS_DilateH): cost 3 → 0, bit-exact

```hlsl
0.0 != float(AutoMaskContour) ? 1.0 : 0.0
```

→

```hlsl
float(AutoMaskContour)
```

| input | type | range |
|---|---|---|
| `float(AutoMaskContour)` | float | [0, 1] |

DXBC 4 → 3 · max abs error 0 · vs exact 0 (original 0)

## AutoMask.fx:1071 (PS_DilateH): cost 15 → 8, bit-exact

```hlsl
min(max(r, max(reach, 0.0 != float(AutoMaskEstablished) ? 1.0 : 0.0)), 3.0)
```

→

```hlsl
max(reach, max(r, float(AutoMaskEstablished)))
```

| input | type | range |
|---|---|---|
| `r` | float | [0, 3] |
| `reach` | float | [0, 3] |
| `float(AutoMaskEstablished)` | float | [0, 1] |

DXBC 7 → 4 · max abs error 0

## AutoMask.fx:1095 (PS_DilateH): cost 8 → 8, bit-exact, faster on other GPUs (same on the chosen one)

```hlsl
max(AutoMaskEdgeKeep(tapLuma, lumaCentre, true), contourLift * verdict)
```

→

```hlsl
max(AutoMaskEdgeKeep(tapLuma, lumaCentre, true), min(contourLift, verdict))
```

| input | type | range |
|---|---|---|
| `AutoMaskEdgeKeep(tapLuma, lumaCentre, true)` | float | [0, 1] |
| `contourLift` | float | [0, 1] |
| `verdict` | float | [0, 1] |

DXBC 4 → 4 · max abs error 0 · vs exact 0 (original 0)

## AutoMask.fx:1241 (PS_DilateV): cost 8 → 4, bit-exact

```hlsl
min(max(r, reach), 3.0)
```

→

```hlsl
max(r, reach)
```

| input | type | range |
|---|---|---|
| `r` | float | [0, 3] |
| `reach` | float | [0, 3] |

DXBC 4 → 3 · max abs error 0

## AutoMask.fx:1499 (PS_Restore): cost 28 → 29, within budget, faster on other GPUs (same on the chosen one)

```hlsl
lerp(color, mark, tint * 0.7)
```

→

```hlsl
mad(mark, tint * 0.7, mad(color, -(tint * 0.7), color))
```

| input | type | range |
|---|---|---|
| `color` | float3 | [0, 1] |
| `mark` | float3 | [0, 1] |
| `tint` | float | [0, 1] |

DXBC 8 → 9 · max abs error 1.19e-07 · vs exact 9.05e-08 (original 1.01e-07)

## AutoMask.fx:1515 (PS_Restore): cost 242 → 241, within budget

```hlsl
saturate(((dot(px - p, px - p) <= 1e-20 || dot(py - p, py - p) <= 1e-20) ? 0.0 : (dot(((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx, ((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx) > 1e-12 ? abs((((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx) * rsqrt(dot(((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx, ((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx))) : 0.0)).y)
```

→

```hlsl
((dot(px - p, px - p) <= 1e-20 || dot(py - p, py - p) <= 1e-20) ? 0.0 : (dot(((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx, ((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx) > 1e-12 ? abs((((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx) * rsqrt(dot(((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx, ((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx))) : 0.0)).y
```

| input | type | range |
|---|---|---|
| `px` | float3 | [-1, 1] |
| `p` | float3 | [-1, 1] |
| `py` | float3 | [-1, 1] |

DXBC 27 → 26 · max abs error 1.19e-07 · vs exact 6.79e-06 (original 6.79e-06)

## AutoMask.fx:1538 (PS_Restore): cost 19 → 8, bit-exact

```hlsl
cellMin - float2(2.0 * cellSize.x, 2.0 * cellSize.y)
```

→

```hlsl
mad(cellSize, -2.0, cellMin)
```

| input | type | range |
|---|---|---|
| `cellMin` | float2 | [0.940740744, 0.990625001] |
| `cellSize` | float2 | [0.00937499944, 0.0592592557] |

DXBC 4 → 4 · max abs error 0

## AutoMask.fxh:51 (AutoMaskDepthMoved): cost 20 → 17, bit-exact

```hlsl
max(max(beforeMin - now, now - beforeMax), 0.0) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE
```

→

```hlsl
RESHADE_DEPTH_LINEARIZATION_FAR_PLANE * saturate(max(beforeMin - now, now - beforeMax))
```

| input | type | range |
|---|---|---|
| `beforeMin` | float | [0, 1] |
| `now` | float | [0, 1] |
| `beforeMax` | float | [0, 1] |
| `RESHADE_DEPTH_LINEARIZATION_FAR_PLANE` | float | [0, 2000] |

DXBC 6 → 5 · max abs error 0 · vs exact 0.000119 (original 0.000119)

## AutoMask.fxh:51-52 (AutoMaskDepthMoved): cost 68 → 61, within budget

```hlsl
smoothstep(metres * 0.5, metres, max(max(beforeMin - now, now - beforeMax), 0.0) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE)
```

→

```hlsl
saturate((mad(metres, -0.5, saturate(max(beforeMin - now, now - beforeMax)) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE) + mad(metres, -0.5, saturate(max(beforeMin - now, now - beforeMax)) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE)) / metres) * (saturate((mad(metres, -0.5, saturate(max(beforeMin - now, now - beforeMax)) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE) + mad(metres, -0.5, saturate(max(beforeMin - now, now - beforeMax)) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE)) / metres) * mad(saturate((mad(metres, -0.5, saturate(max(beforeMin - now, now - beforeMax)) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE) + mad(metres, -0.5, saturate(max(beforeMin - now, now - beforeMax)) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE)) / metres), -2.0, 3.0))
```

| input | type | range |
|---|---|---|
| `metres` | float | [0.00100000005, 2] |
| `beforeMin` | float | [0, 1] |
| `now` | float | [0, 1] |
| `beforeMax` | float | [0, 1] |
| `RESHADE_DEPTH_LINEARIZATION_FAR_PLANE` | float | [0, 2000] |

DXBC 12 → 11 · max abs error 0 · vs exact 2.69e-07 (original 2.69e-07)

## AutoMask.fxh:51-52 (AutoMaskDepthMoved): cost 68 → 62, within budget

```hlsl
smoothstep(metres * 0.5, metres, max(max(beforeMin - now, now - beforeMax), 0.0) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE)
```

→

```hlsl
saturate((saturate(max(beforeMin - now, now - beforeMax)) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE - metres * 0.5) / (metres - metres * 0.5)) * (saturate((saturate(max(beforeMin - now, now - beforeMax)) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE - metres * 0.5) / (metres - metres * 0.5)) * mad(saturate((saturate(max(beforeMin - now, now - beforeMax)) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE - metres * 0.5) / (metres - metres * 0.5)), -2.0, 3.0))
```

| input | type | range |
|---|---|---|
| `metres` | float | [0.00100000005, 2] |
| `beforeMin` | float | [0, 1] |
| `now` | float | [0, 1] |
| `beforeMax` | float | [0, 1] |
| `RESHADE_DEPTH_LINEARIZATION_FAR_PLANE` | float | [0, 2000] |

DXBC 12 → 10 · max abs error 2.38e-07 · vs exact 2.19e-07 (original 2.69e-07)

## AutoMask.fxh:52 (AutoMaskDepthMoved): cost 48 → 44, within budget

```hlsl
smoothstep(metres * 0.5, metres, moved)
```

→

```hlsl
saturate((mad(metres, -0.5, moved) + mad(metres, -0.5, moved)) / metres) * (saturate((mad(metres, -0.5, moved) + mad(metres, -0.5, moved)) / metres) * mad(saturate((mad(metres, -0.5, moved) + mad(metres, -0.5, moved)) / metres), -2.0, 3.0))
```

| input | type | range |
|---|---|---|
| `metres` | float | [0.00100000005, 2] |
| `moved` | float | [0, 10000] |

DXBC 9 → 8 · max abs error 0 · vs exact 1.78e-07 (original 1.78e-07)

## AutoMask.fxh:85 (AutoMaskDepthInvariant): cost 240 → 217, within budget

```hlsl
(dot(px - p, px - p) <= 1e-20 || dot(py - p, py - p) <= 1e-20) ? 0.0 : (dot(((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx, ((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx) > 1e-12 ? abs((((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx) * rsqrt(dot(((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx, ((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx))) : 0.0)
```

→

```hlsl
dot(((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx, ((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx) > 1e-12 ? abs((((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx) * rsqrt(dot(((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx, ((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx))) : 0.0
```

| input | type | range |
|---|---|---|
| `px` | float3 | [-1, 1] |
| `p` | float3 | [-1, 1] |
| `py` | float3 | [-1, 1] |

DXBC 27 → 23 · max abs error 0

## AutoMask.fxh:96 (AutoMaskRate): cost 27 → 27, within budget, faster on other GPUs (same on the chosen one)

```hlsl
0.504 / max(frames, 1.0)
```

→

```hlsl
0.504 * rcp(frames)
```

| input | type | range |
|---|---|---|
| `frames` | float | [1, 600] |

DXBC 4 → 4 · max abs error 2.98e-08 · vs exact 5.96e-08 (original 5.96e-08) · proven (V3)

## AutoMask.fxh:106 (AutoMaskDecay): cost 8 → 9, bit-exact, faster on other GPUs (same on the chosen one)

```hlsl
max(held - 0.5, 0.0)
```

→

```hlsl
mad(-0.5, saturate(held + held), held)
```

| input | type | range |
|---|---|---|
| `held` | float | [0, 1201] |

DXBC 4 → 4 · max abs error 0

## AutoMask.fxh:117 (AutoMaskDecay): cost 9 → 8, within budget, faster on other GPUs (same on the chosen one)

```hlsl
conf - cost * (1.0 - float(stable))
```

→

```hlsl
mad(cost, float(stable) - 1.0, conf)
```

| input | type | range |
|---|---|---|
| `conf` | float | [-1211, 1] |
| `cost` | float | [0.000840000014, 0.504000008] |
| `float(stable)` | float | [0, 1] |

DXBC 4 → 4 · max abs error 0.000122 · vs exact 6.1e-05 (original 6.1e-05)
