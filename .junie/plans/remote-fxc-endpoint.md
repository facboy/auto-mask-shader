---
sessionId: session-261018-114945-kyg3
---

# Requirements

### Overview & Goals

`tools/verify_shaders.py` needs `fxc.exe`, a Windows binary. On this machine it was reached through WSL interop, which is one grant with no narrower form: registering `binfmt_misc` so a PE can run also lets the sandbox launch any other PE, and `/mnt/c` comes with it. What is being given up is therefore the interop channel, not the compiler.

The replacement is a remote endpoint that does one thing: run `fxc` on the bytes it is given and return the log, the assembly and the bytecode. The check keeps every decision it makes locally — the dialect strip and its four guards, the pass-wiring parse, the instruction-versus-histogram cross-check, the warning split, the docs budget — so a wrong or compromised endpoint cannot report a clean run without producing self-consistent assembly, an instruction count and a histogram that agree.

Two properties make the result as strong as the local run, and both are requirements rather than nice-to-haves: the endpoint must **preserve the argv exactly**, so the bytecode is the byte-identical output of the same compiler, and it must **pin and report the compiler's identity**, so a hash taken today still means the same thing in six months. `docs/verification.md` makes the bytecode identity check the strongest evidence this repo offers; a transport that quietly changed codegen would stale every figure in `docs/performance*.md` with nothing failing.

### Scope

#### In Scope
- A transport seam in `tools/verify_shaders.py`: preprocessing and compiling behind one interface, with a local `fxc.exe` implementation and a remote one.
- The endpoint itself, as `tools/fxc_endpoint.py`, standard library only, in the same repo.
- A pinned compiler identity (`tools/fxc.lock`) that the client compares and **fails** on, not warns.
- The transport-level loud-failure cases, so a refused, unreachable, truncated or mismatched response exits non-zero rather than reading as a pass.
- `docs/verification.md`'s toolchain section, `docs/definitions.md`'s glossary, and `AGENTS.md`'s layout table and verification bullets.

#### Out of Scope
- **A container or image definition.** Hosting is a decision for the machine that runs the endpoint; this plan fixes the wire contract and the service, not the platform. `AGENTS.md`'s "no build system" property stays true.
- **Replacing local compilation.** `FXC` and an installed SDK remain the default path; remote is opt-in through an environment variable, so this machine's account of the toolchain in `docs/verification.md` stays accurate.
- **Any change to `Shaders/`, `README.md` or the shader's behaviour.** Nothing here is user-facing.
- **A pure-Python preprocessor.** `fxc`'s `/P` is what produces the `.i` the strip reads; a second preprocessor is a second thing that can disagree with the compiler.

### User Stories
- As the shader's author working in a sandbox, I want the compile check to run with no Windows drive, no interop and no `fxc` on disk, so verification is available where I actually work.
- As the shader's author, I want a `--hashes` comparison taken through the endpoint to mean what it means locally, so `docs/performance.md`'s slot counts remain evidence rather than trivia.
- As the operator of the endpoint, I want it to accept only the two invocations the check makes and nothing else, so the thing I am exposing is a compiler call and not a shell.

### Functional Requirements

**Transport selection.** `AUTOMASK_FXC_URL` set selects remote; unset, the check behaves exactly as it does today (`$FXC`, `PATH`, then the newest kit). `AUTOMASK_FXC_TOKEN` carries the bearer credential. A `--remote URL` flag overrides the variable for one run. Nothing about `check-docs` changes: it still needs no compiler.

**The seam.** Two operations, not a forwarded argv:

```python
class Compiler(Protocol):
    def identity(self) -> CompilerIdentity: ...
    def preprocess(self, source: Path, definitions: dict[str, str]) -> str: ...
    def compile(self, stripped: str, entries: list[EntryPoint]) -> dict[str, EntryResult]: ...
```

`build_workspace` and `compile_entry` are split so the local implementation keeps `run_fxc`, and the shared post-processing — `INSTRUCTION_COUNT`, the histogram, the `HARNESS_WARNINGS` split, `sha256` — runs once over either transport's `asm`/`bin`. Both implementations **write `PS_*.asm` and `PS_*.bin` into `tools/.work/`**, because `docs/performance.md` reads its tables off those files and that workflow must not become remote-only.

