#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Offline compile-and-cost check for the AutoMask shader.

ReShade compiles its effects at runtime, so an ordinary compiler cannot read an
`.fx` file as-is: the effect dialect adds annotations and technique blocks, and
ReShade injects the BUFFER_* macros. Annotations and technique blocks carry no
code -- they are metadata and wiring, parsed and discarded when one entry point
is compiled -- so the way to get real bytecode out is to preprocess the file,
drop those two constructs and hand the result to fxc, entirely in a scratch copy
under tools/.work/. The repository files are never modified.

The compiler sits behind a transport. Locally it runs fxc.exe, a Windows binary
reached from WSL through wslpath or on Windows natively; remotely it sends the
same two operations to tools/fxc_endpoint.py, selected by AUTOMASK_FXC_URL.
Everything the check decides -- the dialect strip and its guards, the pass parse,
the instruction-versus-histogram cross-check -- stays above that seam.

    uv run tools/verify_shaders.py init         # fetch the pinned headers
    uv run tools/verify_shaders.py check        # compile every entry point
    uv run tools/verify_shaders.py check-docs    # refuse prose framing in the docs

There is no baseline to compare against: this project has no shipped behaviour
to preserve, so the point is only "it compiles, here is the pass list, and here
is what it costs".

Eight properties are deliberate and must survive any change to this file:

- Every failure is loud. A shader that compiles *and emits no bytecode* is an
  error here, not a pass, because a missing hash compares equal to another
  missing hash -- so a run that produced nothing would read as clean.
- An entry point that is missed is a failure. The guard is not line-anchored:
  a macro-generated entry point can sit mid-line once macros expand, and a
  silently skipped entry point is indistinguishable from a passing one.
- Every variant in the matrix is compiled. A variant list is a crossing of
  switches, and a name built by concatenating suffixes can collide with another,
  which would show the same combination twice and leave the other uncompiled --
  coverage read off a report that does not have it. A duplicate name is therefore
  refused at import, so a silently skipped variant cannot hide in a changed list.
- A dialect spelling this tool rewrites cannot be checked by compiling. Storage
  declarations are translated to `RWTexture*` before fxc sees them, so a keyword
  ReShade would reject compiles here regardless -- a shader that loads in this
  check but not in the game. The spellings the translation touches are therefore
  pinned to ReShade's own lexer and a near-miss fails loudly instead of being
  rewritten; that is the `MISSPELLED_STORAGE` guard. It was added after a
  lowercase `storage2d` passed this check and failed in ReShade with a bare
  X3000 pointing at the line rather than the case.
- A compute pass is read from its own wiring: `ComputeShader` and
  `DispatchSizeX/Y/Z` alongside `PixelShader`, compiled at `cs_5_0` rather than
  `ps_5_0`, and a compute pass declaring no dispatch size exits non-zero the way
  ReShade rejects it (error 3012). A pixel-only parse sees none of that and
  would call a technique with a dropped compute pass clean.
- A name ReShade's parser does not know cannot be checked by compiling either,
  and this one is not a translation gap: the intrinsic is real HLSL, so fxc
  implements it and the compile below succeeds on source ReShade refuses with
  X3004 (`undeclared identifier or no matching intrinsic overload`). `fmod` did
  exactly that -- a clean pass here, a failed load in the game -- so the names
  fxc has and ReShade does not are refused outright. That is `NOT_IN_RESHADE`.
- The same blind spot covers a *word* rather than a call. ReShade's lexer emits
  some spellings as a reserved token where HLSL has no such thing, so `float
  sample = ...` is well-formed HLSL that fxc compiles and ReShade rejects at load
  with X3000 (`unexpected reserved word, expected identifier`). That reached a
  game, so the reserved set is read from ReShade's own lexer and refused; that is
  `RESERVED_WORD`.
- A warning is a failure too, with one exception that is the harness's own
  artefact. ReShade prints every warning its compile emits to the log, so one is
  a defect rather than a note: a log a user cannot read is how a real warning
  gets missed, and a genuinely noisy load is what the shader should not ship.
  The check reports a warning entry as `WARN` and fails on it. The single
  exception is `X3579` (`ps_5_0 does not support groupshared, groupshared
  ignored`), which is this harness's own artefact rather than the shader's: the
  whole preprocessed file is compiled once per entry point, so fxc sees the
  compute path's file-scope `groupshared` tally when compiling a pixel entry
  point, where ReShade -- compiling one pass's shader at a time -- does not. The
  game's own log carries no such warning, which is what says the cause is the
  harness. See `HARNESS_WARNINGS`; the split is on the reported code because
  this `fxc` does not accept `/wd`.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tokenize
import tomllib
import urllib.error
import urllib.request
from pathlib import Path
from typing import NamedTuple, Protocol

REPO = Path(__file__).resolve().parent.parent
SHADERS = REPO / "Shaders"
TOOLS = REPO / "tools"
WORK = TOOLS / ".work"

# The compiler of record the remote transport is pinned to, and the largest response
# the client will decode: a variant's whole assembly set is far under a MiB.
LOCK = TOOLS / "fxc.lock"
# The endpoint this host talks to, when no environment variable names one: a
# machine-local file, `.gitignore`d, so the token never enters a commit. The same
# file the endpoint reads, so each key belongs to whichever side uses it.
ENDPOINT_CONFIG = REPO / "tools" / "fxc-endpoint.toml"
ENDPOINT_KEYS = frozenset(("url", "token", "fxc", "host", "port"))
MAX_RESPONSE = 32 * 1024 * 1024
# One request carries a variant's entries, so the ceiling has to cover the endpoint's
# 60-second per-compile timeout multiplied by the entries in a batch.
REQUEST_TIMEOUT = 900

# Pinned so the evidence is reproducible: crosire/reshade-shaders @ main.
HEADER_COMMIT = "6db142b4b1a05c764222e5b0bd9a644b7ccfe1dc"
HEADERS = ("ReShade.fxh", "ReShadeUI.fxh", "DrawText.fxh")
HEADER_URL = "https://raw.githubusercontent.com/crosire/reshade-shaders/{}/Shaders/{}"

# Windows Kits roots in both spellings, WSL's /mnt/c and native Windows' C:\.
# The candidates that are not real on the running host simply do not exist, so
# scanning the whole list needs no host detection to get wrong.
KITS = (
    "/mnt/c/Program Files (x86)/Windows Kits/10/bin",
    "/mnt/c/Program Files/Windows Kits/10/bin",
    r"C:\Program Files (x86)\Windows Kits\10\bin",
    r"C:\Program Files\Windows Kits\10\bin",
)

# (name, extra definitions). Every switch is `#ifndef`-guarded in the shader, so
# defining one in the prelude is exactly the path a ReShade-level definition or a
# preset takes -- the check exercises the override rather than a patched copy, and
# every combination is compiled so a guard that drops a pass from the technique
# body cannot hide.
BASE_VARIANTS = (
    ("default", {}),
    ("antibloom-off", {"AutoMaskAntiBloom": "0"}),
    ("diagnostics", {"AutoMaskDiagnostics": "1"}),
    ("antibloom-off-diagnostics", {"AutoMaskAntiBloom": "0", "AutoMaskDiagnostics": "1"}),
)
# The compute switch swaps a pass for one of another type, the depth switch adds
# a full-resolution target, and the held-edge switch adds its ping-pong targets,
# so all three are crossed with everything.
VARIANTS = tuple(
    (name + ("-compute" if compute else "") + ("-depth" if depth else "")
     + ("-edge" if edge else ""),
     dict(definitions, AutoMaskCompute=str(compute), AutoMaskDepthMotion=str(depth),
          AutoMaskEdgeHold=str(edge)))
    for edge in (0, 1)
    for depth in (0, 1)
    for compute in (0, 1)
    for name, definitions in BASE_VARIANTS
)
# A changed variant list is exactly where a silently skipped variant could hide, and
# the names are built by concatenating suffixes, so a base name that already ends in
# one of them collides rather than erroring. Two variants under one name means the
# report shows the same combination twice and the other is never compiled, so it is
# refused here instead of being read as coverage that is not there.
_names = [name for name, _ in VARIANTS]
_duplicates = sorted({name for name in _names if _names.count(name) > 1})
if _duplicates:
    # `sys.exit` rather than `fail` below: this runs at import, before the helper
    # is defined.
    sys.exit("FAIL -- duplicate variant name(s) %s; the list must be a crossing of "
             "distinct combinations, or one variant silently stands in for another"
             % ", ".join(_duplicates))
# Sized to the longest variant name so the report stays aligned as switches are added.
VARIANT_WIDTH = max(len(name) for name in _names)

# An annotation block is `< ... >` containing `key = value;` pairs and possibly a
# bare macro such as `__UNIFORM_SLIDER_FLOAT1`. It is NOT matched by walking to
# the next `;`, because a value can legitimately contain one -- a tooltip with a
# semicolon in its prose broke that assumption and left `ui_type = "slider";`
# un-stripped, which fxc then rejected with "unrecognized identifier 'ui_type'".
# So a quoted value is matched whole, semicolons and all, and the lookahead keeps
# the pattern off ordinary `<` comparisons.
ANNOTATION = re.compile(
    r'<(?=[^<>]*=)'                                                  # annotations always have an `=`
    r'(?:\s*(?:__UNIFORM_\w+'                                        # bare macro token
    r'|[A-Za-z_]\w*\s*=\s*(?:"[^"]*"|[^;>])*\s*;))*'                 # key = value;
    r'\s*>')
# Entry points come in two shapes, and which one a function is decides how it is
# compiled. Both patterns are deliberately NOT line-anchored: a generated entry
# point can sit mid-line once macros expand.
PIXEL_ENTRY_POINT = re.compile(
    r'(?:float[234]?|void)\s+(\w+)\s*\([^)]*\)\s*:\s*SV_Target[0-7]?\b')
