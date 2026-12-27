# sopt report

- Effects: 1 parsed, 0 failed
- Regions searched: 127, with cheaper variants: 39
- Cost model: nvidia-blackwell
- Variant effects re-parsed: 21, failed: 0
- Time: 1922.4 s

Costs are the static cost model's (quarter-VALU units for rdna3); amd / nv are measured instructions (fxstat + RGA, ptxas + nvdisasm), with the change against the original (row 0); amd vgpr / nv regs: registers of the measured shader (whole-shader counts with the test scaffolding, so only the change against row 0 matters: more registers can mean fewer waves in flight). Classes: bit-exact; 8-bit identical; within budget; too exact (outside the budget only where at least as close to exact math as the original); less accurate (listed for you to judge by its error); "more accurate": at most a quarter of the original's error against exact math, "(not faster)": kept for its accuracy at up to one instruction more. spirv / dxbc (--backends): instructions after the compilers' optimizers (SPIR-V: fxstat's spirv-opt passes; DXBC: Microsoft's fxc -O3, what DX9-DX11 games get), "same" = identical code to the original's there, i.e. the compiler already does it on that backend. "vs exact" is the max error against exact math. "auto" marks what SOPT_AUTO = 1 selects on that vendor. Ranges marked *assumed* are defaults, not facts: check them before using a variant.

Scheduling (regions with uniforms or texture fetches): "perf. mode" is the cost with ReShade's performance mode on (uniforms are constants there); tail: the cost of the work that waits for the last texture fetch (shorter lets the GPU do more while the samples arrive). "faster in performance mode" / "better scheduling" variants are not faster otherwise (at most one instruction slower where measured); like the other "(not faster)" ones, SOPT_AUTO never picks them.

## Classical rewrites

Source changes before the superoptimizer, each under its own switch (0 = original, 1 = rewritten; SOPT_GROUP sets it like the variants). amd: the effect's pixel / compute shaders measured (RGA) with the switch off and on, scratch: spilled registers in memory, reads: texture / memory reads.

| switch | where | rewrite | amd | scratch | reads | amd, performance mode |
|---|---|---|---|---|---|---|
| `SOPT_AutoMask_V1033` | AutoMask.fx:1033 (PS_DilateH) | pixel shader math to the vertex shader sopt_VS_PS_DilateH (2 flat (uniforms only); calls F__PostProcessVS of ReShade.fxh:119) | - | - | - | - |
| `SOPT_AutoMask_V1214` | AutoMask.fx:1214 (PS_DilateV) | pixel shader math to the vertex shader sopt_VS_PS_DilateV (2 flat (uniforms only); calls F__PostProcessVS of ReShade.fxh:119) | - | - | - | - |

## Regions with variants

### `SOPT_ReShade_105` — ReShade.fxh:105 (GetLinearizedDepth)

```hlsl
		depth = (exp(depth * log(C + 1.0)) - 1.0) / C;
```

Applies only while `(RESHADE_DEPTH_INPUT_IS_LOGARITHMIC)` (preprocessor).

Inputs:
- `depth` in [0, 1] — likely: name looks like depth

Budget: rel 1e-06 (intermediate value). Original cost 36. Original's max error vs exact math: 1.81e-05.

| # | code | cost | dxbc | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|---|
| 0 | `(exp(depth * log(1.01)) - 1.0) / 0.01` | 36 | 6 | original | 0 | 1.81e-05 | |
| 1 | `mad(depth, 0.990099 + depth * 0.009950321, depth) * 0.49998704` | 13 (-64%) | 5 (-17%) | within budget, more accurate | 1.88e-05 | 8.68e-07 | sampled, proven on 55.98% |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 32 | 32 | 23 | 41 | 39 | 18 | 22 | 22 | 22 | 24 | 24 | 36 | 36 | 36 | 20 | 19 | 26 | 23 | 25 | |
| 1 | **-62%** | **-62%** | **-48%** | **-71%** | **-69%** | **-56%** | **-45%** | **-45%** | **-45%** | **-50%** | **-50%** | **-67%** | **-67%** | **-67%** | **-50%** | **-37%** | **-54%** | **-48%** | **-52%** | -62.1% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_ReShade_108_111` — ReShade.fxh:108-111 (GetLinearizedDepth)

```hlsl
		depth = 1.0 - depth;
		depth /= RESHADE_DEPTH_LINEARIZATION_FAR_PLANE - depth * (RESHADE_DEPTH_LINEARIZATION_FAR_PLANE - N);
```

Applies only while `(RESHADE_DEPTH_INPUT_IS_REVERSED)` (preprocessor).

Inputs:
- `depth` in [0, 1] — likely: name looks like depth
- `RESHADE_DEPTH_LINEARIZATION_FAR_PLANE` in [0, 2000] — likely: preprocessor definition, twice its value

Budget: rel 1e-06 (intermediate value). Original cost 32. Original's max error vs exact math: 9.19e-05.

| # | code | cost | dxbc | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|---|
| 0 | `(1.0 - depth) / (RESHADE_DEPTH_LINEARIZATION_FAR_PLANE - (1.0 - depth) * (RESHADE_DEPTH_LINEARIZATION_FAR_PLANE - 1.0))` | 32 | 5 | original | 0 | 9.19e-05 | |
| 1 | `(1.0 - depth) / mad(depth, RESHADE_DEPTH_LINEARIZATION_FAR_PLANE, 1.0 - depth)` | 31 (-3%) | 5 | within budget, more accurate (not faster) | 9.19e-05 | 1.8e-07 | sampled |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 24 | 24 | 19 | 36 | 35 | 16 | 18 | 18 | 18 | 20 | 20 | 32 | 32 | 31 | 17 | 12 | 20 | 19 | 20 | |
| 1 | = | = | = | = | = | +12% | = | = | = | = | = | = | = | = | +6% | = | = | = | = | +0.0% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_564` — AutoMask.fx:564 (CS_Accum)

```hlsl
		float3 nowLevels = round(now * 255.0);
```

Inputs:
- `now` in [0, 1] grid 255 — BackBuffer (8-bit SDR assumed)

Budget: rel 1e-06 (intermediate value). Original cost 81. Original's max error vs exact math: 0.

| # | code | cost | dxbc | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|---|
| 0 | `round(now * 255.0)` | 81 | 5 | original | 0 | 0 | |
| 1 | `now * 255.0` | 12 (-85%) | 4 (-20%) | bit-exact; only where `BUFFER_COLOR_BIT_DEPTH == 8 && BUFFER_COLOR_SPACE <= 1` | 0 | 0 | all points |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 24 | 24 | 24 | 36 | 36 | 21 | 42 | 42 | 42 | 48 | 48 | 84 | 84 | 81 | 18 | 24 | 24 | 24 | 24 | |
| 1 | **-50%** | **-50%** | **-50%** | **-67%** | **-67%** | **-71%** | **-71%** | **-71%** | **-71%** | **-75%** | **-75%** | **-86%** | **-86%** | **-85%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | -78.6% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_576_578` — AutoMask.fx:576-578 (CS_Accum)

```hlsl
		float3 driftDiff = abs(now - drift) * 255.0;
		float maxDrift = max(driftDiff.r, max(driftDiff.g, driftDiff.b));
```

Inputs:
- `now` in [0, 1] — derived
- `drift` in [-0.063, 1.063] — user (facts file)

Budget: exact (used in a comparison). Original cost 38.

| # | code | cost | dxbc | class | max abs err | verified |
|---|---|---|---|---|---|---|
| 0 | `max((abs(now - drift) * 255.0).x, max((abs(now - drift) * 255.0).y, (abs(now - drift) * 255.0).z))` | 38 | 8 | original | 0 | |
| 1 | `255.0 * max(abs(now - drift).x, max(abs(now - drift).y, abs(now - drift).z))` | 30 (-21%) | 8 | bit-exact | 0 | sampled |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 28 | 28 | 28 | 32 | 32 | 22 | 34 | 34 | 38 | 28 | 28 | 34 | 34 | 32 | 24 | 38 | 32 | 32 | 32 | |
| 1 | **-29%** | **-29%** | **-29%** | **-25%** | **-25%** | **-18%** | **-24%** | **-24%** | **-21%** | **-29%** | **-29%** | **-24%** | **-24%** | **-25%** | **-25%** | **-21%** | **-25%** | **-25%** | **-25%** | -24.8% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_582` — AutoMask.fx:582 (CS_Accum)

```hlsl
		float deadband = AutoMaskDeadband();
```

Inputs:
- `AutoMaskEps` in [1, 8] — ui_min/ui_max

Budget: exact (used in a comparison). Original cost 27.

| # | code | cost | perf. mode | tail | dxbc | class | max abs err | verified |
|---|---|---|---|---|---|---|---|---|
| 0 | `max(ceil(AutoMaskEps), 1.0)` | 27 | 0 | 0 | 4 | original | 0 | |
| 1 | `ceil(AutoMaskEps)` | 23 (-15%) | 0 | 0 | 3 (-25%) | bit-exact | 0 | sampled |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 8 | 8 | 8 | 13 | 13 | 10 | 15 | 15 | 17 | 14 | 14 | 29 | 29 | 27 | 6 | 11 | 8 | 8 | 8 | |
| 1 | **-50%** | **-50%** | **-50%** | **-38%** | **-38%** | **-50%** | **-33%** | **-33%** | **-41%** | **-14%** | **-14%** | **-17%** | **-17%** | **-15%** | **-50%** | **-64%** | **-50%** | **-50%** | **-50%** | -22.6% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_585` — AutoMask.fx:585 (CS_Accum)

```hlsl
			deadband = clamp(tex2Dfetch(AutoStep, int2(0, 0)).r, 1.0, 8.0);