**The wire contract.** Two routes, batched so a run costs one request per variant rather than one per entry point (82 compiles today):

```
GET  /v1/identity
     -> {"exe_sha256": ..., "d3dcompiler_sha256": ..., "asm_header": "..."}

POST /v1/preprocess
     {"files": {"build.fx": <b64>, "AutoMask.fx": <b64>, ...},
      "input_sha256": {"build.fx": ...}}
     -> {"preprocessed_sha256": ..., "preprocessed": <b64>, "log": "..."}

POST /v1/compile
     {"files": {"stripped.fx": <b64>, ...},
      "entries": [{"name": "PS_DilateH", "profile": "ps_5_0"}],
      "input_sha256": {...}}
     -> {"results": [{"name": ..., "returncode": 0, "log": ...,
                      "asm": <b64>, "bin": <b64>, "bin_sha256": ...}]}
```

Every request carries `Authorization: Bearer <token>` and an `input_sha256` per uploaded file, which the endpoint verifies before compiling and the client verifies against what it sent. A response that compiled different bytes than were uploaded is refused, because a stale or mis-routed `ok` is exactly the failure the ten existing loud-failure cases exist to prevent.

**The argv is reconstructed, never forwarded.** The endpoint builds `/P` and `/Gec` itself: `/T` whitelisted to `{ps_5_0, cs_5_0}`, `/E` matched against `^\w+$`, `/I` and the working directory fixed to the job directory, no `/D`, no arbitrary flags, no shell. The uploaded `build.fx` carries the prelude the check already writes, so the definitions still arrive the way a ReShade preset's would.

**Compiler identity is pinned and enforced.** `tools/fxc.lock` holds the `exe_sha256` and `d3dcompiler_sha256` of the compiler of record. `check --hashes` through the endpoint fetches `/v1/identity`, compares, and **exits non-zero** on a mismatch, printing both. `init` prints the identity either way.

#### Acceptance criteria
1. With `AUTOMASK_FXC_URL` unset, `check --hashes --opcodes` produces byte-identical output to the current tool — the local path is not touched in behaviour.
2. With it set, all sixteen variants and all 82 entry points compile, and every entry point's instruction count, histogram and `bytecode_sha256` equal the local run's, on the same shader revision.
3. A wrong token, an unreachable endpoint, a response over the size cap, a mismatched `input_sha256`, and an identity mismatch each exit non-zero with a `FAIL --` line naming the cause. None of them reports a skip.
4. `uv run tools/verify_shaders.py check-docs` still passes and still needs no compiler.
5. The endpoint refuses `/T` values outside the whitelist, `/E` values outside `^\w+$`, and an absolute or `..`-bearing `#include` in an uploaded file.

### Non-Functional Requirements
- **Standard library only**, matching `tools/pyproject.toml`'s stated property: `http.server.ThreadingHTTPServer`, `hmac.compare_digest`, `subprocess`, `tempfile`, `base64`.
- **No state between requests.** One job directory per request, deleted after; no cache, no queue beyond the thread pool, no persistence of uploaded sources.
- **Bounds, not trust.** Per-request body cap (8 MiB), per-compile timeout (60 s), a capped log tail in the response, and at most `min(8, cpu_count)` concurrent jobs.
- **The endpoint never widens what `fxc` can read.** It runs with the job directory as cwd and its only `-I`; the uploaded tree is all that is visible to the include path. Host-level isolation is the operator's choice and is documented as such.
- **No warning is introduced** in `tools/verify_shaders.py`'s own prose budget, and the new file is added to the docs check's scanned set so the same budget covers it.

### Known limit, stated up front

**Nothing in this change can be verified in this sandbox.** There is no `fxc` and no endpoint, so the compile evidence for every step has to be produced on a machine that has one. What the sandbox can run is `check-docs`, the endpoint's own unit-level guards against a stub, and a **contract double**: a local HTTP server that returns canned responses, which proves the client's request shape, its response mapping, its failure mapping and its identity check — but cannot prove bytecode equality, because that would require the compiler under test. That proof is `docs/verification.md`'s job and is a delivery step of its own, not a checkbox in this plan.

# Technical Design

### Current Implementation

`tools/verify_shaders.py` compiles through two calls and one seam:

- `build_workspace(source, definitions)` (`:723`) copies `Shaders/*.fx`, `*.fxh` and the three pinned headers into `tools/.work/`, writes `build.fx` with the prelude (`__RESHADE__`, `BUFFER_WIDTH`/`HEIGHT`, `RCP`, `RGBA8`, the variant's `#undef`/`#define` pairs, then `#include "<source>"`), and runs `fxc /P preprocessed.i /I <work> build.fx` through `run_fxc` (`:745`).
- `compile_entry(stripped, entry)` (`:1075`) runs `fxc /Gec /T <profile> /E <name> /I <work> stripped.fx /Fc <name>.asm /Fo <name>.bin`, then reads `asm` and `bin` off disk to derive the instruction count, the histogram, the hash and the warning list.
- `run_fxc(args)` (`:405`) is the only `subprocess.run` on a Windows binary; `windows_path(path)` (`:391`) is the only `wslpath` call, and it exists solely to spell the `/I` and output paths for the Windows side.
- `cmd_check` (`:1142`) loops `VARIANTS × source_files()`, calls the two above, and prints per-entry rows; `--pass-list`, `--opcodes` and `--hashes` read from the same in-memory results and from `tools/.work/*.asm`.
- `main` (`:1236`) resolves `FXC` for every command except `check-docs`.

Everything the check *decides* is above that seam: `strip_for_fxc` (`:751`) with its annotation, storage-spelling, access-spelling, reserved-word and not-in-ReShade guards; `technique_bindings` (`:1007`) with its three keyword cross-checks; the instruction-versus-histogram comparison (`:1109`); `HARNESS_WARNINGS` (`:201`). None of it needs the compiler.

### Key Decisions

1. **A seam over two operations, not a forwarded argv.** Shipping the argv would make the endpoint a remote shell over `fxc`, and would put `/T`, `/E` and the paths in the attacker's hands. Reconstructing them server-side from a validated request means the endpoint can be described in one sentence and audited in one sitting. It also drops `windows_path()` and `wslpath` from the remote path entirely, since nothing is spelled as a Windows path any more.

2. **`fxc`'s `/P` stays the preprocessor.** The strip needs the preprocessed text, so a pure-Python preprocessor would sit between the source and the compiler as a second authority on what the source means. It is also the one place a divergence would be invisible: the compile would pass on text the compiler never saw.

3. **The endpoint writes nothing the client does not re-derive.** It returns `log`, `asm` and `bin` verbatim; the instruction count, histogram, warning split and hash are computed by `verify_shaders.py` from those bytes, in the same code the local path uses. This is what keeps a buggy endpoint from faking a `PASS` — it would have to emit self-consistent assembly, a slot count and a histogram, which is close enough to "be `fxc`" that the risk is honest rather than dressed up.

4. **Batched compile, one request per variant.** 82 compile requests would be 82 chances to half-fail and a slow run over any real link; one request per variant carrying its entry list is 16. The variants are already independent, and the endpoint holds no state between them.

5. **Identity pinned on the remote transport, and the local one left as it is.** `find_fxc`'s docstring records a measurement: the SDK version does not change whether a shader *compiles*. That is not the same claim as bytecode identity, and `docs/performance.md`'s figures are bytecode identity. Pinning remote is where the cross-time comparison is made, so pinning there is what the evidence needs; failing a local run because a user upgraded their SDK would contradict a measured property of the local path and annoy without buying anything. The consequence — that local and remote can differ if the two hosts carry different compilers — is exactly what acceptance criterion 2 tests once, on a machine that has both.

6. **`tools/.work/` stays the output directory for both transports.** `docs/performance.md` §1 opens by reading `tools/.work/PS_Dilate*.asm`; a remote run that kept its assembly in memory would quietly retire that workflow. Writing the returned bytes to the same names keeps every asm-reading habit, `--opcodes` and any manual diff working unchanged.

7. **No Dockerfile, no image, no service unit.** A Windows container that can run `fxc` needs the SDK and a `d3dcompiler`, which is a hosting problem, not a repo problem, and one this sandbox cannot test. The plan fixes the contract and the process; the operator decides where it runs and as whom.

### Proposed Changes

**`tools/verify_shaders.py`.**

- `CompilerIdentity` and `EntryResult` NamedTuples; `EntryResult` mirrors today's `compile_entry` dict so `cmd_check`'s printing does not move.
- `LocalCompiler`: today's `run_fxc` bodies, plus `identity()` reading the `exe_sha256` and the asm header.
- `RemoteCompiler`: `urllib.request` with the bearer header, `input_sha256` per file, and every failure mapped through `fail()` — never a fallback to local, never a skip.
- `read_asm(text, kind) -> dict` extracted from `compile_entry`, so both transports share the histogram and instruction-count parse.
- `compile_entries(stripped, entries)` replacing the per-entry loop, taking a list.
- `main`: `--remote URL`, `AUTOMASK_FXC_URL`/`AUTOMASK_FXC_TOKEN`, identity check when `--hashes` is on, `init` printing the identity.
- `PROSE`'s scanned set gains `tools/fxc_endpoint.py`.

**`tools/fxc_endpoint.py`.** Stdlib `ThreadingHTTPServer`; the three routes; bearer compare via `hmac.compare_digest`; body cap, per-compile timeout, thread cap, capped log; `subprocess.run` with a list and `cwd=jobdir`; job directory removed in a `finally`; `/T` and `/E` validation; an `#include` scan refusing absolute paths and `..`; every rejection a distinct non-2xx with a one-line reason.

**`tools/fxc.lock`.** Two hashes and the asm header line, with the compiler's origin (`Windows Kits 10.0.xxxxx`, `D3DCompiler_47`) recorded beside them.

**Docs.** `docs/verification.md` §*The toolchain* gains the two transports, the identity pin and what the endpoint must refuse; `docs/definitions.md` gains **endpoint**, **compiler identity**, **transport**; `AGENTS.md`'s layout table gains the two new `tools/` rows and its Verification bullets note that the check runs either transport, with remote opt-in and the identity pin. `README.md` is untouched: this is not user-facing behaviour.

### Data Models / Contracts

```python
class CompilerIdentity(NamedTuple):
    exe_sha256: str
    d3dcompiler_sha256: str
    asm_header: str          # "Microsoft (R) HLSL Shader Compiler 10.1"

class EntryResult(NamedTuple):
    status: str              # "ok" | "error"
    instructions: int | None
    histogram: dict[str, int]
    bytecode_sha256: str | None
    warnings: list[str]
    error: str | None
```

```text
AUTOMASK_FXC_URL=http://host:8080   -> RemoteCompiler
AUTOMASK_FXC_TOKEN=<bearer>         -> Authorization header
FXC=C:\...\fxc.exe                  -> LocalCompiler, unchanged precedence
```

### File Structure

| Path | Change |
| --- | --- |
| `tools/verify_shaders.py` | The seam, the two implementations, `read_asm`, the identity check, the new flags and variables. |
| `tools/fxc_endpoint.py` | New: the service, standard library only. |
| `tools/fxc.lock` | New: the pinned compiler identity. |
| `tools/pyproject.toml` | Unchanged; the endpoint adds no dependency. |
| `docs/verification.md` | The toolchain section: two transports, the identity pin, the endpoint's contract and refusals. |
| `docs/definitions.md` | **endpoint**, **compiler identity**, **transport**. |
| `AGENTS.md` | Layout table rows; the Verification bullets on how the check is run. |
| `README.md` | Untouched. |

No shader, no header, no target, no uniform, no variant-count change.

### Architecture Diagram

```mermaid
 graph TD
    CC[cmd_check] --> C{transport}
    C -->|FXC / PATH| L[LocalCompiler]
    C -->|AUTOMASK_FXC_URL| R[RemoteCompiler]
    L -->|subprocess| F[fxc.exe]
    R -->|HTTPS + bearer| E[fxc_endpoint]
    E -->|subprocess, jobdir| F
    L --> W[tools/.work asm + bin]
    R --> W
    W --> A[read_asm: instructions, histogram, sha256]
    A --> CC
    CC --> S[strip_for_fxc + its guards, technique_bindings, warning split]
```

The seam is the `transport` branch; everything above it is transport-blind, and the four guards plus the two cross-checks stay on the client whatever runs the compiler.

### Risks

- **The assembly header is the only version string `fxc` offers.** There is no `--version`; `identity()` has to read it from a compiled artifact or from `/help`. Mitigation: pin the binary and the DLL hash, which is the property that actually determines codegen, and treat the header as a human-readable echo rather than the decision.
- **Absolute paths leak into the preprocessed `.i`.** `#line` directives carry `D:\git\...` locally and would carry the job directory remotely. The asm and bin inspected here show no path text, which suggests hashes are path-independent, but "suggests" is not the standard this repo holds. Mitigation: acceptance criterion 2 is run on a machine with both transports and the result is recorded in `docs/verification.md`; if a difference appears, the remote hashes become a recorded baseline rather than a silent second truth.
- **A Windows host may lack `d3dcompiler_47.dll`.** `fxc.exe` binds it at load. Mitigation: `/v1/identity` reports the DLL it resolves; a missing one fails the first request loudly rather than at the first compile.
- **Two code paths drift.** Mitigation: one seam, one `read_asm`, one post-processing path; the local path stays the reference and the contract double pins the remote path's shape.
- **The endpoint becomes an arbitrary-file reader if it is careless.** An uploaded source can name any path in an `#include`. Mitigation: the include scan, `cwd`-only resolution, no other `-I`, and the documented statement that host isolation is the operator's call — the endpoint narrows the grant, it does not replace a sandbox.
- **Latency and flakiness over a real link.** 32 requests per full run. Mitigation: batching, one retry on a transport error that is not a compile failure, and a `FAIL --` on the second, so a flaky network cannot read as a shader defect.

# Testing

### Validation Approach

Nothing here is automatically testable in the sense the repo means — the compile evidence needs `fxc`. The split follows `docs/verification.md`: what the sandbox can execute is run here, and what needs a compiler is named as a command for the machine that has one.

**Runnable in this sandbox.**
- `uv run tools/verify_shaders.py check-docs` after every edit, including the new file once it is in the scanned set.
- The endpoint's guards against a stub: wrong token (`401`), oversized body (`413`), `/T` off the whitelist, `/E` containing `;` or `/`, an `#include "..\x"` in an uploaded file, and a mismatched `input_sha256` — each a distinct non-2xx and none of them a 200.
- The **contract double**: a stdlib server returning canned `asm`/`bin` bytes, with the client asserting that its request carries the full file set and the four `EntryPoint` profiles, that `read_asm` produces the same numbers as parsing the same `asm` from disk, and that each failure mode lands on `FAIL --` with a non-zero exit.
- `AUTOMASK_FXC_URL` unset: `check` still fails with `FAIL -- fxc.exe not found`, not a skip.

**Needs a machine with `fxc` and the endpoint.**
- `uv run tools/verify_shaders.py check --hashes --opcodes` locally, then the same with `AUTOMASK_FXC_URL` set, and a diff of the two reports: all sixteen variants, all 82 entry points, identical instruction counts, histograms and hashes.
- The ten existing loud-failure cases re-exercised through the remote transport, since a transport that swallows a non-zero exit would defeat all ten at once.

### Key Scenarios

1. **Local path untouched.** `check --hashes --opcodes` with no endpoint set, before and after the change, byte-identical reports. This is the property the seam rewrite must clear first, and it is checked before the endpoint exists.
2. **Transport equality.** The same shader revision through both transports: 82 entry points, instruction count, histogram and `bytecode_sha256` equal. Recorded in `docs/verification.md` with the compiler identity of both hosts.
3. **Identity mismatch fails.** `/v1/identity` altered to a different `exe_sha256`; `check --hashes` must exit non-zero naming both values, and `check` without `--hashes` must still compile.
4. **A refusal is not a skip.** Wrong token, no route, timeout, 20 MiB response, `input_sha256` mismatch — five distinct `FAIL --` lines, five non-zero exits.
5. **The endpoint cannot be talked past its argv.** Requests with `/T ps_4_0`, `/E "PS_Accum /Fo evil"`, `#include "C:\Windows\win.ini"` and `#include "..\..\secrets"` are all refused before `fxc` is started.
6. **`.work` is still written.** After a remote run, `tools/.work/PS_DilateV.asm` exists and `--opcodes` reads from it, so `docs/performance.md`'s workflow survives.
7. **`check-docs` needs no compiler.** Run with no endpoint, no `fxc` and no token: passes on the sixteen prose files, and the new `tools/fxc_endpoint.py` is in the scanned set.

# Delivery Steps

###   Step 1: Put the compiler behind a seam, with the local path unchanged
`verify_shaders.py` compiles through one interface, and the local run is indistinguishable from today's.

- Add `CompilerIdentity`, `EntryResult` and the `Compiler` protocol.
- Split `compile_entry` into `read_asm(text, kind)` (shared, transport-blind) and a transport fetch; split `build_workspace` into the workspace write and a `preprocess` call.
- `LocalCompiler` holds today's `run_fxc` bodies verbatim, including the `WORK` output paths and the `windows_path` spelling, so nothing about the local path moves.
- `compile_entries(stripped, entries)` takes the list the transport returns, and `cmd_check` iterates it.
- Resolve the transport in `main`: `--remote`, then `AUTOMASK_FXC_URL`, then `find_fxc()`.
- Check here: `check-docs` passes; `check` with no transport fails on `fxc.exe not found`. Check on a host with `fxc`: `check --hashes --opcodes` byte-identical to the pre-change report.
- No docs change yet.

###   Step 2: The endpoint, and the remote transport
A stateless service runs `fxc` on the two request shapes, and the client speaks to it.

- `tools/fxc_endpoint.py`: `ThreadingHTTPServer`, `/v1/identity`, `/v1/preprocess`, `/v1/compile`; bearer via `hmac.compare_digest`; 8 MiB body cap, 60 s compile timeout, `min(8, cpu_count)` threads, log tail capped; one `tempfile.mkdtemp` job directory per request, removed in a `finally`.
- Reconstructed argv only: `/T` in `{ps_5_0, cs_5_0}`, `/E` against `^\w+$`, `cwd` and the sole `-I` the job directory. No forwarded flags, no shell, no `shutil.which`.
- Refuse an uploaded file whose `#include` is absolute or carries `..`, and every `input_sha256` that does not match the received bytes.
- `RemoteCompiler` in the check: one request per variant for `preprocess`, one batched request for its entries; returned `asm`/`bin` written into `tools/.work/` under the names the local path uses; every non-2xx, timeout and short response through `fail()`.
- One retry on a transport error that is not a compile failure, and `FAIL --` on the second.
- Check here: the guards above against the stub, each a non-zero exit; `check-docs` passes.
- Check on the endpoint's host: `check --hashes --opcodes` end to end, all sixteen variants.

###   Step 3: Pin the compiler of record
A hash taken today means the same thing in six months.

- `tools/fxc.lock`: `exe_sha256`, `d3dcompiler_sha256`, the asm header, and the origin of the two files.
- `identity()` on both implementations; `init` prints it; `check --hashes` fetches and compares, exiting non-zero with both values on a mismatch.
- The lock is a recorded fact, not a preference: a mismatch is a new decision, which is why it fails rather than warns.
- Check here: identity mismatch against the stub fails non-zero.
- Check on the host: `/v1/identity` reports the DLL it resolves, and a host without `d3dcompiler_47.dll` fails at the first request rather than mid-run.

###   Step 4: Prove the transports agree, and record it
The strongest evidence this repo has has to survive the change of transport.

- On a machine with `fxc` and the endpoint: the same shader revision local and remote, `--hashes --opcodes`, and a diff of the two reports over all 82 entry points.
- The ten loud-failure cases re-exercised through the remote transport.
- Record both in `docs/verification.md`: the compiler identity of each host, whether the bytecode is identical, and — if it is not — that the remote hashes are a separate recorded baseline with the reason.
- This step is the acceptance gate for the change, and it cannot run here. It is reported as pending until it does.

###   Step 5: Land the docs
The toolchain account matches what the tool does, and the budget stays met.

- `docs/verification.md` §*The toolchain*: the two transports, the opt-in variable, the identity pin, and the endpoint's contract and refusals in the same register as the existing loud-failure list.
- `docs/definitions.md`: **endpoint**, **compiler identity**, **transport**, each beside the offline check's existing entries.
- `AGENTS.md`: two rows in the layout table, and the Verification bullets noting that the check runs either transport with remote opt-in, so a future agent does not "helpfully" make remote the default.
- Add `tools/fxc_endpoint.py` to the docs check's scanned set, then `uv run tools/verify_shaders.py check-docs` and fix every hit — including any pre-existing one the new file surfaces.
- `README.md` untouched: no user-facing behaviour changes.
