"""The HIP back end of the Rust core, without an AMD GPU. A pretend HIP runtime (tests/fake_hip/mock_hip.cpp) executes the
real kernels.cu on the CPU behind the real Rust code, and can make any call fail.

Needs Linux, g++, numba and a wheel of these sources: a pcbroute_core-*.whl in the repository root or in
rust/pcbroute-core/target/wheels, or the folder COPPERWAY_TEST_CORE_SITE. With COPPERWAY_ROCM_SDK (the folder of an
unpacked rocm-sdk-core package that holds lib/) the real hipRTC compiles the kernels too, and we read the machine code."""
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import amd_session  # noqa: E402

CRATE = ROOT / "rust" / "pcbroute-core"
SDK = os.environ.get("COPPERWAY_ROCM_SDK")
FLAGS = ["-O2", "-std=c++20", "-fPIC", "-shared", "-fopenmp", "-ffp-contract=off", "-fvisibility=hidden"]
linux = pytest.mark.skipif(not sys.platform.startswith("linux") or not shutil.which("g++"), reason="needs Linux and g++")


def _mock(dst: Path, kernels: Path) -> Path:
    dst.mkdir(parents=True, exist_ok=True)
    for name, extra in (("libamdhip64.so.7", []), ("libhiprtc.so.7", ["-DRTC_ONLY"])):
        subprocess.run(["g++", *FLAGS, *extra, f'-DKERNELS="{kernels}"', f"-Wl,-soname,{name}", "-o", str(dst / name),
                        str(ROOT / "tests" / "fake_hip" / "mock_hip.cpp")], check=True)
    return dst


@pytest.fixture(scope="module")
def mock(tmp_path_factory):
    return _mock(tmp_path_factory.mktemp("mock"), CRATE / "src" / "kernels.cu")


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    if s := os.environ.get("COPPERWAY_TEST_CORE_SITE"):
        return Path(s)
    for w in [*ROOT.glob("pcbroute_core-*.whl"), *(CRATE / "target" / "wheels").glob("pcbroute_core-*.whl")]:
        d = tmp_path_factory.mktemp("site")
        zipfile.ZipFile(w).extractall(d)
        r = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(d)!r}); import pcbroute_core as p; print(p.source_hash())"],
                           capture_output=True, text=True)
        if r.stdout.strip() == str(amd_session.source_hash()):
            return d
    pytest.skip("no wheel of these sources: cd rust/pcbroute-core && maturin build --release")


def _env(mock, site, **more):
    env = {**os.environ, "COPPERWAY_FAKE_HIP": "1", "COPPERWAY_CORE_SITE": str(site), "OMP_WAIT_POLICY": "passive",
           "PYTHONPATH": os.pathsep.join([str(ROOT / "tests" / "fake_hip"), str(site), str(ROOT)]), **more}
    if mock:
        env["COPPERWAY_FAKE_HIP_LIBS"] = str(mock)
    for v in ("OMP_NUM_THREADS",):  # (conftest sets 1; the pretend GPU runs its blocks in parallel)
        env.pop(v, None)
    return env


LOAD = """
import json, warnings
with warnings.catch_warnings(record=True) as w:
    warnings.simplefilter("always")
    from copperway.router import core
    pc = core.load()
    core.load()
print(json.dumps([pc is not None, [str(x.message) for x in w if "HIP core" in str(x.message)]]))
"""