```

Inputs:
- `tex2Dfetch(AutoStep, int2(0, 0)).x` in [0, 8] — user (facts file)

Budget: exact (used in a comparison). Original cost 8.

| # | code | cost | perf. mode | tail | dxbc | class | max abs err | verified |
|---|---|---|---|---|---|---|---|---|
| 0 | `clamp(tex2Dfetch(AutoStep, int2(0, 0)).x, 1.0, 8.0)` | 8 | 8 | 8 | 4 | original | 0 | |
| 1 | `max(tex2Dfetch(AutoStep, int2(0, 0)).x, 1.0)` | 4 (-50%) | 4 (-50%) | 4 (-50%) | 3 (-25%) | bit-exact | 0 | sampled |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 8 | 8 | 8 | 8 | 8 | 13 | 12 | 12 | 14 | 4 | 4 | 10 | 10 | 8 | 5 | 12 | 8 | 8 | 8 | |
| 1 | **-50%** | **-50%** | **-50%** | **-38%** | **-38%** | **-62%** | **-58%** | **-58%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-40%** | **-42%** | **-50%** | **-50%** | **-50%** | -49.3% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_597` — AutoMask.fx:597 (CS_Accum)

```hlsl
				float depthScale = AutoMaskDepthScale();
```

Inputs:
- `AutoMaskDepthUpscale` in [0, 6] grid 6 — ui_items

Budget: exact (used in a comparison). Original cost 48.

| # | code | cost | perf. mode | tail | dxbc | class | max abs err | verified |
|---|---|---|---|---|---|---|---|---|
| 0 | `AutoMaskDepthUpscale == 1u ? 1.0 : (AutoMaskDepthUpscale == 2u ? 0.77 : (AutoMaskDepthUpscale == 3u ? 0.6666667 : (AutoMaskDepthUpscale == 4u ? 0.58 : (AutoMaskDepthUpscale == 5u ? 0.5 : (AutoMaskDepthUpscale == 6u ? 0.33333334 : 1.0)))))` | 48 | 0 | 0 | 16 | original | 0 | |
| 1 | `AutoMaskDepthUpscale == 2u ? 0.77 : (AutoMaskDepthUpscale == 3u ? 0.6666667 : (AutoMaskDepthUpscale == 4u ? 0.58 : (AutoMaskDepthUpscale == 5u ? 0.5 : (AutoMaskDepthUpscale == 6u ? 0.33333334 : 1.0))))` | 40 (-17%) | 0 | 0 | 14 (-12%) | bit-exact | 0 | all points |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 48 | 48 | 42 | 66 | 72 | 36 | 72 | 72 | 72 | 24 | 24 | 60 | 60 | 48 | 30 | 42 | 48 | 48 | 48 | |
| 1 | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | -16.7% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_615` — AutoMask.fx:615 (CS_Accum)

```hlsl
				motion = AutoMaskDepthMoved(depthNow, depthMin, depthMax, AutoMaskDepthEps);
```

Inputs:
- `AutoMaskDepthEps` in [0.001, 2] — ui_min/ui_max
- `depthMin` in [0, 1] — likely: name looks like depth
- `depthNow` in [0, 1] — likely: name looks like depth
- `depthMax` in [0, 1] — likely: name looks like depth
- `RESHADE_DEPTH_LINEARIZATION_FAR_PLANE` in [0, 2000] — likely: preprocessor definition, twice its value

Budget: exact (used in a comparison). Original cost 68.

| # | code | cost | perf. mode | tail | dxbc | class | max abs err | verified |
|---|---|---|---|---|---|---|---|---|
| 0 | `smoothstep(AutoMaskDepthEps * 0.5, AutoMaskDepthEps, max(max(depthMin - depthNow, depthNow - depthMax), 0.0) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE)` | 68 | 64 | 0 | 12 | original | 0 | |
| 1 | `smoothstep(AutoMaskDepthEps * 0.5, AutoMaskDepthEps, saturate(max(depthMin - depthNow, depthNow - depthMax)) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE)` | 65 (-4%) | 61 (-5%) | 0 | 11 (-8%) | within budget | 0 | sampled |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 57 | 57 | 52 | 73 | 72 | 43 | 57 | 57 | 61 | 53 | 53 | 71 | 71 | 68 | 46 | 55 | 57 | 56 | 57 | |
| 1 | = | = | = | = | = | **-12%** | **-9%** | **-9%** | **-11%** | **-4%** | **-4%** | **-7%** | **-7%** | **-6%** | **-7%** | **-13%** | **-7%** | **-7%** | **-7%** | -5.8% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_631` — AutoMask.fx:631 (CS_Accum)

```hlsl
				motion = max(max(smoothstep(deadband - 1.0, deadband + 2.0, maxDiff),
				                 smoothstep(deadband, deadband * AUTOMASK_DRIFT_LAG, maxDrift)),
				             motion);
```

Applies only while `(AutoMaskCompute == 1)` (preprocessor).

Inputs:
- `deadband` in [1, 8] — user (facts file)
- `maxDiff` in [0, 255] — derived
- `maxDrift` in [0, 271.065] — derived
- `motion` in [0, 1] — derived

Budget: rel 1e-06 (intermediate value). Original cost 108. Original's max error vs exact math: 2.33e-07.

| # | code | cost | dxbc | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|---|
| 0 | `max(max(smoothstep(deadband - 1.0, deadband + 2.0, maxDiff), smoothstep(deadband, deadband * 2.0, maxDrift)), motion)` | 108 | 16 | original | 0 | 2.33e-07 | |
| 1 | `max(max(smoothstep(deadband - 1.0, deadband + 2.0, maxDiff), saturate((maxDrift - deadband) / deadband) * (saturate((maxDrift - deadband) / deadband) * mad(saturate((maxDrift - deadband) / deadband), -2.0, 3.0))), motion)` | 100 (-7%) | 15 (-6%) | within budget | 0 | 2.33e-07 | sampled, proven on 98.42% |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 90 | 90 | 80 | 118 | 116 | 66 | 84 | 84 | 88 | 82 | 82 | 112 | 112 | 108 | 71 | 76 | 86 | 84 | 86 | |
| 1 | **-10%** | **-10%** | **-11%** | **-8%** | **-9%** | **-8%** | **-11%** | **-11%** | **-10%** | **-11%** | **-11%** | **-8%** | **-8%** | **-8%** | **-10%** | **-12%** | **-10%** | **-11%** | **-10%** | -8.9% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_644` — AutoMask.fx:644 (CS_Accum)

```hlsl
		float3 next = (maxDiff < max(deadband, 8.0)) ? lerp(now, drift, 1.0 - 1.0 / horizon) : now;
```

Inputs:
- `maxDiff` in [0, 255] — derived
- `deadband` in [1, 8] — user (facts file)
- `now` in [0, 1] — derived
- `drift` in [-0.063, 1.063] — user (facts file)
- `horizon` in [1, 600] — derived

Budget: rel 1e-06 (intermediate value). Original cost 70. Original's max error vs exact math: 1.3e-07.

| # | code | cost | perf. mode | tail | dxbc | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|---|---|---|
| 0 | `maxDiff < max(deadband, 8.0) ? lerp(now, drift, 1.0 - 1.0 / horizon) : now` | 70 | 46 | 0 | 13 | original | 0 | 1.3e-07 | |
| 1 | `maxDiff < max(deadband, 8.0) ? mad(1.0 - 1.0 / horizon, drift, mad(now, -(1.0 - 1.0 / horizon), now)) : now` | 71 (+1%) | 46 | 0 | 13 | within budget, faster on other GPUs (same on the chosen one) | 1.27e-07 | 1.47e-07 | sampled, proven on 63.71% |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 72 | 72 | 55 | 85 | 87 | 42 | 65 | 65 | 63 | 46 | 46 | 73 | 73 | 69 | 38 | 45 | 56 | 55 | 56 | |
| 1 | **-17%** | **-17%** | **-5%** | **-7%** | **-7%** | +21% | = | = | = | = | = | = | = | = | +24% | +7% | = | = | = | -1.1% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_648` — AutoMask.fx:648 (CS_Accum)

```hlsl
		float3 reach = deadband * AUTOMASK_DRIFT_LAG / 255.0;
```

Applies only while `(AutoMaskCompute == 1)` (preprocessor).

Inputs:
- `deadband` in [1, 8] — user (facts file)

Budget: rel 1e-06 (intermediate value). Original cost 8. Original's max error vs exact math: 1.49e-08.

| # | code | cost | dxbc | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|---|
| 0 | `deadband * 2.0 / 255.0` | 8 | 3 | original | 0 | 1.49e-08 | |
| 1 | `deadband * 0.007843138` | 4 (-50%) | same | within budget | 7.45e-09 | 7.42e-09 | proven |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 8 | 8 | 8 | 8 | 8 | 4 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 6 | 8 | 8 | 8 | 8 | |
| 1 | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | -50.0% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_644_649` — AutoMask.fx:644-649 (CS_Accum)

```hlsl
		float3 next = (maxDiff < max(deadband, 8.0)) ? lerp(now, drift, 1.0 - 1.0 / horizon) : now;
		float3 reach = deadband * AUTOMASK_DRIFT_LAG / 255.0;
		next = max(now - reach, min(now + reach, next));
