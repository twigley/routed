//! pcbroute's compiled core: the grid router's search kernels (kernels.cu, compiled by NVRTC for the GPU present)
//! launched from Rust on PyTorch's own stream and memory. Tensors cross as raw device pointers (no copies);
//! the stream is PyTorch's current one, so ordering with torch ops is kept.

use std::ffi::{c_void, CString};
use std::ptr::null_mut;
use std::sync::OnceLock;

use cudarc::driver::sys as cu;
use cudarc::nvrtc::{compile_ptx_with_opts, CompileOptions};
use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;

const SRC: &str = include_str!("kernels.cu");
const SCAN_BLOCK: u32 = 128; // lanes per block, as sweep.BLOCK
const VIA_BLOCK: u32 = 1024;
const TRACE_BLOCK: u32 = 64;

struct Core {
    ctx: cu::CUcontext,
    scan: cu::CUfunction,
    via: cu::CUfunction,
    trace: cu::CUfunction,
    arch: String,
}
// The handles are plain driver handles, valid from any thread once the context is current there.
unsafe impl Send for Core {}
unsafe impl Sync for Core {}

static CORE: OnceLock<Result<Core, String>> = OnceLock::new();

fn ok(r: cu::CUresult, what: &str) -> Result<(), String> {
    if r == cu::CUresult::CUDA_SUCCESS {
        Ok(())
    } else {
        Err(format!("{what}: {r:?}"))
    }
}

fn init() -> Result<Core, String> {
    unsafe {
        ok(cu::cuInit(0), "cuInit")?;
        let mut dev: cu::CUdevice = 0;
        ok(cu::cuDeviceGet(&mut dev, 0), "cuDeviceGet")?;
        let (mut major, mut minor) = (0, 0);
        ok(cu::cuDeviceGetAttribute(&mut major, cu::CUdevice_attribute::CU_DEVICE_ATTRIBUTE_COMPUTE_CAPABILITY_MAJOR, dev), "major")?;
        ok(cu::cuDeviceGetAttribute(&mut minor, cu::CUdevice_attribute::CU_DEVICE_ATTRIBUTE_COMPUTE_CAPABILITY_MINOR, dev), "minor")?;
        let arch: &'static str = Box::leak(format!("sm_{major}{minor}").into_boxed_str());
        // fmad off: the Triton build runs without fused multiply-add, and the sums must round the same way
        let opts = CompileOptions { fmad: Some(false), arch: Some(arch), ..Default::default() };
        let ptx = compile_ptx_with_opts(SRC, opts).map_err(|e| format!("NVRTC: {e:?}"))?;
        let mut ctx: cu::CUcontext = null_mut();
        ok(cu::cuDevicePrimaryCtxRetain(&mut ctx, dev), "cuDevicePrimaryCtxRetain")?; // torch's context
        ok(cu::cuCtxSetCurrent(ctx), "cuCtxSetCurrent")?;
        let image = CString::new(ptx.to_src()).map_err(|e| e.to_string())?;
        let mut module: cu::CUmodule = null_mut();
        ok(cu::cuModuleLoadData(&mut module, image.as_ptr() as *const c_void), "cuModuleLoadData")?;
        let func = |name: &str| -> Result<cu::CUfunction, String> {
            let mut f: cu::CUfunction = null_mut();
            let n = CString::new(name).unwrap();
            ok(cu::cuModuleGetFunction(&mut f, module, n.as_ptr()), name)?;
            Ok(f)
        };
        Ok(Core { ctx, scan: func("scan_vertical")?, via: func("via")?, trace: func("trace")?, arch: arch.to_string() })
    }
}

fn core() -> PyResult<&'static Core> {
    CORE.get_or_init(init).as_ref().map_err(|e| PyRuntimeError::new_err(e.clone()))
}

/// Launch f on `stream` (a CUstream handle from torch); args are the kernel's parameters, in order.
fn launch(c: &Core, f: cu::CUfunction, grid: (u32, u32), block: u32, stream: u64, args: &mut [*mut c_void]) -> PyResult<()> {
    unsafe {
        ok(cu::cuCtxSetCurrent(c.ctx), "cuCtxSetCurrent").map_err(PyRuntimeError::new_err)?;
        let r = cu::cuLaunchKernel(f, grid.0, grid.1, 1, block, 1, 1, 0, stream as cu::CUstream, args.as_mut_ptr(), null_mut());
        ok(r, "cuLaunchKernel").map_err(PyRuntimeError::new_err)
    }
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
    let (mut d, mut wt, mut flag, mut h, mut w, mut nl, mut dy, mut dx) = (d, wt, flag, h, w, nl, dy, dx);
    let blocks = ((nl + SCAN_BLOCK as i64 - 1) / SCAN_BLOCK as i64) as u32;
    launch(c, c.scan, (planes, blocks), SCAN_BLOCK, stream, args!(d, wt, flag, h, w, nl, dy, dx))
}

/// The via step (see kernels.cu via): D (B, L, HW) float32 in place, CV (B, HW).
#[pyfunction]
fn via(d: u64, cv: u64, b: u32, hw: i64, l: i32, stream: u64) -> PyResult<()> {
    let c = core()?;
    let (mut d, mut cv, mut hw, mut l) = (d, cv, hw, l);
    let blocks = ((hw + VIA_BLOCK as i64 - 1) / VIA_BLOCK as i64) as u32;
    launch(c, c.via, (blocks, b), VIA_BLOCK, stream, args!(d, cv, hw, l))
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

#[pymodule]
fn pcbroute_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(arch, m)?)?;
    m.add_function(wrap_pyfunction!(scan, m)?)?;
    m.add_function(wrap_pyfunction!(via, m)?)?;
    m.add_function(wrap_pyfunction!(trace, m)?)?;
    Ok(())
}
