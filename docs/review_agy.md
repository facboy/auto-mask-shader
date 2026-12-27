# Code Review: Shaders and Tools

## 1. Scope & Verification Limits

Files reviewed:

- `Shaders/AutoMask.fx`
- `Shaders/AutoMask.fxh`
- `tools/verify_shaders.py`
- `tools/fxc_endpoint.py`
- `tools/fxc.lock`
- `tools/fxc-endpoint.example.toml`
- `tools/pyproject.toml`

Verification ran static review, `uv run tools/verify_shaders.py check-docs`, and `uv run tools/verify_shaders.py check --hashes` against the pinned `fxc` endpoint (`Microsoft (R) HLSL Shader Compiler 10.1`, `fxc.exe 3c1d8f3aa0d1c970`). All 32 variants compiled with bytecode, zero warnings, and matching instruction-count histograms. No in-game ReShade run was performed.

### Compile Check Summary

- Compiler identity: matches `tools/fxc.lock` (`fxc.exe 3c1d8f3aa0d1c970`).
- Result: `PASS -- every entry point compiled, with bytecode and a matching histogram` (32/32 variants, 0 warnings).
- Representative instruction counts (`AutoMaskAntiBloom=1`, `AutoMaskEdgeHold=0`):
  - `default`: `PS_Accum` 90, `PS_Motion` 27, `PS_MotionAvg` 24, `PS_DilateH` 166, `PS_DilateV` 77, `PS_AntiBloom` 7, `PS_Restore` 6.
  - `diagnostics`: `PS_Restore` 119 (other passes match `default`).
  - `default-compute`: `CS_Accum` 195, `CS_Finish` 66, `PS_DilateH` 170, `PS_DilateV` 77, `PS_AntiBloom` 7, `PS_Restore` 6.
  - `diagnostics-compute`: `CS_Accum` 221, `CS_Finish` 77, `PS_DilateH` 170, `PS_DilateV` 77, `PS_AntiBloom` 7, `PS_Restore` 205.
  - `default-depth`: `PS_Accum` 161, `PS_DilateH` 166, `PS_DilateV` 81 (other passes match `default`).
  - `diagnostics-depth`: `PS_Restore` 170.
  - `default-compute-depth`: `CS_Accum` 268, `CS_Finish` 66, `PS_DilateH` 170, `PS_DilateV` 81, `PS_AntiBloom` 7, `PS_Restore` 6.
  - `diagnostics-compute-depth`: `CS_Accum` 294, `CS_Finish` 77, `PS_DilateH` 170, `PS_DilateV` 81, `PS_AntiBloom` 7, `PS_Restore` 254.
- `*-edge` variants (`AutoMaskEdgeHold=1`) enable `texAutoEdgeA`/`texAutoEdgeB` (`PS_DilateH` 267 on `default-compute-depth-edge`, `PS_DilateV` 83).
- `antibloom-off*` variants drop `PS_AntiBloom` with identical instruction counts and hashes on remaining entry points.

## 2. Shaders (`Shaders/AutoMask.fx` & `Shaders/AutoMask.fxh`)

### High / Correctness

- **`UIDebugContour` samples post-anti-bloom `ReShade::BackBuffer` (`AutoMask.fx:1358-1379`).** `PS_Restore` reads `live` and `ReShade::BackBuffer` at neighbour taps after `PS_AntiBloom` blacks every claimed pixel to `(0, 0, 0)` and downstream effects run. The luma-step test compares against black instead of the untouched HUD colour; sample `AutoHistory` instead. Secondary discrepancies: `step(AutoMaskEdge, stepLuma)` tests `>=` while `AutoMaskEdgeKeep` tests `<=` (so crossing adds `>`), and the loop checks only a 4-way cross on `AutoAccumB.r` rather than the separable closing's `claimed` flag.
- **[Fixed] `PS_DilateH` double-counts the centre pixel in `nearby` (`AutoMask.fx:960, 1059`).** `nearby` initializes to `step(0.5, centre.r)` and later executes `nearby += step(0.5, edge)`. Any pixel claimed by both the accumulator and `AutoMaskEdgeHold` contributes `2` to `texAutoDilate.g`, inflating `rowCount` and neighbours' `nearby` box counts in `PS_DilateV`. Resolved: `nearby` starts at `0.0` and adds `max(step(0.5, centre.r), step(0.5, edge))` once.
- **[Fixed] `upright` exclusion diverges between `CS_Accum` and `PS_Accum`/`PS_Motion` (`AutoMask.fx:601-608, 845, 859-862`).** `CS_Accum` drops `upright` pixels from both `groupChanged` and `groupActive`. `PS_Accum` zeroed `.a` (`eligible`) for `upright` pixels while leaving `motion` in `.b`, so `PS_Motion` still counted changed `upright` pixels. Resolved: `PS_Accum` publishes `upright ? 0.0 : motion` in `.b`.
- **[Fixed] `AutoMaskDepthInvariant` edge cases (`AutoMask.fxh:47-52`, `AutoMask.fx:552-561, 804-813`).** `normalize(cross(px - p, py - p))` divided by zero (`NaN`) on unbound `0.0` depth or clamped screen edges, and wide FOV with constant `1.0` depth dropped outer pixels from picture motion. Resolved: `AutoMaskDepthInvariant` and `UIDebugDepthNormal` guard `lenSq <= 1e-12`, and `CS_Accum`/`PS_Accum` compute `upright` only when `depthNow > 1e-5 && depthNow < 0.999`.
- **[Fixed] `AutoMask` UI category split by `Held edges` (`AutoMask.fx:163-286`).** `AutoMaskDilate`, `AutoMaskEdge`, and `AutoMaskContour` use `ui_category = "AutoMask"`, followed by the five `Held edges` uniforms, followed by `AutoMaskDrift`, `AutoMaskNeighbour`, and `AutoMaskEps` using `ui_category = "AutoMask"` again. Because ReShade treats a category as a contiguous run, this renders two separate `AutoMask` headings. Resolved: `Held edges` sits after `Retention`, leaving `AutoMask` one contiguous run.