```

Applies only while `(AutoMaskCompute == 1)` (preprocessor).

Inputs:
- `now` in [0, 1] — derived
- `deadband` in [1, 8] — user (facts file)
- `maxDiff` in [0, 255] — derived
- `drift` in [-0.063, 1.063] — user (facts file)
- `horizon` in [1, 600] — derived

Budget: rel 1e-06 (intermediate value). Original cost 126. Original's max error vs exact math: 1.04e-07.

| # | code | cost | perf. mode | tail | dxbc | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|---|---|---|
| 0 | `max(now - deadband * 2.0 / 255.0, min(now + deadband * 2.0 / 255.0, maxDiff < max(deadband, 8.0) ? lerp(now, drift, 1.0 - 1.0 / horizon) : now))` | 126 | 102 | 0 | 16 | original | 0 | 1.04e-07 | |
| 1 | `max(now - deadband * 0.007843138, min(mad(deadband, 0.007843138, now), maxDiff < max(deadband, 8.0) ? lerp(now, drift, 1.0 - 1.0 / horizon) : now))` | 122 (-3%) | 98 (-4%) | 0 | same | within budget | 1.19e-07 | 1.04e-07 | sampled |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 128 | 128 | 111 | 135 | 137 | 88 | 127 | 127 | 137 | 90 | 90 | 135 | 135 | 125 | 80 | 119 | 112 | 111 | 112 | |
| 1 | **-3%** | **-3%** | **-4%** | **-3%** | **-3%** | +5% | **-3%** | **-3%** | **-3%** | **-4%** | **-4%** | **-3%** | **-3%** | **-3%** | = | **-3%** | **-4%** | **-4%** | **-4%** | -3.2% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_648_649` — AutoMask.fx:648-649 (CS_Accum)

```hlsl
		float3 reach = deadband * AUTOMASK_DRIFT_LAG / 255.0;
		next = max(now - reach, min(now + reach, next));
```

Applies only while `(AutoMaskCompute == 1)` (preprocessor).

Inputs:
- `now` in [0, 1] — derived
- `deadband` in [1, 8] — user (facts file)
- `next` in [-0.062895, 1.06289] — derived

Budget: rel 1e-06 (intermediate value). Original cost 56. Original's max error vs exact math: 7.13e-08.

| # | code | cost | dxbc | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|---|
| 0 | `max(now - deadband * 2.0 / 255.0, min(now + deadband * 2.0 / 255.0, next))` | 56 | 8 | original | 0 | 7.13e-08 | |
| 1 | `max(now - deadband * 0.007843138, min(now + deadband * 0.007843138, next))` | 52 (-7%) | same | within budget | 1.19e-07 | 6.45e-08 | sampled, proven on 5.6% |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 56 | 56 | 56 | 50 | 50 | 46 | 62 | 62 | 74 | 44 | 44 | 62 | 62 | 56 | 42 | 74 | 56 | 56 | 56 | |
| 1 | **-7%** | **-7%** | **-7%** | **-8%** | **-8%** | **-4%** | **-6%** | **-6%** | **-5%** | **-9%** | **-9%** | **-6%** | **-6%** | **-7%** | **-7%** | **-5%** | **-7%** | **-7%** | **-7%** | -7.0% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_651` — AutoMask.fx:651 (CS_Accum)

```hlsl
		float gain = AutoMaskRate(AutoMaskRise);
```

Inputs:
- `AutoMaskRise` in [1, 600] — ui_min/ui_max

Budget: rel 1e-06 (intermediate value). Original cost 27. Original's max error vs exact math: 5.96e-08.

| # | code | cost | perf. mode | tail | dxbc | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|---|---|---|
| 0 | `0.504 / max(AutoMaskRise, 1.0)` | 27 | 0 | 0 | 4 | original | 0 | 5.96e-08 | |
| 1 | `0.504 * rcp(AutoMaskRise)` | 27 | 0 | 0 | 4 | within budget, faster on other GPUs (same on the chosen one) | 2.98e-08 | 5.96e-08 | proven |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 20 | 20 | 15 | 32 | 31 | 17 | 15 | 15 | 17 | 14 | 14 | 29 | 29 | 27 | 14 | 11 | 16 | 15 | 16 | |
| 1 | = | = | **-7%** | **-3%** | **-3%** | **-18%** | **-7%** | **-7%** | **-18%** | +14% | +14% | **-3%** | **-3%** | = | = | **-27%** | = | = | = | -1.4% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_652` — AutoMask.fx:652 (CS_Accum)

```hlsl
		float cost = AutoMaskRate(AutoMaskFall);
```

Inputs:
- `AutoMaskFall` in [1, 60] — ui_min/ui_max

Budget: rel 1e-06 (intermediate value). Original cost 27. Original's max error vs exact math: 6.92e-08.

| # | code | cost | perf. mode | tail | dxbc | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|---|---|---|
| 0 | `0.504 / max(AutoMaskFall, 1.0)` | 27 | 0 | 0 | 4 | original | 0 | 6.92e-08 | |
| 1 | `0.504 * rcp(AutoMaskFall)` | 27 | 0 | 0 | 4 | within budget, faster on other GPUs (same on the chosen one) | 5.96e-08 | 6.92e-08 | proven |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 20 | 20 | 15 | 32 | 31 | 17 | 15 | 15 | 17 | 14 | 14 | 29 | 29 | 27 | 14 | 11 | 16 | 15 | 16 | |
| 1 | = | = | **-7%** | **-3%** | **-3%** | **-18%** | **-7%** | **-7%** | **-18%** | +14% | +14% | **-3%** | **-3%** | = | = | **-27%** | = | = | = | -1.4% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_745` — AutoMask.fx:745 (CS_Accum)

```hlsl
			tex2Dstore(AutoAccumStore, int2(tid.xy), float4(clamp(conf, -cost * AutoMaskMoveMemory, 1.0), held, motion, 1.0));
```

Inputs:
- `conf` in [-1211, 1] — user (facts file)
- `cost` in [0.00084, 0.504] — derived
- `AutoMaskMoveMemory` in [0, 600] — ui_min/ui_max
- `held` in [0, 1201] — user (facts file)
- `motion` in [0, 1] — derived

Budget: rel 1e-06 (stored to a resource). Original cost 14. Original's max error vs exact math: 1.52e-05.

| # | code | cost | perf. mode | tail | dxbc | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|---|---|---|
| 0 | `float4(clamp(conf, -cost * AutoMaskMoveMemory, 1.0), held, motion, 1.0)` | 14 | 14 | 0 | 9 | original | 0 | 1.52e-05 | |
| 1 | `float4(max(conf, -cost * AutoMaskMoveMemory), held, motion, 1.0)` | 10 (-29%) | 10 (-29%) | 0 | 8 (-11%) | bit-exact | 0 | 1.52e-05 | sampled |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 12 | 12 | 12 | 12 | 12 | 15 | 16 | 16 | 18 | 8 | 8 | 14 | 14 | 12 | 8 | 16 | 12 | 12 | 12 | |
| 1 | **-33%** | **-33%** | **-33%** | **-25%** | **-25%** | **-53%** | **-44%** | **-44%** | **-39%** | **-25%** | **-25%** | **-36%** | **-36%** | **-33%** | **-25%** | **-31%** | **-33%** | **-33%** | **-33%** | -33.3% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_789` — AutoMask.fx:789 (CS_Finish)

```hlsl
			float step = AutoMaskDeadband();
```

Inputs:
- `AutoMaskEps` in [1, 8] — ui_min/ui_max

Budget: exact (used in a comparison). Original cost 27.

| # | code | cost | perf. mode | tail | dxbc | class | max abs err | verified |
|---|---|---|---|---|---|---|---|---|
| 0 | `max(ceil(AutoMaskEps), 1.0)` | 27 | 0 | 0 | 4 | original | 0 | |
| 1 | `ceil(AutoMaskEps)` | 23 (-15%) | 0 | 0 | 3 (-25%) | bit-exact | 0 | sampled |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 8 | 8 | 8 | 13 | 13 | 10 | 15 | 15 | 17 | 14 | 14 | 29 | 29 | 27 | 6 | 11 | 8 | 8 | 8 | |
| 1 | **-50%** | **-50%** | **-50%** | **-38%** | **-38%** | **-50%** | **-33%** | **-33%** | **-41%** | **-14%** | **-14%** | **-17%** | **-17%** | **-15%** | **-50%** | **-64%** | **-50%** | **-50%** | **-50%** | -22.6% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_1044` — AutoMask.fx:1044 (PS_DilateH)

```hlsl
	float r = floor(AutoMaskDilate + 0.5);
```

Inputs:
- `AutoMaskDilate` in [0, 3] — ui_min/ui_max

Budget: exact (used in a comparison). Original cost 27.

| # | code | cost | perf. mode | tail | dxbc | class | max abs err | verified |
|---|---|---|---|---|---|---|---|---|
| 0 | `floor(AutoMaskDilate + 0.5)` | 27 | 0 | 0 | 4 | original | 0 | |
| 1 | `float(uint(AutoMaskDilate + 0.5))` | 25 (-7%) | 0 | 0 | 5 (+25%) | bit-exact | 0 | sampled |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 8 | 8 | 8 | 12 | 12 | 7 | 14 | 14 | 14 | 16 | 16 | 28 | 28 | 27 | 6 | 8 | 8 | 8 | 8 | |
| 1 | +50% | +50% | +50% | +50% | +58% | +100% | **-43%** | **-43%** | **-43%** | +50% | +50% | **-11%** | **-11%** | **-7%** | +133% | +112% | +50% | +50% | +25% | +5.5% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_1046` — AutoMask.fx:1046 (PS_DilateH)

