#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Run fxc for a client that cannot, and return the bytes it produced.

`tools/verify_shaders.py` normally runs `fxc.exe` itself, which needs a Windows
host. This service exposes the same two operations over HTTP -- preprocess and
compile -- so the check runs where no Windows drive and no interop are available:

    uv run tools/fxc_endpoint.py                 # reads tools/fxc-endpoint.toml
    uv run tools/fxc_endpoint.py --config PATH   # or a file kept elsewhere

The argv is reconstructed here, never forwarded: the client sends bytes and
entry names, and this file builds `/P` and `/Gec` from a whitelisted profile and
a validated entry name. A request can therefore reach exactly the two compiler
invocations the check makes, and nothing else the machine could run.

Standard library only. The client re-derives everything it reports -- the
instruction count, the opcode histogram, the warning split, the hash -- from the
bytes returned here, so a wrong answer from this service cannot read as a pass
without also producing self-consistent assembly.

Routes:

    GET  /v1/identity    -> exe_sha256, d3dcompiler_sha256, asm_header
    POST /v1/preprocess  -> preprocessed, preprocessed_sha256, log
    POST /v1/compile     -> results: name, returncode, log, asm, bin, bin_sha256

Every request carries `Authorization: Bearer <token>` and, per uploaded file,
an `input_sha256` the service verifies before writing or compiling a byte.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import tomllib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# The file this script reads when `--config` names none: beside the script, so
# the endpoint's own settings sit next to the endpoint.
DEFAULT_CONFIG = Path(__file__).resolve().parent / "fxc-endpoint.toml"
# What the file may set. `fxc` and `token` are the service's own; `url` is the
# client's and is ignored here, since a service does not dial itself.
CONFIG_KEYS = frozenset(("fxc", "token", "url", "host", "port"))

# Bounds rather than trust: the body this service will read, the seconds one
# compile may take, the concurrent jobs it will run and the log it returns.
MAX_BODY = 8 * 1024 * 1024
COMPILE_TIMEOUT = 60
MAX_JOBS = min(8, os.cpu_count() or 1)
LOG_TAIL = 64 * 1024
# At most MAX_JOBS compiles at once: a burst queues on this rather than spawning a
# thread and an fxc process each.
JOBS = threading.Semaphore(MAX_JOBS)

# The only profiles and entry names the check asks for. `/E` is matched, never
# quoted, so an argument list cannot grow a second flag.
PROFILES = frozenset(("ps_5_0", "cs_5_0"))
ENTRY_NAME = re.compile(r"^\w+$")
UPLOAD_NAME = re.compile(r"^\w[\w.\-]*$")
INCLUDE = re.compile(r'^[ \t]*#[ \t]*include[ \t]*"([^"]*)"', re.M)

# A path this service will not resolve: a drive letter, a UNC share, a rooted
# path, or a `..` anywhere in it.
DRIVE_ABSOLUTE = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\)")
PROBE = "float4 PS_Probe() : SV_Target { return float4(0, 0, 0, 0); }\n"


