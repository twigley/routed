//! pcbroute's compiled core: the grid router's search kernels (kernels.cu, compiled for the GPU present by NVRTC on
//! Nvidia, by hipRTC on AMD) launched from Rust on PyTorch's own stream and memory. Tensors cross as raw device
//! pointers (no copies); the stream is PyTorch's current one, so ordering with torch ops is kept.
//! The driver calls are in cuda.rs and hip.rs. CUDA starts at the first use; AMD needs a call of init_hip first.

mod cuda;
mod hip;

use std::ffi::c_void;
use std::sync::OnceLock;

use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;
use pyo3::types::PyBytes;

const SRC: &str = include_str!("kernels.cu");
const SCAN_BLOCK: u32 = 128; // lanes per block, as sweep.BLOCK
const VIA_BLOCK: u32 = 1024;
const TRACE_BLOCK: u32 = 64;

type Function = *mut c_void; // CUfunction or hipFunction_t

enum Driver {
    Cuda(cuda::Cuda),
    Hip(hip::Hip),
}

impl Driver {
    fn function(&self, name: &str) -> Result<Function, String> {
        match self {
            Driver::Cuda(d) => d.function(name),
            Driver::Hip(d) => d.function(name),
        }
    }
    fn launch(&self, f: Function, g: [u32; 3], b: [u32; 3], stream: u64, args: &mut [*mut c_void]) -> Result<(), String> {
        match self {
            Driver::Cuda(d) => d.launch(f, g, b, stream, args),
            Driver::Hip(d) => d.launch(f, g, b, stream, args),
        }
    }
    fn read(&self, dst: *mut c_void, src: u64, n: usize, stream: u64) -> Result<(), String> {
        match self {
            Driver::Cuda(d) => d.read(dst, src, n, stream),
            Driver::Hip(d) => d.read(dst, src, n, stream),
        }
    }
}

struct Core {
    driver: Driver,
    scans: [Function; 6], // (dy, dx): (1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)
    via: Function,
    trace: Function,
    transpose: Function,
    targets: Function,
    round_begin: Function,
    round_end: Function,
    own_mark: Function,
    others: Function,
    costs: [Function; 2], // owner maps int16, int32
    arch: String,
}
// The handles are plain driver handles, valid from any thread: each launch sets the context (CUDA) or device (HIP) there.
unsafe impl Send for Core {}
unsafe impl Sync for Core {}

static CORE: OnceLock<Result<Core, String>> = OnceLock::new();

fn build(driver: Driver, arch: String) -> Result<Core, String> {
    let func = |name: &str| driver.function(name);
    let scans = [func("scan_p0")?, func("scan_m0")?, func("scan_pp")?, func("scan_pm")?, func("scan_mp")?, func("scan_mm")?];
    Ok(Core { scans, via: func("via")?, trace: func("trace")?, transpose: func("transpose")?,
              targets: func("targets")?, round_begin: func("round_begin")?, round_end: func("round_end")?,
              own_mark: func("own_mark")?, others: func("others")?, costs: [func("costs_i16")?, func("costs_i32")?],
              arch, driver })
}

fn init_cuda() -> Result<Core, String> {
    let (d, arch) = cuda::Cuda::new(SRC)?;
    build(Driver::Cuda(d), arch)
}

fn core() -> PyResult<&'static Core> {
    CORE.get_or_init(init_cuda).as_ref().map_err(|e| PyRuntimeError::new_err(e.clone()))
}

/// Start the core on AMD, before any other call: `arch` is torch's gcnArchName ("gfx942:sramecc+:xnack-"), `device` its
/// GPU number. Returns the architecture, or raises (and then every later call raises the same error).
#[pyfunction]
fn init_hip(arch: String, device: i32) -> PyResult<String> {
    let c = CORE.get_or_init(|| build(Driver::Hip(hip::Hip::new(SRC, &arch, device)?), arch.clone()));
    c.as_ref().map(|c| c.arch.clone()).map_err(|e| PyRuntimeError::new_err(e.clone()))
}

/// Compile the kernels for an AMD architecture and return the code object. Needs hipRTC, but no GPU: for tests.
#[pyfunction]
fn compile_hip(py: Python<'_>, arch: String) -> PyResult<Py<PyBytes>> {
    let code = hip::compile(SRC, &arch).map_err(PyRuntimeError::new_err)?;
    Ok(PyBytes::new(py, &code).unbind())
}