# A compute entry point is a void function, addressed by a group-size attribute on
# it or by a thread-addressing parameter. ReShade takes the group size from the
# function or inline in the pass, so either shape is an entry point; a pass
# binding a name neither pattern finds cannot hide, because every binding is
# cross-checked against the entry points gathered here.
COMPUTE_ENTRY_POINT = re.compile(
    r'\[\s*numthreads\s*\([^)]*\)\s*\]\s*void\s+(\w+)\s*\(')
COMPUTE_ENTRY_POINT_THREADED = re.compile(
    r'void\s+(\w+)\s*\([^)]*SV_(?:DispatchThreadID|GroupID|GroupThreadID|GroupIndex)[^)]*\)')

# The fxc profile each kind of entry point compiles under.
PROFILES = {"pixel": "ps_5_0", "compute": "cs_5_0"}

# Warning codes that are this harness's own artefact rather than a shader defect,
# and so are not failures. The reason is structural: this tool compiles the whole
# preprocessed file once per entry point, so fxc sees every function in it,
# referenced or not, while ReShade emits each pass's shader separately from that
# pass's reachable code. The real log is what proves the difference -- it carries
# no X3579 for a compute variant, which is why this is filtered here instead of
# chased in the shader:
#
# - 3579: `ps_5_0 does not support groupshared, groupshared ignored`. The
#   `groupshared` tally belongs to `CS_Accum` and is declared at file scope because
#   the dialect forbids it inside a shader body (X3010), so a whole-file compile of
#   a pixel entry point carries it into a pixel profile and fxc remarks on it. No
#   pixel pass in the game reaches that declaration. `fxc` here does not accept
#   `/wd` ("Unknown or invalid option" under D3DCompiler 43), so the split has to
#   happen on the codes as reported.
#
# Everything else is the shader's own, and a warning ReShade would print into the
# log the user reads is a defect rather than a note, so it fails the check.
HARNESS_WARNINGS = frozenset((3579,))
WARNING = re.compile(r"warning (X\d+):")

# ReShade's compute dialect is not HLSL: storage objects, group barriers and the
# atomic family are its own surface vocabulary, and ReShade's own codegen
# translates them before handing the result to a shader compiler (storage becomes
# a `RWTexture*`, `barrier()` becomes `GroupMemoryBarrierWithGroupSync()`, and the
# atomics become the `Interlocked*` family). fxc compiles the source itself here,
# so the same translation is written out below -- otherwise no compute entry point
# could be compiled at all, and the whole point of stage 1 would be unreachable.
#
# The declaration spelling of a storage is `<dimension><element>`, and the group
# the storage belongs to is its position in the file; fxc wants neither, so the
# `{ Texture = ...; }` block is dropped and the element type goes into the
# `RWTexture` form.
#
# The dimension letter is CAPITAL and only these spellings are real: ReShade's own
# lexer registers `storage`, `storage1D`, `storage2D` and `storage3D`, nothing
# else. `storage2d` therefore lexes as an ordinary identifier and the declaration
# fails inside ReShade with a bare X3000 pointing at the line rather than the case
# -- and since this tool rewrites the dialect before compiling, a pattern that
# accepted either case would translate an invalid shader into a valid one and
# report it clean. So the pattern is strict here and the near-miss is a loud
# failure below.
STORAGE = re.compile(
    r'\bstorage(1D|2D|3D)?\s*<\s*(\w+)\s*>\s*(\w+)'
    r'\s*(?::[^{};]*)?\{[^{}]*\}\s*;')
# A storage keyword with the dimension letter lowercased: not a keyword at all to
# ReShade, so it is a failure here rather than something to rewrite.
MISSPELLED_STORAGE = re.compile(r'\bstorage[123]d\b')
# Names fxc implements and ReShade's parser does not, so the compile below cannot
# see the mistake: the source is well-formed HLSL and only the effect parser
# rejects it, with X3004 (`undeclared identifier or no matching intrinsic
# overload`). `fmod` is the one that reached a game -- it passed every variant
# here and failed to load -- so the set is refused rather than left to the
# compiler. It is ReShade's own intrinsic table, read from
# `source/effect_symbol_table_intrinsics.inl`, crossed against the HLSL names fxc
# has: everything ReShade does provide (`frac`, `floor`, `round`, `saturate`,
# `lerp`, `smoothstep`, `step`, `mad`, `ddx`/`ddy`, the `tex2D*` family) is
# absent from this list on purpose, and the list is a deny set rather than an
# allow set, so an ordinary identifier -- a local, a uniform, a user function --
# is never mistaken for a missing intrinsic. It is not a translation gap like the
# storage spellings above, so nothing here is rewritten; the call is simply
# refused.
NOT_IN_RESHADE = frozenset((
    "fmod", "clip", "dst", "lit", "noise", "fma", "msad4", "D3DCOLORtoUBYTE4",
    "tex1Dbias", "tex1Dproj", "tex2Dbias", "tex2Dproj", "tex3Dbias", "tex3Dproj",
    "texCUBE", "texCUBEbias", "texCUBEgrad", "texCUBElod", "texCUBEproj",
))
# Matched as a call -- `name(` -- because these only matter where they are called,
# and a bare word has to stay legal so prose and identifiers are untouched. The
# longest names come first so `texCUBElod` is not read as `texCUBE`.
NOT_IN_RESHADE_CALL = re.compile(
    r'\b(%s)\s*\(' % "|".join(sorted(NOT_IN_RESHADE, key=len, reverse=True)))
# The other half of the same blind spot, and a third form of it: a word ReShade's
# lexer emits as a reserved token rather than an identifier. fxc has no such token,
# so `float sample = ...` compiles here and fails in ReShade with X3000 (`unexpected
# 'reserved word', expected 'identifier'`) at load -- which is how this reached a
# game. The list is read from ReShade's own lexer, `source/effect_lexer.cpp`, the
# `(name, tokenid::reserved)` table, not guessed. It is a deny set, so an ordinary
# identifier is never mistaken for a reserved word, and the type-like entries
# (`double`, `half`, `Texture2D`) are in it on purpose: ReShade lexes those as
# reserved too, so writing one as an identifier fails there whatever fxc makes of it.
RESERVED_WORDS = frozenset((
    "SamplerState", "Texture1D", "Texture1DArray", "Texture2D", "Texture2DArray",
    "Texture2DMS", "Texture2DMSArray", "Texture3D", "TextureCube", "TextureCubeArray",
    "asm", "asm_fragment", "auto", "cast", "catch", "centroid", "char", "class",
    "column_major", "compile", "const_cast", "delete", "double", "dynamic_cast", "enum",
    "explicit", "external", "foreach", "friend", "globallycoherent", "goto", "half",
    "half2", "half2x1", "half2x2", "half2x3", "half2x4", "half3", "half3x1", "half3x2",
    "half3x3", "half3x4", "half4", "half4x1", "half4x2", "half4x3", "half4x4", "inline",
    "interface", "long", "mutable", "new", "noinline", "operator", "packed", "packoffset",
    "private", "protected", "public", "register", "reinterpret_cast", "restrict",
    "row_major", "sample", "sampler1DArray", "sampler2DArray", "sampler2DMS",
    "sampler2DMSArray", "samplerCUBE", "samplerCube", "samplerCubeArray", "samplerRECT",
    "samplerRect", "sampler_state", "shared", "short", "signed", "sizeof", "snorm",
    "static_cast", "template", "textureCUBE", "textureRECT", "this", "try", "typedef",
    "union", "unorm", "unsigned", "using", "virtual",
))
# A bare word, so a member (`a.sample`) is refused too -- ReShade rejects the token
# wherever it stands -- while an identifier that merely contains one (`sampler2D`) is
# untouched by the word boundaries. The longest names come first so `half2x1` is read
# before `half2`, and `half` before it as well.
RESERVED_WORD = re.compile(
    r'\b(%s)\b' % "|".join(sorted(RESERVED_WORDS, key=len, reverse=True)))
# A function the shader defines itself, read the same way the entry points are: a
# type keyword, then the name, then a parameter list. A local definition of one of
# the names above is legal in ReShade -- the call resolves to it before any
# intrinsic lookup -- so the guard must not refuse a shader that supplies its own.
FUNCTION_DEFINITION = re.compile(
    r'\b(?:void|float[234]?|half[234]?|double[234]?|int[234]?|uint[234]?|bool[234]?'
    r'|min16\w*|matrix\s*<[^>]+>)\s+(\w+)\s*\(')
STORAGE_DIMENSIONS = {None: "2D", "1D": "1D", "2D": "2D", "3D": "3D"}
# Reading and writing a storage object goes through these intrinsics: a storage
# cannot be indexed in the dialect at all. Its element type is a storage type
# rather than a vector, matrix or array, and the index-expression rule accepts
# only those three -- so `store[coord]` is rejected by ReShade's own parser with
# X3121 (`array, matrix, vector, or indexable object type expected in index
# expression`), reported against the call site rather than the declaration. The
# two intrinsics are the only legal access, and ReShade's codegen emits the
# `name[coord]` form for them before handing the result to a shader compiler,
# which is the same rewrite written out below. The dimensions are spelled as
# ReShade's intrinsics are (`tex1Dfetch`/`tex2Dstore`/`tex3Dstore`), and the
# count of arguments is fixed: a load takes the object and its coordinate, a
# store takes those plus the value.
STORAGE_ACCESS = re.compile(r'\btex([123])D(fetch|store)\s*\(')
MISSPELLED_STORAGE_ACCESS = re.compile(r'\btex[123]d(fetch|store)\b')
STORAGE_ACCESS_ARITY = {"fetch": 2, "store": 3}
# A call, so the arguments are read by balancing parens rather than by a regex:
# an argument can itself contain parens and commas (`uint2(0, 0)`), which a
# comma-splitting pattern would cut through the middle of.
ATOMIC = re.compile(r'\batomic(Add|And|Or|Xor|Min|Max|Exchange|CompareExchange)\s*\(')
# The group barrier and the two memory barriers, which are ReShade intrinsics with
# no fxc counterpart under those names. `barrier` needs the word boundary so it does
# not match inside the other two.
BARRIERS = (
    (re.compile(r'\bbarrier\s*\(\s*\)'), "GroupMemoryBarrierWithGroupSync()"),
    (re.compile(r'\bgroupMemoryBarrier\s*\(\s*\)'), "GroupMemoryBarrier()"),
    (re.compile(r'\bmemoryBarrier\s*\(\s*\)'), "AllMemoryBarrier()"),
)
TECHNIQUE = re.compile(r'technique\s+(\w+)[^{]*\{', re.S)
# A pass may be named (`pass P0 {`) or not (`pass {`), so the name is optional.
# Requiring it to be absent silently matches nothing for a named pass, which is
# indistinguishable from a technique that has no passes at all.
PASS = re.compile(r'pass\s+(?:\w+\s*)?\{([^}]*)\}')
INSTRUCTION_COUNT = re.compile(r'// Approximately (\d+) instruction slots used')


