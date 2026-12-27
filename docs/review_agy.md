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

Verification ran static review, `uv run tools/verify_shaders.py check-docs`, and `uv run tools/verify_shaders.py check --hashes` against the pinned `fxc` endpoint (`Microsoft (R) HLSL Shader Compiler 10.1`, `fxc.exe 3c1d8f3aa0d1c970`). All 16 variants compiled with bytecode, zero warnings, and matching instruction-count histograms. No in-game ReShade run was performed.

### Compile Check Summary

- Compiler identity: matches `tools/fxc.lock` (`fxc.exe 3c1d8f3aa0d1c970`).
- Result: `PASS -- every entry point compiled, with bytecode and a matching histogram` (16/16 variants, 0 warnings).
- Representative instruction counts (`AutoMaskAntiBloom=1`):
  - `default`: `PS_Accum` 90, `PS_Motion` 27, `PS_MotionAvg` 24, `PS_DilateH` 266, `PS_DilateV` 79, `PS_AntiBloom` 7, `PS_Restore` 6.
  - `diagnostics`: `PS_Restore` 121 (other passes match `default`).
  - `default-compute`: `CS_Accum` 195, `CS_Finish` 66, `PS_DilateH` 269, `PS_DilateV` 79, `PS_AntiBloom` 7, `PS_Restore` 6.
  - `diagnostics-compute`: `CS_Accum` 221, `CS_Finish` 77, `PS_DilateH` 269, `PS_DilateV` 79, `PS_AntiBloom` 7, `PS_Restore` 205.
  - `default-depth`: `PS_Accum` 149, `PS_DilateH` 264, `PS_DilateV` 83 (other passes match `default`).
  - `diagnostics-depth`: `PS_Restore` 168.
  - `default-compute-depth`: `CS_Accum` 256, `CS_Finish` 66, `PS_DilateH` 267, `PS_DilateV` 83, `PS_AntiBloom` 7, `PS_Restore` 6.
  - `diagnostics-compute-depth`: `CS_Accum` 283, `CS_Finish` 77, `PS_DilateH` 267, `PS_DilateV` 83, `PS_AntiBloom` 7, `PS_Restore` 252.
- `antibloom-off*` variants drop `PS_AntiBloom` with identical instruction counts and hashes on remaining entry points.

## 2. Shaders (`Shaders/AutoMask.fx` & `Shaders/AutoMask.fxh`)

### High / Correctness

- **`UIDebugContour` samples post-anti-bloom `ReShade::BackBuffer` (`AutoMask.fx:1358-1379`).** `PS_Restore` reads `live` and `ReShade::BackBuffer` at neighbour taps after `PS_AntiBloom` blacks every claimed pixel to `(0, 0, 0)` and downstream effects run. The luma-step test compares against black instead of the untouched HUD colour; sample `AutoHistory` instead. Secondary discrepancies: `step(AutoMaskEdge, stepLuma)` tests `>=` while `AutoMaskEdgeKeep` tests `<=` (so crossing adds `>`), and the loop checks only a 4-way cross on `AutoAccumB.r` rather than the separable closing's `claimed` flag.
- **`PS_DilateH` double-counts the centre pixel in `nearby` (`AutoMask.fx:960, 1059`).** `nearby` initializes to `step(0.5, centre.r)` and later executes `nearby += step(0.5, edge)`. Any pixel claimed by both the accumulator and `AutoMaskEdgeHold` contributes `2` to `texAutoDilate.g`, inflating `rowCount` and neighbours' `nearby` box counts in `PS_DilateV`.
- **`upright` exclusion diverges between `CS_Accum` and `PS_Accum`/`PS_Motion` (`AutoMask.fx:601-608, 845, 859-862`).** `CS_Accum` drops `upright` pixels from both `groupChanged` and `groupActive`. `PS_Accum` zeros `.a` (`eligible`) for `upright` pixels but leaves `motion` in `.b`; `PS_Motion` then computes `eligible += max(accum.a, changed)`, so changed `upright` pixels are still counted in both `sum` and `eligible` on the pixel path.
- **`AutoMaskDepthInvariant` edge cases (`AutoMask.fxh:47-52`, `AutoMask.fx:552-561, 804-813`).** `normalize(cross(px - p, py - p))` divides by zero (`NaN`) when depth is `0.0` (unbound) or at clamped right/bottom screen edges (`px == p` or `py == p`). When depth is constant `1.0` (unbound) and `AutoMaskDepthFOV` is wide (90–120°), `n.z < AUTOMASK_DEPTH_ALIGNED` marks outer-screen pixels `upright = true`, dropping them from the picture motion tally even when `AutoMaskDepthOnly == false` (contradicting the comment at `AutoMask.fx:31-34`).
- **`AutoMask` UI category split by `Held edges` (`AutoMask.fx:163-286`).** `AutoMaskDilate`, `AutoMaskEdge`, and `AutoMaskContour` use `ui_category = "AutoMask"`, followed by the five `Held edges` uniforms, followed by `AutoMaskDrift`, `AutoMaskNeighbour`, and `AutoMaskEps` using `ui_category = "AutoMask"` again. Because ReShade treats a category as a contiguous run, this renders two separate `AutoMask` headings. Move `Held edges` beside the other gated categories (`RGB step detection`, `Isolated pixels`, `Retention`).