def _load(mock, site, code=LOAD, **more):
    r = subprocess.run([sys.executable, "-c", code], env=_env(mock, site, **{"COPPERWAY_HIP_CORE": "1", **more}), capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0, r.stdout + r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


# ------------------------------------------------------------ selection
@linux
def test_the_core_starts_only_when_asked(mock, site, tmp_path):
    log = tmp_path / "log"
    assert _load(mock, site, MOCK_HIP_LOG=str(log)) == [True, []]
    assert "--offload-arch=gfx942:sramecc+:xnack- -O3 -std=c++17 -ffp-contract=off" in log.read_text() and "destroyed" in log.read_text()
    log.unlink()
    for off in ("0", ""):
        assert _load(mock, site, COPPERWAY_HIP_CORE=off, MOCK_HIP_LOG=str(log)) == [False, []]
    assert not log.exists()  # nothing was compiled


@linux
@pytest.mark.parametrize("call", ["hipInit", "hipRuntimeGetVersion", "hipSetDevice", "hiprtcCreateProgram", "hiprtcCompileProgram",
                                  "hiprtcGetCodeSize", "hiprtcGetCode", "hipModuleLoadData", "hipModuleGetFunction", "hipModuleGetFunction:16",
                                  "hipModuleLaunchKernel", "hipModuleLaunchKernel:9", "hipMemcpyDtoHAsync", "hipStreamSynchronize"])
def test_each_failing_call_gives_one_warning_and_triton(mock, site, call):
    ok, msgs = _load(mock, site, MOCK_HIP_FAIL=call)
    assert not ok and len(msgs) == 1 and "Triton scans run instead" in msgs[0] and call.split(":")[0] in msgs[0]
    if call == "hiprtcCompileProgram":
        assert "a pretend error" in msgs[0]


@linux
def test_other_reasons_not_to_start(mock, site, tmp_path):
    assert "too old" in _load(mock, site, MOCK_HIP_VERSION="50000000")[1][0]
    assert "no libamdhip64" in _load(None, site)[1][0]
    half = tmp_path / "half"
    half.mkdir()
    shutil.copy(mock / "libamdhip64.so.7", half)
    assert "no usable hipRTC" in _load(half, site)[1][0]
    two = f"import ctypes; ctypes.CDLL({str(half / 'libamdhip64.so.7')!r})\n" + LOAD
    assert "2 HIP runtimes" in _load(mock, site, two)[1][0]
    empty = tmp_path / "empty"
    empty.mkdir()
    assert "ModuleNotFoundError" in _load(mock, empty)[1][0]
    (empty / "pcbroute_core.py").write_text("def abi(): return 2\n")  # a wheel from before the HIP back end
    assert "an older build" in _load(mock, empty)[1][0]
    (empty / "pcbroute_core.py").write_text("def abi(): return 1\ndef init_hip(a, d): return a\n")
    assert "an older build" in _load(mock, empty)[1][0]


@linux
def test_buffers_outlive_the_calls_that_got_them(mock, site, tmp_path):
    """HIP keeps the pointer to the code object, and writes an asynchronous copy later: the pretend runtime checks both."""
    log = tmp_path / "log"
    assert _load(mock, site, MOCK_HIP_LOG=str(log)) == [True, []]
    assert "freed" not in log.read_text() and "stack" not in log.read_text()


@linux
def test_an_error_after_the_start_raises_and_does_not_hang(mock, site):
    code = """
import torch, json
from copperway.router import core, grid
assert core.load() is not None
D = torch.full((1, 1, 90, 90), float("inf"), device="cuda"); D[0, 0, 0, 0] = 0
try:
    grid.relax(D, torch.ones_like(D), torch.ones((1, 1, 90, 90), device="cuda"), 500, scan=True); print(json.dumps("no error"))
except RuntimeError as e:
    print(json.dumps(str(e)))
"""
    assert _load(mock, site, code, MOCK_HIP_FAIL="hipModuleLaunchKernel:170") == "hipModuleLaunchKernel: mockHipError719"


# ------------------------------------------------------------ the kernels, run by the session's own steps
def _step(mock, site, tmp_path, name, *args, **more):
    f = tmp_path / f"{name}.json"
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "amd_session.py"), "--child", name, str(f), *args], env=_env(mock, site, **more),
                       capture_output=True, text=True, cwd=ROOT)
    assert f.exists(), r.stdout + r.stderr
    return json.loads(f.read_text())


@linux
@pytest.mark.timeout(900)
@pytest.mark.parametrize("order", ["", "1"])  # (1: the threads of a block and the blocks run backwards)
def test_every_kernel_equals_the_cpu_path(mock, site, tmp_path, order):
    pytest.importorskip("numba")
    r = _step(mock, site, tmp_path, "core-kernels", **({"MOCK_HIP_ORDER": order} if order else {}))
    assert r["ok"], r
    assert len(r["kernels"]) == 14 and all(k["runs"] >= 6 for k in r["kernels"].values())


@linux
@pytest.mark.timeout(900)
def test_the_comparison_finds_broken_kernels(site, tmp_path):
    pytest.importorskip("numba")
    text = (CRATE / "src" / "kernels.cu").read_text()
    for a, b in (("state[2] >= 2", "state[2] >= 3"), ("if (m < D[k]) D[k] = m;", "if (m < D[k]) D[k] = m + 1e-6f;"),
                 ("full ? 1.5f : 2.0f", "full ? 1.5f : 2.5f"), ("if (DX == 1) {       // col", "if (DX == 1 && H < 0) {  // col")):
        assert text.count(a) == 1, a
        text = text.replace(a, b)
    (tmp_path / "kernels.cu").write_text(text)
    r = _step(_mock(tmp_path / "mock", tmp_path / "kernels.cu"), site, tmp_path, "core-kernels")
    bad = {k for k, v in r.get("kernels", {}).items() if v["bad"]}
    assert not r["ok"] and (not bad or {"via", "relax with targets"} <= bad)  # (or the self-test stops it before)
    assert bad or "self-test" in r["error"]


