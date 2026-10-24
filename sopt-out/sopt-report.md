# sopt report

- Effects: 1 parsed, 0 failed
- Regions searched: 34, with cheaper variants: 13
- Cost model: nvidia-blackwell
- Variant effects re-parsed: 7, failed: 0
- Time: 1136.3 s

Costs are the static cost model's (quarter-VALU units for rdna3); amd / nv are measured instructions (fxstat + RGA, ptxas + nvdisasm), with the change against the original (row 0); amd vgpr / nv regs: registers of the measured shader (whole-shader counts with the test scaffolding, so only the change against row 0 matters: more registers can mean fewer waves in flight). Classes: bit-exact; 8-bit identical; within budget; too exact (outside the budget only where at least as close to exact math as the original); less accurate (listed for you to judge by its error); "more accurate": at most a quarter of the original's error against exact math, "(not faster)": kept for its accuracy at up to one instruction more. spirv / dxbc (--backends): instructions after the compilers' optimizers (SPIR-V: fxstat's spirv-opt passes; DXBC: Microsoft's fxc -O3, what DX9-DX11 games get), "same" = identical code to the original's there, i.e. the compiler already does it on that backend. "vs exact" is the max error against exact math. "auto" marks what SOPT_AUTO = 1 selects on that vendor. Ranges marked *assumed* are defaults, not facts: check them before using a variant.

Scheduling (regions with uniforms or texture fetches): "perf. mode" is the cost with ReShade's performance mode on (uniforms are constants there); tail: the cost of the work that waits for the last texture fetch (shorter lets the GPU do more while the samples arrive). "faster in performance mode" / "better scheduling" variants are not faster otherwise (at most one instruction slower where measured); like the other "(not faster)" ones, SOPT_AUTO never picks them.

## Classical rewrites

Source changes before the superoptimizer, each under its own switch (0 = original, 1 = rewritten; SOPT_ALL sets it like the variants). amd: the effect's pixel / compute shaders measured (RGA) with the switch off and on, scratch: spilled registers in memory, reads: texture / memory reads.

| switch | where | rewrite | amd | scratch | reads | amd, performance mode |
|---|---|---|---|---|---|---|
| `SOPT_AutoMask_V952` | AutoMask.fx:952 (PS_DilateH) | pixel shader math to the vertex shader sopt_VS_PS_DilateH (2 flat (uniforms only)) | - | - | - | - |
| `SOPT_AutoMask_V1122` | AutoMask.fx:1122 (PS_DilateV) | pixel shader math to the vertex shader sopt_VS_PS_DilateV (2 flat (uniforms only)) | - | - | - | - |

## Regions with variants

### `SOPT_AutoMask_776` — AutoMask.fx:776 (PS_Accum)

```hlsl
	float3 nowLevels = round(now * 255.0);
```

Inputs:
- `now` in [0, 1] grid 255 — BackBuffer (8-bit SDR assumed)

Budget: rel 1e-06 (intermediate value). Original cost 81. Original's max error vs exact math: 0.

