"""Offline unit tests for tools/fxc_endpoint.py."""

from __future__ import annotations

import base64
import hashlib
import http.client
import io
import json
from pathlib import Path

import pytest

import fxc_endpoint as ep


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ------------------------------------------------------------------------ settings

def test_settings_variants(tmp_path: Path):
    assert ep.settings(tmp_path / "missing.toml") == {}

    good = tmp_path / "good.toml"
    good.write_text('[fxc]\nfxc = "fxc.exe"\ntoken = "tok"\nport = 9000\n', encoding="utf-8")
    assert ep.settings(good) == {"fxc": "fxc.exe", "token": "tok", "port": "9000"}

    bad = tmp_path / "bad.toml"
    bad.write_text("[fxc\nfxc =", encoding="utf-8")
    with pytest.raises(SystemExit, match="FAIL --"):
        ep.settings(bad)

    unknown = tmp_path / "unknown.toml"
    unknown.write_text('[fxc]\ntokn = "typo"\n', encoding="utf-8")
    with pytest.raises(SystemExit, match="FAIL --"):
        ep.settings(unknown)


# ------------------------------------------------------------------------- uploads

def test_uploads_valid():
    data = b"float4 PS() : SV_Target { return 0; }\n"
    out = ep.uploads({
        "files": {"build.fx": _b64(data)},
        "input_sha256": {"build.fx": _sha(data)},
    })
    assert out == {"build.fx": data}


@pytest.mark.parametrize("body", [
    {},
    {"files": {}},
    {"files": {"a.fx": _b64(b"x")}},
    {"files": {"../a.fx": _b64(b"x")}, "input_sha256": {"../a.fx": _sha(b"x")}},
    {"files": {"sub/a.fx": _b64(b"x")}, "input_sha256": {"sub/a.fx": _sha(b"x")}},
    {"files": {"/abs.fx": _b64(b"x")}, "input_sha256": {"/abs.fx": _sha(b"x")}},
    {"files": {"a.fx": "not-base64!!!"}, "input_sha256": {"a.fx": _sha(b"x")}},
])
def test_uploads_refuses_bad_requests_with_400(body: dict):
    with pytest.raises(ep.Refusal) as exc:
        ep.uploads(body)
    assert exc.value.status == 400


def test_uploads_refuses_sha_mismatch_with_409():
    with pytest.raises(ep.Refusal) as exc:
        ep.uploads({
            "files": {"a.fx": _b64(b"hello")},
            "input_sha256": {"a.fx": _sha(b"world")},
        })
    assert exc.value.status == 409


# ------------------------------------------------------------------ guard_includes

def test_guard_includes_allows_local_and_refuses_traversal():
    ep.guard_includes({
        "AutoMask.fx": b'#include "AutoMask.fxh"\n#include <ReShade.fxh>\n',
    })
    for bad in (
        b'#include "../secret.fxh"\n',
        b'#include "/etc/passwd"\n',
        b'#include "C:\\secret.fxh"\n',
        b'#include "..\\secret.fxh"\n',
    ):
        with pytest.raises(ep.Refusal) as exc:
            ep.guard_includes({"a.fx": bad})
        assert exc.value.status == 400


# ----------------------------------------------------------------- compile_entries