/// Compile the kernels to PTX for an Nvidia architecture ("sm_86"). Needs NVRTC, but no GPU: for tests.
#[pyfunction]
fn compile_cuda(arch: String) -> PyResult<String> {
    cuda::compile(SRC, Box::leak(arch.into_boxed_str())).map_err(PyRuntimeError::new_err)
}

/// FNV-1a over the source files, without carriage returns, computed by the compiler.
#[allow(long_running_const_eval)]
const SOURCE_HASH: u64 = {
    let files = [include_bytes!("lib.rs").as_slice(), include_bytes!("cuda.rs"), include_bytes!("hip.rs"),
                 include_bytes!("hip_prelude.h"), include_bytes!("kernels.cu")];
    let (mut h, mut f) = (0xcbf29ce484222325u64, 0);
    while f < files.len() {
        let mut i = 0;
        while i < files[f].len() {
            if files[f][i] != b'\r' {
                h = (h ^ files[f][i] as u64).wrapping_mul(0x100000001b3);
            }
            i += 1;
        }
        f += 1;
    }
    h
};

/// Identifies the source of this build: scripts/amd_session.py compares it with the files, to refuse an old wheel.
#[pyfunction]
fn source_hash() -> u64 {
    SOURCE_HASH
}

/// Launch f with a 3-d grid and 2-d block (the tiled transpose).
fn launch3(c: &Core, f: Function, grid: (u32, u32, u32), block: (u32, u32), stream: u64, args: &mut [*mut c_void]) -> PyResult<()> {
    c.driver.launch(f, [grid.0, grid.1, grid.2], [block.0, block.1, 1], stream, args).map_err(PyRuntimeError::new_err)
}

/// Launch f on `stream` (a CUstream or hipStream_t handle from torch); args are the kernel's parameters, in order.
fn launch(c: &Core, f: Function, grid: (u32, u32), block: u32, stream: u64, args: &mut [*mut c_void]) -> PyResult<()> {
    c.driver.launch(f, [grid.0, grid.1, 1], [block, 1, 1], stream, args).map_err(PyRuntimeError::new_err)
}

fn scan_fn(c: &Core, dy: i32, dx: i32) -> PyResult<Function> {
    let k = match (dy, dx) {
        (1, 0) => 0,
        (-1, 0) => 1,
        (1, 1) => 2,
        (1, -1) => 3,
        (-1, 1) => 4,
        (-1, -1) => 5,
        _ => return Err(PyRuntimeError::new_err(format!("no scan for ({dy}, {dx})"))),
    };
    Ok(c.scans[k])
}

macro_rules! args {
    ($($v:ident),*) => { &mut [$(&mut $v as *mut _ as *mut c_void),*] };
}

/// The GPU architecture the kernels were built for (compiles them on first call).
#[pyfunction]
fn arch() -> PyResult<String> {
    Ok(core()?.arch.clone())
}

/// One directional scan (see kernels.cu scan_vertical) over `planes` planes of H x W: D, Wt float32, flag int32.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn scan(d: u64, wt: u64, flag: u64, planes: u32, h: i64, w: i64, nl: i64, dy: i32, dx: i32, stream: u64) -> PyResult<()> {
    let c = core()?;
    let f = scan_fn(c, dy, dx)?;
    let (mut d, mut wt, mut flag, mut h, mut w, mut nl) = (d, wt, flag, h as i32, w as i32, nl as i32);
    let blocks = ((nl + SCAN_BLOCK as i32 - 1) / SCAN_BLOCK as i32) as u32;
    launch(c, f, (planes, blocks), SCAN_BLOCK, stream, args!(d, wt, flag, h, w, nl))
}

/// The via step (see kernels.cu via): D (B, L, HW) float32 in place, CV (B, HW); state: a round state (int32 [5],
/// done = state[3] = 0).
#[pyfunction]
fn via(d: u64, cv: u64, b: u32, hw: i64, l: i32, state: u64, stream: u64) -> PyResult<()> {
    let c = core()?;
    let (mut d, mut cv, mut hw, mut l, mut st) = (d, cv, hw, l, state);
    let blocks = ((hw + VIA_BLOCK as i64 - 1) / VIA_BLOCK as i64) as u32;
    launch(c, c.via, (blocks, b), VIA_BLOCK, stream, args!(d, cv, hw, l, st))
}

