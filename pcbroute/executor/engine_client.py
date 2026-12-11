"""Thin client for the PCBWorld engine server (GPLv3 engine; one RLRouter per server process).

Protocol (see third_party engine_server/rl_engine_server.py): length-prefixed pickles over a unix socket.
Server -> client handshake {"protocol", "schema": {type: [fields]}, "constants", "pid"}; then
request (op, payload) -> {"ok": True, "value": wire} | {"ok": False, "etype", "msg", "tb"}.
Wire values: primitives, lists, dicts, ("__tuple__", [...]) and ("__krl__", type_name, fields).
We decode tagged values into namedtuples built from the handshake schema, so no engine code is imported.
"""
from __future__ import annotations

import os
import pickle
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
from collections import namedtuple
from pathlib import Path

PROTOCOL = 2
_LEN = struct.Struct(">Q")


class EngineError(RuntimeError):
    def __init__(self, etype: str, msg: str, tb: str = ""):
        super().__init__(f"{etype}: {msg}")
        self.etype, self.msg, self.tb = etype, msg, tb


def engine_paths() -> dict:
    """Locations of the engine checkout and build. Override with PCBROUTE_ENGINE_DIR / PCBROUTE_ENGINE_BUILD."""
    root = Path(__file__).resolve().parents[2]
    default = Path(os.environ.get("PCBROUTE_WORK", root / ".work")) / "engine"   # where scripts/setup_env.sh builds it
    eng = Path(os.environ.get("PCBROUTE_ENGINE_DIR", default))
    build = Path(os.environ.get("PCBROUTE_ENGINE_BUILD", eng / "build_rl"))
    return {
        "engine_dir": eng,
        "server": eng / "engine_server" / "rl_engine_server.py",
        "build_dir": build,
        "module_dir": build / "pcbnew" / "python" / "rl",
        "pcbnew_dir": build / "pcbnew",
        "kicad_cli": build / "kicad" / "kicad-cli",
    }


ENGINE_INSTALL = ("bash scripts/setup_env.sh --with-engine" if sys.platform != "win32" else
                  "not possible on native Windows (the engine build is Linux-only: use WSL2, see docs/platforms/NATIVE_WINDOWS.md)")


class EngineMissing(RuntimeError):
    """The KiCad 9 routing engine is not installed (the lite install); the message says how to add it."""


def engine_installed() -> bool:
    p = engine_paths()
    return p["server"].exists() and (p["module_dir"] / "kicad_rl_router.so").exists()


def engine_missing_message(what: str) -> str:
    return (f"{what} needs the KiCad 9 routing engine, which is not installed (this is the lite install).\n"
            f"Add it once (it builds KiCad: the hour-long, 2.2 GB step):  {ENGINE_INSTALL}\n"
            "Without it, the default GPU router still works: pcbroute auto <board> (no -c, no --guides, no --router portfolio).")


def require_engine(what: str) -> None:
    if not engine_installed():
        raise EngineMissing(engine_missing_message(what))


class EngineClient:
    """Spawns one engine server and proxies calls: ``client.call("start_route", x, y, layer)`` or ``client.r.start_route(...)``."""

    def __init__(self, python: str | None = None, connect_timeout: float = 60.0):
        require_engine("This step")
        p = engine_paths()
        self._dir = tempfile.mkdtemp(prefix="krl_ipc_")
        sock_path = os.path.join(self._dir, "s.sock")
        env = dict(os.environ, PCBWORLD_KICAD_RL_MODULE_DIR=str(p["module_dir"]))
        self._stderr = open(os.path.join(self._dir, "client_stderr.log"), "w+b")
        self.proc = subprocess.Popen(
            [python or os.environ.get("PCBROUTE_ENGINE_PYTHON", "python3"), str(p["server"]), sock_path, str(os.getpid())],
            env=env, stdout=subprocess.DEVNULL, stderr=self._stderr)
        deadline = time.monotonic() + connect_timeout
        while not os.path.exists(sock_path):
            if self.proc.poll() is not None or time.monotonic() > deadline:
                raise EngineError("SpawnError", f"engine server did not start: {self._read_stderr()}")
            time.sleep(0.02)
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(sock_path)
        hs = self._recv()
        if hs.get("protocol") != PROTOCOL:
            raise EngineError("ProtocolError", f"server protocol {hs.get('protocol')} != {PROTOCOL}")
        self.constants: dict[str, int] = hs["constants"]
        self.pid: int = hs["pid"]
        self._types = {name: namedtuple(name, fields) for name, fields in hs["schema"].items()}
        self.r = _RouterProxy(self)

    # --- transport
    def _read_stderr(self) -> str:
        self._stderr.seek(0)
        return self._stderr.read().decode(errors="replace")[-4000:]

    def _send(self, obj) -> None:
        data = pickle.dumps(obj, protocol=pickle.HIGHEST_PROTOCOL)
        self.sock.sendall(_LEN.pack(len(data)) + data)

    def _recv_exact(self, n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            b = self.sock.recv(min(n - len(buf), 1 << 20))
            if not b:
                raise EngineError("EngineCrash", f"engine server closed the socket: {self._read_stderr()}")
            buf += b
        return bytes(buf)

    def _recv(self):
        (n,) = _LEN.unpack(self._recv_exact(_LEN.size))
        return pickle.loads(self._recv_exact(n))

    def _request(self, op: str, payload):
        self._send((op, payload))
        rep = self._recv()
        if not rep["ok"]:
            raise EngineError(rep["etype"], rep["msg"], rep.get("tb", ""))
        return rep["value"]

    def _decode(self, v):
        if isinstance(v, tuple):
            if v and v[0] == "__krl__":
                _, tname, fields = v
                return self._types[tname](*(self._decode(f) for f in fields))
            if v and v[0] == "__tuple__":
                return tuple(self._decode(x) for x in v[1])
            return tuple(self._decode(x) for x in v)
        if isinstance(v, list):
            return [self._decode(x) for x in v]
        if isinstance(v, dict):
            return {k: self._decode(x) for k, x in v.items()}
        return v

    # --- API
    def ping(self) -> bool:
        return self._request("ping", None) == "pong"

    def construct(self, board_path: str | Path, project_path: str | Path = "", engine_seed: int = -1,
                  shove_iter_limit: int = 250, followbranch_iter_limit: int = 1_000_000) -> None:
        # the server requires every value (no server-side defaults); these are the binding's defaults
        self._request("construct", dict(board_path=str(board_path), project_path=str(project_path),
                                        seed=engine_seed, shove_iter_limit=shove_iter_limit,
                                        followbranch_iter_limit=followbranch_iter_limit))

    def call(self, name: str, *args, **kwargs):
        return self._decode(self._request("call", (name, args, kwargs)))

    def batch(self, calls: list[tuple]) -> list:
        """calls: [(name, args) or (name, args, kwargs)] executed sequentially in one round trip."""
        norm = [(c[0], tuple(c[1]), c[2] if len(c) > 2 else {}) for c in calls]
        return [self._decode(v) for v in self._request("batch", norm)]

    def module_call(self, name: str, *args):
        return self._decode(self._request("module_call", (name, args)))

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self._stderr.close()
        shutil.rmtree(self._dir, ignore_errors=True)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class _RouterProxy:
    def __init__(self, client: EngineClient):
        self._c = client

    def __getattr__(self, name):
        return lambda *a, **k: self._c.call(name, *a, **k)