class Refusal(Exception):
    """A request this service will not run, with the status and reason it reports."""

    def __init__(self, status: int, reason: str) -> None:
        super().__init__(reason)
        self.status = status
        self.reason = reason


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def settings(config: Path) -> dict[str, str]:
    """The machine-local `[fxc]` table, or an empty map when the file is absent.

    Read by both sides of the wire: the check takes `url` and `token`, this
    service takes `fxc` and `token` and may take `host`/`port`. `url` is the
    client's, so a service reading this file ignores it. An unknown key or a
    malformed file stops the process rather than being silently skipped -- a
    mistyped `tokn` would otherwise read as a missing credential.
    """
    if not config.is_file():
        return {}
    try:
        values = tomllib.loads(config.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        sys.exit("FAIL -- %s is not valid TOML: %s" % (config, error))
    table = values.get("fxc", {})
    if not isinstance(table, dict):
        sys.exit("FAIL -- %s: [fxc] is not a table" % config)
    unknown = sorted(set(table) - CONFIG_KEYS)
    if unknown:
        sys.exit("FAIL -- %s: unknown key(s) %s in [fxc]"
                 % (config, ", ".join(unknown)))
    return {key: str(table[key]) for key in CONFIG_KEYS if table.get(key)}


def compiler(found: dict[str, str], config: Path) -> Path:
    """The fxc this service runs: `$FXC`, then the `[fxc] fxc` key in the config file."""
    configured = os.environ.get("FXC") or found.get("fxc")
    if not configured or not Path(configured).is_file():
        sys.exit("FAIL -- name the fxc.exe this service should run: set FXC, or put its "
                 "path in [fxc] fxc in %s" % config)
    return Path(configured)


def d3dcompiler_sha256(exe: Path) -> str:
    """The hash of the `d3dcompiler_47.dll` the loader binds for `exe`."""
    system = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    for candidate in (exe.with_name("d3dcompiler_47.dll"),
                      system / "System32" / "d3dcompiler_47.dll",
                      system / "SysWOW64" / "d3dcompiler_47.dll"):
        if candidate.is_file():
            return sha256(candidate.read_bytes())
    return ""


def asm_header(exe: Path) -> str:
    """The version line fxc writes on every assembly, read from one trivial compile."""
    with tempfile.TemporaryDirectory() as jobdir:
        job = Path(jobdir)
        (job / "probe.fx").write_text(PROBE, encoding="utf-8", newline="\n")
        try:
            run = subprocess.run([str(exe), "/Gec", "/T", "ps_5_0", "/E", "PS_Probe",
                                  "/I", str(job), "probe.fx", "/Fc", "probe.asm",
                                  "/Fo", "probe.bin"],
                                 cwd=job, capture_output=True, text=True,
                                 errors="replace", timeout=COMPILE_TIMEOUT)
        except (OSError, subprocess.SubprocessError):
            return ""
        if run.returncode != 0 or not (job / "probe.asm").is_file():
            return ""
        text = (job / "probe.asm").read_text(encoding="utf-8", errors="replace")
    match = re.search(r"^// Generated by (.+)$", text, re.M)
    return match.group(1).strip() if match else ""


def uploads(body: dict) -> dict[str, bytes]:
    """The uploaded files, refused unless every digest matches the bytes received."""
    files = body.get("files")
    digests = body.get("input_sha256")
    if not isinstance(files, dict) or not files:
        raise Refusal(400, "no files were uploaded")
    if not isinstance(digests, dict):
        raise Refusal(400, "no input_sha256 map was sent")
    out: dict[str, bytes] = {}
    for name, encoded in files.items():
        if not isinstance(name, str) or not UPLOAD_NAME.match(name):
            # A name is a file name, not a path: no separators, no `..`.
            raise Refusal(400, "uploaded file name %r is not a plain file name" % (name,))
        if not isinstance(encoded, str):
            raise Refusal(400, "uploaded file %r is not base64 text" % name)
        try:
            data = base64.b64decode(encoded, validate=True)
        except ValueError:
            raise Refusal(400, "uploaded file %r is not valid base64" % name)
        if digests.get(name) != sha256(data):
            raise Refusal(409, "input_sha256 for %r does not match the bytes uploaded"
                          % name)
        out[name] = data
    return out


def guard_includes(files: dict[str, bytes]) -> None:
    """Refuse an `#include` that leaves the job directory.

    fxc resolves a quoted include against the including file's directory and then
    the include path, so an absolute path or a `..` would read a file this service
    was never asked about.
    """
    for name, data in files.items():
        text = data.decode("utf-8", "replace")
        for target in INCLUDE.findall(text):
            parts = target.replace("\\", "/").split("/")
            if (not target or DRIVE_ABSOLUTE.match(target) or target.startswith("/")
                    or ".." in parts):
                raise Refusal(400, "%s includes %r, which leaves the job directory"
                              % (name, target))


def place(job: Path, files: dict[str, bytes]) -> None:
    for name, data in files.items():
        (job / name).write_bytes(data)


def run(job: Path, exe: Path, args: list[str]) -> subprocess.CompletedProcess:
    try:
        return subprocess.run([str(exe)] + args, cwd=job, capture_output=True,
                              text=True, errors="replace", timeout=COMPILE_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise Refusal(504, "fxc did not finish within %d s" % COMPILE_TIMEOUT)


def preprocess(job: Path, exe: Path) -> dict:
    run_fxc = run(job, exe, ["/P", "preprocessed.i", "/I", str(job), "build.fx"])
    log = run_fxc.stdout + run_fxc.stderr
    output = job / "preprocessed.i"
    if run_fxc.returncode != 0 or not output.is_file():
        raise Refusal(422, first_error(log, "preprocessing failed"))
    text = output.read_bytes()
    return {"preprocessed": base64.b64encode(text).decode("ascii"),
            "preprocessed_sha256": sha256(text),
            "log": log[-LOG_TAIL:]}


def compile_entries(job: Path, exe: Path, body: dict) -> dict:
    entries = body.get("entries")
    if not isinstance(entries, list) or not entries:
        raise Refusal(400, "no entries were requested")
    results = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise Refusal(400, "an entry is not an object")
        name, profile = entry.get("name"), entry.get("profile")
        if not isinstance(name, str) or not ENTRY_NAME.match(name):
            raise Refusal(400, "entry name %r is not a plain identifier" % (name,))
        if profile not in PROFILES:
            raise Refusal(400, "profile %r is not one of %s"
                          % (profile, ", ".join(sorted(PROFILES))))
        results.append(compile_one(job, exe, name, profile))
    return {"results": results}


def compile_one(job: Path, exe: Path, name: str, profile: str) -> dict:
    asm = job / ("%s.asm" % name)
    binary = job / ("%s.bin" % name)
    for stale in (asm, binary):
        stale.unlink(missing_ok=True)
    run_fxc = run(job, exe, ["/Gec", "/T", profile, "/E", name, "/I", str(job),
                             "stripped.fx", "/Fc", asm.name, "/Fo", binary.name])
    log = (run_fxc.stdout + run_fxc.stderr)[-LOG_TAIL:]
    asm_bytes = asm.read_bytes() if asm.is_file() else b""
    bin_bytes = binary.read_bytes() if binary.is_file() else b""
    return {"name": name, "returncode": run_fxc.returncode, "log": log,
            "asm": base64.b64encode(asm_bytes).decode("ascii"),
            "bin": base64.b64encode(bin_bytes).decode("ascii"),
            "bin_sha256": sha256(bin_bytes)}


def first_error(log: str, fallback: str) -> str:
    match = re.search(r"error X\d+: .*", log)
    return match.group(0).strip() if match else fallback


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "fxc-endpoint"
    token = ""
    exe = Path(".")

    def log_message(self, fmt: str, *args) -> None:
        # The client's own output is the record; a served request adds nothing.
        return

    def do_GET(self) -> None:
        self._guard(lambda body: self._identity())

    def do_POST(self) -> None:
        if self.path not in ("/v1/preprocess", "/v1/compile"):
            self._reply(404, {"error": "no route %s" % self.path})
            return
        self._guard(self._dispatch)

    def _guard(self, action) -> None:
        try:
            body = self._body() if self.command == "POST" else None
            answer = action(body)
        except Refusal as refusal:
            self._reply(refusal.status, {"error": refusal.reason})
            return
        except Exception as error:  # a bug here must not read as a compile result
            self._reply(500, {"error": "%s: %s" % (type(error).__name__, error)})
            return
        self._reply(200, answer)

    def _body(self) -> dict:
        if not self._authorized():
            raise Refusal(401, "the bearer credential is missing or wrong")
        length = self.headers.get("Content-Length")
        if length is None:
            raise Refusal(411, "no Content-Length")
        try:
            size = int(length)
        except ValueError:
            raise Refusal(400, "Content-Length is not a number")
        if size > MAX_BODY:
            raise Refusal(413, "the body is %d bytes, over the %d-byte cap"
                          % (size, MAX_BODY))
        raw = self.rfile.read(size)
        try:
            body = json.loads(raw)
        except json.JSONDecodeError:
            raise Refusal(400, "the body is not JSON")
        if not isinstance(body, dict):
            raise Refusal(400, "the body is not a JSON object")
        return body

    def _authorized(self) -> bool:
        header = self.headers.get("Authorization", "")
        scheme, _, presented = header.partition(" ")
        if scheme.lower() != "bearer":
            return False
        return hmac.compare_digest(presented.strip(), self.token)

    def _identity(self) -> dict:
        if self.path != "/v1/identity":
            raise Refusal(404, "no route %s" % self.path)
        if not self._authorized():
            raise Refusal(401, "the bearer credential is missing or wrong")
        return {"exe_sha256": sha256(self.exe.read_bytes()),
                "d3dcompiler_sha256": d3dcompiler_sha256(self.exe),
                "asm_header": asm_header(self.exe)}

    def _dispatch(self, body: dict) -> dict:
        files = uploads(body)
        guard_includes(files)
        with JOBS:
            jobdir = tempfile.mkdtemp(prefix="fxc-endpoint-")
            try:
                job = Path(jobdir)
                place(job, files)
                if self.path == "/v1/preprocess":
                    return preprocess(job, self.exe)
                return compile_entries(job, self.exe, body)
            finally:
                # No state between requests: the uploaded tree goes with the job.
                for child in sorted(Path(jobdir).glob("*")):
                    child.unlink(missing_ok=True)
                Path(jobdir).rmdir()

    def _reply(self, status: int, answer: dict) -> None:
        payload = json.dumps(answer).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


class Server(ThreadingHTTPServer):
    daemon_threads = True


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", metavar="PATH", type=Path, default=DEFAULT_CONFIG,
                        help="TOML file to read; default %s" % DEFAULT_CONFIG.name)
    parser.add_argument("--host", help="listen address; default 127.0.0.1, "
                                       "or [fxc] host in the config file")
    parser.add_argument("--port", type=int, help="listen port; default 8080, "
                                                 "or [fxc] port in the config file")
    args = parser.parse_args()
    found = settings(args.config)
    token = os.environ.get("AUTOMASK_FXC_TOKEN") or found.get("token", "")
    if not token:
        sys.exit("FAIL -- set AUTOMASK_FXC_TOKEN, or put it in [fxc] token in %s"
                 % args.config)
    Handler.token = token
    Handler.exe = compiler(found, args.config)
    host = args.host or found.get("host", "127.0.0.1")
    port = args.port if args.port is not None else int(found.get("port", 8080))
    server = Server((host, port), Handler)
    print("fxc endpoint on http://%s:%d, running %s" % (host, port, Handler.exe))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        return 0
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