/// Backtrace of every job (see kernels.cu trace): out (B, maxlen) int64, n_out (B,) int64.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn trace(d: u64, c_: u64, cv: u64, start: u64, out: u64, n_out: u64, b: i64, hb: i64, wb: i64, maxlen: i64, tie: f32, l: i32,
         stream: u64) -> PyResult<()> {
    let c = core()?;
    let (mut d, mut cc, mut cv, mut start, mut out, mut n_out, mut bb, mut hb, mut wb, mut maxlen, mut tie, mut l) =
        (d, c_, cv, start, out, n_out, b, hb, wb, maxlen, tie, l);
    let blocks = (b as u32).div_ceil(TRACE_BLOCK);
    launch(c, c.trace, (blocks, 1), TRACE_BLOCK, stream, args!(d, cc, cv, start, out, n_out, bb, hb, wb, maxlen, tie, l))
}

fn transpose_planes(c: &Core, src: u64, dst: u64, planes: u32, h: i64, w: i64, state: u64, stream: u64) -> PyResult<()> {
    let (mut src, mut dst, mut h, mut w, mut st) = (src, dst, h as i32, w as i32, state);
    let grid = (((w + 31) / 32) as u32, ((h + 31) / 32) as u32, planes);
    launch3(c, c.transpose, grid, (32, 8), stream, args!(src, dst, h, w, st))
}

/// grid.relax's scan loop with no Python per round, stopping by the same rule (kernels.cu round_end): a round is the
/// via step (L > 1), the 8 directional scans (+-x on transposed copies), then the target check. Rounds are queued
/// in growing chunks and the host reads the state once per chunk; rounds after the stop do nothing.
/// D (B, L, H, W) float32 in place; C its entering costs; ct, dt scratch of the same size; cv (B, H, W);
/// tgt (B, T) int64 flat cells per job (T = 0: none); prev (B,) float32 set to nan; state (5,) int32 zeros.
/// Returns the rounds used.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn relax(d: u64, c_: u64, ct: u64, dt: u64, cv: u64, tgt: u64, prev: u64, state: u64, b: i64, l: i64, h: i64, w: i64, t: i64,
         max_iter: i64, stream: u64) -> PyResult<i64> {
    let c = core()?;
    let planes = (b * l) as u32;
    transpose_planes(c, c_, ct, planes, h, w, state, stream)?; // the +-x scans walk the transposed costs
    let (blocks_v, blocks_h) = (((w + 127) / 128) as u32, ((h + 127) / 128) as u32);
    let one_round = || -> PyResult<()> {
        let mut st = state;
        launch(c, c.round_begin, (1, 1), 1, stream, args!(st))?;
        if l > 1 {
            let (mut d_, mut cv_, mut hw, mut l_, mut st) = (d, cv, h * w, l as i32, state);
            launch(c, c.via, (((h * w + VIA_BLOCK as i64 - 1) / VIA_BLOCK as i64) as u32, b as u32), VIA_BLOCK, stream,
                   args!(d_, cv_, hw, l_, st))?;
        }
        transpose_planes(c, d, dt, planes, h, w, state, stream)?;
        for dx in [1i32, -1] {  // (0, dx) in D is (dx, 0) in the transposed copy: H and W swap
            let (mut dt_, mut ct_, mut fl, mut hh, mut ww, mut nl) = (dt, ct, state, w as i32, h as i32, h as i32);
            launch(c, scan_fn(c, dx, 0)?, (planes, blocks_h), SCAN_BLOCK, stream, args!(dt_, ct_, fl, hh, ww, nl))?;
        }
        transpose_planes(c, dt, d, planes, w, h, state, stream)?;
        for (dy, dx) in [(1i32, 0i32), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)] {
            let nl = if dx != 0 { w + h - 1 } else { w };
            let blocks = if dx != 0 { ((nl + 127) / 128) as u32 } else { blocks_v };
            let (mut d_, mut c2, mut fl, mut hh, mut ww, mut nl_) = (d, c_, state, h as i32, w as i32, nl as i32);
            launch(c, scan_fn(c, dy, dx)?, (planes, blocks), SCAN_BLOCK, stream, args!(d_, c2, fl, hh, ww, nl_))?;
        }
        if t > 0 {
            let (mut d_, mut tg, mut pv, mut fl, mut bb, mut tt, mut plane) = (d, tgt, prev, state, b, t, l * h * w);
            launch(c, c.targets, (((b + 127) / 128) as u32, 1), 128, stream, args!(d_, tg, pv, fl, bb, tt, plane))?;
        }
        let (mut st, mut use_tgt, mut mi) = (state, (t > 0) as i32, max_iter);
        launch(c, c.round_end, (1, 1), 1, stream, args!(st, use_tgt, mi))
    };
    let mut host = [0i32; 5];
    let (mut queued, mut chunk) = (0i64, 4i64);
    while queued < max_iter {
        for _ in 0..chunk.min(max_iter - queued) {
            one_round()?;
        }
        queued += chunk.min(max_iter - queued);
        c.driver.read(host.as_mut_ptr() as *mut c_void, state, 20, stream).map_err(PyRuntimeError::new_err)?;
        if host[3] != 0 {
            break;
        }
        chunk = (chunk * 2).min(32);
    }
    Ok(host[4] as i64)
}

