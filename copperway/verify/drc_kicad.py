"""Independent DRC via the user's own kicad-cli (KiCad 10 on the Windows host, or a native one)."""
from __future__ import annotations

import atexit
import contextlib
import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from ..platform_env import is_wsl, kicad_cli_candidates, user_kicad_config_dirs
from ..stop import run_child

def find_kicad_cli() -> str | None:
    """First of platform_env.kicad_cli_candidates(): $COPPERWAY_KICAD_CLI, PATH, then the platform's usual installs.
    shortcut: a Flatpak KiCad (a command prefix, not one executable) is not supported; see docs/platforms/NATIVE_LINUX.md."""
    c = kicad_cli_candidates()
    return c[0] if c else None


def _is_windows_exe(cli: str) -> bool:
    return cli.lower().endswith(".exe")


def _arg_path(cli: str, p: Path) -> str:
    """Windows kicad-cli.exe needs Windows paths (\\\\wsl.localhost\\... for WSL files)."""
    if not _is_windows_exe(cli) or not is_wsl():  # a native kicad-cli takes plain paths
        return str(p)
    return subprocess.run(["wslpath", "-w", str(p.resolve())], capture_output=True, text=True, check=True).stdout.strip()


def kicad_cli_version(cli: str | None = None) -> str | None:
    cli = cli or find_kicad_cli()
    if not cli:
        return None
    r = subprocess.run([cli, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    return r.stdout.strip() or None


LIBRARY_CHECKS = ("lib_footprint_issues", "lib_footprint_mismatch")  # "is the footprint as in its library?"
_quiet: dict = {"home": None, "off": False}


def _library_errors(board: Path) -> bool:
    """Whether the project makes a library check an error: the check then needs the user's libraries."""
    try:
        project = json.loads(Path(board).with_suffix(".kicad_pro").read_text(encoding="utf-8-sig"))
        levels = project["board"]["design_settings"]["rule_severities"]
        return any(levels.get(check) == "error" for check in LIBRARY_CHECKS)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


def quiet_env(cli: str, board: Path) -> dict | None:
    """An environment for a DRC without the user's global library tables. kicad-cli loads every library in them at each
    start, which takes most of the time of a small board. The DRC needs them for the library checks only. The project's
    own table, rules and text variables stay. None: use the user's settings.

    The folder must hold tables: with an empty folder, kicad-cli 10.0.6 crashes. It is made once for each process.
    KiCad writes its default settings there, and never touches those of the user."""
    if _quiet["off"] or _library_errors(board):
        return None
    if _quiet["home"] is None:
        home = Path(tempfile.mkdtemp(prefix="copperway-kicad-"))
        atexit.register(shutil.rmtree, home, ignore_errors=True)
        mine = os.environ.get("KICAD_CONFIG_HOME")
        advanced = next((p for d in ([f"{mine}/10.0"] if mine else user_kicad_config_dirs())
                         if (p := Path(d) / "kicad_advanced").is_file()), None)
        for version in ("9.0", "10.0", "11.0"):
            (home / version).mkdir()
            for kind in ("fp", "sym", "design_block"):
                (home / version / f"{kind.replace('_', '-')}-lib-table").write_text(
                    f"({kind}_lib_table\n  (version 7)\n)\n", encoding="utf-8")
            if advanced:  # the user's hidden options can change the check
                shutil.copyfile(advanced, home / version / "kicad_advanced")
        _quiet["home"] = home
    env = {**os.environ, "KICAD_CONFIG_HOME": str(_quiet["home"])}
    if _is_windows_exe(cli) and is_wsl():  # WSL passes only the variables in WSLENV to Windows; /p converts the path
        env["WSLENV"] = ":".join(x for x in (os.environ.get("WSLENV"), "KICAD_CONFIG_HOME/p") if x)
    return env


def quiet_off() -> None:
    """The quiet settings failed where the user's own worked: do not try them again in this process."""
    _quiet["off"] = True


# KiCad stops after this many "unconnected items" in one DRC run (its limit for this check is 499; other checks stop
# at 199). A count at the limit is "at least this many", not an exact count.
UNCONNECTED_LIMIT = 499
ERROR_LIMIT = 199


@dataclass
class DrcResult:
    kicad_version: str
    violations: list[dict]
    unconnected: list[dict]
    raw: dict = field(repr=False)

    @property
    def errors(self) -> list[dict]:
        return [v for v in self.violations if v.get("severity") == "error"]

    @property
    def unconnected_capped(self) -> bool:
        """True when KiCad stopped listing: the real number of open connections is not smaller than the count."""
        return len(self.unconnected) >= UNCONNECTED_LIMIT

    @property
    def capped_types(self) -> list[str]:
        """The error types of which KiCad stopped listing more."""
        count: dict[str, int] = {}
        for v in self.errors:
            count[v["type"]] = count.get(v["type"], 0) + 1
        return sorted(t for t, n in count.items() if n >= ERROR_LIMIT)

    @property
    def clean(self) -> bool:
        """Clean = no error-severity violations and nothing unconnected."""
        return not self.errors and not self.unconnected

    def by_type(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for v in self.violations:
            out[v["type"]] = out.get(v["type"], 0) + 1
        return out


def parse_drc_json(data: dict) -> DrcResult:
    return DrcResult(
        kicad_version=data.get("kicad_version", ""),
        violations=list(data.get("violations", [])),
        unconnected=list(data.get("unconnected_items", [])),
        raw=data,
    )


def stage_project(board: Path, directory: Path, schematic: Path | None = None) -> Path:
    """Make a writable snapshot. KiCad pairs files by basename and resolves sheets relative to their parent."""
    from ..io import sexpr
    from ..io.outputs import COMPANIONS
    dst = directory / (schematic.with_suffix(".kicad_pcb").name if schematic else board.name)
    shutil.copyfile(board, dst)
    for ext in COMPANIONS:
        src = board.with_suffix(ext)
        if src.is_file():
            shutil.copyfile(src, dst.with_suffix(ext))
    if schematic:
        if schematic.suffix != ".kicad_sch":
            raise ValueError("Expected a KiCad schematic (.kicad_sch)")
        root = schematic.resolve().parent
        pending, seen = [schematic.resolve()], set()
        while pending:
            src = pending.pop()
            if src in seen:
                continue
            if not src.is_relative_to(root) or src.suffix != ".kicad_sch":
                raise ValueError(f"Cannot stage sheet outside the schematic project: {src}")
            seen.add(src)
            target = directory / src.relative_to(root)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, target)
            tree = sexpr.parse(target.read_text(encoding="utf-8-sig"))
            for sheet in tree.children("sheet"):
                name = next((sexpr.unquote(p[2]) for p in sheet.children("property")
                             if sexpr.unquote(p[1]).lower().replace(" ", "") == "sheetfile"), None)
                if not name or Path(name).is_absolute():
                    raise ValueError(f"Unresolved sheet file in {src}")
                pending.append((src.parent / name).resolve())
    return dst


@contextlib.contextmanager
def keep_view_file(board: Path):
    """kicad-cli writes `<board>.kicad_prl` (the view settings of the user) beside the board it reads. The check must leave
    the folder as it was: a file that was not there is removed after the call, and a file that was there gets its bytes back
    if the call changed them. Nothing else is touched, so the project and its rules stay in use."""
    prl = Path(board).with_suffix(".kicad_prl")
    try:
        before = prl.read_bytes() if os.path.lexists(prl) else None
    except OSError:  # it is there, but we cannot read it: never remove or write it
        yield
        return
    try:
        yield
    finally:
        try:
            if before is None:
                if prl.is_file():
                    prl.unlink()
            elif not prl.is_file() or prl.read_bytes() != before:
                prl.write_bytes(before)
        except OSError:
            pass


def run_drc(board: Path, cli: str | None = None, timeout: float = 600, save: bool = False,
            *, parity: bool = False, refill: bool | None = None, libraries: bool = False) -> DrcResult:
    """kicad-cli DRC. With COPPERWAY_REFILL_POURS=1 the pours are refilled first; only with `save` (a board copperway
    wrote) is the refilled board written back. Never save a user's input or a fixture.
    libraries: also compare the footprints with the user's libraries. Without it the result has no library checks, and
    the call is faster (quiet_env). A crash or a missing report then gets a second call with the user's settings. There
    is never a result without a new and complete report."""
    with keep_view_file(Path(board)):
        return _run_drc(Path(board), cli, timeout, save, parity=parity, refill=refill, libraries=libraries)


def _run_drc(board: Path, cli: str | None, timeout: float, save: bool, *, parity: bool, refill: bool | None,
             libraries: bool) -> DrcResult:
    cli = cli or find_kicad_cli()
    if not cli:
        raise FileNotFoundError("kicad-cli not found (set COPPERWAY_KICAD_CLI)")
    with tempfile.TemporaryDirectory(prefix=".drc-", ignore_cleanup_errors=True) as td:  # input may be read-only
        if refill is None:
            refill = os.environ.get("COPPERWAY_REFILL_POURS") == "1"
        flags = (["--refill-zones"] + (["--save-board"] if save else [])) if refill else []
        if parity:
            flags.append("--schematic-parity")
        quiet = None if libraries else quiet_env(cli, board)
        before = board.read_bytes() if "--save-board" in flags else None
        for env in ([quiet] if quiet else []) + [None]:
            out = Path(td) / ("drc.json" if env is None else "quiet.json")
            cmd = [cli, "pcb", "drc", "--format", "json", "--severity-all", "--units", "mm", *flags,
                   "-o", _arg_path(cli, out), _arg_path(cli, board)]
            try:
                r = run_child(cmd, text=True, encoding="utf-8", errors="replace", timeout=timeout, env=env)
            except subprocess.TimeoutExpired:
                if before is not None:
                    board.write_bytes(before)
                raise
            report = _report(out) if not r.returncode else None
            if report is not None:
                break
            if before is not None:  # a crash can leave half a board
                board.write_bytes(before)
        if report is None:
            raise RuntimeError(f"kicad-cli drc failed ({r.returncode}): "
                               f"{((r.stdout or '') + (r.stderr or '')).strip() or 'no complete report'}")
        if env is not None:
            report["violations"] = [v for v in report["violations"] if v.get("type") not in LIBRARY_CHECKS]
        elif quiet:
            quiet_off()
        return parse_drc_json(report)


def _report(path: Path) -> dict | None:
    """A DRC report, or None if it is missing or not complete."""
    try:
        report = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    complete = isinstance(report, dict) and all(isinstance(report.get(k), list) for k in ("violations", "unconnected_items"))
    return report if complete else None