@linux
@pytest.mark.timeout(900)
def test_repeated_searches_agree_with_triton(mock, site, tmp_path):
    pytest.importorskip("numba")
    r = _step(mock, site, tmp_path, "core-stress", "--repeat", "3")
    assert r["ok"] and r["equals_triton"] and r["different_results"] == {}, r


# ------------------------------------------------------------ AMD's own compiler and runtime, where the package is there
@pytest.fixture(scope="module")
def sdk():
    if not SDK or not (Path(SDK) / "lib" / "libhiprtc.so.7").exists():
        pytest.skip("set COPPERWAY_ROCM_SDK to the folder of an unpacked rocm-sdk-core package")
    return Path(SDK)


@linux
@pytest.mark.parametrize("arch,wave", [("gfx942:sramecc+:xnack-", 64), ("gfx1030", 32), ("gfx1031", 32), ("gfx1032", 32), ("gfx1034", 32), ("gfx1035", 32),
                                       ("gfx1036", 32), ("gfx1100", 32), ("gfx1101", 32), ("gfx1201", 32)])
def test_real_hiprtc_compiles_every_kernel(sdk, site, tmp_path, arch, wave):
    out = tmp_path / "k.co"
    code = (f"import ctypes, sys; sys.path.insert(0, {str(site)!r}); ctypes.CDLL({str(sdk / 'lib' / 'libamdhip64.so.7')!r}); "
            f"import pcbroute_core as p; open({str(out)!r}, 'wb').write(p.compile_hip({arch!r}))")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    llvm = sdk / "lib" / "llvm" / "bin"
    notes = subprocess.run([str(llvm / "llvm-readobj"), "--notes", str(out)], capture_output=True, text=True, check=True).stdout

    def field(name):
        return re.findall(rf"\.{name}: +(\S+)", notes)
    assert field("wavefront_size") == [str(wave)] * 16
    assert set(field("private_segment_fixed_size")) == {"0"} and set(field("uses_dynamic_stack")) == {"false"}  # no stack
    assert max(map(int, field("group_segment_fixed_size"))) == 32 * 33 * 4 and min(map(int, field("max_flat_workgroup_size"))) >= 1024
    asm = subprocess.run([str(llvm / "llvm-objdump"), "-d", str(out)], capture_output=True, text=True, check=True).stdout
    fused = [x for x in asm.splitlines() if re.search(r"\b[vs]_\w*(fma|fmac|mad|fmaak|fmamk|madak|madmk)\w*_f32", x)]
    # the only ones left belong to the integer divisions: their constants are 2^32 and its neighbours
    assert not [x for x in fused if not re.search(r"0x[4c]f(800000|7ffffe)", x)] and len(fused) < 40
    if wave == 32:  # a diagonal step starts its four loads, then waits: no wait between them (AFTER_LOADS)
        for name in ("scan_pp", "scan_pm", "scan_mp", "scan_mm"):
            body = asm.split(f"<{name}>:")[1].split(">:")[0]
            order = ["load" if "global_load" in x else "wait" for x in re.findall(r"global_load|s_waitcnt vmcnt|s_wait_loadcnt", body)]
            assert order[:5] == ["load"] * 4 + ["wait"], (name, order)


@linux
def test_real_runtime_without_a_gpu_is_a_clean_error(sdk, site):
    code = (f"import ctypes, sys; sys.path.insert(0, {str(site)!r}); ctypes.CDLL({str(sdk / 'lib' / 'libamdhip64.so.7')!r})\n"
            "import pcbroute_core as p\ntry: p.init_hip('gfx942', 0)\nexcept RuntimeError as e: print(e)")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert r.returncode == 0 and "hipInit: hipErrorNoDevice" in r.stdout, r.stdout + r.stderr


def test_kernels_source_is_shared_and_the_prelude_is_only_for_amd():
    src = CRATE / "src"
    assert "hip_prelude" not in (src / "cuda.rs").read_text() + (src / "kernels.cu").read_text()
    assert "Cuda::new(SRC)" in (src / "lib.rs").read_text() and "fmad: Some(false)" in (src / "cuda.rs").read_text()