### Medium / Architecture, Diagnostics & Performance

- **[Fixed] Unconditional `texAutoEdgeA`/`texAutoEdgeB` allocation and MRT writes (`AutoMask.fx:375-382, 926-933, 1068, 1075-1081, 1138, 1495-1520`).** Two full-resolution `R16F` targets (14.75 MB at 1440p, 33.18 MB at 4K) were allocated and written every frame even with `AutoMaskEdgeHold` off. Resolved: `AutoMaskEdgeHold` is a `#ifndef` switch (default `0`) guarding its uniforms, targets, samplers, helpers, and MRT bindings; `default` `PS_DilateH` drops from 270 to 166 instructions and `PS_DilateV` from 79 to 77.
- **`UIDebugProvenance` mislabels held-edge pixels (`AutoMask.fx:1344-1356`).** A pixel claimed by `AutoMaskEdgeHold` (`verdict < 0.5`, `stored.a == 1.0`) renders magenta (retention) when `AutoMaskEstablished` is on, and blue (grow radius) when `AutoMaskEstablished` is off.
- **Redundant `#if AutoMaskDiagnostics == 1` and step-readout guard (`AutoMask.fx:1317, 1398-1425`).** Line 1409 nests `#if AutoMaskDiagnostics == 1` inside an already-open `#if AutoMaskDiagnostics == 1` block. Because the step readout (`AutoMaskAutoStep`) sits inside the outer guard (and `AutoMaskDigit`/`AutoMaskCellDigit` at line 1277 require `AutoMaskDiagnostics == 1`), the step readout does not draw when `AutoMaskDiagnostics == 0`, contradicting `AGENTS.md`.

### Low / Cleanup & Consistency

- **Dead `(1.0 - stable)` in `AutoMaskDecay` (`AutoMask.fxh:79, 84`).** Inside the `else` branch of `if (stable)`, `stable` is `false`, so `(1.0 - stable)` is identically `1.0`.
- **Missing `[branch]` on uniform-gated texture blocks.** `if (AutoMaskEdgeHold)` (`AutoMask.fx:1037`, 10 taps) and `if (AutoMaskNeighbour)` (`AutoMask.fx:582, 825`, 4 taps) omit `[branch]`, unlike `AutoMaskEstablished`, `AutoMaskIsolated`, `AutoMaskAutoStep`, and `!AutoMaskDepthOnly`.
- **Doc/code mismatch on `AutoMaskDensity` widget (`AutoMask.fx:313`).** Declares `__UNIFORM_DRAG_FLOAT1`, whereas `docs/editing-conventions.md` describes it as `__UNIFORM_INPUT_FLOAT1`.
- **Minor UV consistency (`AutoMask.fx:1403, 1413`).** `AutoStep` and `AutoLevel` in `PS_Restore` sample `float2(0.5, 0.0)` instead of `float2(0.5, 0.5)`.

## 3. Tools (`tools/fxc_endpoint.py` & `tools/verify_shaders.py`)

### `tools/fxc_endpoint.py`