### Medium / Architecture, Diagnostics & Performance

- **Unconditional `texAutoEdgeA`/`texAutoEdgeB` allocation and MRT writes (`AutoMask.fx:375-382, 926-933, 1068, 1075-1081, 1138, 1495-1520`).** Two full-resolution `R16F` targets (14.75 MB at 1440p, 33.18 MB at 4K) are allocated unconditionally and read/written every frame via MRT in `PS_DilateH` and `PS_DilateV` even when `AutoMaskEdgeHold` is off (the default). Under `AGENTS.md` ("A feature with a pass, a shader or a target of its own gets a definition"), this belongs behind a `#if` switch or needs a target-free design.
- **`UIDebugProvenance` mislabels held-edge pixels (`AutoMask.fx:1344-1356`).** A pixel claimed by `AutoMaskEdgeHold` (`verdict < 0.5`, `stored.a == 1.0`) renders magenta (retention) when `AutoMaskEstablished` is on, and blue (grow radius) when `AutoMaskEstablished` is off.
- **Redundant `#if AutoMaskDiagnostics == 1` and step-readout guard (`AutoMask.fx:1317, 1398-1425`).** Line 1409 nests `#if AutoMaskDiagnostics == 1` inside an already-open `#if AutoMaskDiagnostics == 1` block. Because the step readout (`AutoMaskAutoStep`) sits inside the outer guard (and `AutoMaskDigit`/`AutoMaskCellDigit` at line 1277 require `AutoMaskDiagnostics == 1`), the step readout does not draw when `AutoMaskDiagnostics == 0`, contradicting `AGENTS.md`.

### Low / Cleanup & Consistency

- **Dead `(1.0 - stable)` in `AutoMaskDecay` (`AutoMask.fxh:79, 84`).** Inside the `else` branch of `if (stable)`, `stable` is `false`, so `(1.0 - stable)` is identically `1.0`.
- **Missing `[branch]` on uniform-gated texture blocks.** `if (AutoMaskEdgeHold)` (`AutoMask.fx:1037`, 10 taps) and `if (AutoMaskNeighbour)` (`AutoMask.fx:582, 825`, 4 taps) omit `[branch]`, unlike `AutoMaskEstablished`, `AutoMaskIsolated`, `AutoMaskAutoStep`, and `!AutoMaskDepthOnly`.
- **Doc/code mismatch on `AutoMaskDensity` widget (`AutoMask.fx:313`).** Declares `__UNIFORM_DRAG_FLOAT1`, whereas `docs/editing-conventions.md` describes it as `__UNIFORM_INPUT_FLOAT1`.
- **Minor UV consistency (`AutoMask.fx:1403, 1413`).** `AutoStep` and `AutoLevel` in `PS_Restore` sample `float2(0.5, 0.0)` instead of `float2(0.5, 0.5)`.

## 3. Tools (`tools/fxc_endpoint.py` & `tools/verify_shaders.py`)

### `tools/fxc_endpoint.py`