/// route.Router._costs for a whole batch (kernels.cu own_mark / others / costs): jobs (B, 10) int32 rows (i0, j0, h, w,
/// net, class, extra, d, m, dv); z (B, Hb, Wb) uint8 zone beside narrow pads (read where m > 0); own footprints as flat cells idx_t (L x H x W) / idx_v (H x W) with the job of each in who_t /
/// who_v; mt (B, L, Hb, Wb) / mv (B, Hb, Wb) uint8 zeros and o / ov float32 scratch; c / cv the outputs, filled with inf.
/// owner_t / owner_n (classes, L, H, W), owner_v (classes, H, W), tht (H, W): int16 (i16 = true) or int32.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn costs(jobs: u64, b: i64, idx_t: u64, who_t: u64, n_t: i64, idx_v: u64, who_v: u64, n_v: i64, mt: u64, mv: u64,
         occ_t: u64, occ_v: u64, o: u64, ov: u64, hist: u64, layer_cost: u64, owner_t: u64, owner_n: u64, owner_v: u64,
         tht: u64, z: u64, c_: u64, cv: u64, l: i32, h: i32, w: i32, hb: i32, wb: i32, pres: f32, via_cost: f32, hard: bool,
         i16: bool, stream: u64) -> PyResult<()> {
    let c = core()?;
    for (idx, who, n, m, layered) in [(idx_t, who_t, n_t, mt, 1i32), (idx_v, who_v, n_v, mv, 0i32)] {
        if n > 0 {
            let (mut idx, mut who, mut n_, mut jb, mut m, mut lay, mut l_, mut h_, mut w_, mut hb_, mut wb_) =
                (idx, who, n, jobs, m, layered, l, h, w, hb, wb);
            launch(c, c.own_mark, (((n + 255) / 256) as u32, 1), 256, stream,
                   args!(idx, who, n_, jb, m, lay, l_, h_, w_, hb_, wb_))?;
        }
    }
    let cells = ((hb as i64 * wb as i64 + 255) / 256) as u32;
    let (mut ot, mut ovv, mut mt_, mut mv_, mut jb, mut o_, mut ov_, mut bb, mut l_, mut h_, mut w_, mut hb_, mut wb_) =
        (occ_t, occ_v, mt, mv, jobs, o, ov, b as i32, l, h, w, hb, wb);
    launch(c, c.others, (cells, b as u32), 256, stream, args!(ot, ovv, mt_, mv_, jb, o_, ov_, bb, l_, h_, w_, hb_, wb_))?;
    let (mut jb, mut o_, mut ov_, mut hi, mut lc, mut otn, mut onn, mut ovw, mut th, mut cc, mut cvv) =
        (jobs, o, ov, hist, layer_cost, owner_t, owner_n, owner_v, tht, c_, cv);
    let mut zz = z;
    let (mut l_, mut h_, mut w_, mut hb_, mut wb_, mut pr, mut vc, mut hd) = (l, h, w, hb, wb, pres, via_cost, hard as i32);
    launch(c, c.costs[if i16 { 0 } else { 1 }], (cells, b as u32), 256, stream,
           args!(jb, o_, ov_, hi, lc, otn, onn, ovw, th, zz, cc, cvv, l_, h_, w_, hb_, wb_, pr, vc, hd))
}

/// The version of these functions' arguments: router/core.py refuses a build that does not match.
#[pyfunction]
fn abi() -> u32 {
    2
}

#[pymodule]
fn pcbroute_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(abi, m)?)?;
    m.add_function(wrap_pyfunction!(arch, m)?)?;
    m.add_function(wrap_pyfunction!(init_hip, m)?)?;
    m.add_function(wrap_pyfunction!(compile_hip, m)?)?;
    m.add_function(wrap_pyfunction!(compile_cuda, m)?)?;
    m.add_function(wrap_pyfunction!(source_hash, m)?)?;
    m.add_function(wrap_pyfunction!(scan, m)?)?;
    m.add_function(wrap_pyfunction!(via, m)?)?;
    m.add_function(wrap_pyfunction!(trace, m)?)?;
    m.add_function(wrap_pyfunction!(relax, m)?)?;
    m.add_function(wrap_pyfunction!(costs, m)?)?;
    Ok(())
}