```hlsl
	float reach = AutoMaskIsolated ? max(floor(AutoMaskIsolation + 0.5), 1.0) : 0.0;
```

Inputs:
- `float(AutoMaskIsolated)` in [0, 1] grid 1 — bool
- `AutoMaskIsolation` in [0, 3] — ui_min/ui_max

Budget: exact (used in a comparison). Original cost 39.

| # | code | cost | perf. mode | tail | dxbc | class | max abs err | verified |
|---|---|---|---|---|---|---|---|---|
| 0 | `0.0 != float(AutoMaskIsolated) ? max(floor(AutoMaskIsolation + 0.5), 1.0) : 0.0` | 39 | 0 | 0 | 7 | original | 0 | |
| 1 | `floor(max(float(AutoMaskIsolated), mad(float(AutoMaskIsolated), AutoMaskIsolation, 0.5)))` | 31 (-21%) | 0 | 0 | 5 (-29%) | bit-exact | 0 | sampled |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 20 | 20 | 19 | 28 | 29 | 18 | 31 | 31 | 33 | 22 | 22 | 43 | 43 | 39 | 14 | 22 | 20 | 20 | 20 | |
| 1 | **-40%** | **-40%** | **-37%** | **-39%** | **-41%** | **-22%** | **-39%** | **-39%** | **-36%** | **-18%** | **-18%** | **-23%** | **-23%** | **-21%** | **-29%** | **-32%** | **-40%** | **-40%** | **-40%** | -25.6% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_1061` — AutoMask.fx:1061 (PS_DilateH)

```hlsl
	float contourLift = AutoMaskContour ? 1.0 : 0.0;
```

Inputs:
- `float(AutoMaskContour)` in [0, 1] grid 1 — bool

Budget: rel 1e-06 (intermediate value). Original cost 3. Original's max error vs exact math: 0.

| # | code | cost | perf. mode | tail | dxbc | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|---|---|---|
| 0 | `0.0 != float(AutoMaskContour) ? 1.0 : 0.0` | 3 | 0 | 0 | 4 | original | 0 | 0 | |
| 1 | `float(AutoMaskContour)` | 0 (-100%) | 0 | 0 | 3 (-25%) | bit-exact | 0 | 0 | all points |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 8 | 8 | 7 | 11 | 12 | 6 | 12 | 12 | 12 | 4 | 4 | 10 | 10 | 8 | 5 | 7 | 8 | 8 | 8 | |
| 1 | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | -100.0% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_1071` — AutoMask.fx:1071 (PS_DilateH)

```hlsl
	float span = min(max(r, max(reach, AutoMaskEstablished ? 1.0 : 0.0)), AUTOMASK_DILATE_MAX);
```

Inputs:
- `r` in [0, 3] — derived
- `reach` in [0, 3] — derived
- `float(AutoMaskEstablished)` in [0, 1] grid 1 — bool

Budget: exact (used in a comparison). Original cost 15.

| # | code | cost | perf. mode | tail | dxbc | class | max abs err | verified |
|---|---|---|---|---|---|---|---|---|
| 0 | `min(max(r, max(reach, 0.0 != float(AutoMaskEstablished) ? 1.0 : 0.0)), 3.0)` | 15 | 0 | 0 | 7 | original | 0 | |
| 1 | `max(reach, max(r, float(AutoMaskEstablished)))` | 8 (-47%) | 0 | 0 | 4 (-43%) | bit-exact | 0 | sampled |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 16 | 16 | 15 | 21 | 22 | 21 | 27 | 27 | 33 | 10 | 10 | 25 | 25 | 20 | 14 | 28 | 20 | 20 | 20 | |
| 1 | **-75%** | **-75%** | **-73%** | **-76%** | **-77%** | **-52%** | **-63%** | **-63%** | **-58%** | **-60%** | **-60%** | **-60%** | **-60%** | **-60%** | **-57%** | **-50%** | **-60%** | **-60%** | **-60%** | -61.8% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_1095` — AutoMask.fx:1095 (PS_DilateH)

```hlsl
			keep = max(AutoMaskEdgeKeep(tapLuma, lumaCentre, true), contourLift * verdict);
```

Inputs:
- `AutoMaskEdgeKeep(tapLuma, lumaCentre, true)` in [0, 1] — constant
- `contourLift` in [0, 1] — constant
- `verdict` in [0, 1] grid 1 — derived

Budget: rel 1e-06 (intermediate value). Original cost 8. Original's max error vs exact math: 0.

| # | code | cost | perf. mode | tail | dxbc | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|---|---|---|
| 0 | `max(AutoMaskEdgeKeep(tapLuma, lumaCentre, true), contourLift * verdict)` | 8 | 8 | 4 | 4 | original | 0 | 0 | |
| 1 | `max(AutoMaskEdgeKeep(tapLuma, lumaCentre, true), min(contourLift, verdict))` | 8 | 8 | 2 (-50%) | 4 | bit-exact, faster on other GPUs (same on the chosen one) | 0 | 0 | sampled, proven on 65.61% |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 8 | 8 | 8 | 9 | 9 | 7 | 9 | 9 | 11 | 6 | 6 | 9 | 9 | 8 | 6 | 11 | 8 | 8 | 8 | |
| 1 | = | = | = | **-44%** | **-44%** | +43% | +11% | +11% | +27% | **-33%** | **-33%** | +11% | +11% | = | = | +27% | = | = | = | +0.0% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_1224` — AutoMask.fx:1224 (PS_DilateV)

```hlsl
	float r = floor(AutoMaskDilate + 0.5);
```

Inputs:
- `AutoMaskDilate` in [0, 3] — ui_min/ui_max

Budget: exact (used in a comparison). Original cost 27.

| # | code | cost | perf. mode | tail | dxbc | class | max abs err | verified |
|---|---|---|---|---|---|---|---|---|
| 0 | `floor(AutoMaskDilate + 0.5)` | 27 | 0 | 0 | 4 | original | 0 | |
| 1 | `float(uint(AutoMaskDilate + 0.5))` | 25 (-7%) | 0 | 0 | 5 (+25%) | bit-exact | 0 | sampled |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 8 | 8 | 8 | 12 | 12 | 7 | 14 | 14 | 14 | 16 | 16 | 28 | 28 | 27 | 6 | 8 | 8 | 8 | 8 | |
| 1 | +50% | +50% | +50% | +50% | +58% | +100% | **-43%** | **-43%** | **-43%** | +50% | +50% | **-11%** | **-11%** | **-7%** | +133% | +112% | +50% | +50% | +25% | +5.5% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_1225` — AutoMask.fx:1225 (PS_DilateV)

```hlsl
	float reach = AutoMaskIsolated ? max(floor(AutoMaskIsolation + 0.5), 1.0) : 0.0;
```

Inputs:
- `float(AutoMaskIsolated)` in [0, 1] grid 1 — bool
- `AutoMaskIsolation` in [0, 3] — ui_min/ui_max

Budget: exact (used in a comparison). Original cost 39.

| # | code | cost | perf. mode | tail | dxbc | class | max abs err | verified |
|---|---|---|---|---|---|---|---|---|
| 0 | `0.0 != float(AutoMaskIsolated) ? max(floor(AutoMaskIsolation + 0.5), 1.0) : 0.0` | 39 | 0 | 0 | 7 | original | 0 | |
| 1 | `floor(max(float(AutoMaskIsolated), mad(float(AutoMaskIsolated), AutoMaskIsolation, 0.5)))` | 31 (-21%) | 0 | 0 | 5 (-29%) | bit-exact | 0 | sampled |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 20 | 20 | 19 | 28 | 29 | 18 | 31 | 31 | 33 | 22 | 22 | 43 | 43 | 39 | 14 | 22 | 20 | 20 | 20 | |
| 1 | **-40%** | **-40%** | **-37%** | **-39%** | **-41%** | **-22%** | **-39%** | **-39%** | **-36%** | **-18%** | **-18%** | **-23%** | **-23%** | **-21%** | **-29%** | **-32%** | **-40%** | **-40%** | **-40%** | -25.6% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_1230` — AutoMask.fx:1230 (PS_DilateV)

```hlsl
	float contourLift = AutoMaskContour ? 1.0 : 0.0;
```

Inputs:
- `float(AutoMaskContour)` in [0, 1] grid 1 — bool

Budget: rel 1e-06 (intermediate value). Original cost 3. Original's max error vs exact math: 0.

| # | code | cost | perf. mode | tail | dxbc | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|---|---|---|
| 0 | `0.0 != float(AutoMaskContour) ? 1.0 : 0.0` | 3 | 0 | 0 | 4 | original | 0 | 0 | |
| 1 | `float(AutoMaskContour)` | 0 (-100%) | 0 | 0 | 3 (-25%) | bit-exact | 0 | 0 | all points |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 8 | 8 | 7 | 11 | 12 | 6 | 12 | 12 | 12 | 4 | 4 | 10 | 10 | 8 | 5 | 7 | 8 | 8 | 8 | |
| 1 | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | **-100%** | -100.0% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_1241` — AutoMask.fx:1241 (PS_DilateV)

```hlsl
	float span = min(max(r, reach), AUTOMASK_DILATE_MAX);
