"""Test-run settings (project review finding 4): one CPU thread for torch / BLAS, so small-op router tests do not
slow down 1000x on a many-thread host and results do not depend on the machine's core count; and a per-test
wall-clock limit (pytest-timeout is not installed; SIGALRM, Unix only), 600 s unless @pytest.mark.timeout(s)."""
import os
import signal

import pytest

for v in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ.setdefault(v, "1")

DEFAULT_TIMEOUT_S = 600


def pytest_configure(config):
    config.addinivalue_line("markers", "timeout(seconds): wall-clock limit for one test (default 600)")
    try:
        import torch
        torch.set_num_threads(1)
    except ImportError:
        pass


@pytest.fixture(autouse=True)
def _restore_environ():
    """A command run in-process (cli.main) sets variables such as PCBROUTE_REFILL_POURS; they must not leak into
    later tests (one leaked into a DRC run that then rewrote a fixture board in place)."""
    saved = dict(os.environ)
    yield
    os.environ.clear()
    os.environ.update(saved)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
    m = item.get_closest_marker("timeout")
    limit = int(m.args[0]) if m else DEFAULT_TIMEOUT_S
    if not hasattr(signal, "SIGALRM"):
        yield
        return

    def fire(*_):
        raise TimeoutError(f"{item.nodeid} exceeded {limit} s")
    old = signal.signal(signal.SIGALRM, fire)
    signal.alarm(limit)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


@pytest.fixture
def wsl(monkeypatch):
    """Behave as under WSL2 whatever the host is (CI runs on plain Linux): for tests of Windows-path handling."""
    for v in ("PCBROUTE_NO_WSL", "PCBROUTE_FAKE_WINDOWS", "PCBROUTE_FAKE_MACOS"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr("platform.release", lambda: "5.15.0-microsoft-standard-WSL2")