class Pass(NamedTuple):
    """One pass of a technique, as the wiring reads it from the source.

    `kind` is the shader type the pass runs, and it is what decides how the
    entry point compiles. `dispatch` is the group count a compute pass declares
    (x, y and optionally z); a pixel pass has none. `targets` is every render
    target the pass binds, in index order, so a merge of several passes into one
    cannot hide a target it folded behind the check.
    """

    technique: str
    shader: str | None
    kind: str
    targets: tuple[str, ...]
    dispatch: tuple[str, ...] | None


class EntryPoint(NamedTuple):
    """A compilable function and the profile its shape compiles under."""

    name: str
    kind: str


class CompilerIdentity(NamedTuple):
    """What a transport reports about the compiler it runs.

    `asm_header` is the only version string fxc offers, read off a compiled
    artifact; the two hashes are the property that actually decides codegen.
    """

    exe_sha256: str
    d3dcompiler_sha256: str
    asm_header: str


class EntryResult(NamedTuple):
    """One entry point's outcome, as `cmd_check` prints it.

    `status` is `ok` or `error`; the four fields after it are only meaningful on
    an `ok`, and `error` only on an `error`. A failed entry never carries a hash,
    because a missing hash would compare equal to another missing one.
    """

    status: str
    instructions: int | None
    histogram: dict[str, int]
    bytecode_sha256: str | None
    warnings: list[str]
    error: str | None


def entry_error(why: str) -> EntryResult:
    """A failed entry point, with no count, histogram, hash or warnings."""
    return EntryResult("error", None, {}, None, [], why)


class Compiler(Protocol):
    """The two operations every transport provides, and nothing else.

    The argv is never shipped: the local implementation spells it for fxc, the
    remote one asks the endpoint to reconstruct it. Everything above this seam
    is transport-blind.
    """

    def identity(self) -> CompilerIdentity: ...

    def preprocess(self, source: Path, definitions: dict[str, str]) -> str: ...

    def compile(self, stripped: str, entries: list[EntryPoint]) -> dict[str, EntryResult]: ...


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def find_fxc(config_path: Path) -> Path:
    """Locate fxc.exe: $FXC, then the config file's `fxc` key, then PATH, then the
    newest Windows Kits SDK.

    The lookup is host-agnostic and runs under WSL and natively on Windows
    alike: the kits sit behind /mnt/c under WSL and behind C:\\ natively, and
    the candidates that are not real on the running host simply do not exist,
    so both spellings are scanned and neither needs detecting.

    The choice of SDK version does not affect what this check reports. That was
    measured rather than assumed: the shader that ReShade refused to compile
    (X3511 on a forced unroll) compiles cleanly under every installed fxc at every
    optimisation level, oldest and newest alike. So there is nothing to be gained
    by preferring one version, and the newest is simply the most predictable
    default.

    The consequence is worth keeping in mind: an `ok` from this check means the
    HLSL is well-formed and the passes are wired as documented. It does not mean
    ReShade will accept it, and no installed fxc can tell you the difference.
    """
    configured = endpoint_config(config_path).get("fxc")
    for candidate in (os.environ.get("FXC"), configured, shutil.which("fxc.exe")):
        if candidate and Path(candidate).is_file():
            return Path(candidate)
    if configured:
        # Reached only when it was the one that should have answered, so a stale
        # path is reported rather than silently skipped for the kit scan.
        fail("%s names fxc %r, which is not a file; fix it, or set $FXC to override it"
             % (shown(config_path), configured))
    kits_found = []
    for root in KITS:
        kits = Path(root)
        if kits.is_dir():
            kits_found += [p / "x64" / "fxc.exe" for p in kits.iterdir()
                           if (p / "x64" / "fxc.exe").is_file()]
    if not kits_found:
        fail("fxc.exe not found; set $FXC to its path, or put it in [fxc] fxc in %s "
             "(needs the Windows SDK)" % shown(config_path))
    kits_found.sort(key=lambda p: [int(n) for n in re.findall(r"\d+", p.parent.parent.name)])
    return kits_found[-1]


def windows_path(path: Path) -> str:
    """Hand the path over in the spelling fxc.exe wants on the running host.

    Under WSL the check runs on the Linux side and fxc on the Windows side, so
    the path crosses the boundary and wslpath -w translates it. Natively both
    run on Windows and the path already is in the right spelling.
    """
    if sys.platform == "win32":
        return str(path)
    out = subprocess.run(["wslpath", "-w", str(path)],
                         capture_output=True, text=True, check=True)
    return out.stdout.strip()