```

Inputs:
- `r` in [0, 3] — derived
- `reach` in [0, 3] — derived

Budget: exact (used in a comparison). Original cost 8.

| # | code | cost | perf. mode | tail | dxbc | class | max abs err | verified |
|---|---|---|---|---|---|---|---|---|
| 0 | `min(max(r, reach), 3.0)` | 8 | 0 | 0 | 4 | original | 0 | |
| 1 | `max(r, reach)` | 4 (-50%) | 0 | 0 | 3 (-25%) | bit-exact | 0 | sampled |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 8 | 8 | 8 | 5 | 5 | 10 | 10 | 10 | 14 | 4 | 4 | 10 | 10 | 8 | 6 | 14 | 8 | 8 | 8 | |
| 1 | **-50%** | **-50%** | **-50%** | = | = | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | -47.0% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_1420` — AutoMask.fx:1420 (AutoMaskCellDigit)

```hlsl
	color = lerp(color, float3(0.0, 0.0, 0.0), 0.8);
```

Applies only while `(AutoMaskCompute == 1 && AutoMaskDiagnostics == 1)` (preprocessor).

Inputs:
- `color` in [0, 1] — call sites

Budget: rel 1e-06 (intermediate value). Original cost 24. Original's max error vs exact math: 2.83e-08.

| # | code | cost | dxbc | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|---|
| 0 | `lerp(color, 0.0, 0.8)` | 24 | 4 | original | 0 | 2.83e-08 | |
| 1 | `color * 0.19999999` | 12 (-50%) | same | within budget | 2.98e-08 | 7.45e-09 | sampled, proven on 96.98% |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 36 | 36 | 27 | 30 | 30 | 15 | 24 | 24 | 24 | 24 | 24 | 24 | 24 | 24 | 15 | 21 | 24 | 24 | 24 | |
| 1 | **-67%** | **-67%** | **-56%** | **-60%** | **-60%** | **-60%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-40%** | **-43%** | **-50%** | **-50%** | **-50%** | -51.2% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_1499` — AutoMask.fx:1499 (PS_Restore)

```hlsl
		color = lerp(color, mark, tint * 0.7);
```

Applies only while `(AutoMaskDiagnostics == 1)` (preprocessor).

Inputs:
- `color` in [0, 1] grid 255 — derived
- `mark` in [0, 1] — constant
- `tint` in [0, 1] — derived

Budget: rel 1e-06 (intermediate value). Original cost 28. Original's max error vs exact math: 1.01e-07.

| # | code | cost | dxbc | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|---|
| 0 | `lerp(color, mark, tint * 0.7)` | 28 | 8 | original | 0 | 1.01e-07 | |
| 1 | `mad(mark, tint * 0.7, mad(color, -(tint * 0.7), color))` | 29 (+4%) | 9 (+12%) | within budget, faster on other GPUs (same on the chosen one) | 1.19e-07 | 9.05e-08 | sampled |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 40 | 40 | 31 | 34 | 34 | 17 | 28 | 28 | 28 | 28 | 28 | 28 | 28 | 28 | 18 | 25 | 28 | 28 | 28 | |
| 1 | **-30%** | **-30%** | **-10%** | **-18%** | **-18%** | +53% | = | = | = | = | = | = | = | = | +50% | +12% | = | = | = | -2.2% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_1507` — AutoMask.fx:1507 (PS_Restore)

```hlsl
				float depthScale = AutoMaskDepthScale();
```

Applies only while `(AutoMaskDepthMotion == 1) && (AutoMaskDiagnostics == 1)` (preprocessor).

Inputs:
- `AutoMaskDepthUpscale` in [0, 6] grid 6 — ui_items

Budget: rel 1e-06 (intermediate value). Original cost 48. Original's max error vs exact math: 0.

| # | code | cost | perf. mode | tail | dxbc | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|---|---|---|
| 0 | `AutoMaskDepthUpscale == 1u ? 1.0 : (AutoMaskDepthUpscale == 2u ? 0.77 : (AutoMaskDepthUpscale == 3u ? 0.6666667 : (AutoMaskDepthUpscale == 4u ? 0.58 : (AutoMaskDepthUpscale == 5u ? 0.5 : (AutoMaskDepthUpscale == 6u ? 0.33333334 : 1.0)))))` | 48 | 0 | 0 | 16 | original | 0 | 0 | |
| 1 | `AutoMaskDepthUpscale == 2u ? 0.77 : (AutoMaskDepthUpscale == 3u ? 0.6666667 : (AutoMaskDepthUpscale == 4u ? 0.58 : (AutoMaskDepthUpscale == 5u ? 0.5 : (AutoMaskDepthUpscale == 6u ? 0.33333334 : 1.0))))` | 40 (-17%) | 0 | 0 | 14 (-12%) | bit-exact | 0 | 0 | all points |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 48 | 48 | 42 | 66 | 72 | 36 | 72 | 72 | 72 | 24 | 24 | 60 | 60 | 48 | 30 | 42 | 48 | 48 | 48 | |
| 1 | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | **-17%** | -16.7% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_1515` — AutoMask.fx:1515 (PS_Restore)

```hlsl
				color = saturate(AutoMaskDepthNormal(p, px, py).y).xxx;