def test_compile_entries_validation_and_dispatch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    calls: list[tuple[str, str]] = []

    def fake_compile_one(job: Path, exe: Path, name: str, profile: str) -> dict:
        calls.append((name, profile))
        return {"name": name, "returncode": 0, "log": "", "asm": "", "bin": "", "bin_sha256": _sha(b"")}

    monkeypatch.setattr(ep, "compile_one", fake_compile_one)

    for bad_body in (
        {},
        {"entries": []},
        {"entries": "not-a-list"},
        {"entries": ["not-a-dict"]},
        {"entries": [{"name": "PS_Main /x", "profile": "ps_5_0"}]},
        {"entries": [{"name": "../x", "profile": "ps_5_0"}]},
        {"entries": [{"name": "PS_Main", "profile": "vs_5_0"}]},
        {"entries": [{"name": "PS_Main", "profile": "ps_4_0"}]},
    ):
        with pytest.raises(ep.Refusal) as exc:
            ep.compile_entries(tmp_path, Path("fxc.exe"), bad_body)
        assert exc.value.status == 400

    out = ep.compile_entries(tmp_path, Path("fxc.exe"), {
        "entries": [
            {"name": "PS_Main", "profile": "ps_5_0"},
            {"name": "CS_Main", "profile": "cs_5_0"},
        ],
    })
    assert calls == [("PS_Main", "ps_5_0"), ("CS_Main", "cs_5_0")]
    assert len(out["results"]) == 2


# ------------------------------------------------------------------ HTTP Handler

def _invoke(
    method: str,
    path: str,
    headers: dict[str, str] | None = None,
    body: bytes = b"",
    token: str = "secret",
) -> tuple[int, dict]:
    handler = ep.Handler.__new__(ep.Handler)
    handler.token = token
    handler.command = method
    handler.path = path
    handler.request_version = "HTTP/1.1"
    handler.requestline = f"{method} {path} HTTP/1.1"
    handler.close_connection = False
    handler.client_address = ("127.0.0.1", 12345)
    msg = http.client.HTTPMessage()
    for key, value in (headers or {}).items():
        msg[key] = value
    handler.headers = msg
    handler.rfile = io.BytesIO(body)
    handler.wfile = io.BytesIO()
    if method == "GET":
        handler.do_GET()
    else:
        handler.do_POST()
    raw = handler.wfile.getvalue()
    head, _, payload = raw.partition(b"\r\n\r\n")
    status = int(head.splitlines()[0].split()[1])
    return status, json.loads(payload)


def test_handler_auth_and_routes():
    status, _ = _invoke("GET", "/v1/identity", headers={})
    assert status == 401

    status, _ = _invoke("GET", "/v1/identity", headers={"Authorization": "Bearer wrong"})
    assert status == 401

    status, _ = _invoke("GET", "/v1/unknown", headers={"Authorization": "Bearer secret"})
    assert status == 404

    status, _ = _invoke("POST", "/v1/unknown", headers={"Authorization": "Bearer secret"})
    assert status == 404


@pytest.mark.parametrize("headers,body,expected", [
    ({"Authorization": "Bearer secret"}, b"{}", 411),
    ({"Authorization": "Bearer secret", "Content-Length": "-1"}, b"", 400),
    ({"Authorization": "Bearer secret", "Content-Length": "abc"}, b"", 400),
    ({"Authorization": "Bearer secret", "Content-Length": str(ep.MAX_BODY + 1)}, b"", 413),
    ({"Authorization": "Bearer secret", "Content-Length": "3"}, b"{no", 400),
    ({"Authorization": "Bearer secret", "Content-Length": "2"}, b"[]", 400),
])
def test_handler_body_validation(headers: dict[str, str], body: bytes, expected: int):
    status, _ = _invoke("POST", "/v1/compile", headers=headers, body=body)
    assert status == expected


def test_handler_identity_ok(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    fake_exe = tmp_path / "fxc.exe"
    fake_exe.write_bytes(b"fake-fxc")
    ep.Handler.exe = fake_exe
    monkeypatch.setattr(ep, "d3dcompiler_sha256", lambda exe: "dll-sha")
    monkeypatch.setattr(ep, "asm_header", lambda exe: "fxc banner")

    status, data = _invoke("GET", "/v1/identity", headers={"Authorization": "Bearer secret"})
    assert status == 200
    assert data == {
        "exe_sha256": _sha(b"fake-fxc"),
        "d3dcompiler_sha256": "dll-sha",
        "asm_header": "fxc banner",
    }
