"""Offline unit tests for tools/verify_shaders.py."""

from __future__ import annotations

import argparse
from pathlib import Path

import pytest

import verify_shaders as vs


# ------------------------------------------------------------------ strip & dialect

def test_strip_annotations_and_techniques():
    src = """
uniform float AutoMaskEps <
    __UNIFORM_SLIDER_FLOAT1
    ui_type = "slider";
    ui_tooltip = "first; second; third";
> = 2.0;

float4 PS_Main(float4 pos : SV_Position, float2 uv : TEXCOORD) : SV_Target {
    return float4(uv, 0.0, 1.0);
}

technique AutoMask {
    pass { PixelShader = PS_Main; }
}
"""
    stripped = vs.strip_for_fxc(src)
    assert "ui_type" not in stripped
    assert "ui_tooltip" not in stripped
    assert "__UNIFORM_SLIDER_FLOAT1" not in stripped
    assert "technique AutoMask" not in stripped
    assert "float4 PS_Main" in stripped


def test_strip_fails_on_annotation_residue():
    src = "uniform float x ui_type = \"slider\";\n"
    with pytest.raises(SystemExit, match="annotation stripping left"):
        vs.strip_for_fxc(src)


def test_translate_storage_dimensions():
    src = (
        "storage<float4> sDef { Texture = t0; };\n"
        "storage1D<uint> s1 { Texture = t1; };\n"
        "storage2D<uint> s2 { Texture = t2; };\n"
        "storage3D<uint> s3 { Texture = t3; };\n"
    )
    out = vs.translate_storage(src)
    assert "RWTexture2D<float4> sDef;" in out
    assert "RWTexture1D<uint> s1;" in out
    assert "RWTexture2D<uint> s2;" in out
    assert "RWTexture3D<uint> s3;" in out


def test_strip_fails_on_misspelled_storage():
    with pytest.raises(SystemExit, match="storage2d"):
        vs.strip_for_fxc("storage2d<uint> s { Texture = t0; };\n")


def test_translate_storage_access_and_nested_parens():
    src = (
        "uint v = tex1Dfetch(s1, uint(0));\n"
        "uint w = tex2Dfetch(s2, uint2(1, 2));\n"
        "uint z = tex3Dfetch(s3, uint3(1, 2, 3));\n"
        "tex2Dstore(s2, uint2(0, 0), float4(1, 2, 3, 4));\n"
    )
    out = vs.translate_storage_access(src)
    assert "uint v = s1[uint(0)];" in out
    assert "uint w = s2[uint2(1, 2)];" in out
    assert "uint z = s3[uint3(1, 2, 3)];" in out
    assert "s2[uint2(0, 0)] = float4(1, 2, 3, 4);" in out


def test_translate_storage_access_distinguishes_samplers():
    src = (
        "uint a = tex2Dfetch(s_uav, p);\n"
        "float4 b = tex2Dfetch(s_tex, p);\n"
        "float4 c = tex2Dfetch(s_tex, p, 1.0);\n"
    )
    out = vs.translate_storage_access(src, {"s_uav"})
    assert "uint a = s_uav[p];" in out
    assert "float4 b = tex2Dlod(s_tex, float4(float2(p), 0.0, 0.0));" in out
    assert "float4 c = tex2Dlod(s_tex, float4(float2(p), 0.0, 1.0));" in out


@pytest.mark.parametrize("src", [
    "uint v = tex2dfetch(s, p);\n",
    "tex2dstore(s, p, v);\n",
])
def test_strip_fails_on_misspelled_storage_access(src):
    with pytest.raises(SystemExit, match="not a ReShade intrinsic"):
        vs.strip_for_fxc(src)


@pytest.mark.parametrize("src", [
    "uint v = tex2Dfetch(s, p, extra);\n",
    "tex2Dstore(s, p);\n",
])
def test_translate_storage_access_fails_on_wrong_arity(src):
    with pytest.raises(SystemExit, match="takes"):
        vs.translate_storage_access(src)