```

Applies only while `(AutoMaskDepthMotion == 1) && (AutoMaskDiagnostics == 1)` (preprocessor).

Inputs:
- `px` in [-1, 1] — user (facts file)
- `p` in [-1, 1] — user (facts file)
- `py` in [-1, 1] — user (facts file)

Budget: rel 1e-06 (intermediate value). Original cost 242. Original's max error vs exact math: 6.79e-06.

| # | code | cost | dxbc | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|---|
| 0 | `saturate(((dot(px - p, px - p) <= 1e-20 \|\| dot(py - p, py - p) <= 1e-20) ? 0.0 : (dot(((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx, ((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx) > 1e-12 ? abs((((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx) * rsqrt(dot(((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx, ((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx))) : 0.0)).y)` | 242 | 27 | original | 0 | 6.79e-06 | |
| 1 | `((dot(px - p, px - p) <= 1e-20 \|\| dot(py - p, py - p) <= 1e-20) ? 0.0 : (dot(((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx, ((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx) > 1e-12 ? abs((((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx) * rsqrt(dot(((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx, ((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx))) : 0.0)).y` | 241 (-0%) | 26 (-4%) | within budget | 1.19e-07 | 6.79e-06 | sampled |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 209 | 209 | 185 | 266 | 270 | 137 | 212 | 212 | 206 | 177 | 177 | 240 | 240 | 231 | 154 | 170 | 197 | 194 | 197 | |
| 1 | **-0%** | **-0%** | **-1%** | **-0%** | **-0%** | **-1%** | **-0%** | **-0%** | **-0%** | **-1%** | **-1%** | **-0%** | **-0%** | **-0%** | **-1%** | **-1%** | **-1%** | **-1%** | **-1%** | -0.4% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_1538` — AutoMask.fx:1538 (PS_Restore)

```hlsl
		float2 levelMin = cellMin - float2(2.0 * cellSize.x, 2.0 * cellSize.y);
```

Applies only while `(AutoMaskCompute == 1 && AutoMaskDiagnostics == 1)` (preprocessor).

Inputs:
- `cellMin` in [0.940741, 0.990625] — derived (at common back buffer sizes)
- `cellSize` in [0.009375, 0.0592593] — derived (at common back buffer sizes)

Budget: exact (used in a comparison). Original cost 19.

| # | code | cost | perf. mode | tail | dxbc | class | max abs err | verified |
|---|---|---|---|---|---|---|---|---|
| 0 | `cellMin - float2(2.0 * cellSize.x, 2.0 * cellSize.y)` | 19 | 0 | 0 | 4 | original | 0 | |
| 1 | `mad(cellSize, -2.0, cellMin)` | 8 (-58%) | 0 | 0 | 4 | bit-exact | 0 | sampled |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 16 | 16 | 16 | 18 | 18 | 8 | 16 | 16 | 16 | 16 | 16 | 16 | 16 | 16 | 12 | 16 | 16 | 16 | 16 | |
| 1 | **-50%** | **-50%** | **-50%** | **-56%** | **-56%** | = | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-50%** | **-33%** | **-50%** | **-50%** | **-50%** | **-50%** | -50.3% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_8` — AutoMask.fxh:8 (AutoMaskDeadband)

```hlsl
	return max(ceil(AutoMaskEps), 1.0);
```

Inputs:
- `AutoMaskEps` in [1, 8] — ui_min/ui_max

Budget: rel 1e-06 (returned value). Original cost 27. Original's max error vs exact math: 0.

| # | code | cost | perf. mode | tail | dxbc | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|---|---|---|
| 0 | `max(ceil(AutoMaskEps), 1.0)` | 27 | 0 | 0 | 4 | original | 0 | 0 | |
| 1 | `ceil(AutoMaskEps)` | 23 (-15%) | 0 | 0 | 3 (-25%) | bit-exact | 0 | 0 | sampled, proven on >99.99% |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 8 | 8 | 8 | 13 | 13 | 10 | 15 | 15 | 17 | 14 | 14 | 29 | 29 | 27 | 6 | 11 | 8 | 8 | 8 | |
| 1 | **-50%** | **-50%** | **-50%** | **-38%** | **-38%** | **-50%** | **-33%** | **-33%** | **-41%** | **-14%** | **-14%** | **-17%** | **-17%** | **-15%** | **-50%** | **-64%** | **-50%** | **-50%** | **-50%** | -22.6% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_51` — AutoMask.fxh:51 (AutoMaskDepthMoved)

```hlsl
	float moved = max(max(beforeMin - now, now - beforeMax), 0.0) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE;
```

Inputs:
- `beforeMin` in [0, 1] — user (facts file)
- `now` in [0, 1] — user (facts file)
- `beforeMax` in [0, 1] — user (facts file)
- `RESHADE_DEPTH_LINEARIZATION_FAR_PLANE` in [0, 2000] — likely: preprocessor definition, twice its value

Budget: rel 1e-06 (intermediate value). Original cost 20. Original's max error vs exact math: 0.000119.

| # | code | cost | dxbc | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|---|
| 0 | `max(max(beforeMin - now, now - beforeMax), 0.0) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE` | 20 | 6 | original | 0 | 0.000119 | |
| 1 | `RESHADE_DEPTH_LINEARIZATION_FAR_PLANE * saturate(max(beforeMin - now, now - beforeMax))` | 17 (-15%) | 5 (-17%) | bit-exact | 0 | 0.000119 | sampled, proven on 77.4% |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 16 | 16 | 16 | 19 | 19 | 16 | 22 | 22 | 26 | 16 | 16 | 22 | 22 | 20 | 15 | 26 | 20 | 20 | 20 | |
| 1 | = | = | = | = | = | **-31%** | **-23%** | **-23%** | **-27%** | **-12%** | **-12%** | **-23%** | **-23%** | **-20%** | **-20%** | **-27%** | **-20%** | **-20%** | **-20%** | -18.2% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_51_52` — AutoMask.fxh:51-52 (AutoMaskDepthMoved)

```hlsl
	float moved = max(max(beforeMin - now, now - beforeMax), 0.0) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE;
	return smoothstep(metres * 0.5, metres, moved);
```

Inputs:
- `metres` in [0.001, 2] — call sites
- `beforeMin` in [0, 1] — user (facts file)
- `now` in [0, 1] — user (facts file)
- `beforeMax` in [0, 1] — user (facts file)
- `RESHADE_DEPTH_LINEARIZATION_FAR_PLANE` in [0, 2000] — likely: preprocessor definition, twice its value

Budget: rel 1e-06 (returned value). Original cost 68. Original's max error vs exact math: 2.69e-07.

| # | code | cost | dxbc | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|---|
| 0 | `smoothstep(metres * 0.5, metres, max(max(beforeMin - now, now - beforeMax), 0.0) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE)` | 68 | 12 | original | 0 | 2.69e-07 | |
| 1 | `saturate((mad(metres, -0.5, saturate(max(beforeMin - now, now - beforeMax)) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE) + mad(metres, -0.5, saturate(max(beforeMin - now, now - beforeMax)) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE)) / metres) * (saturate((mad(metres, -0.5, saturate(max(beforeMin - now, now - beforeMax)) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE) + mad(metres, -0.5, saturate(max(beforeMin - now, now - beforeMax)) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE)) / metres) * mad(saturate((mad(metres, -0.5, saturate(max(beforeMin - now, now - beforeMax)) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE) + mad(metres, -0.5, saturate(max(beforeMin - now, now - beforeMax)) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE)) / metres), -2.0, 3.0))` | 61 (-10%) | 11 (-8%) | within budget | 0 | 2.69e-07 | sampled, proven on 55.23% |
| 2 | `saturate((saturate(max(beforeMin - now, now - beforeMax)) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE - metres * 0.5) / (metres - metres * 0.5)) * (saturate((saturate(max(beforeMin - now, now - beforeMax)) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE - metres * 0.5) / (metres - metres * 0.5)) * mad(saturate((saturate(max(beforeMin - now, now - beforeMax)) * RESHADE_DEPTH_LINEARIZATION_FAR_PLANE - metres * 0.5) / (metres - metres * 0.5)), -2.0, 3.0))` | 62 (-9%) | 10 (-17%) | within budget | 2.38e-07 | 2.19e-07 | sampled, proven on 56.1% |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 57 | 57 | 52 | 73 | 72 | 43 | 57 | 57 | 61 | 53 | 53 | 71 | 71 | 68 | 46 | 55 | 57 | 56 | 57 | |
| 1 | **-9%** | **-9%** | **-10%** | **-10%** | **-10%** | **-14%** | **-18%** | **-18%** | **-20%** | **-13%** | **-13%** | **-14%** | **-14%** | **-13%** | **-13%** | **-22%** | **-16%** | **-16%** | **-16%** | -13.6% |
| 2 | **-9%** | **-9%** | **-10%** | **-8%** | **-8%** | **-19%** | **-18%** | **-18%** | **-20%** | **-13%** | **-13%** | **-14%** | **-14%** | **-13%** | **-15%** | **-22%** | **-16%** | **-16%** | **-16%** | -13.6% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_52` — AutoMask.fxh:52 (AutoMaskDepthMoved)

```hlsl
	return smoothstep(metres * 0.5, metres, moved);
```

Inputs:
- `metres` in [0.001, 2] — call sites
- `moved` in [0, 10000] — user (facts file)

Budget: rel 1e-06 (returned value). Original cost 48. Original's max error vs exact math: 1.78e-07.

| # | code | cost | dxbc | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|---|
| 0 | `smoothstep(metres * 0.5, metres, moved)` | 48 | 9 | original | 0 | 1.78e-07 | |
| 1 | `saturate((mad(metres, -0.5, moved) + mad(metres, -0.5, moved)) / metres) * (saturate((mad(metres, -0.5, moved) + mad(metres, -0.5, moved)) / metres) * mad(saturate((mad(metres, -0.5, moved) + mad(metres, -0.5, moved)) / metres), -2.0, 3.0))` | 44 (-8%) | 8 (-11%) | within budget | 0 | 1.78e-07 | sampled, proven on 99.99% |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 41 | 41 | 36 | 54 | 53 | 27 | 35 | 35 | 35 | 37 | 37 | 49 | 49 | 48 | 31 | 29 | 37 | 36 | 37 | |
| 1 | **-12%** | **-12%** | **-14%** | **-13%** | **-13%** | **-4%** | **-14%** | **-14%** | **-14%** | **-14%** | **-14%** | **-10%** | **-10%** | **-10%** | **-10%** | **-17%** | **-14%** | **-14%** | **-14%** | -11.4% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_85` — AutoMask.fxh:85 (AutoMaskDepthInvariant)

```hlsl
	float3 n = AutoMaskDepthNormal(p, px, py);
```

Inputs:
- `px` in [-1, 1] — user (facts file)
- `p` in [-1, 1] — user (facts file)
- `py` in [-1, 1] — user (facts file)

Budget: exact (used in a comparison). Original cost 240.

| # | code | cost | dxbc | class | max abs err | verified |
|---|---|---|---|---|---|---|
| 0 | `(dot(px - p, px - p) <= 1e-20 \|\| dot(py - p, py - p) <= 1e-20) ? 0.0 : (dot(((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx, ((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx) > 1e-12 ? abs((((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx) * rsqrt(dot(((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx, ((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx))) : 0.0)` | 240 | 27 | original | 0 | |
| 1 | `dot(((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx, ((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx) > 1e-12 ? abs((((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx) * rsqrt(dot(((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx, ((px - p) * rsqrt(dot(px - p, px - p))).yzx * ((py - p) * rsqrt(dot(py - p, py - p))).zxy - ((px - p) * rsqrt(dot(px - p, px - p))).zxy * ((py - p) * rsqrt(dot(py - p, py - p))).yzx))) : 0.0` | 217 (-10%) | 23 (-15%) | within budget | 0 | sampled |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 208 | 208 | 184 | 265 | 269 | 136 | 211 | 211 | 205 | 176 | 176 | 239 | 239 | 230 | 153 | 169 | 196 | 193 | 196 | |
| 1 | **-12%** | **-12%** | **-11%** | **-13%** | **-14%** | **-13%** | **-17%** | **-17%** | **-16%** | **-7%** | **-7%** | **-11%** | **-11%** | **-10%** | **-10%** | **-14%** | **-12%** | **-12%** | **-12%** | -11.0% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_96` — AutoMask.fxh:96 (AutoMaskRate)

```hlsl
	return 0.504 / max(frames, 1.0);
```

Inputs:
- `frames` in [1, 600] — call sites

Budget: rel 1e-06 (returned value). Original cost 27. Original's max error vs exact math: 5.96e-08.

| # | code | cost | dxbc | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|---|
| 0 | `0.504 / max(frames, 1.0)` | 27 | 4 | original | 0 | 5.96e-08 | |
| 1 | `0.504 * rcp(frames)` | 27 | 4 | within budget, faster on other GPUs (same on the chosen one) | 2.98e-08 | 5.96e-08 | proven |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 20 | 20 | 15 | 32 | 31 | 17 | 15 | 15 | 17 | 14 | 14 | 29 | 29 | 27 | 14 | 11 | 16 | 15 | 16 | |
| 1 | = | = | **-7%** | **-3%** | **-3%** | **-18%** | **-7%** | **-7%** | **-18%** | +14% | +14% | **-3%** | **-3%** | = | = | **-27%** | = | = | = | -1.4% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_106` — AutoMask.fxh:106 (AutoMaskDecay)

```hlsl
		held = max(held - 0.5, 0.0);
```

Inputs:
- `held` in [0, 1201] — call sites

Budget: exact (used in a comparison). Original cost 8.

| # | code | cost | dxbc | class | max abs err | verified |
|---|---|---|---|---|---|---|
| 0 | `max(held - 0.5, 0.0)` | 8 | 4 | original | 0 | |
| 1 | `mad(-0.5, saturate(held + held), held)` | 9 (+12%) | 4 | bit-exact, faster on other GPUs (same on the chosen one) | 0 | sampled |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 8 | 8 | 8 | 10 | 10 | 7 | 9 | 9 | 11 | 6 | 6 | 9 | 9 | 8 | 6 | 11 | 8 | 8 | 8 | |
| 1 | = | = | = | **-20%** | **-20%** | **-14%** | **-11%** | **-11%** | **-27%** | +33% | +33% | **-11%** | **-11%** | = | +17% | **-27%** | = | = | = | -3.9% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_117` — AutoMask.fxh:117 (AutoMaskDecay)

```hlsl
		conf = conf - cost * (1.0 - stable);
```

Inputs:
- `conf` in [-1211, 1] — derived
- `cost` in [0.00084, 0.504] — call sites
- `float(stable)` in [0, 1] — user (facts file)

Budget: rel 1e-06 (intermediate value). Original cost 9. Original's max error vs exact math: 6.1e-05.

| # | code | cost | dxbc | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|---|
| 0 | `conf - cost * (1.0 - float(stable))` | 9 | 4 | original | 0 | 6.1e-05 | |
| 1 | `mad(cost, float(stable) - 1.0, conf)` | 8 (-11%) | 4 | within budget, faster on other GPUs (same on the chosen one) | 0.000122 | 6.1e-05 | sampled, proven on 99.61% |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN 4 (0.0%) | AMD GCN 5 (2.2%) | AMD RDNA 2 (3.5%) | AMD RDNA 3 (2.5%) | AMD RDNA 4 (2.7%) | NVIDIA Fermi (0.0%) | NVIDIA Maxwell 1 (0.2%) | NVIDIA Maxwell 2 (0.3%) | NVIDIA Pascal (4.8%) | NVIDIA Turing GTX (5.8%) | NVIDIA Turing RTX (4.2%) | NVIDIA Ampere (18.8%) | NVIDIA Ada (19.0%) | NVIDIA Blackwell (18.3%) | Intel Gen6 (0.0%) | Intel Gen7.5 (0.2%) | Intel Gen9 (1.1%) | Intel Gen12 (2.1%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 8 | 8 | 8 | 9 | 9 | 4 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 6 | 8 | 8 | 8 | 8 | |
| 1 | = | = | = | **-11%** | **-11%** | +50% | = | = | = | = | = | = | = | = | +17% | = | = | = | = | -0.7% |

Shares: Steam Hardware & Software Survey, October 2026 (cards without a model of their own left out).

## Regions that need value ranges

Some input has no known range. A check on made-up ranges proves nothing, so no variant is shown. Give the
ranges in sopt-facts.txt (--facts) or with --ask, or add ui_min/ui_max, and run again.


## Regions without cheaper variants

- ReShade.fxh:89 (cost 4): `texcoord.x / RESHADE_DEPTH_INPUT_X_SCALE`
- ReShade.fxh:90 (cost 4): `texcoord.y / RESHADE_DEPTH_INPUT_Y_SCALE`
- ReShade.fxh:94 (cost 4): `texcoord.x - RESHADE_DEPTH_INPUT_X_OFFSET / 2.0`
- ReShade.fxh:99 (cost 4): `texcoord.y + RESHADE_DEPTH_INPUT_Y_OFFSET / 2.0`
- ReShade.fxh:108 (cost 5): `1.0 - tex2Dlod(DepthBuffer, float4(texcoord, 0, 0)).x * RESHADE_DEPTH_MULTIPLIER`
- ReShade.fxh:111 (cost 28, search limit hit (levels complete to 11 of 36), only explicit fma/modifiers): `depth / (RESHADE_DEPTH_LINEARIZATION_FAR_PLANE - depth * (RESHADE_DEPTH_LINEARIZATION_FAR_PLANE - 1.0))`
- ReShade.fxh:111 (cost 33, search limit hit (levels complete to 9 of 42)): `(1.0 - tex2Dlod(DepthBuffer, float4(texcoord, 0, 0)).x * RESHADE_DEPTH_MULTIPLIER) / (RESHADE_DEPTH_LINEARIZATION_FAR_PLANE - (1.0 - tex2Dlod(DepthBuffer, float4(texcoord, 0, 0)).x * RESHADE_DEPTH_MULTIPLIER) * (RESHADE_DEPTH_LINEARIZATION_FAR_PLANE - 1.0))`
- AutoMask.fx:547 (cost 16): `(float2(tid.xy) + 0.5) * float2(1.0 / BUFFER_WIDTH, 1.0 / BUFFER_HEIGHT)`
- AutoMask.fx:566 (cost 12): `nowLevels / 255.0`
- AutoMask.fx:572 (cost 15): `abs(nowLevels - beforeLevels)`
- AutoMask.fx:572 (cost 18, search limit hit (levels complete to 8 of 22)): `abs(nowLevels - before * 255.0)`
- AutoMask.fx:576 (cost 27, search limit hit (levels complete to 8 of 34)): `abs(now - drift) * 255.0`
- AutoMask.fx:577 (cost 29, search limit hit (levels complete to 7 of 37)): `max(abs(nowLevels - before * 255.0).x, max(abs(nowLevels - before * 255.0).y, abs(nowLevels - before * 255.0).z))`
- AutoMask.fx:577 (cost 11): `max(diff.x, max(diff.y, diff.z))`
- AutoMask.fx:578 (cost 11): `max(driftDiff.x, max(driftDiff.y, driftDiff.z))`
- AutoMask.fx:602 (cost 58, search limit hit (levels complete to 11 of 76)): `max(1.0, floor(1.0 / depthScale)) * float2(1.0 / BUFFER_WIDTH, 1.0 / BUFFER_HEIGHT)`
- AutoMask.fx:620 (cost 88, search limit hit (levels complete to 7 of 116)): `sin(AutoMaskDepthFOV * 0.017453292 * 0.5) / cos(AutoMaskDepthFOV * 0.017453292 * 0.5) * float2(BUFFER_WIDTH * (1.0 / BUFFER_HEIGHT), 1.0)`
- AutoMask.fx:621 (cost 24, search limit hit (levels complete to 11 of 30)): `float2(1.0 / BUFFER_WIDTH / depthScale, 0.0)`
- AutoMask.fx:622 (cost 24, search limit hit (levels complete to 11 of 30)): `float2(0.0, 1.0 / BUFFER_HEIGHT / depthScale)`
- AutoMask.fx:623 (cost 78, search limit hit (levels complete to 8 of 102), only explicit fma/modifiers): `depthNow * float3((texcoord * 2.0 - 1.0) * halfFOV, 1.0) * rsqrt(dot(float3((texcoord * 2.0 - 1.0) * halfFOV, 1.0), float3((texcoord * 2.0 - 1.0) * halfFOV, 1.0)))`
- AutoMask.fx:638 (cost 18, search limit hit (levels complete to 10 of 34)): `(maxDiff < deadband && maxDrift < deadband && 0.0 == clipped) ? 1.0 : 0.0`
- AutoMask.fx:649 (cost 48, search limit hit (levels complete to 7 of 62)): `max(now - reach, min(now + reach, next))`
- AutoMask.fx:663 (cost 24, search limit hit (levels complete to 7 of 30)): `step(0.5, tex2Dlod(AutoAccumA, float4(texcoord + float2(texel.x, 0.0), 0.0, 0.0)).x) + step(0.5, tex2Dlod(AutoAccumA, float4(texcoord - float2(texel.x, 0.0), 0.0, 0.0)).x) + step(0.5, tex2Dlod(AutoAccumA, float4(texcoord + float2(0.0, texel.y), 0.0, 0.0)).x) + step(0.5, tex2Dlod(AutoAccumA, float4(texcoord - float2(0.0, texel.y), 0.0, 0.0)).x)`
- AutoMask.fx:765 (cost 27, search limit hit (levels complete to 11 of 34)): `float(changedCount) / max(float(activeCount), 1.0)`
- AutoMask.fx:788 (cost 12): `AutoMaskNoiseFloor * 0.01 * max(float(activeCount), 1.0)`
- AutoMask.fx:970 (cost 12): `dot(rgb, float3(0.299, 0.587, 0.114))`
- AutoMask.fx:975 (cost 9): `abs(luma - lumaCentre) * 255.0`
- AutoMask.fx:1020 (cost 46, search limit hit (levels complete to 8 of 60)): `a / max(a.x + a.y + a.z, 0.001)`
- AutoMask.fx:1021 (cost 46, search limit hit (levels complete to 8 of 60)): `b / max(b.x + b.y + b.z, 0.001)`
- AutoMask.fx:1022 (cost 33, search limit hit (levels complete to 7 of 42)): `max(abs(ha.x - hb.x), max(abs(ha.y - hb.y), abs(ha.z - hb.z))) * 100.0`
- AutoMask.fx:1022 (cost 125, search limit hit (levels complete to 7 of 165)): `max(abs((a / max(a.x + a.y + a.z, 0.001)).x - (b / max(0.001, b.x + b.y + b.z)).x), max(abs((a / max(a.x + a.y + a.z, 0.001)).y - (b / max(0.001, b.x + b.y + b.z)).y), abs((a / max(a.x + a.y + a.z, 0.001)).z - (b / max(0.001, b.x + b.y + b.z)).z))) * 100.0`
- AutoMask.fx:1053 (cost 3): `step(0.5, centre.x)`
- AutoMask.fx:1063 (cost 12): `dot(rgbCentre, float3(0.299, 0.587, 0.114))`
- AutoMask.fx:1080 (cost 13): `texcoord + float2(float(i) * texel.x, 0.0)`
- AutoMask.fx:1086 (cost 3): `step(0.5, neighbour)`
- AutoMask.fx:1098 (cost 13, only explicit fma/modifiers): `nearby + (abs(float(i)) <= reach ? verdict : 0.0)`
- AutoMask.fx:1103 (cost 13): `max(rowNear, abs(float(i)) <= 1.0 ? verdict : 0.0)`
- AutoMask.fx:1104 (cost 8): `max(mask, neighbour * keep)`
- AutoMask.fx:1131 (cost 17): `d == 0u ? float2(texel.x, 0.0) : float2(0.0, texel.y)`
- AutoMask.fx:1147 (cost 3): `step(AutoMaskHueStep(tex2Dlod(ReShade::BackBuffer, float4(uvP, 0.0, 0.0)).rgb, rgbCentre), AutoMaskHue)`
- AutoMask.fx:1149 (cost 3): `step(AutoMaskHueStep(tex2Dlod(ReShade::BackBuffer, float4(uvN, 0.0, 0.0)).rgb, rgbCentre), AutoMaskHue)`
- AutoMask.fx:1194 (cost 7, only explicit fma/modifiers): `nearby + step(0.5, centre.x)`
- AutoMask.fx:1204 (cost 5): `float4(mask, nearby / 255.0, claimed, lumaCentre)`
- AutoMask.fx:1246 (cost 13): `texcoord + float2(0.0, float(i) * texel.y)`
- AutoMask.fx:1251 (cost 19, search limit hit (levels complete to 8 of 24), only explicit fma/modifiers): `max(AutoMaskEdgeKeep(row.a, lumaCentre, inRange), 0.0 != float(inRange) ? contourLift * step(0.5, row.z) : 0.0)`
- AutoMask.fx:1256 (cost 5): `nearby + row.y * 255.0`
- AutoMask.fx:1263 (cost 8): `max(mask, row.x * keep)`
- AutoMask.fx:1273 (cost 5, only explicit fma/modifiers): `2.0 * reach + 1.0`
- AutoMask.fx:1274 (cost 8): `max(reach + 1.0, 3.0)`
- AutoMask.fx:1275 (cost 12): `max(rowCount, max(column, max(diagDown, diagUp)))`
- AutoMask.fx:1275 (cost 16, search limit hit (levels complete to 8 of 20)): `max(centre.y * 255.0, max(column, max(diagDown, diagUp)))`
- AutoMask.fx:1296 (cost 24, search limit hit (levels complete to 8 of 30), only explicit fma/modifiers): `0.0 != float(AutoMaskEstablished) ? (mask > 0.5 ? (centre.z > 0.5 ? 1.0 : 0.6) : 0.0) : mask`
- AutoMask.fx:1307 (cost 3): `step(0.5, tex2D(AutoHistory, uv).w)`
- AutoMask.fx:1315 (cost 17): `float4(frame * (1.0 - mask), 1.0)`
- AutoMask.fx:1315 (cost 17): `float4(tex2D(ReShade::BackBuffer, texcoord).xyz * (1.0 - AutoMaskPublished(texcoord)), 1.0)`
- AutoMask.fx:1408 (cost 54, search limit hit (levels complete to 9 of 70)): `floor(uv * float2(3.0, 5.0))`
- AutoMask.fx:1421 (cost 24, search limit hit (levels complete to 8 of 30)): `lerp(color, tint, AutoMaskDigit((local - 0.14) * (1.0 / 0.72), digit))`
- AutoMask.fx:1432 (cost 20, search limit hit (levels complete to 8 of 25)): `stored.w >= 0.5 ? stored.xyz : live`
- AutoMask.fx:1440 (cost 3): `step(0.5, accum.x)`
- AutoMask.fx:1441 (cost 5): `saturate(accum.z * UIDebugGain)`
- AutoMask.fx:1445 (cost 8, only explicit fma/modifiers): `float(UIDebugMotion) != 0.0 ? changed : verdict`
- AutoMask.fx:1445 (cost 13, search limit hit (levels complete to 9 of 16), only explicit fma/modifiers): `float(UIDebugMotion) != 0.0 ? saturate(accum.z * UIDebugGain) : verdict`
- AutoMask.fx:1446 (cost 18): `float(UIDebugMotion) != 0.0 ? float3(1.0, 0.0, 0.0) : float3(0.0, 1.0, 0.0)`
- AutoMask.fx:1451 (cost 18): `confidence >= 0.5 ? float3(0.0, 1.0, 1.0) : float3(1.0, 0.0, 1.0)`
- AutoMask.fx:1452 (cost 3): `confidence > 0.0 ? 1.0 : 0.0`
- AutoMask.fx:1459 (cost 3): `step(0.5, stored.w)`
- AutoMask.fx:1467 (cost 36, search limit hit (levels complete to 11 of 46)): `verdict >= 0.5 ? float3(0.0, 1.0, 0.0) : (held > 0.5 ? float3(1.0, 0.0, 1.0) : float3(0.25, 0.5, 1.0))`
- AutoMask.fx:1479 (cost 12): `dot(stored.xyz, float3(0.299, 0.587, 0.114))`
- AutoMask.fx:1487 (cost 11): `texcoord + float2(float(ox), float(oy)) * texel`
- AutoMask.fx:1489 (cost 9): `abs(AutoMaskLuma(tex2Dlod(AutoHistory, float4(uv, 0.0, 0.0)).rgb) - ownLuma) * 255.0`
- AutoMask.fx:1497 (cost 3): `0.0 != float(crossed) ? 1.0 : 0.0`
- AutoMask.fx:1508 (cost 88, search limit hit (levels complete to 7 of 116)): `sin(AutoMaskDepthFOV * 0.017453292 * 0.5) / cos(AutoMaskDepthFOV * 0.017453292 * 0.5) * float2(BUFFER_WIDTH * (1.0 / BUFFER_HEIGHT), 1.0)`
- AutoMask.fx:1509 (cost 24, search limit hit (levels complete to 11 of 30)): `float2(1.0 / BUFFER_WIDTH / depthScale, 0.0)`
- AutoMask.fx:1510 (cost 24, search limit hit (levels complete to 11 of 30)): `float2(0.0, 1.0 / BUFFER_HEIGHT / depthScale)`
- AutoMask.fx:1541 (cost 54, search limit hit (levels complete to 9 of 70)): `(texcoord - levelMin) / cellSize`
- AutoMask.fx:1542 (cost 10, only explicit fma/modifiers): `float(UIDebugLevelsUnmasked) != 0.0 ? level.xz.y : level.xz.x`
- AutoMask.fx:1543 (cost 10, only explicit fma/modifiers): `float(UIDebugLevelsUnmasked) != 0.0 ? level.yw.y : level.yw.x`
- AutoMask.fxh:61 (cost 68, search limit hit (levels complete to 8 of 89)): `depth * float3(offset * halfAngle, 1.0) * rsqrt(dot(float3(offset * halfAngle, 1.0), float3(offset * halfAngle, 1.0)))`
- AutoMask.fxh:61 (cost 59, search limit hit (levels complete to 8 of 77)): `depth * ray * rsqrt(dot(ray, ray))`
- AutoMask.fxh:70 (cost 12): `dot(a, a)`
- AutoMask.fxh:71 (cost 12): `dot(b, b)`
- AutoMask.fxh:74 (cost 101, search limit hit (levels complete to 7 of 133)): `(a * rsqrt(la)).yzx * (b * rsqrt(lb)).zxy - (a * rsqrt(la)).zxy * (b * rsqrt(lb)).yzx`
- AutoMask.fxh:75 (cost 12): `dot(cr, cr)`
- AutoMask.fxh:76 (cost 56, search limit hit (levels complete to 8 of 73)): `lenSq > 1e-12 ? abs(cr * rsqrt(lenSq)) : 0.0`
- AutoMask.fxh:76 (cost 68, search limit hit (levels complete to 8 of 89)): `dot(cr, cr) > 1e-12 ? abs(cr * rsqrt(dot(cr, cr))) : 0.0`
- AutoMask.fxh:109 (cost 8): `min(0.0, conf + cost)`
- AutoMask.fxh:111 (cost 8): `min(1.0, conf + earn)`
- AutoMask.fxh:122 (cost 17, search limit hit (levels complete to 8 of 21)): `max(conf, -cost * AutoMaskMoveMemory * (1.0 - float(stable)))`

## Skipped statements

| reason | count |
|---|---|
| copy or constant | 97 |
| ReShade's copy of a call argument | 47 |
| one instruction (value used several times) | 12 |
| boolean value | 8 |
| loop header | 7 |
| non-float arithmetic (int) | 6 |
| one instruction (value used once) | 5 |
| non-float variable (int) | 3 |
| non-float variable (bool) | 3 |
| compile-time constant expression | 3 |
| window: a temporary is used under other settings | 2 |
| non-float texture fetch | 2 |
| non-float arithmetic (uint) | 2 |
| no assignment | 2 |
| window: non-float variable (bool) | 1 |
| uses a macro (a setting) 'AutoMaskTargetFPS' | 1 |
| one instruction (value not used) | 1 |
| not a simple statement | 1 |
| non-float constant (bool) | 1 |
| assignment shape | 1 |
| access chain | 1 |