def run_fxc(exe: Path, args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run([str(exe)] + args, cwd=WORK, capture_output=True,
                          text=True, errors="replace")


def first_error(log: str) -> str:
    match = re.search(r"error X\d+: .*", log)
    return match.group(0).strip() if match else "unknown compile failure"


def fail(why: str) -> None:
    """Exit with a `FAIL -- ...` message. Every guard reports this way, and the exit
    is the point: a check that prints and carries on reports a clean run over data it
    could not read.
    """
    sys.exit("FAIL -- " + why)


def read_asm(text: str, entry: EntryPoint, bytecode_sha256: str | None = None,
             warnings: list[str] | None = None) -> EntryResult:
    """The instruction count and opcode histogram of one entry point's assembly.

    Transport-blind: both implementations hand it the assembly bytes they
    produced, so the endpoint cannot fake a pass by reporting numbers of its own.
    """
    match = INSTRUCTION_COUNT.search(text)
    histogram: dict[str, int] = {}
    # fxc's slot count covers executable instructions only, so dcl_* is excluded
    # here too -- otherwise the cross-check trips on a purely definitional gap.
    body = text.split(PROFILES[entry.kind], 1)[-1]
    for line in body.splitlines():
        line = line.strip()
        if not line or line.startswith("//") or line.startswith("dcl_"):
            continue
        opcode = line.split()[0].split("_")[0]
        histogram[opcode] = histogram.get(opcode, 0) + 1
    instructions = int(match.group(1)) if match else None
    # Two independent readings of the same shader, so a broken parse cannot
    # masquerade as a clean result.
    if instructions is None:
        return entry_error("no instruction count in the assembly for %s" % entry.name)
    if sum(histogram.values()) != instructions:
        return entry_error("histogram sums to %d but fxc reports %d instructions"
                           % (sum(histogram.values()), instructions))
    return EntryResult("ok", instructions, dict(sorted(histogram.items())),
                       bytecode_sha256, list(warnings or ()), None)


def asm_header(text: str) -> str:
    """The `Generated by ...` line fxc writes at the top of every assembly."""
    match = re.search(r"^// Generated by (.+)$", text, re.M)
    return match.group(1).strip() if match else ""


# A one-line shader compiled only to make fxc write an assembly whose header can be
# read. `fxc` has no `--version`, and `/help` prints a different string from the one
# the assembly carries, so the probe is what keeps this field meaning one thing
# across both transports.
PROBE = "float4 PS_Probe() : SV_Target { return float4(0, 0, 0, 0); }\n"


def probe_header(exe: Path) -> str:
    """The assembly header of `exe`, from one trivial compile in a scratch directory."""
    with tempfile.TemporaryDirectory() as jobdir:
        job = Path(jobdir)
        (job / "probe.fx").write_text(PROBE, encoding="utf-8", newline="\n")
        try:
            run = subprocess.run([str(exe), "/Gec", "/T", "ps_5_0", "/E", "PS_Probe",
                                  "/I", str(job), "probe.fx", "/Fc", "probe.asm",
                                  "/Fo", "probe.bin"],
                                 cwd=job, capture_output=True, text=True,
                                 errors="replace", timeout=120)
        except (OSError, subprocess.SubprocessError):
            return ""
        if run.returncode != 0 or not (job / "probe.asm").is_file():
            return ""
        return asm_header((job / "probe.asm").read_text(encoding="utf-8", errors="replace"))


def d3dcompiler_path(exe: Path) -> Path | None:
    """The `d3dcompiler_47.dll` the loader binds: beside the exe, then the system copies."""
    candidates = [exe.with_name("d3dcompiler_47.dll")]
    for root in (Path(os.environ.get("SystemRoot", r"C:\Windows")), Path("/mnt/c/Windows")):
        candidates.append(root / "System32" / "d3dcompiler_47.dll")
        candidates.append(root / "SysWOW64" / "d3dcompiler_47.dll")
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def dll_sha256(exe: Path) -> str:
    found = d3dcompiler_path(exe)
    return sha256_file(found) if found else ""


def lock_identity(path: Path) -> CompilerIdentity:
    """The pinned compiler of record, read from `tools/fxc.lock` or `--lock`."""
    if not path.is_file():
        fail("%s is missing; the remote transport has no compiler of record to "
             "compare against" % shown(path))
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    missing = [key for key in ("exe_sha256", "d3dcompiler_sha256") if not values.get(key)]
    if missing:
        fail("%s has no %s; record the three lines `init` prints on the host that "
             "runs the endpoint" % (shown(path), ", ".join(missing)))
    return CompilerIdentity(values["exe_sha256"], values["d3dcompiler_sha256"],
                            values.get("asm_header", ""))


def check_identity(compiler: Compiler, where: str, path: Path) -> None:
    """Refuse a hash the pinned compiler did not produce.

    A mismatch is a new decision rather than a warning: `docs/performance.md`'s
    figures are bytecode identity, so a different compiler would stale every one
    of them with nothing failing.
    """
    pinned = lock_identity(path)
    found = compiler.identity()
    for label, want, got in (("fxc.exe", pinned.exe_sha256, found.exe_sha256),
                             ("d3dcompiler_47.dll", pinned.d3dcompiler_sha256,
                              found.d3dcompiler_sha256)):
        if want != got:
            fail("%s identity mismatch: %s reports %s for %s, %s pins %s; the "
                 "hashes would not be comparable"
                 % (label, where, got or "(absent)", label, shown(path), want))
    print("compiler identity: %s, fxc.exe %s"
          % (found.asm_header or "(no banner)", found.exe_sha256[:16]))


class LocalCompiler:
    """fxc.exe on this host: the default transport, with the argv as it has always been."""

    def __init__(self, exe: Path) -> None:
        self.exe = exe
        self.label = str(exe)

    def identity(self) -> CompilerIdentity:
        return CompilerIdentity(sha256_file(self.exe), dll_sha256(self.exe),
                                probe_header(self.exe))

    def preprocess(self, source: Path, definitions: dict[str, str]) -> str:
        stage_workspace(source, definitions)
        result = run_fxc(self.exe, ["/P", "preprocessed.i", "/I", windows_path(WORK), "build.fx"])
        if result.returncode != 0:
            fail("preprocessing failed: %s" % first_error(result.stdout + result.stderr))
        return (WORK / "preprocessed.i").read_text(encoding="utf-8", errors="replace")

    def compile(self, stripped: str, entries: list[EntryPoint]) -> dict[str, EntryResult]:
        path = WORK / "stripped.fx"
        path.write_text(stripped, encoding="utf-8", newline="\n")
        # The workspace has to hold the same `stripped.fx` either transport compiles,
        # so the assembly kept for docs/performance.md matches the run that made it.
        return {entry.name: self._compile_one(path, entry) for entry in entries}

    def _compile_one(self, stripped: Path, entry: EntryPoint) -> EntryResult:
        asm = WORK / ("%s.asm" % entry.name)
        binary = WORK / ("%s.bin" % entry.name)
        # Never let a previous run's output be mistaken for this run's result.
        for stale in (asm, binary):
            stale.unlink(missing_ok=True)
        result = run_fxc(self.exe, ["/Gec", "/T", PROFILES[entry.kind], "/E", entry.name,
                                    "/I", windows_path(WORK), stripped.name,
                                    "/Fc", asm.name, "/Fo", binary.name])
        log = result.stdout + result.stderr
        if result.returncode != 0:
            return entry_error(first_error(log))
        if not binary.is_file():
            # Compiling "succeeded" but emitted nothing: refuse to report it as ok.
            return entry_error("fxc produced no bytecode for %s" % entry.name)
        warnings = [code for code in WARNING.findall(log)
                    if int(code[1:]) not in HARNESS_WARNINGS]
        return read_asm(asm.read_text(encoding="utf-8", errors="replace"), entry,
                        sha256_file(binary), warnings)


class RemoteCompiler:
    """`tools/fxc_endpoint.py` over HTTP: the bytes go out, the log and assembly come back.

    Every failure is a `FAIL --` line and an exit, never a fallback to the local
    compiler: a transport that silently fell back would report a result from a
    compiler the run did not name.
    """

    def __init__(self, url: str, token: str) -> None:
        self.url = url.rstrip("/")
        self.token = token
        self.label = self.url

    def identity(self) -> CompilerIdentity:
        answer = self._call("GET", "/v1/identity", None)
        return CompilerIdentity(str(answer.get("exe_sha256", "")),
                                str(answer.get("d3dcompiler_sha256", "")),
                                str(answer.get("asm_header", "")))

    def preprocess(self, source: Path, definitions: dict[str, str]) -> str:
        stage_workspace(source, definitions)
        payload = upload_payload({name: path.read_bytes()
                                  for name, path in preprocess_upload().items()})
        answer = self._call("POST", "/v1/preprocess", payload)
        text = decode_field(answer, "preprocessed", "/v1/preprocess")
        if answer.get("preprocessed_sha256") != hashlib.sha256(text).hexdigest():
            fail("/v1/preprocess returned bytes that do not hash to the "
                 "preprocessed_sha256 it reported; the response and the request "
                 "are not the same job")
        return text.decode("utf-8", "replace")

    def compile(self, stripped: str, entries: list[EntryPoint]) -> dict[str, EntryResult]:
        # The source itself is kept beside the assembly, so a reader of
        # docs/performance.md can see what the run compiled without the endpoint.
        (WORK / "stripped.fx").write_text(stripped, encoding="utf-8", newline="\n")
        payload = upload_payload(
            {"stripped.fx": stripped.encode("utf-8")},
            {"entries": [{"name": entry.name, "profile": PROFILES[entry.kind]}
                         for entry in entries]})
        answer = self._call("POST", "/v1/compile", payload)
        results = answer.get("results")
        if not isinstance(results, list):
            fail("/v1/compile returned no results list")
        wanted = {entry.name: entry for entry in entries}
        out: dict[str, EntryResult] = {}
        for item in results:
            name = item.get("name")
            entry = wanted.get(name)
            if entry is None:
                fail("/v1/compile returned a result for %r, which was not asked for" % name)
            for suffix in ("asm", "bin"):
                (WORK / ("%s.%s" % (name, suffix))).unlink(missing_ok=True)
            binary = decode_field(item, "bin", "/v1/compile")
            assembly = decode_field(item, "asm", "/v1/compile")
            digest = hashlib.sha256(binary).hexdigest()
            if item.get("bin_sha256") != digest:
                fail("/v1/compile's bin for %s does not hash to the bin_sha256 it "
                     "reported; the bytes are not the ones that were compiled" % name)
            (WORK / ("%s.bin" % name)).write_bytes(binary)
            (WORK / ("%s.asm" % name)).write_bytes(assembly)
            if item.get("returncode") != 0:
                out[name] = entry_error(first_error(str(item.get("log", ""))))
                continue
            if not binary:
                out[name] = entry_error("fxc produced no bytecode for %s" % name)
                continue
            warnings = [code for code in WARNING.findall(str(item.get("log", "")))
                        if int(code[1:]) not in HARNESS_WARNINGS]
            out[name] = read_asm(assembly.decode("utf-8", "replace"), entry, digest,
                                 warnings)
        missing = sorted(set(wanted) - set(out))
        if missing:
            fail("/v1/compile returned no result for %s" % ", ".join(missing))
        return out

    def _call(self, method: str, path: str, payload: dict | None) -> dict:
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        for attempt in (1, 2):
            request = urllib.request.Request(self.url + path, data=body, method=method)
            request.add_header("Authorization", "Bearer " + self.token)
            if body is not None:
                request.add_header("Content-Type", "application/json")
            try:
                with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
                    raw = response.read(MAX_RESPONSE + 1)
            except urllib.error.HTTPError as error:
                detail = error.read(2048).decode("utf-8", "replace").strip()
                fail("%s refused by %s: HTTP %d%s" % (
                    path, self.url, error.code, ": " + detail if detail else ""))
            except (urllib.error.URLError, TimeoutError, OSError) as error:
                # A transport failure is not a compile failure, so it earns one retry;
                # a flaky link must not read as a shader defect.
                if attempt == 2:
                    fail("%s to %s failed twice: %s" % (path, self.url, error))
                continue
            if len(raw) > MAX_RESPONSE:
                fail("%s from %s exceeded the %d-byte response cap"
                     % (path, self.url, MAX_RESPONSE))
            try:
                answer = json.loads(raw)
            except json.JSONDecodeError:
                fail("%s from %s returned %d bytes that are not JSON"
                     % (path, self.url, len(raw)))
            if not isinstance(answer, dict):
                fail("%s from %s returned a %s, not an object"
                     % (path, self.url, type(answer).__name__))
            return answer
        fail("%s to %s failed" % (path, self.url))


def upload_payload(files: dict[str, bytes], extra: dict | None = None) -> dict:
    """The request body: the bytes, and the digest of each so the endpoint can refuse them."""
    payload = {"files": {name: base64.b64encode(data).decode("ascii")
                         for name, data in files.items()},
               "input_sha256": {name: hashlib.sha256(data).hexdigest()
                                for name, data in files.items()}}
    payload.update(extra or {})
    return payload


def decode_field(answer: dict, field: str, route: str) -> bytes:
    """A base64 field of a response, refused rather than guessed at when it is absent."""
    encoded = answer.get(field)
    if not isinstance(encoded, str):
        fail("%s returned no %r field" % (route, field))
    try:
        return base64.b64decode(encoded, validate=True)
    except ValueError:
        fail("%s returned a %r field that is not valid base64" % (route, field))


def shown(path: Path) -> str:
    """A path for a message: relative when it sits in the repo, absolute otherwise."""
    try:
        return str(path.relative_to(REPO))
    except ValueError:
        return str(path)


def endpoint_config(path: Path) -> dict[str, str]:
    """The machine-local `tools/fxc-endpoint.toml`, or an empty map when it is absent.

    The same file the endpoint itself reads: the check takes `url` and `token`,
    the service takes `fxc`, `token`, `host` and `port`, so each side ignores the
    other's keys. An unknown key is refused rather than skipped, because a
    mistyped `tokn` would otherwise read as a missing credential. `--config`
    names another file, which is what a test or a second endpoint wants.
    """
    if not path.is_file():
        return {}
    try:
        values = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        fail("%s is not valid TOML: %s" % (shown(path), error))
    table = values.get("fxc", {})
    if not isinstance(table, dict):
        fail("%s: [fxc] is not a table" % shown(path))
    unknown = sorted(set(table) - ENDPOINT_KEYS)
    if unknown:
        fail("%s: unknown key(s) %s in [fxc]" % (shown(path), ", ".join(unknown)))
    return {key: str(table[key]) for key in ENDPOINT_KEYS if table.get(key)}


def resolve_compiler(args) -> Compiler:
    """Pick the transport: `--remote`, then AUTOMASK_FXC_URL, then the config file,
    then this host's fxc.

    Remote is opt-in and never a fallback, so a run that names no endpoint cannot
    quietly use one, and a run that names one cannot quietly use fxc. The
    environment wins over the file, so one shell can point at another endpoint
    without editing a file that other runs read.
    """
    path = getattr(args, "config", None) or ENDPOINT_CONFIG
    config = endpoint_config(path)
    url = (getattr(args, "remote", None) or os.environ.get("AUTOMASK_FXC_URL")
           or config.get("url"))
    if not url:
        return LocalCompiler(find_fxc(path))
    token = os.environ.get("AUTOMASK_FXC_TOKEN") or config.get("token", "")
    if not token:
        fail("the remote transport needs a bearer credential: set AUTOMASK_FXC_TOKEN, "
             "or put url and token in the [fxc] table of %s" % shown(path))
    return RemoteCompiler(url, token)


def report_hits(label: str, hits: list[str], advice: str) -> int:
    """Print a non-empty hit list under `label` and report the run as failed, so the
    docs check's two lists share one copy of the printing and of that decision.
    """
    if not hits:
        return 0
    print("FAIL -- %d %s:" % (len(hits), label))
    for hit in hits:
        print("  " + hit)
    print("\n" + advice)
    return 1


def source_files() -> list[Path]:
    return sorted(SHADERS.glob("*.fx"))


def header_files() -> list[Path]:
    """The shaders' own headers, `.fxh`, in `Shaders/`.

    Separate from `source_files` on purpose: a header holds no entry point, so
    compiling it as a source is not just unnecessary but wrong -- it would report
    "no entry points found" and "no technique passes found" for a file that is not
    meant to have either. It is still this project's source in every way that
    matters to the comment budget, and it still has to reach the workspace, because
    a shader `#include`s it by name and the preprocessor resolves that against the
    including file's own directory.
    """
    return sorted(SHADERS.glob("*.fxh"))


def workspace_sources() -> list[Path]:
    """Every file the preprocessor needs in the workspace: the shaders and their headers."""
    return source_files() + header_files()


# ---------------------------------------------------------------------- check-docs
# Two prose rules, neither with a compile consequence, so the mechanically detectable
# half of each is refused here rather than left to memory; `docs/editing-conventions.md`
# holds the reasoning and `--list` prints the entries.
# - *Framing*: state the fact, not the writing. `which is why`, `load-bearing` and
#   `should`/`must` are left alone, each usually a real claim.
# - *Time*: a comment describes what the code does now, not how it changed, so a fact
#   framed by the design it replaced is refused; comparing a shipped design against a
#   retired one states a fact and stays. `used to`, `no longer`, `the old` and
#   `previously` alone are left alone.
# A record of a closed investigation is the exception to the second rule and carries
# `prose-ok` where it names the design.
PROSE_PHRASES = (
    (r"this (?:section|document|review|file|page|chapter)\s+(?:explains?|describes?|shows?|outlines?|"
     r"lists?|covers?|presents?|states?|sets out|summarises|summarizes|examines)",
     "names the writing and its verb rather than the subject"),
    (r"(?:the|this) (?:section|document|review|file|page|chapter) (?:above|below)",
     "points at reading order instead of the fact; use a section number"),
    (r"as (?:we|i) (?:saw|noted|said|have seen|have said)",
     "points at the reading order rather than the fact"),
    (r"as (?:noted|described|stated|explained) (?:above|below|earlier)",
     "points at the reading order rather than the fact"),
    (r"worth (?:stating|recording|noting|saying|mentioning|pointing out)\b",
     "announces that a statement is valuable instead of making it"),
    (r"it is (?:important|worth) (?:to )?(?:note|mention|say)",
     "announces that a statement is valuable instead of making it"),
    (r"it should be (?:noted|said|mentioned|observed)",
     "announces that a statement is valuable instead of making it"),
    (r"in other words", "restatement by construction"),
    (r"as if it were (?:cheap|free|neutral|trivial|obvious)",
     "a rhetorical frame rather than a measurement"),
    (r"(?:that|this) is the (?:strongest|best|main) argument",
     "a worth-label rather than the argument itself"),
    (r"the purpose of this|the goal (?:here )?is to (?:explain|describe|show)",
     "describes the writing's intent rather than its subject"),
    (r"(?:has|have|had) since been",
     "frames the current design by the one it followed; state what ships"),
    (r"(?:first|earlier|later|previous|original) version",
     "frames the current design by the one it followed; state what ships"),
    (r"in an? (?:earlier|previous|original) (?:version|cut|draft|attempt)",
     "frames the current design by the one it followed; state what ships"),
    (r"(?:was|were|is|are) subsequently|subsequently (?:replaced|moved|removed|landed|built)",
     "frames the current design by the one it followed; state what ships"),
    (r"(?:this|that|which|it) used to be",
     "frames the current design by the one it followed; state what ships"),
    (r"\bused to (?:be|read|write|carry|hold|store|live)\b",
     "frames the current design by the one it followed; state what ships"),
    (r"(?:was|were) originally|originally (?:shipped|built|written|stored|measured|landed|named)",
     "frames the current design by the one it followed; state what ships"),
    (r"previously (?:stated|described|shipped|used|landed|read|held|written|named|called|covered)",
     "frames the current design by the one it followed; state what ships"),
    (r"(?:the|a|its|an) (?:previous|earlier|former|original|prior) "
     r"(?:design|implementation|channel|store|version|form|shape|behaviour|behavior|rule|spelling|"
     r"comparison|arithmetic|target|pass|shader|filter|gate)",
     "frames the current design by the one it followed; state what ships"),
    (r"formerly|at the time of writing",
     "frames the current design by the one it followed; state what ships"),
)
PROSE = tuple((re.compile(r"(?<![\w-])(?:%s)(?![\w-])" % pattern, re.I), why)
              for pattern, why in PROSE_PHRASES)
# A line carrying this marker is skipped -- the escape hatch for a phrase that is
# genuinely the subject rather than framing, e.g. quoting the rule itself.
PROSE_ALLOW = "prose-ok"
PROSE_FENCE = re.compile(r"^\s*(?:```|~~~)")
PROSE_FILES = (REPO / "README.md", REPO / "AGENTS.md", *(REPO / "docs").glob("*.md"))
# The check's own sources, held to the same budget as the docs: this file and the
# endpoint it can speak to.
PROSE_SOURCES = (TOOLS / "verify_shaders.py", TOOLS / "fxc_endpoint.py")

# The budget's second half, which only the shader breaks: a comment block longer than
# this is refused, the same way a banned phrase is. `AGENTS.md` calls the HLSL comments
# short and sparse, and this is what "short" is worth in lines -- a number, so a block
# that outgrows the file's own register is a decision rather than a drift. It is not a
# ratio of comments to code: commit history has comment-only commits and one-line fixes
# with a paragraph of reasoning, so that number says nothing about whether a comment
# earns its place. Length is the half a machine can see.
COMMENT_BLOCK_MAX = 4
# The credit block at the head of the shader is fenced with this, and is exempt: it is
# the one ruled block the file's conventions name as an exception.
COMMENT_FENCE = re.compile(r"^\s*//\+{8,}\s*$")


def prose_lines(text: str) -> list[tuple[int, str]]:
    """The lines with fenced code and inline code spans blanked out.

    A phrase inside code is not prose, and this file's own list quotes the
    phrases, so the span is dropped rather than reported. A span is blanked
    across the whole text rather than line by line, because a wrapped quote --
    a phrase opened in backticks on one line and closed on the next -- is one
    span to markdown and was two half-spans to a line-wise strip. Newlines are
    preserved so the reported line numbers stay the file's own.
    """
    kept: list[str] = []
    in_fence = False
    for line in text.splitlines():
        if PROSE_FENCE.match(line):
            in_fence = not in_fence
            kept.append("")
            continue
        kept.append("" if in_fence else line)
    joined = "\n".join(kept)
    blanked = re.sub(r"`[^`]*`", lambda span: re.sub(r"[^\n]", " ", span.group(0)), joined)
    return list(enumerate(blanked.splitlines(), 1))


def source_prose_lines(path: Path) -> list[tuple[int, str]]:
    """The `//` lines of a shader, or the comments and docstrings of a Python file.

    The prose rules are the same in a source comment as in a doc, so the scan
    covers both. Line numbers are the file's own, so a hit points at the line to
    edit; inline code spans are blanked the same way `prose_lines` blanks them.
    """
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix in (".fx", ".fxh"):
        hits: list[tuple[int, str]] = []
        for number, line in prose_lines(text):
            stripped = re.sub(r'"(?:[^"\\]|\\.)*"', '""', line)
            idx = stripped.find("//")
            if idx != -1:
                hits.append((number, stripped[idx:]))
        return hits
    kept: list[tuple[int, str]] = []
    for token in tokenize.generate_tokens(io.StringIO(text).readline):
        if token.type == tokenize.COMMENT:
            kept.append((token.start[0], token.string))
        elif token.type == tokenize.STRING and token.string[:3] in ('"""', "'''"):
            for offset, line in enumerate(token.string.splitlines()):
                kept.append((token.start[0] + offset, line))
    return [(number, re.sub(r"`[^`]*`", " ", line)) for number, line in kept]


def comment_block_hits() -> list[str]:
    """Every `//` block in the shaders and their headers longer than COMMENT_BLOCK_MAX.

    A run of adjacent `//` lines is one block, so wrapping a comment further down
    counts as lengthening it rather than spreading it. The credit header is fenced
    with `////...` and is skipped, fence and body both, since it is the file's one
    named exception.
    """
    hits: list[str] = []
    for path in workspace_sources():
        text = path.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        first, last = 0, 0
        for number, line in enumerate(lines + [""], 1):
            fenced = COMMENT_FENCE.match(line)
            commented = line.strip().startswith("//") and not fenced
            if commented and first == 0:
                first = number
            if commented:
                last = number
                continue
            if first and not fenced:
                length = last - first + 1
                block = "\n".join(lines[first - 1:last])
                if length > COMMENT_BLOCK_MAX and PROSE_ALLOW not in block:
                    hits.append("%s:%d-%d: %d-line comment block"
                                % (path.relative_to(REPO), first, last, length))
            # The fence sits just above the header it closes, so entering or leaving
            # the fenced run also ends any block in progress.
            first = last = 0
    return hits


def cmd_check_docs(args) -> int:
    if args.list:
        for pattern, why in PROSE_PHRASES:
            print("%-72s %s" % (pattern, why))
        print("%-72s %s" % ("a comment block over %d lines" % COMMENT_BLOCK_MAX,
                            "the HLSL half of the budget: short and sparse, or marked prose-ok"))
        return 0
    files = [path for path in PROSE_FILES if path.is_file()]
    if not files:
        # Nothing to check is not a pass; say so rather than reporting a clean run.
        fail("no prose files found; nothing was read")
    hits: list[str] = []
    for path in files:
        for number, line in prose_lines(path.read_text(encoding="utf-8", errors="replace")):
            if PROSE_ALLOW in line:
                continue
            for pattern, why in PROSE:
                match = pattern.search(line)
                if match:
                    hits.append("%s:%d: %r -- %s"
                                % (path.relative_to(REPO), number, match.group(0), why))
    for path in source_files() + header_files() + [path for path in PROSE_SOURCES
                                                  if path.is_file()]:
        for number, line in source_prose_lines(path):
            if PROSE_ALLOW in line:
                continue
            for pattern, why in PROSE:
                match = pattern.search(line)
                if match:
                    hits.append("%s:%d: %r -- %s"
                                % (path.relative_to(REPO), number, match.group(0), why))
    failed = report_hits("prose-budget hit(s)", hits,
                         "State the fact and stop. See: "
                         "uv run tools/verify_shaders.py check-docs --list")
    if failed:
        return failed
    long_blocks = comment_block_hits()
    failed = report_hits("comment block(s) over %d lines" % COMMENT_BLOCK_MAX, long_blocks,
                         "Split the block or say it in fewer lines. See: "
                         "uv run tools/verify_shaders.py check-docs --list")
    if failed:
        return failed
    print("PASS -- %d prose file(s), no framing from the list" % len(files))
    return 0


# --------------------------------------------------------------------------- init

def cmd_init(args) -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    for name in HEADERS:
        dest = WORK / name
        url = HEADER_URL.format(HEADER_COMMIT, name)
        with urllib.request.urlopen(url, timeout=60) as response:
            payload = response.read()
        digest = hashlib.sha256(payload).hexdigest()
        if dest.is_file() and sha256_file(dest) == digest:
            print("up to date  %s" % name)
            continue
        dest.write_bytes(payload)
        print("fetched     %s  sha256=%s" % (name, digest[:16]))
    print("workspace ready at %s (headers pinned at %s)"
          % (WORK.relative_to(REPO), HEADER_COMMIT[:12]))
    compiler = resolve_compiler(args)
    print("fxc: %s" % compiler.label)
    found = compiler.identity()
    # Printed as the lock's own three lines, so they can be pasted into it without
    # a translation step from a label to a key.
    print("record these in %s:" % shown(getattr(args, "lock", None) or LOCK))
    print("exe_sha256 = %s" % (found.exe_sha256 or ""))
    print("d3dcompiler_sha256 = %s" % (found.d3dcompiler_sha256 or ""))
    print("asm_header = %s" % found.asm_header)
    return 0


# -------------------------------------------------------------------------- check

def without_comments(text: str) -> str:
    """The source with `/* ... */` and `//` comments dropped, so prose cannot trip a guard.

    This file's own tooltips name the spellings the guards below refuse, and a
    comment quoting one is not a use of it.
    """
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def include_names(path: Path) -> set[str]:
    """The `.fx`/`.fxh` names `path` includes by quotes, as written.

    `#include` is what decides whether a stale copy in the workspace can stand in
    for a file that is gone, so the names are read from the source rather than
    guessed: a header the shader does not include is a scratch file of the
    author's, not this check's business.
    """
    text = without_comments(path.read_text(encoding="utf-8", errors="replace"))
    return set(re.findall(r'#include\s+"([^"]+\.fxh?)"', text))


def clear_stale_workspace(keep: set[str]) -> list[str]:
    """Delete workspace copies of this project's shader files that no longer exist in it.

    A copy left from an earlier run is a file the current run must not resolve
    against: with a deleted header's stale copy still sitting there, the include
    succeeds and the check reports a clean pass for a shader that cannot load in the
    game -- the loud-failure property the module docstring opens with. The sweep is
    deliberately narrow: only a name the sources themselves `#include` is removed, so
    the author's own probes and captured assembly under `tools/.work/` are left alone.
    """
    removed: list[str] = []
    for name in sorted(keep):
        stale = WORK / name
        if (name.endswith((".fx", ".fxh")) and stale.is_file()
                and not (SHADERS / name).is_file() and name not in HEADERS):
            stale.unlink()
            removed.append(name)
    return removed


def stage_workspace(source: Path, definitions: dict[str, str]) -> None:
    """Write the prelude and copy every source into the workspace.

    Every shader and header is copied in, because a shader `#include`s its header
    by name and the preprocessor resolves that against its own directory -- `/I`
    cannot stand in for the copy, since a name that collides with one in the
    ReShade headers would then be resolved from the wrong file.
    """
    workspace = workspace_sources()
    clear_stale_workspace({name for path in workspace for name in include_names(path)})
    for path in workspace:
        shutil.copy(path, WORK / path.name)
    prelude = ["#define __RESHADE__ 52000", "#define __RESHADE_FXC__ 1",
               "#define __RENDERER__ 0xb000",
               "#define BUFFER_WIDTH      2560", "#define BUFFER_HEIGHT     1440",
               "#define BUFFER_RCP_WIDTH  (1.0 / 2560.0)",
               "#define BUFFER_RCP_HEIGHT (1.0 / 1440.0)", "#define RGBA8 28"]
    # Blank the shader's own guarded defaults so the variant's value is the one
    # that takes effect, whatever order the file declares them in.
    prelude += ["#undef %s" % key for key in definitions]
    prelude += ["#define %s %s" % (key, value) for key, value in definitions.items()]
    prelude.append('#include "%s"' % source.name)
    (WORK / "build.fx").write_text("\n".join(prelude) + "\n",
                                   encoding="utf-8", newline="\n")


def preprocess_upload() -> dict[str, Path]:
    """The files the remote preprocessor needs: the prelude plus every include.

    `build.fx` carries the definitions, so they arrive the way a ReShade preset's
    would and the endpoint needs no notion of a variant.
    """
    names = [path.name for path in workspace_sources()] + list(HEADERS) + ["build.fx"]
    missing = [name for name in names if not (WORK / name).is_file()]
    if missing:
        fail("the workspace is missing %s; run: uv run tools/verify_shaders.py init"
             % ", ".join(missing))
    return {name: WORK / name for name in names}


def build_workspace(compiler: Compiler, source: Path,
                    definitions: dict[str, str]) -> str:
    """Preprocess one shader through the transport; returns the preprocessed text."""
    return compiler.preprocess(source, definitions)


def strip_for_fxc(text: str) -> str:
    """Turn the `.fx` dialect into source fxc can compile.

    Two jobs. Annotations and technique blocks carry no code, so they go -- the
    technique strip runs to end-of-file, which assumes the techniques are the
    last thing in the shader. That is the ReShade convention and what the pack
    does. If code ever followed them it would be dropped here, and a missing
    symbol would surface as a compile error -- loud, not silent.

    Then the compute dialect, which is what ReShade's own codegen emits before it
    calls a shader compiler: storage objects become `RWTexture*`, the group and
    memory barriers get their HLSL names, and the atomics become `Interlocked*`.
    A storage element is addressed as it is in the dialect; the two-argument form
    addresses a `groupshared` variable directly, and the three-argument form picks
    an element out of a storage, which is the only difference between them.
    """
    text = ANNOTATION.sub("", text)
    # Loud guard: if any annotation residue survives, fxc reports it as an
    # unrecognized identifier far from the cause (`ui_type` with no hint that a
    # tooltip broke the strip). Fail here instead, naming the construct.
    residue = re.search(r'\b(ui_\w+|__UNIFORM_\w+)\s*=', text)
    if residue:
        fail("annotation stripping left %r in the source; the "
             "annotation pattern is wrong" % residue.group(0))
    # Loud guard, same reasoning as the annotation one above: a storage keyword
    # ReShade does not know is not a compile error here, because the translation
    # below would rewrite it into valid HLSL and the check would pass a shader the
    # game cannot load. The dimension letter is capital in ReShade's lexer, so a
    # lowercased one is exactly that case.
    code = drop_comments_and_strings(text)
    misspelled = MISSPELLED_STORAGE.search(code)
    if misspelled:
        fail("%r is not a ReShade keyword; the dimension letter is "
             "capital (storage, storage1D, storage2D, storage3D). ReShade "
             "lexes it as an identifier and fails with a bare X3000, and this "
             "check would otherwise translate it into valid HLSL and report it "
             "clean" % misspelled.group(0))
    # Loud guard, on the same reasoning as the storage keyword one above: the
    # intrinsic name is case sensitive, and the translation below would rewrite
    # a lowercased one into valid HLSL, so the misspelling has to fail here.
    misspelled_access = MISSPELLED_STORAGE_ACCESS.search(code)
    if misspelled_access:
        fail("%r is not a ReShade intrinsic; the dimension letter is "
             "capital (tex1Dfetch, tex2Dfetch, tex3Dfetch and their store "
             "counterparts). ReShade would report the bare identifier as "
             "undeclared, and this check would otherwise translate it into "
             "valid HLSL and report it clean" % misspelled_access.group(0))
    # Loud guard, the same class as the two above and a third form of it: a word
    # ReShade lexes as a reserved token. fxc has no such token, so this source is
    # well-formed HLSL and the compile below succeeds on a shader ReShade refuses
    # with X3000 -- `float sample = ...` did exactly that. Comments and string
    # literals are dropped first, since `sample` is an ordinary English word and
    # this file's own tooltips say it.
    reserved = RESERVED_WORD.search(code)
    if reserved:
        fail("%r is a reserved word in ReShade's lexer, so it cannot be "
             "an identifier there and the effect fails at load with X3000 "
             "('unexpected reserved word, expected identifier'); fxc accepts it, "
             "so this check would compile it clean. Rename the identifier"
             % reserved.group(0))
    # Loud guard, on the same reasoning as the two above but a different cause: the
    # name is real HLSL, so fxc compiles it and the translation has nothing to do
    # with it. Only ReShade's parser rejects it, and it does so at load time with
    # X3004 -- which is a shader that passes this check and fails in the game.
    # A definition of the same name is read out so a shader supplying its own is
    # not refused for calling it.
    defined = set(FUNCTION_DEFINITION.findall(code))
    not_in_reshade = [name for name in NOT_IN_RESHADE_CALL.findall(code)
                      if name not in defined]
    if not_in_reshade:
        fail("%r is called but is not one of the intrinsics ReShade's "
             "parser knows, so the effect would fail to load with X3004 "
             "('undeclared identifier or no matching intrinsic overload') while "
             "compiling cleanly here, because fxc does implement it. Use a form "
             "ReShade provides (integer arithmetic, %% , frac, floor, round) "
             "instead" % sorted(not_in_reshade)[0])
    text = re.sub(r"(?sm)^[ \t]*technique\b.*\Z", "", text)
    # Guard before any translation below: the bracket form this rejects is what
    # the access translation produces on its way out, and the declaration names
    # are what it has to read, so it needs the source as written.
    storages = storages_in(text)
    guard_storage_index(text, storages)
    text = translate_storage(text)
    for pattern, replacement in BARRIERS:
        text = pattern.sub(replacement, text)
    text = translate_atomics(text)
    return translate_storage_access(text, storages)


def drop_comments_and_strings(text: str) -> str:
    """The source with string literals and comments blanked out.

    Reserved words are ordinary English -- `sample`, `new`, `this` -- so a guard
    that read prose or a tooltip would refuse a file over its own comments.
    Strings are blanked before comments for a reason: a `//` inside a literal
    would otherwise be read as a comment and cut the literal short.
    """
    text = re.sub(r'"(?:[^"\\]|\\.)*"', '""', text)
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return without_comments(text)


def storages_in(text: str) -> set[str]:
    """The names a storage object is declared as.

    The one property a storage declaration carries is its `Texture`, so the name
    to look for in an index expression is the declared name, not the texture's:
    that is the symbol in scope at the call site.
    """
    return {match.group(3) for match in STORAGE.finditer(text)}


def guard_storage_index(text: str, names: set[str]) -> None:
    """Refuse a storage object indexed directly, the way ReShade does.

    A storage cannot be indexed in this dialect at all, so the source this tool
    compiles and ReShade rejects has to be caught here rather than translated
    into valid HLSL: the declaration's element type is a storage type rather
    than a vector, matrix or array, and the index-expression rule accepts only
    those three. ReShade reports it against the call site -- `array, matrix,
    vector, or indexable object type expected in index expression` (X3121) --
    while this check would compile the translated `name[coord]` form clean,
    which is exactly how this reached a real game. Reading and writing a storage
    goes through `tex2Dfetch`/`tex2Dstore` (see `translate_storage_access`).
    """
    code = drop_comments_and_strings(text)
    for name in sorted(names):
        if re.search(r'\b%s\s*\[' % re.escape(name), code):
            fail("'%s' is a storage object, which cannot be indexed in "
                 "ReShade (it would fail with X3121, 'array, matrix, vector, or "
                 "indexable object type expected in index expression'); read and "
                 "write it with tex2Dfetch/tex2Dstore. This check would otherwise "
                 "translate the bracket access into valid HLSL and report it clean"
                 % name)


def translate_storage(text: str) -> str:
    def rewrite(match: re.Match) -> str:
        dimensions = STORAGE_DIMENSIONS[match.group(1)]
        return "RWTexture%s<%s> %s;" % (dimensions, match.group(2), match.group(3))
    return STORAGE.sub(rewrite, text)


def call_arguments(text: str, open_paren: int) -> tuple[list[str], int]:
    """The arguments of the call whose `(` is at `open_paren`, and its `)`."""
    depth, index, arguments, current = 1, open_paren + 1, [], ""
    while index < len(text):
        char = text[index]
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                break
        if char == "," and depth == 1:
            arguments.append(current)
            current = ""
        else:
            current += char
        index += 1
    if depth != 0:
        fail("unbalanced parentheses in call argument list")
    arguments.append(current)
    return [argument.strip() for argument in arguments], index


def rewrite_calls(text: str, pattern: re.Pattern, render) -> str:
    """Rewrite every call `pattern` finds, with `render` deciding the replacement.

    Both translations below are the same scan: find a call, read its arguments by
    balancing parens (see `call_arguments`), and emit something else in its place.
    Only the emitted text differs, so the walk lives here and each caller supplies a
    `render(match, arguments) -> str`.
    """
    out: list[str] = []
    index = 0
    while True:
        match = pattern.search(text, index)
        if not match:
            out.append(text[index:])
            return "".join(out)
        out.append(text[index:match.start()])
        arguments, close = call_arguments(text, match.end() - 1)
        out.append(render(match, arguments))
        index = close + 1


def translate_atomics(text: str) -> str:
    """Rewrite the atomic family into its `Interlocked*` counterpart.

    The argument shapes differ from the HLSL ones: the dialect takes a storage
    object and an index as two arguments, HLSL takes the addressed element. The
    shared-variable form is passed through with the name alone changed, which is
    the same call in both.

    `atomicCompareExchange` has no expression form in HLSL -- it needs an `out`
    variable for the original, which a call cannot supply -- so it is refused
    rather than translated into something that would not compile for a reason
    nothing here could explain. It is not used by this shader.
    """
    def render(match: re.Match, arguments: list[str]) -> str:
        name = "Interlocked%s" % match.group(1)
        if match.group(1) == "CompareExchange":
            fail("atomicCompareExchange has no HLSL expression form "
                 "(it needs an out parameter); translate it by hand if it is "
                 "ever needed")
        if len(arguments) == 3:
            return "%s(%s[%s], %s)" % (name, arguments[0], arguments[1], arguments[2])
        return "%s(%s)" % (name, ", ".join(arguments))
    return rewrite_calls(text, ATOMIC, render)


def translate_storage_access(text: str, storages: set[str] | None = None) -> str:
    """Rewrite the storage-access intrinsics into the HLSL they stand for.

    This is the other half of the storage translation above: ReShade's dialect
    has no bracket access on a storage object at all, so the only way to read or
    write one is `tex2Dfetch(s, coord)` / `tex2Dstore(s, coord, value)`, and
    ReShade's own codegen turns those into `s[coord] = value` before calling a
    shader compiler. fxc compiles the source itself here, so the same rewrite is
    written out -- and, as with the storage keyword, the spelling the rewrite
    touches is pinned to the real one (see `MISSPELLED_STORAGE_ACCESS`).

    When `storages` is provided, a `tex*Dfetch` targeting a name outside that set
    is treated as a sampler fetch (`tex2Dfetch(sampler, coord[, lod])`) and
    rewritten to `tex2Dlod` for fxc compatibility.

    The call is read by balancing parens rather than by a regex, so an argument
    can be any expression. Both forms end at the same place -- the value's
    position in the call -- which is why one function covers the load and the
    store: a load names the element, a store names it and assigns to it. An
    arity that is not the fixed one is a loud failure, because a mismatch would
    otherwise be silently dropped on the floor here while ReShade rejected it.
    """
    def render(match: re.Match, arguments: list[str]) -> str:
        kind = match.group(2)
        if storages is not None and kind == "fetch" and arguments[0] not in storages:
            if len(arguments) not in (2, 3):
                fail("tex%sDfetch on sampler '%s' takes 2 or 3 arguments in ReShade "
                     "but %d were given" % (match.group(1), arguments[0], len(arguments)))
            lod = arguments[2] if len(arguments) == 3 else "0.0"
            return "tex2Dlod(%s, float4(float2(%s), 0.0, %s))" % (arguments[0], arguments[1], lod)
        if len(arguments) != STORAGE_ACCESS_ARITY[kind]:
            fail("tex%sD%s takes %d argument(s) in ReShade but %d were "
                 "given; the call cannot be translated and would otherwise be "
                 "dropped silently"
                 % (match.group(1), kind, STORAGE_ACCESS_ARITY[kind], len(arguments)))
        addressed = "%s[%s]" % (arguments[0], arguments[1])
        return addressed if kind == "fetch" else "%s = %s" % (addressed, arguments[2])
    return rewrite_calls(text, STORAGE_ACCESS, render)


def entry_points(text: str) -> dict[str, str]:
    """Every entry point in the source, mapped to the kind of shader it is.

    The kind is read from the shape of the function rather than from the pass
    that binds it, because that is what fxc's target has to match: a compute
    entry point compiled at `ps_5_0` fails on its thread-address semantic, and a
    pixel entry point compiled at `cs_5_0` fails on `SV_Target`.
    """
    found: dict[str, str] = {}
    for name in PIXEL_ENTRY_POINT.findall(text):
        found[name] = "pixel"
    for pattern in (COMPUTE_ENTRY_POINT, COMPUTE_ENTRY_POINT_THREADED):
        for name in pattern.findall(text):
            found.setdefault(name, "compute")
    return found


def technique_bindings(preprocessed: str) -> list[Pass]:
    """Every pass of every technique, in order, as it is wired in the source.

    Compiling a single entry point discards the technique blocks, so the pass
    wiring has to be read from the preprocessed source. This is what shows the
    passes still bind the same shader in the documented order -- and what makes
    a pass dropped by a guard visible as a missing pass rather than a silent
    pass. Compute passes are read for their dispatches here; a compute pass
    without both dispatch sizes is rejected the way ReShade rejects it, so a
    technique that loses a compute pass cannot pass for a technique that never
    had one.
    """
    text = drop_comments_and_strings(preprocessed)
    out: list[Pass] = []
    for tech, body in technique_blocks(text):
        passes = PASS.findall(body)
        # Cross-check the parse against the keyword count, the same way the
        # instruction count is cross-checked against the histogram: a pattern
        # that misses a pass must not look like a technique with fewer passes.
        keywords = len(re.findall(r"\bpass\b", body))
        if keywords != len(passes):
            fail("technique %s: parsed %d pass(es) but found %d pass keyword(s); "
                 "the pass pattern is wrong" % (tech, len(passes), keywords))
        found: list[Pass] = []
        for one in passes:
            cs = re.search(r"ComputeShader\s*=\s*(\w+)", one)
            ps = re.search(r"PixelShader\s*=\s*(\w+)", one)
            kind = "compute" if cs else "pixel"
            shader = cs or ps
            # Every render target the pass binds, in index order: RenderTarget,
            # RenderTarget1, ... ReShade accepts only indices 0-7, so the parse
            # carries just those; an index it does not (RenderTarget8) is left
            # unparsed and caught by the keyword cross-check below rather than
            # passing as a target ReShade would reject at load.
            targets = tuple(
                match.group(2)
                for match in sorted(
                    re.finditer(r"RenderTarget([0-7]?)\s*=\s*(\w+)", one),
                    key=lambda m: int(m.group(1) or 0)))
            dispatch = tuple(match.group(1).strip() for match in re.finditer(
                r"DispatchSize[XYZ]\s*=\s*([^;\n]+?)\s*;", one))
            if kind == "compute" and len(dispatch) < 2:
                # ReShade's own error 3012: a compute pass needs both sizes, and
                # a pass that lost one to a bad guard would otherwise read as a
                # pass that simply has fewer properties.
                fail("technique %s: compute pass '%s' declares %d dispatch "
                     "size(s); ReShade requires both DispatchSizeX and DispatchSizeY"
                     % (tech, shader.group(1) if shader else "?", len(dispatch)))
            found.append(Pass(tech, shader.group(1) if shader else None, kind,
                              targets, dispatch or None))
        # The parse is cross-checked against the keyword counts the same way the
        # pass list is: a compute binding or dispatch size the patterns miss must
        # not look like a pass that never declared one.
        for label, pattern, parsed in (
                ("ComputeShader", r"\bComputeShader\b\s*=",
                 sum(1 for bound in found if bound.kind == "compute")),
                ("DispatchSize", r"\bDispatchSize[XYZ]\b\s*=",
                 sum(len(bound.dispatch or ()) for bound in found)),
                ("RenderTarget", r"\bRenderTarget[0-9]*\b\s*=",
                 sum(len(bound.targets) for bound in found))):
            keywords = len(re.findall(pattern, body))
            if keywords != parsed:
                fail("technique %s: parsed %d %s binding(s) but found %d keyword(s); "
                     "the pass pattern is wrong" % (tech, parsed, label, keywords))
        out += found
    return out


def technique_blocks(text: str) -> list[tuple[str, str]]:
    """Yield (name, body) per technique, by brace matching.

    A regex that expects the closing brace on its own line rejects a technique
    written on one line, which is valid ReShade. Matching braces accepts both
    shapes; the pass-count cross-check in the caller is still what catches a
    pattern that under-matches.
    """
    out: list[tuple[str, str]] = []
    for match in TECHNIQUE.finditer(text):
        depth, index = 1, match.end()
        start = index
        while index < len(text) and depth:
            char = text[index]
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
            index += 1
        out.append((match.group(1), text[start:index - 1]))
    return out


def cmd_check(args) -> int:
    if not (WORK / "ReShade.fxh").is_file():
        fail("headers missing; run: uv run tools/verify_shaders.py init")
    sources = source_files()
    if not sources:
        # Nothing to check is not a pass. Say so loudly rather than reporting a
        # clean run over an empty set.
        fail("no shaders found in %s; nothing was compiled"
             % SHADERS.relative_to(REPO))

    failed: list[str] = []
    compiler = resolve_compiler(args)
    if isinstance(compiler, RemoteCompiler) and args.hashes:
        # The pin is the remote transport's: a hash taken through the endpoint has
        # to mean the same thing in six months. The local path is left unpinned,
        # because the SDK version does not change whether a shader compiles.
        check_identity(compiler, "the endpoint", getattr(args, "lock", None) or LOCK)
    print("%-*s %-30s %6s  %s" % (VARIANT_WIDTH, "variant", "entry point", "instr", "status"))
    for name, definitions in VARIANTS:
        for source in sources:
            text = build_workspace(compiler, source, definitions)
            bindings = technique_bindings(text)
            entries = entry_points(text)
            if not entries:
                failed.append("%s %s: no shader entry points found"
                              % (name, source.name))
                continue
            if not bindings:
                # A shader with no technique passes is not a shader: something
                # dropped them, either a guard or a broken parse. Never a pass.
                failed.append("%s %s: no technique passes found; nothing was wired up"
                              % (name, source.name))
                continue
            if args.pass_list:
                for bound in bindings:
                    wire = bound.shader or "?"
                    if bound.dispatch:
                        wire += " [%s]" % ", ".join(bound.dispatch)
                    target = " + ".join(bound.targets) or "?"
                    print("  %-*s %-22s %-9s %s -> %s"
                          % (VARIANT_WIDTH, name, bound.technique, bound.kind, wire, target))
            # Every binding is checked twice: against the entry points that exist,
            # and against the kind its shape declares. A pass whose shader is a
            # compute entry point but whose function the patterns read as a pixel
            # one would otherwise be compiled at the wrong profile and reported
            # clean.
            missing = sorted({bound.shader for bound in bindings
                              if bound.shader and bound.shader not in entries})
            if missing:
                failed.append("%s %s: techniques bind %s but no such entry point was found"
                              % (name, source.name, ", ".join(missing)))
            for bound in bindings:
                actual = entries.get(bound.shader)
                if actual and actual != bound.kind:
                    failed.append("%s %s: pass binds %s as a %s shader but it reads as a %s one"
                                  % (name, source.name, bound.shader, bound.kind, actual))
            stripped = strip_for_fxc(text)
            outcomes = compiler.compile(stripped, [EntryPoint(entry_name, kind)
                                                   for entry_name, kind in sorted(entries.items())])
            for entry_name, kind in sorted(entries.items()):
                outcome = outcomes[entry_name]
                if outcome.status != "ok":
                    failed.append("%s %s %s (%s): %s"
                                  % (name, source.name, entry_name, kind,
                                     outcome.error))
                elif outcome.warnings:
                    # A warning is a failure, not a note. ReShade prints every
                    # warning its compile emits into the log it shows the user,
                    # so shipping one means shipping an unreadable log -- which
                    # is how a real warning gets missed. The harness's own
                    # artefact is filtered out of the list it was read from
                    # (see `HARNESS_WARNINGS`), so everything reaching here is
                    # the shader's own.
                    failed.append("%s %s %s (%s): compiled with %s"
                                  % (name, source.name, entry_name, kind,
                                     ", ".join(outcome.warnings)))
                status = outcome.status
                if status == "ok" and outcome.warnings:
                    status = "WARN"
                print("%-*s %-30s %6s  %s"
                      % (VARIANT_WIDTH, name, entry_name,
                         outcome.instructions if outcome.instructions is not None else "-",
                         status))
                if args.hashes and outcome.status == "ok":
                    print("  %s %s sha256=%s" % (name, entry_name, outcome.bytecode_sha256))
                if args.opcodes and outcome.status == "ok":
                    for opcode, count in outcome.histogram.items():
                        print("      %-14s %d" % (opcode, count))
            print("  %s: %d technique pass(es): %s"
                  % (name, len(bindings),
                     ", ".join(bound.shader or "?" for bound in bindings)))

    if failed:
        print("\nFAIL -- %d problem(s):" % len(failed))
        for problem in failed:
            print("  " + problem)
        return 1
    print("\nPASS -- every entry point compiled, with bytecode and a matching histogram")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="fetch the pinned ReShade headers")
    init.add_argument("--remote", metavar="URL",
                      help="report the identity of the endpoint at URL instead of this "
                           "host's fxc")
    init.add_argument("--config", metavar="PATH", type=Path, default=ENDPOINT_CONFIG,
                      help="TOML file to read for url/token/fxc; default "
                           "tools/fxc-endpoint.toml")
    init.set_defaults(func=cmd_init)

    check = sub.add_parser("check", help="compile every entry point in every variant")
    check.add_argument("--opcodes", action="store_true",
                       help="print the opcode histogram for each shader")
    check.add_argument("--hashes", action="store_true",
                       help="print the bytecode sha256 of each shader, for comparing "
                            "a variant against the same variant before a change")
    check.add_argument("--pass-list", action="store_true",
                       help="print each technique's passes before compiling")
    check.add_argument("--remote", metavar="URL",
                       help="compile through tools/fxc_endpoint.py at URL for this run; "
                            "AUTOMASK_FXC_URL selects it otherwise, and "
                            "AUTOMASK_FXC_TOKEN carries the bearer credential")
    check.add_argument("--config", metavar="PATH", type=Path, default=ENDPOINT_CONFIG,
                       help="TOML file to read for url/token/fxc; default "
                            "tools/fxc-endpoint.toml")
    check.add_argument("--lock", metavar="PATH", type=Path, default=LOCK,
                       help="compiler pin to compare against under --hashes; default "
                            "tools/fxc.lock")
    check.set_defaults(func=cmd_check)

    docs = sub.add_parser("check-docs",
                          help="refuse prose framing in the docs and in source comments")
    docs.add_argument("--list", action="store_true",
                      help="print the refused phrases and why each is refused")
    docs.set_defaults(func=cmd_check_docs)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