def test_guard_storage_index_refuses_storage_allows_other():
    src = (
        "storage2D<uint> myStore { Texture = t0; };\n"
        "uint a = tex[uint2(0, 0)];\n"
    )
    # Negative control: indexing a non-storage identifier stays untouched.
    assert "tex[uint2(0, 0)]" in vs.strip_for_fxc(src)

    bad = src + "uint b = myStore[uint2(0, 0)];\n"
    with pytest.raises(SystemExit, match="X3121"):
        vs.strip_for_fxc(bad)


@pytest.mark.parametrize("src", [
    "float sample = 1.0;\n",
    "float v = a.sample;\n",
])
def test_strip_fails_on_reserved_word(src):
    with pytest.raises(SystemExit, match="reserved word"):
        vs.strip_for_fxc(src)


def test_strip_ignores_reserved_words_in_comments_strings_and_substrings():
    src = (
        "// sample new this\n"
        '/* sample */\n'
        'uniform float x < ui_tooltip = "sample // new"; > = 1.0;\n'
        "sampler2D sTex;\n"
    )
    out = vs.strip_for_fxc(src)
    assert "sampler2D sTex;" in out


def test_strip_refuses_not_in_reshade_unless_defined():
    with pytest.raises(SystemExit, match="fmod"):
        vs.strip_for_fxc("float x = fmod(a, b);\n")

    user_def = (
        "float fmod(float a, float b) { return a - b * floor(a / b); }\n"
        "float x = fmod(1.0, 2.0);\n"
    )
    assert "fmod(1.0, 2.0)" in vs.strip_for_fxc(user_def)


def test_translate_barriers_and_atomics():
    src = (
        "barrier();\n"
        "groupMemoryBarrier();\n"
        "memoryBarrier();\n"
        "atomicAdd(sharedCount, 1);\n"
        "atomicAdd(sStore, uint2(0, 0), 1);\n"
    )
    out = vs.strip_for_fxc(src)
    assert "GroupMemoryBarrierWithGroupSync();" in out
    assert "GroupMemoryBarrier();" in out
    assert "AllMemoryBarrier();" in out
    assert "InterlockedAdd(sharedCount, 1);" in out
    assert "InterlockedAdd(sStore[uint2(0, 0)], 1);" in out


def test_translate_atomics_fails_on_compare_exchange():
    with pytest.raises(SystemExit, match="atomicCompareExchange"):
        vs.translate_atomics("atomicCompareExchange(a, b, c);\n")


# -------------------------------------------------------------- entry points & passes

def test_entry_points_pixel_and_compute():
    src = (
        "/* macro */ float4 PS_Mid(float4 p : SV_Position) : SV_Target0 { return 0; }\n"
        "float4 PS_Plain(float4 p : SV_Position) : SV_Target { return 0; }\n"
        "[numthreads(8, 8, 1)] void CS_One(uint3 id : SV_DispatchThreadID) {}\n"
        "void CS_Two(uint3 id : SV_DispatchThreadID) {}\n"
    )
    assert vs.entry_points(src) == {
        "PS_Mid": "pixel",
        "PS_Plain": "pixel",
        "CS_One": "compute",
        "CS_Two": "compute",
    }


def test_technique_bindings_parses_targets_and_dispatch():
    src = """
technique AutoMask {
    pass P0 {
        ComputeShader = CS_Accum;
        DispatchSizeX = 16;
        DispatchSizeY = 9;
        DispatchSizeZ = 1;
    }
    pass {
        PixelShader = PS_Close;
        RenderTarget2 = texC;
        RenderTarget = texA;
        RenderTarget1 = texB;
    }
}
"""
    passes = vs.technique_bindings(src)
    assert len(passes) == 2
    assert passes[0] == vs.Pass("AutoMask", "CS_Accum", "compute", (), ("16", "9", "1"))
    assert passes[1] == vs.Pass("AutoMask", "PS_Close", "pixel", ("texA", "texB", "texC"), None)


