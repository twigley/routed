"""Keep each routing attempt separate from files left by previous runs."""
import errno
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

from ..platform_env import is_wsl

COMPANIONS = (".kicad_pro", ".kicad_dru")


def refuse_overwrite(board: Path, *dsts: Path) -> None:
    """Exit if an output path is the input board itself: the original file is never written."""
    for d in dsts:
        if Path(d).exists() and Path(d).samefile(board):
            sys.exit(f"copperway: the output would overwrite the input board {board}. Choose another output folder.")


def write_summary(out: Path, summary: dict) -> None:
    """Replace a standalone report without writing through a previous result link."""
    with tempfile.TemporaryDirectory(dir=out) as td:
        tmp = Path(td) / "report.json"
        tmp.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
        tmp.replace(out / "report.json")


def publish_auto(board: Path, out: Path, summary: dict) -> None:
    """Publish a linked summary on native Linux and a regular JSON file for Windows."""
    best, report = out / "best", out / "report.json"
    check_destination(board, best)
    target = Path("best/summary.json")
    if report.is_symlink():
        if report.readlink() != target:
            sys.exit(f"copperway: {report} is an unrelated link. Choose another output folder.")
    if sys.platform != "linux" or is_wsl():
        # Windows cannot open WSL symlinks. Replace even an old copperway link
        # with a regular file, without ever writing through it.
        publish(board, best, summary, standalone=True)
        return
    if not report.is_symlink():
        if (out / target).is_symlink() or (out / target).exists():
            sys.exit(f"copperway: {best} already has a summary. Choose another output folder.")
        try:
            with tempfile.TemporaryDirectory(dir=out) as td:
                link = Path(td) / "report.json"
                link.symlink_to(target)
                if report.exists():
                    # Keep a previous standalone report readable until the directory swap.
                    best.mkdir(exist_ok=True)
                    (out / target).hardlink_to(report)
                link.replace(report)
        except OSError:
            publish(board, best, summary, standalone=True)
            return
    try:
        publish(board, best, summary)
    finally:
        if report.is_symlink() and not report.exists():
            report.unlink()


def fresh_attempt(path: Path) -> Path:
    """Keep the usual name on the first run. Leave earlier attempts intact."""
    try:
        path.mkdir(parents=True)
        return path
    except FileExistsError:
        return Path(tempfile.mkdtemp(prefix=path.name + "-", dir=path.parent))


def check_destination(board: Path, out: Path) -> None:
    """Do not delete a pre-existing rule file or let it affect the new board."""
    if out.is_symlink() or (out.exists() and not out.is_dir()):
        sys.exit(f"copperway: {out} is not a regular folder. Choose another output folder.")
    for src in (board, board.parent / "report.json", *(board.with_suffix(ext) for ext in COMPANIONS)):
        path = out / src.name
        stale_rule = src.suffix in COMPANIONS and not src.is_file()
        if path.is_symlink() or (path.exists() and (not path.is_file() or stale_rule)):
            sys.exit(f"copperway: {path} conflicts with the new result. Choose another output folder.")


def _exchange(staged: Path, out: Path) -> None:
    """Swap two directories with one filesystem operation, or leave both unchanged."""
    import ctypes

    renameat2 = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None) if sys.platform == "linux" else None
    if renameat2 is None:
        raise OSError(errno.ENOSYS, "directory exchange unavailable")
    at_fdcwd, rename_exchange = -100, 2
    if renameat2(at_fdcwd, os.fsencode(staged), at_fdcwd, os.fsencode(out), rename_exchange):
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def _install(staged: Path, out: Path, standalone: bool) -> Path:
    """Install a complete result and return the location of the previous directory."""
    previous = staged
    identity = staged.stat()
    existed = out.exists()
    report = out.parent / "report.json"
    pending = None
    try:
        if standalone:
            with tempfile.NamedTemporaryFile(dir=out.parent, prefix=".publish-", delete=False) as tmp:
                pending = Path(tmp.name)
                tmp.write((staged / "summary.json").read_bytes())
        try:
            if not existed:
                staged.rename(out)
            else:
                try:
                    _exchange(staged, out)
                except OSError as exc:
                    if exc.errno not in (errno.ENOSYS, errno.EINVAL, errno.ENOTSUP):
                        raise
                    # DrvFS and native Windows cannot exchange directories.
                    # Keep the whole old set until the new report is in place.
                    previous = staged.with_name(staged.name + "-old")
                    out.rename(previous)
                    staged.rename(out)
        finally:
            # A signal can arrive just after the swap completed.
            if pending is not None and out.exists() and os.path.samestat(identity, out.stat()):
                pending.replace(report)
    except BaseException:
        if existed and not out.exists() and previous != staged and previous.exists():
            previous.rename(out)
        elif pending is not None and pending.exists() and out.exists() and os.path.samestat(identity, out.stat()):
            # The report was locked or could not be replaced. Roll back the board too.
            if not existed:
                out.rename(staged)
            elif previous == staged:
                _exchange(staged, out)
            else:
                out.rename(staged)
                previous.rename(out)
        raise
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)
    return previous


def publish(board: Path, out: Path, summary: dict | None = None, *, standalone: bool = False) -> None:
    """Publish one complete directory. Never merge files into a live result."""
    if not board.is_file():
        sys.exit(f"copperway: routing did not produce {board}. No result was published.")
    check_destination(board, out)
    files = [board, *(board.with_suffix(ext) for ext in COMPANIONS)]
    for name in ("report.json", "summary.json"):
        if name == "summary.json" and summary is not None:
            continue
        report = board.parent / name
        if (out / name).exists() and not report.is_file():
            sys.exit(f"copperway: {out} contains a report from an earlier run. Choose another output folder.")
        files.append(report)
    out.parent.mkdir(parents=True, exist_ok=True)
    staged = Path(tempfile.mkdtemp(dir=out.parent, prefix=".publish-"))
    previous = {}
    staging_id = staged.stat()
    try:
        if summary is not None:
            (staged / "summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
        for src in files:
            if src.is_file():
                shutil.copy2(src, staged)
        for item in out.iterdir() if out.exists() else ():
            if item.is_symlink() or not item.is_file():
                sys.exit(f"copperway: cannot preserve {item}. Choose another output folder.")
            previous[item.name] = item.stat()
            if not (staged / item.name).exists():
                # Preserve unrelated regular files without copying their contents.
                (staged / item.name).hardlink_to(item)
        staged = _install(staged, out, standalone)
    except OSError as exc:
        sys.exit(f"copperway: cannot publish {out} ({exc}). Check folder permissions and close open result files.")
    finally:
        # After an exchange the old result occupies the staging path. Never recursively
        # delete that directory. Leave any unexpected files there, even on interruption.
        if staged.exists():
            if os.path.samestat(staged.stat(), staging_id):
                shutil.rmtree(staged)
            else:
                for name, original in previous.items():
                    path = staged / name
                    if path.exists() and os.path.samestat(path.lstat(), original):
                        path.unlink()
                if not any(staged.iterdir()):
                    staged.rmdir()