| # | code | cost | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|
| 0 | `round(now * 255.0)` | 81 | original | 0 | 0 | |
| 1 | `now * 255.0` | 12 (-85%) | bit-exact; only where `BUFFER_COLOR_BIT_DEPTH == 8 && BUFFER_COLOR_SPACE <= 1` | 0 | 0 | all points |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN (1.9%) | AMD RDNA 2 (2.8%) | AMD RDNA 3 (2.3%) | AMD RDNA 4 (2.4%) | NVIDIA Maxwell 1 (0.0%) | NVIDIA Maxwell 2 (0.2%) | NVIDIA Pascal (4.3%) | NVIDIA Turing (9.6%) | NVIDIA Ampere (17.4%) | NVIDIA Ada (20.2%) | NVIDIA Blackwell (23.0%) | Intel Gen7.5 (0.0%) | Intel Gen9 (0.9%) | Intel Gen12 (1.8%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 24 | 24 | 36 | 36 | 42 | 42 | 42 | 48 | 84 | 84 | 81 | 24 | 24 | 24 | 24 | |
| 1 | **-50%** | **-50%** | **-67%** | **-67%** | **-71%** | **-71%** | **-71%** | **-75%** | **-86%** | **-86%** | **-85%** | **-50%** | **-50%** | **-50%** | **-50%** | -79.6% |

Shares: Steam Hardware & Software Survey, September 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_777` — AutoMask.fx:777 (PS_Accum)

```hlsl
	float3 beforeLevels = round(before * 255.0);
```

Inputs:
- `before` in [0, 1] grid 255 — 8-bit texture

Budget: rel 1e-06 (intermediate value). Original cost 81. Original's max error vs exact math: 0.

| # | code | cost | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|
| 0 | `round(before * 255.0)` | 81 | original | 0 | 0 | |
| 1 | `before * 255.0` | 12 (-85%) | bit-exact | 0 | 0 | all points |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN (1.9%) | AMD RDNA 2 (2.8%) | AMD RDNA 3 (2.3%) | AMD RDNA 4 (2.4%) | NVIDIA Maxwell 1 (0.0%) | NVIDIA Maxwell 2 (0.2%) | NVIDIA Pascal (4.3%) | NVIDIA Turing (9.6%) | NVIDIA Ampere (17.4%) | NVIDIA Ada (20.2%) | NVIDIA Blackwell (23.0%) | Intel Gen7.5 (0.0%) | Intel Gen9 (0.9%) | Intel Gen12 (1.8%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 24 | 24 | 36 | 36 | 42 | 42 | 42 | 48 | 84 | 84 | 81 | 24 | 24 | 24 | 24 | |
| 1 | **-50%** | **-50%** | **-67%** | **-67%** | **-71%** | **-71%** | **-71%** | **-75%** | **-86%** | **-86%** | **-85%** | **-50%** | **-50%** | **-50%** | **-50%** | -79.6% |

Shares: Steam Hardware & Software Survey, September 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_777_782` — AutoMask.fx:777-782 (PS_Accum)

```hlsl
	float3 beforeLevels = round(before * 255.0);
	float3 diff = abs(nowLevels - beforeLevels);
```

Inputs:
- `nowLevels` in [0, 255] — derived
- `before` in [0, 1] grid 255 — 8-bit texture

Budget: rel 1e-06 (intermediate value). Original cost 96. Original's max error vs exact math: 7.63e-06.

| # | code | cost | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|
| 0 | `abs(nowLevels - round(before * 255.0))` | 96 | original | 0 | 7.63e-06 | |
| 1 | `abs(nowLevels - (mad(before, 255.0, 12582912.0) - 12582912.0))` | 39 (-59%) | bit-exact | 0 | 7.63e-06 | sampled |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN (1.9%) | AMD RDNA 2 (2.8%) | AMD RDNA 3 (2.3%) | AMD RDNA 4 (2.4%) | NVIDIA Maxwell 1 (0.0%) | NVIDIA Maxwell 2 (0.2%) | NVIDIA Pascal (4.3%) | NVIDIA Turing (9.6%) | NVIDIA Ampere (17.4%) | NVIDIA Ada (20.2%) | NVIDIA Blackwell (23.0%) | Intel Gen7.5 (0.0%) | Intel Gen9 (0.9%) | Intel Gen12 (1.8%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 39 | 39 | 54 | 54 | 66 | 66 | 66 | 63 | 99 | 99 | 96 | 39 | 39 | 39 | 39 | |
| 1 | = | = | **-17%** | **-17%** | **-27%** | **-27%** | **-27%** | **-38%** | **-61%** | **-61%** | **-59%** | = | = | = | = | -48.5% |

Shares: Steam Hardware & Software Survey, September 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_777_783` — AutoMask.fx:777-783 (PS_Accum)

```hlsl
	float3 beforeLevels = round(before * 255.0);
	float3 diff = abs(nowLevels - beforeLevels);
	float maxDiff = max(diff.r, max(diff.g, diff.b));
```

Inputs:
- `nowLevels` in [0, 255] — derived
- `before` in [0, 1] grid 255 — 8-bit texture

Budget: exact (used in a comparison). Original cost 107.

| # | code | cost | class | max abs err | verified |
|---|---|---|---|---|---|
| 0 | `max(abs(nowLevels - round(before * 255.0)).x, max(abs(nowLevels - round(before * 255.0)).y, abs(nowLevels - round(before * 255.0)).z))` | 107 | original | 0 | |
| 1 | `max(abs(nowLevels - (mad(before, 255.0, 12582912.0) - 12582912.0)).x, max(abs(nowLevels - (mad(before, 255.0, 12582912.0) - 12582912.0)).y, abs(nowLevels - (mad(before, 255.0, 12582912.0) - 12582912.0)).z))` | 50 (-53%) | bit-exact | 0 | sampled |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN (1.9%) | AMD RDNA 2 (2.8%) | AMD RDNA 3 (2.3%) | AMD RDNA 4 (2.4%) | NVIDIA Maxwell 1 (0.0%) | NVIDIA Maxwell 2 (0.2%) | NVIDIA Pascal (4.3%) | NVIDIA Turing (9.6%) | NVIDIA Ampere (17.4%) | NVIDIA Ada (20.2%) | NVIDIA Blackwell (23.0%) | Intel Gen7.5 (0.0%) | Intel Gen9 (0.9%) | Intel Gen12 (1.8%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 40 | 40 | 56 | 56 | 64 | 64 | 68 | 64 | 106 | 106 | 101 | 50 | 44 | 44 | 44 | |
| 1 | = | = | **-16%** | **-16%** | **-28%** | **-28%** | **-26%** | **-38%** | **-57%** | **-57%** | **-56%** | = | = | = | = | -45.9% |

Shares: Steam Hardware & Software Survey, September 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_957` — AutoMask.fx:957 (PS_DilateH)

```hlsl
	float r = floor(AutoMaskDilate + 0.5);
```

Inputs:
- `AutoMaskDilate` in [0, 3] — ui_min/ui_max

Budget: exact (used in a comparison). Original cost 27.

| # | code | cost | perf. mode | tail | class | max abs err | verified |
|---|---|---|---|---|---|---|---|
| 0 | `floor(AutoMaskDilate + 0.5)` | 27 | 0 | 0 | original | 0 | |
| 1 | `AutoMaskDilate + 0.5 + 12582912.0 - 12582912.0 - saturate((AutoMaskDilate + 0.5 + 12582912.0 - 12582912.0 - (AutoMaskDilate + 0.5)) * 1e+38)` | 25 (-7%) | 0 | 0 | bit-exact | 0 | sampled |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN (1.9%) | AMD RDNA 2 (2.8%) | AMD RDNA 3 (2.3%) | AMD RDNA 4 (2.4%) | NVIDIA Maxwell 1 (0.0%) | NVIDIA Maxwell 2 (0.2%) | NVIDIA Pascal (4.3%) | NVIDIA Turing (9.6%) | NVIDIA Ampere (17.4%) | NVIDIA Ada (20.2%) | NVIDIA Blackwell (23.0%) | Intel Gen7.5 (0.0%) | Intel Gen9 (0.9%) | Intel Gen12 (1.8%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 8 | 8 | 12 | 12 | 14 | 14 | 14 | 16 | 28 | 28 | 27 | 8 | 8 | 8 | 8 | |
| 1 | +200% | +200% | +125% | +125% | +71% | +71% | +71% | +50% | **-14%** | **-14%** | **-11%** | +200% | +200% | +200% | +200% | +23.9% |

Shares: Steam Hardware & Software Survey, September 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_959` — AutoMask.fx:959 (PS_DilateH)

```hlsl
	float reach = max(floor(AutoMaskIsolation + 0.5), 1.0);
```

Inputs:
- `AutoMaskIsolation` in [0, 3] — ui_min/ui_max

Budget: exact (used in a comparison). Original cost 31.

| # | code | cost | perf. mode | tail | class | max abs err | verified |
|---|---|---|---|---|---|---|---|
| 0 | `max(floor(AutoMaskIsolation + 0.5), 1.0)` | 31 | 0 | 0 | original | 0 | |
| 1 | `AutoMaskIsolation + 0.5 + 12582912.0 + (max(AutoMaskIsolation, 1.0) - (AutoMaskIsolation + 0.5 + 12582912.0))` | 20 (-35%) | 0 | 0 | bit-exact | 0 | sampled |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN (1.9%) | AMD RDNA 2 (2.8%) | AMD RDNA 3 (2.3%) | AMD RDNA 4 (2.4%) | NVIDIA Maxwell 1 (0.0%) | NVIDIA Maxwell 2 (0.2%) | NVIDIA Pascal (4.3%) | NVIDIA Turing (9.6%) | NVIDIA Ampere (17.4%) | NVIDIA Ada (20.2%) | NVIDIA Blackwell (23.0%) | Intel Gen7.5 (0.0%) | Intel Gen9 (0.9%) | Intel Gen12 (1.8%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 12 | 12 | 17 | 17 | 19 | 19 | 21 | 18 | 33 | 33 | 31 | 15 | 12 | 12 | 12 | |
| 1 | +67% | +67% | +29% | +29% | +11% | +11% | +10% | = | **-36%** | **-36%** | **-35%** | +53% | +67% | +67% | +67% | -17.4% |

Shares: Steam Hardware & Software Survey, September 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_1127` — AutoMask.fx:1127 (PS_DilateV)

```hlsl
	float r = floor(AutoMaskDilate + 0.5);
```

Inputs:
- `AutoMaskDilate` in [0, 3] — ui_min/ui_max

Budget: exact (used in a comparison). Original cost 27.

| # | code | cost | perf. mode | tail | class | max abs err | verified |
|---|---|---|---|---|---|---|---|
| 0 | `floor(AutoMaskDilate + 0.5)` | 27 | 0 | 0 | original | 0 | |
| 1 | `AutoMaskDilate + 0.5 + 12582912.0 - 12582912.0 - saturate((AutoMaskDilate + 0.5 + 12582912.0 - 12582912.0 - (AutoMaskDilate + 0.5)) * 1e+38)` | 25 (-7%) | 0 | 0 | bit-exact | 0 | sampled |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN (1.9%) | AMD RDNA 2 (2.8%) | AMD RDNA 3 (2.3%) | AMD RDNA 4 (2.4%) | NVIDIA Maxwell 1 (0.0%) | NVIDIA Maxwell 2 (0.2%) | NVIDIA Pascal (4.3%) | NVIDIA Turing (9.6%) | NVIDIA Ampere (17.4%) | NVIDIA Ada (20.2%) | NVIDIA Blackwell (23.0%) | Intel Gen7.5 (0.0%) | Intel Gen9 (0.9%) | Intel Gen12 (1.8%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 8 | 8 | 12 | 12 | 14 | 14 | 14 | 16 | 28 | 28 | 27 | 8 | 8 | 8 | 8 | |
| 1 | +200% | +200% | +125% | +125% | +71% | +71% | +71% | +50% | **-14%** | **-14%** | **-11%** | +200% | +200% | +200% | +200% | +23.9% |

Shares: Steam Hardware & Software Survey, September 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_1128` — AutoMask.fx:1128 (PS_DilateV)

```hlsl
	float reach = max(floor(AutoMaskIsolation + 0.5), 1.0);
```

Inputs:
- `AutoMaskIsolation` in [0, 3] — ui_min/ui_max

Budget: exact (used in a comparison). Original cost 31.

| # | code | cost | perf. mode | tail | class | max abs err | verified |
|---|---|---|---|---|---|---|---|
| 0 | `max(floor(AutoMaskIsolation + 0.5), 1.0)` | 31 | 0 | 0 | original | 0 | |
| 1 | `AutoMaskIsolation + 0.5 + 12582912.0 + (max(AutoMaskIsolation, 1.0) - (AutoMaskIsolation + 0.5 + 12582912.0))` | 20 (-35%) | 0 | 0 | bit-exact | 0 | sampled |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN (1.9%) | AMD RDNA 2 (2.8%) | AMD RDNA 3 (2.3%) | AMD RDNA 4 (2.4%) | NVIDIA Maxwell 1 (0.0%) | NVIDIA Maxwell 2 (0.2%) | NVIDIA Pascal (4.3%) | NVIDIA Turing (9.6%) | NVIDIA Ampere (17.4%) | NVIDIA Ada (20.2%) | NVIDIA Blackwell (23.0%) | Intel Gen7.5 (0.0%) | Intel Gen9 (0.9%) | Intel Gen12 (1.8%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 12 | 12 | 17 | 17 | 19 | 19 | 21 | 18 | 33 | 33 | 31 | 15 | 12 | 12 | 12 | |
| 1 | +67% | +67% | +29% | +29% | +11% | +11% | +10% | = | **-36%** | **-36%** | **-35%** | +53% | +67% | +67% | +67% | -17.4% |

Shares: Steam Hardware & Software Survey, September 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_1332` — AutoMask.fx:1332 (PS_Restore)

```hlsl
	float3 color = lerp(live, stored.rgb, step(0.5, stored.a));
```

Inputs:
- `live` in [0, 1] grid 255 — BackBuffer (8-bit SDR assumed)
- `stored` in [0, 1] grid 255 — 8-bit texture

Budget: rel 1e-06 (intermediate value). Original cost 29. Original's max error vs exact math: 5.96e-08.

| # | code | cost | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|
| 0 | `lerp(live, stored.xyz, step(0.5, stored.w))` | 29 | original | 0 | 5.96e-08 | |
| 1 | `stored.w >= 0.5 ? stored.xyz : live` | 20 (-31%) | within budget, more accurate | 5.96e-08 | 0 | sampled, proven on 28.75% |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN (1.9%) | AMD RDNA 2 (2.8%) | AMD RDNA 3 (2.3%) | AMD RDNA 4 (2.4%) | NVIDIA Maxwell 1 (0.0%) | NVIDIA Maxwell 2 (0.2%) | NVIDIA Pascal (4.3%) | NVIDIA Turing (9.6%) | NVIDIA Ampere (17.4%) | NVIDIA Ada (20.2%) | NVIDIA Blackwell (23.0%) | Intel Gen7.5 (0.0%) | Intel Gen9 (0.9%) | Intel Gen12 (1.8%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 44 | 34 | 42 | 42 | 29 | 29 | 31 | 26 | 29 | 29 | 27 | 28 | 28 | 31 | 28 | |
| 1 | **-64%** | **-62%** | **-45%** | **-38%** | **-10%** | **-10%** | **-29%** | **-69%** | **-31%** | **-31%** | **-33%** | **-54%** | **-43%** | **-48%** | **-43%** | -38.5% |

Shares: Steam Hardware & Software Survey, September 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_1328_1332` — AutoMask.fx:1328-1332 (PS_Restore)

```hlsl
	float3 live = tex2D(ReShade::BackBuffer, texcoord).rgb;
	float4 stored = tex2D(AutoHistory, texcoord);
	float3 color = lerp(live, stored.rgb, step(0.5, stored.a));
```

Inputs:
- `tex2D(ReShade::BackBuffer, texcoord).xyz` in [0, 1] grid 255 — BackBuffer (8-bit SDR assumed)
- `tex2D(AutoHistory, texcoord)` in [0, 1] grid 255 — 8-bit texture

Budget: rel 1e-06 (intermediate value). Original cost 29. Original's max error vs exact math: 5.96e-08.

| # | code | cost | perf. mode | tail | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|---|---|
| 0 | `lerp(tex2D(ReShade::BackBuffer, texcoord).xyz, tex2D(AutoHistory, texcoord).xyz, step(0.5, tex2D(AutoHistory, texcoord).w))` | 29 | 29 | 29 | original | 0 | 5.96e-08 | |
| 1 | `tex2D(AutoHistory, texcoord).w >= 0.5 ? tex2D(AutoHistory, texcoord).xyz : tex2D(ReShade::BackBuffer, texcoord).xyz` | 20 (-31%) | 20 (-31%) | 20 (-31%) | within budget, more accurate | 5.96e-08 | 0 | sampled, proven on 28.76% |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN (1.9%) | AMD RDNA 2 (2.8%) | AMD RDNA 3 (2.3%) | AMD RDNA 4 (2.4%) | NVIDIA Maxwell 1 (0.0%) | NVIDIA Maxwell 2 (0.2%) | NVIDIA Pascal (4.3%) | NVIDIA Turing (9.6%) | NVIDIA Ampere (17.4%) | NVIDIA Ada (20.2%) | NVIDIA Blackwell (23.0%) | Intel Gen7.5 (0.0%) | Intel Gen9 (0.9%) | Intel Gen12 (1.8%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 44 | 34 | 42 | 42 | 29 | 29 | 31 | 26 | 29 | 29 | 27 | 28 | 28 | 31 | 28 | |
| 1 | **-64%** | **-62%** | **-45%** | **-38%** | **-10%** | **-10%** | **-29%** | **-69%** | **-31%** | **-31%** | **-33%** | **-54%** | **-43%** | **-48%** | **-43%** | -38.5% |

Shares: Steam Hardware & Software Survey, September 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_1328_1450` — AutoMask.fx:1328-1450 (PS_Restore)

```hlsl
	float3 live = tex2D(ReShade::BackBuffer, texcoord).rgb;
	float4 stored = tex2D(AutoHistory, texcoord);
	float3 color = lerp(live, stored.rgb, step(0.5, stored.a));
	return float4(color, 1.0);
```

Applies only while `!(AutoMaskDepthMotion == 1) && !(AutoMaskDiagnostics == 1) && !(AutoMaskCompute == 1) && !(AutoMaskDiagnostics == 1)` (preprocessor).

Inputs:
- `tex2D(ReShade::BackBuffer, texcoord).xyz` in [0, 1] grid 255 — BackBuffer (8-bit SDR assumed)
- `tex2D(AutoHistory, texcoord)` in [0, 1] grid 255 — 8-bit texture

Budget: color8, max code diff 0 (pixel shader output, back buffer (8-bit SDR), no blending). Original cost 30. Original's max error vs exact math: 5.96e-08.

| # | code | cost | perf. mode | tail | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|---|---|
| 0 | `float4(lerp(tex2D(ReShade::BackBuffer, texcoord).xyz, tex2D(AutoHistory, texcoord).xyz, step(0.5, tex2D(AutoHistory, texcoord).w)), 1.0)` | 30 | 30 | 30 | original | 0 | 5.96e-08 | |
| 1 | `float4(tex2D(AutoHistory, texcoord).w >= 0.5 ? tex2D(AutoHistory, texcoord).xyz : tex2D(ReShade::BackBuffer, texcoord).xyz, 1.0)` | 21 (-30%) | 21 (-30%) | 21 (-30%) | 8-bit identical, more accurate | 5.96e-08 | 0 | sampled |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN (1.9%) | AMD RDNA 2 (2.8%) | AMD RDNA 3 (2.3%) | AMD RDNA 4 (2.4%) | NVIDIA Maxwell 1 (0.0%) | NVIDIA Maxwell 2 (0.2%) | NVIDIA Pascal (4.3%) | NVIDIA Turing (9.6%) | NVIDIA Ampere (17.4%) | NVIDIA Ada (20.2%) | NVIDIA Blackwell (23.0%) | Intel Gen7.5 (0.0%) | Intel Gen9 (0.9%) | Intel Gen12 (1.8%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 44 | 34 | 42 | 42 | 29 | 29 | 31 | 26 | 29 | 29 | 27 | 28 | 28 | 31 | 28 | |
| 1 | **-64%** | **-62%** | **-45%** | **-38%** | **-10%** | **-10%** | **-29%** | **-69%** | **-31%** | **-31%** | **-33%** | **-54%** | **-43%** | **-48%** | **-43%** | -38.5% |

Shares: Steam Hardware & Software Survey, September 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_8` — AutoMask.fxh:8 (AutoMaskDeadband)

```hlsl
	return max(ceil(AutoMaskEps), 1.0);
```

Inputs:
- `AutoMaskEps` in [1, 8] — ui_min/ui_max

Budget: rel 1e-06 (returned value). Original cost 27. Original's max error vs exact math: 0.

| # | code | cost | perf. mode | tail | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|---|---|
| 0 | `max(ceil(AutoMaskEps), 1.0)` | 27 | 0 | 0 | original | 0 | 0 | |
| 1 | `AutoMaskEps + 12582912.0 - 12582912.0 + saturate((AutoMaskEps - (AutoMaskEps + 12582912.0 - 12582912.0)) * 1e+38)` | 21 (-22%) | 0 | 0 | bit-exact | 0 | 0 | sampled |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN (1.9%) | AMD RDNA 2 (2.8%) | AMD RDNA 3 (2.3%) | AMD RDNA 4 (2.4%) | NVIDIA Maxwell 1 (0.0%) | NVIDIA Maxwell 2 (0.2%) | NVIDIA Pascal (4.3%) | NVIDIA Turing (9.6%) | NVIDIA Ampere (17.4%) | NVIDIA Ada (20.2%) | NVIDIA Blackwell (23.0%) | Intel Gen7.5 (0.0%) | Intel Gen9 (0.9%) | Intel Gen12 (1.8%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 8 | 8 | 13 | 13 | 15 | 15 | 17 | 14 | 29 | 29 | 27 | 11 | 8 | 8 | 8 | |
| 1 | +150% | +150% | +69% | +69% | +33% | +33% | +18% | +43% | **-31%** | **-31%** | **-26%** | +82% | +150% | +150% | +150% | +1.9% |

Shares: Steam Hardware & Software Survey, September 2026 (cards without a model of their own left out).

### `SOPT_AutoMask_61` — AutoMask.fxh:61 (AutoMaskRate)

```hlsl
	return 0.504 / max(frames, 1.0);
```

Inputs:
- `frames` in [1, 600] — call sites

Budget: rel 1e-06 (returned value). Original cost 27. Original's max error vs exact math: 5.96e-08.

| # | code | cost | class | max abs err | vs exact | verified |
|---|---|---|---|---|---|---|
| 0 | `0.504 / max(frames, 1.0)` | 27 | original | 0 | 5.96e-08 | |
| 1 | `0.504 * rcp(frames)` | 27 | within budget, faster on other GPUs (same on the chosen one) | 2.98e-08 | 5.96e-08 | proven |

GPU families (static cost models; change against the original, - = faster):

| # | AMD GCN (1.9%) | AMD RDNA 2 (2.8%) | AMD RDNA 3 (2.3%) | AMD RDNA 4 (2.4%) | NVIDIA Maxwell 1 (0.0%) | NVIDIA Maxwell 2 (0.2%) | NVIDIA Pascal (4.3%) | NVIDIA Turing (9.6%) | NVIDIA Ampere (17.4%) | NVIDIA Ada (20.2%) | NVIDIA Blackwell (23.0%) | Intel Gen7.5 (0.0%) | Intel Gen9 (0.9%) | Intel Gen12 (1.8%) | Intel Xe2 (0.0%) | Steam users |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 20 | 15 | 32 | 31 | 15 | 15 | 17 | 14 | 29 | 29 | 27 | 11 | 16 | 15 | 16 | |
| 1 | = | **-7%** | **-3%** | **-3%** | **-7%** | **-7%** | **-18%** | +14% | **-3%** | **-3%** | = | **-27%** | = | = | = | -1.2% |

Shares: Steam Hardware & Software Survey, September 2026 (cards without a model of their own left out).

## Variants on assumed ranges (not written)

Some input has no known range, so the variant was verified on the default range only and may be wrong for real values. Give the ranges in sopt-facts.txt (--facts) or
with --ask, add ui_min/ui_max, or use --assumed.

- AutoMask.fx:799 (assumed: `deadband`): `smoothstep(deadband - 1.0, deadband + 2.0, maxDiff)` -> `saturate((maxDiff - (deadband - 1.0)) * 0.33333334) * (saturate((maxDiff - (deadband - 1.0)) * 0.33333334) * mad(saturate((maxDiff - (deadband - 1.0)) * 0.33333334), -2.0, 3.0))` (cost 52 -> 25)
- AutoMask.fxh:71 (assumed: `held`): `max(held - 0.5, 0.0)` -> `max(0.0, held - 0.5)` (cost 8 -> 8)

## Regions without cheaper variants

- AutoMask.fx:782 (cost 15): `abs(nowLevels - beforeLevels)`
- AutoMask.fx:783 (cost 11): `max(diff.x, max(diff.y, diff.z))`
- AutoMask.fx:801 (cost 13): `(maxDiff < deadband && 0.0 == clipped) ? 1.0 : 0.0`
- AutoMask.fx:828 (cost 24, search limit hit (levels complete to 7 of 30)): `step(0.5, tex2D(AutoAccumA, texcoord + float2(texel.x, 0.0)).x) + step(0.5, tex2D(AutoAccumA, texcoord - float2(texel.x, 0.0)).x) + step(0.5, tex2D(AutoAccumA, texcoord + float2(0.0, texel.y)).x) + step(0.5, tex2D(AutoAccumA, texcoord - float2(0.0, texel.y)).x)`
- AutoMask.fx:863 (cost 8): `eligible + max(accum.w, changed)`
- AutoMask.fx:866 (cost 9): `float4(sum * 0.25, 0.25 * eligible, 0.0, 1.0)`
- AutoMask.fx:896 (cost 9): `abs(luma - lumaCentre) * 255.0`
- AutoMask.fx:907 (cost 41, search limit hit (levels complete to 7 of 80)): `(min(abs(now), abs(before)) * 255.0 >= AutoMaskEdgeHoldStep && now * before > 0.0 && 255.0 * abs(now - before) <= AutoMaskEdgeHoldSlack) ? 1.0 : 0.0`
- AutoMask.fx:939 (cost 46, search limit hit (levels complete to 8 of 60)): `a / max(a.x + a.y + a.z, 0.001)`
- AutoMask.fx:940 (cost 46, search limit hit (levels complete to 8 of 60)): `b / max(b.x + b.y + b.z, 0.001)`
- AutoMask.fx:941 (cost 33, search limit hit (levels complete to 7 of 42)): `max(abs(ha.x - hb.x), max(abs(ha.y - hb.y), abs(ha.z - hb.z))) * 100.0`
- AutoMask.fx:1009 (cost 8): `max(mask, neighbour * keep)`
- AutoMask.fx:1102 (cost 7, only explicit fma/modifiers): `nearby + step(0.5, edge)`
- AutoMask.fx:1166 (cost 8): `max(mask, row.x * keep)`
- AutoMask.fx:1176 (cost 5, only explicit fma/modifiers): `2.0 * reach + 1.0`
- AutoMask.fx:1178 (cost 12): `max(rowCount, max(column, max(diagDown, diagUp)))`
- AutoMask.fx:1215 (cost 17, search limit hit (levels complete to 9 of 21)): `float4(frame * (1.0 - mask), 1.0)`
- AutoMask.fxh:74 (cost 8): `min(0.0, conf + cost)`
- AutoMask.fxh:76 (cost 8): `min(1.0, conf + earn)`

## Skipped statements

| reason | count |
|---|---|
| copy or constant | 80 |
| fewer than minOps operations | 36 |
| not a simple statement | 19 |
| function call | 19 |
| non-float variable | 17 |
| uses a macro | 9 |
| assignment shape | 8 |
| boolean value | 4 |
| compile-time constant expression | 3 |
| window: too many inputs | 1 |
| window: non-float variable | 1 |
| window: more than maxOps operations | 1 |
| window: function call | 1 |
| vector select | 1 |
| types | 1 |
| non-float arithmetic | 1 |
| access chain | 1 |