def test_technique_bindings_fails_on_missing_dispatch_size():
    src = """
technique T {
    pass {
        ComputeShader = CS_Accum;
        DispatchSizeX = 16;
    }
}
"""
    with pytest.raises(SystemExit, match="DispatchSizeY"):
        vs.technique_bindings(src)


def test_technique_bindings_fails_on_render_target_8():
    src = """
technique T {
    pass {
        PixelShader = PS_Main;
        RenderTarget8 = texBad;
    }
}
"""
    with pytest.raises(SystemExit, match="RenderTarget"):
        vs.technique_bindings(src)


def test_technique_bindings_fails_on_pass_keyword_mismatch():
    src = """
technique T {
    // a broken pass syntax where the word pass appears without braces
    pass P_Bad;
    pass { PixelShader = PS_Main; }
}
"""
    with pytest.raises(SystemExit, match="pass keyword"):
        vs.technique_bindings(src)


# ------------------------------------------------------------------ asm & header

def test_read_asm_valid_missing_and_mismatch():
    asm = (
        "// Generated by Microsoft (R) HLSL Shader Compiler 10.1\n"
        "ps_5_0\n"
        "dcl_globalFlags refactoringAllowed\n"
        "mov o0.xyzw, l(0,0,0,0)\n"
        "add r0.x, r0.x, l(1.0)\n"
        "ret\n"
        "// Approximately 3 instruction slots used\n"
    )
    entry = vs.EntryPoint("PS_Main", "pixel")
    assert vs.asm_header(asm) == "Microsoft (R) HLSL Shader Compiler 10.1"

    res = vs.read_asm(asm, entry, "abc123", ["X3206"])
    assert res.status == "ok"
    assert res.instructions == 3
    assert res.histogram == {"add": 1, "mov": 1, "ret": 1}
    assert res.bytecode_sha256 == "abc123"
    assert res.warnings == ["X3206"]

    no_count = asm.replace("// Approximately 3 instruction slots used", "")
    assert vs.read_asm(no_count, entry).status == "error"

    mismatch = asm.replace("Approximately 3", "Approximately 4")
    assert vs.read_asm(mismatch, entry).status == "error"


# ---------------------------------------------------------------- workspace cleanup

def test_clear_stale_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    work = tmp_path / "work"
    shaders = tmp_path / "Shaders"
    work.mkdir()
    shaders.mkdir()
    monkeypatch.setattr(vs, "WORK", work)
    monkeypatch.setattr(vs, "SHADERS", shaders)

    fx = shaders / "AutoMask.fx"
    fx.write_text('#include "AutoMask.fxh"\n#include "ReShade.fxh"\n', encoding="utf-8")
    (work / "AutoMask.fxh").write_text("// stale\n", encoding="utf-8")
    (work / "ReShade.fxh").write_text("// pinned\n", encoding="utf-8")
    (work / "scratch.fxh").write_text("// user scratch\n", encoding="utf-8")

    removed = vs.clear_stale_workspace(vs.include_names(fx))
    assert removed == ["AutoMask.fxh"]
    assert not (work / "AutoMask.fxh").exists()
    assert (work / "ReShade.fxh").exists()
    assert (work / "scratch.fxh").exists()


# ------------------------------------------------------------ config & identity pin

def test_endpoint_config_variants(tmp_path: Path):
    assert vs.endpoint_config(tmp_path / "missing.toml") == {}

    good = tmp_path / "good.toml"
    good.write_text('[fxc]\nurl = "http://127.0.0.1:8080"\ntoken = "secret"\n', encoding="utf-8")
    assert vs.endpoint_config(good) == {"url": "http://127.0.0.1:8080", "token": "secret"}

    bad_toml = tmp_path / "bad.toml"
    bad_toml.write_text("[fxc\nurl =", encoding="utf-8")
    with pytest.raises(SystemExit, match="not valid TOML"):
        vs.endpoint_config(bad_toml)

    unknown = tmp_path / "unknown.toml"
    unknown.write_text('[fxc]\ntokn = "typo"\n', encoding="utf-8")
    with pytest.raises(SystemExit, match="unknown key"):
        vs.endpoint_config(unknown)