- **Negative `Content-Length` bypasses `MAX_BODY` (`fxc_endpoint.py:282-291`).** `int(length)` accepts negative values, passing `size > MAX_BODY` and calling `self.rfile.read(size)` (read to EOF / hang on keep-alive). Reject `size < 0` with `400`.
- **`guard_includes` Windows path and `<...>` gaps (`fxc_endpoint.py:70, 74, 183-197`).** Root-relative Windows paths (`\Windows\...`) and drive-relative paths (`C:foo.h`) bypass `DRIVE_ABSOLUTE` and `target.startswith("/")`; angle-bracket `#include <...>` is not matched by `INCLUDE`. Normalize slashes before checking leading `/` (or reject any path separator or `:` since uploads are flat filenames) and match `<...>` includes.
- **HTTP/1.1 keep-alive desync on early errors (`fxc_endpoint.py:264, 279-291`).** Returning `401`, `404`, or `413` on `POST` without draining the request body or setting `Connection: close` (`self.close_connection = True`) corrupts pipelined or reused connections.
- **Temp directory cleanup (`fxc_endpoint.py:328-331`).** `glob("*")` + `unlink()` + `rmdir()` fails if a subdirectory is ever created; `tempfile.TemporaryDirectory` or `shutil.rmtree` avoids that failure.

### `tools/verify_shaders.py`

- **`without_comments` leaves strings and `/* ... */` comments intact (`verify_shaders.py:1061, 1179-1215, 1244, 1378`).** `MISSPELLED_STORAGE`, `MISSPELLED_STORAGE_ACCESS`, `NOT_IN_RESHADE_CALL`, `guard_storage_index`, `technique_bindings`, and `include_names` call `without_comments` rather than `drop_comments_and_strings`. A tooltip string containing `clip(` or `noise(` or a `/* ... */` comment can trip these guards.
- **`d3dcompiler_path` WSL gap (`verify_shaders.py:601-608`).** Falls back to `C:\Windows` even on WSL (`sys.platform != "win32"`), unlike `KITS` which checks `/mnt/c/...`.
- **`source_prose_lines` skips trailing inline `//` comments (`verify_shaders.py:962-964`).** `line.strip().startswith("//")` ignores comments after code on the same line (and `/* ... */` comments).
- **Minor hardening.** `cmd_init` (`verify_shaders.py:1034`) calls `urllib.request.urlopen(url)` with no timeout. `PIXEL_ENTRY_POINT` (`verify_shaders.py:216`) omits scalar `float` return type and `SV_Target0` (caught loudly by technique-binding cross-check if ever used). `call_arguments` (`verify_shaders.py:1264-1281`) does not fail loudly on unbalanced parentheses.

### Well-Engineered Aspects

- Server-side argv reconstruction and per-file SHA-256 verification in `tools/fxc_endpoint.py`.
- Compiler identity pinning in `tools/fxc.lock`.
- Loud-failure guards in `tools/verify_shaders.py`: `RESERVED_WORD`, `NOT_IN_RESHADE`, `MISSPELLED_STORAGE`, instruction-count vs histogram cross-check, and the 16-variant matrix.

## 4. Prioritized Action Items

1. Fix `UIDebugContour` (`AutoMask.fx:1358-1379`) to sample `AutoHistory` and match the closing's boundary inequality and claim semantics.
2. Fix `PS_DilateH` (`AutoMask.fx:960, 1059`) so a pixel claimed by both accumulator and `AutoMaskEdgeHold` is counted once in `nearby`.
3. Align `upright` exclusion between `PS_Accum`/`PS_Motion` and `CS_Accum` (`AutoMask.fx:601-608, 845, 859-862`).
4. Guard `AutoMaskDepthInvariant` (`AutoMask.fxh:47-52`) against zero-length normals and unbound constant depth.
5. Move the `Held edges` uniforms (`AutoMask.fx:185-237`) out of the middle of the `AutoMask` category so `AutoMask` renders as one contiguous heading.
6. Reject negative `Content-Length`, close connections on early `POST` errors, and tighten `guard_includes` in `tools/fxc_endpoint.py`.
7. Gate `texAutoEdgeA`/`texAutoEdgeB` behind a `#if` switch (or remove the targets) per `AGENTS.md`.
8. Fix `UIDebugProvenance` held-edge labelling, remove the redundant nested `#if AutoMaskDiagnostics == 1` (and align the step-readout guard with `AGENTS.md`).
9. Switch `tools/verify_shaders.py` guards from `without_comments` to `drop_comments_and_strings`, add WSL fallback in `d3dcompiler_path`, and add a timeout in `cmd_init`.
10. Clean up minor items: drop dead `(1.0 - stable)` in `AutoMaskDecay`, add `[branch]` on `AutoMaskEdgeHold`/`AutoMaskNeighbour`, align `AutoMaskDensity` doc vs widget, sample `(0.5, 0.5)` for `AutoStep`/`AutoLevel`, and use `TemporaryDirectory`/`shutil.rmtree` in `fxc_endpoint.py`.