- **[Fixed in `8d009e8`] Negative `Content-Length` bypasses `MAX_BODY` (`fxc_endpoint.py:282-291`).** `int(length)` accepted negative values, passing `size > MAX_BODY` and calling `self.rfile.read(size)`. Resolved: reject `size < 0` with `400`.
- **[Fixed in `8d009e8`] `guard_includes` Windows path and `<...>` gaps (`fxc_endpoint.py:70, 74, 183-197`).** Root-relative Windows paths (`\Windows\...`), drive-relative paths (`C:foo.h`), and angle-bracket `#include <...>` bypassed the check. Resolved: match quoted and angle-bracket includes, normalize slashes, and reject `:`, leading `/`, or `..`.
- **[Fixed in `8d009e8`] HTTP/1.1 keep-alive desync on early errors (`fxc_endpoint.py:264, 279-291`).** Returning `401`, `404`, or `413` on `POST` without draining the request body or closing the connection risked desync. Resolved: set `close_connection = True` and send `Connection: close` for `status >= 400`.
- **[Fixed in `8d009e8`] Temp directory cleanup (`fxc_endpoint.py:328-331`).** `glob("*")` + `unlink()` + `rmdir()` failed if a subdirectory existed. Resolved: `tempfile.TemporaryDirectory`.

### `tools/verify_shaders.py`

- **[Fixed in `8d009e8`] `without_comments` leaves strings and `/* ... */` comments intact (`verify_shaders.py:1061, 1179-1215, 1244, 1378`).** `MISSPELLED_STORAGE`, `MISSPELLED_STORAGE_ACCESS`, `NOT_IN_RESHADE_CALL`, `guard_storage_index`, `technique_bindings`, and `include_names` called `without_comments` rather than `drop_comments_and_strings`. Resolved: `without_comments` strips `/* ... */`, and code guards call `drop_comments_and_strings`.
- **[Fixed in `8d009e8`] `d3dcompiler_path` WSL gap (`verify_shaders.py:601-608`).** Only checked `C:\Windows`. Resolved: check `/mnt/c/Windows` as well.
- **[Fixed in `8d009e8`] `source_prose_lines` skips trailing inline `//` comments (`verify_shaders.py:962-964`).** `line.strip().startswith("//")` ignored comments after code. Resolved: blank string literals and slice from `//`.
- **[Fixed in `8d009e8`] Minor hardening.** Added `timeout=60` in `cmd_init`, extended `PIXEL_ENTRY_POINT` for scalar `float` and `SV_Target[0-7]`, and fail loudly on unbalanced parentheses in `call_arguments`.

### Well-Engineered Aspects

- Server-side argv reconstruction and per-file SHA-256 verification in `tools/fxc_endpoint.py`.
- Compiler identity pinning in `tools/fxc.lock`.
- Loud-failure guards in `tools/verify_shaders.py`: `RESERVED_WORD`, `NOT_IN_RESHADE`, `MISSPELLED_STORAGE`, instruction-count vs histogram cross-check, and the 32-variant matrix.

## 4. Prioritized Action Items

1. Fix `UIDebugContour` (`AutoMask.fx:1358-1379`) to sample `AutoHistory` and match the closing's boundary inequality and claim semantics.
2. [Fixed] Fix `PS_DilateH` (`AutoMask.fx:960, 1059`) so a pixel claimed by both accumulator and `AutoMaskEdgeHold` is counted once in `nearby`.
3. [Fixed] Align `upright` exclusion between `PS_Accum`/`PS_Motion` and `CS_Accum` (`AutoMask.fx:601-608, 845, 859-862`).
4. [Fixed] Guard `AutoMaskDepthInvariant` (`AutoMask.fxh:47-52`) against zero-length normals and unbound constant depth.
5. [Fixed] Move the `Held edges` uniforms (`AutoMask.fx:185-237`) out of the middle of the `AutoMask` category so `AutoMask` renders as one contiguous heading.
6. [Fixed in `8d009e8`] Reject negative `Content-Length`, close connections on early `POST` errors, and tighten `guard_includes` in `tools/fxc_endpoint.py`.
7. [Fixed] Gate `texAutoEdgeA`/`texAutoEdgeB` behind a `#if` switch (or remove the targets) per `AGENTS.md`.
8. Fix `UIDebugProvenance` held-edge labelling, remove the redundant nested `#if AutoMaskDiagnostics == 1` (and align the step-readout guard with `AGENTS.md`).
9. [Fixed in `8d009e8`] Switch `tools/verify_shaders.py` guards from `without_comments` to `drop_comments_and_strings`, add WSL fallback in `d3dcompiler_path`, and add a timeout in `cmd_init`.
10. Clean up minor items: drop dead `(1.0 - stable)` in `AutoMaskDecay`, add `[branch]` on `AutoMaskEdgeHold`/`AutoMaskNeighbour`, align `AutoMaskDensity` doc vs widget, sample `(0.5, 0.5)` for `AutoStep`/`AutoLevel`, and use `TemporaryDirectory` in `fxc_endpoint.py` (done in `8d009e8`).