def test_lock_and_check_identity(tmp_path: Path):
    with pytest.raises(SystemExit, match="missing"):
        vs.lock_identity(tmp_path / "fxc.lock")

    incomplete = tmp_path / "incomplete.lock"
    incomplete.write_text("exe_sha256 = aaa\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="d3dcompiler_sha256"):
        vs.lock_identity(incomplete)

    lock = tmp_path / "fxc.lock"
    lock.write_text(
        "exe_sha256 = aaa\nd3dcompiler_sha256 = bbb\nasm_header = fxc 10\n",
        encoding="utf-8",
    )

    class StubCompiler:
        def __init__(self, ident):
            self._ident = ident

        def identity(self):
            return self._ident

    vs.check_identity(StubCompiler(vs.CompilerIdentity("aaa", "bbb", "fxc 10")), "stub", lock)

    with pytest.raises(SystemExit, match="fxc.exe identity mismatch"):
        vs.check_identity(StubCompiler(vs.CompilerIdentity("xxx", "bbb", "fxc 10")), "stub", lock)

    with pytest.raises(SystemExit, match="d3dcompiler_47.dll identity mismatch"):
        vs.check_identity(StubCompiler(vs.CompilerIdentity("aaa", "yyy", "fxc 10")), "stub", lock)


# ------------------------------------------------------------ prose & comment budget

def test_prose_lines_blanks_fences_and_multiline_code():
    md = (
        "line 1\n"
        "```\n"
        "this section explains code\n"
        "```\n"
        "line 5 has `this section\n"
        "explains` inside backticks\n"
        "line 7 is prose\n"
    )
    lines = dict(vs.prose_lines(md))
    assert lines[1] == "line 1"
    assert lines[2] == ""
    assert lines[3] == ""
    assert lines[4] == ""
    assert "explains" not in lines[5]
    assert "explains" not in lines[6]
    assert lines[7] == "line 7 is prose"


def test_prose_rules_and_allow_marker():
    framing = "This section explains the mask."
    stale = "The target was originally RGBA8."
    assert any(p.search(framing) for p, _ in vs.PROSE)
    assert any(p.search(stale) for p, _ in vs.PROSE)

    blanked = dict(vs.prose_lines(f"`{framing}`"))[1]
    assert not any(p.search(blanked) for p, _ in vs.PROSE)


def test_source_prose_lines_shader_and_python(tmp_path: Path):
    fx = tmp_path / "a.fx"
    fx.write_text('float x = 1; // comment here\nstring s = "// not comment";\n', encoding="utf-8")
    assert vs.source_prose_lines(fx) == [(1, "// comment here")]

    py = tmp_path / "a.py"
    py.write_text('"""doc line"""\n# hash comment\n', encoding="utf-8")
    assert vs.source_prose_lines(py) == [(1, '"""doc line"""'), (2, "# hash comment")]


def test_comment_block_hits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    shader = tmp_path / "Test.fx"
    shader.write_text(
        "//++++++++++++++++\n"
        "// 1\n// 2\n// 3\n// 4\n// 5\n"
        "//++++++++++++++++\n"
        "\n"
        "// ok1\n// ok2\n// ok3\n// ok4\n"
        "\n"
        "// bad1\n// bad2\n// bad3\n// bad4\n// bad5\n"
        "\n"
        "// allow1\n// allow2\n// allow3\n// allow4\n// allow5 prose-ok\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(vs, "REPO", tmp_path)
    monkeypatch.setattr(vs, "workspace_sources", lambda: [shader])
    hits = vs.comment_block_hits()
    assert len(hits) == 1
    assert "Test.fx" in hits[0]
    assert "5-line comment block" in hits[0]


# --------------------------------------------------------------- cmd_check failures

class _FakeCompiler:
    def __init__(self, preprocessed: str, results: dict[str, vs.EntryResult]):
        self._preprocessed = preprocessed
        self._results = results

    def identity(self) -> vs.CompilerIdentity:
        return vs.CompilerIdentity("a", "b", "fake")

    def preprocess(self, source: Path, definitions: dict[str, str]) -> str:
        return self._preprocessed

    def compile(self, stripped: str, entries: list[vs.EntryPoint]) -> dict[str, vs.EntryResult]:
        return {e.name: self._results[e.name] for e in entries}


def _check_args() -> argparse.Namespace:
    return argparse.Namespace(
        opcodes=False, hashes=False, pass_list=False,
        remote=None, config=None, lock=None,
    )


def _setup_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, shader_text: str):
    work = tmp_path / "work"
    shaders = tmp_path / "Shaders"
    work.mkdir()
    shaders.mkdir()
    (work / "ReShade.fxh").write_text("// stub\n", encoding="utf-8")
    (shaders / "Test.fx").write_text(shader_text, encoding="utf-8")
    monkeypatch.setattr(vs, "WORK", work)
    monkeypatch.setattr(vs, "SHADERS", shaders)
    monkeypatch.setattr(vs, "VARIANTS", (("default", {}),))


def test_cmd_check_fails_when_headers_or_shaders_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    work = tmp_path / "work"
    shaders = tmp_path / "Shaders"
    work.mkdir()
    shaders.mkdir()
    monkeypatch.setattr(vs, "WORK", work)
    monkeypatch.setattr(vs, "SHADERS", shaders)
    monkeypatch.setattr(vs, "REPO", tmp_path)

    with pytest.raises(SystemExit, match="headers missing"):
        vs.cmd_check(_check_args())

    (work / "ReShade.fxh").write_text("// stub\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="no shaders found"):
        vs.cmd_check(_check_args())


def test_cmd_check_fails_on_missing_bound_entry_point(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    src = (
        "float4 PS_Real(float4 p : SV_Position) : SV_Target { return 0; }\n"
        "technique T { pass { PixelShader = PS_Missing; } }\n"
    )
    _setup_check(tmp_path, monkeypatch, src)
    ok = vs.EntryResult("ok", 1, {"ret": 1}, "deadbeef", [], None)
    monkeypatch.setattr(vs, "resolve_compiler", lambda args: _FakeCompiler(src, {"PS_Real": ok}))
    assert vs.cmd_check(_check_args()) == 1


def test_cmd_check_fails_on_kind_mismatch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    src = (
        "[numthreads(1,1,1)] void CS_Only(uint3 id : SV_DispatchThreadID) {}\n"
        "technique T { pass { PixelShader = CS_Only; } }\n"
    )
    _setup_check(tmp_path, monkeypatch, src)
    ok = vs.EntryResult("ok", 1, {"ret": 1}, "deadbeef", [], None)
    monkeypatch.setattr(vs, "resolve_compiler", lambda args: _FakeCompiler(src, {"CS_Only": ok}))
    assert vs.cmd_check(_check_args()) == 1


def test_cmd_check_fails_on_shader_warning_but_allows_harness_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    src = (
        "float4 PS_Main(float4 p : SV_Position) : SV_Target { return 0; }\n"
        "technique T { pass { PixelShader = PS_Main; } }\n"
    )
    _setup_check(tmp_path, monkeypatch, src)

    warn = vs.EntryResult("ok", 1, {"ret": 1}, "deadbeef", ["X3206"], None)
    monkeypatch.setattr(vs, "resolve_compiler", lambda args: _FakeCompiler(src, {"PS_Main": warn}))
    assert vs.cmd_check(_check_args()) == 1

    # Harness-only warnings are stripped in compiler adapters before reaching cmd_check;
    # verify HARNESS_WARNINGS contains 3579 and an empty warning list passes.
    assert 3579 in vs.HARNESS_WARNINGS
    clean = vs.EntryResult("ok", 1, {"ret": 1}, "deadbeef", [], None)
    monkeypatch.setattr(vs, "resolve_compiler", lambda args: _FakeCompiler(src, {"PS_Main": clean}))
    assert vs.cmd_check(_check_args()) == 0
