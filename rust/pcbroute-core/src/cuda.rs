//! The Nvidia driver layer: NVRTC and the CUDA driver API, through cudarc (libraries loaded at run time).

use std::ffi::{c_void, CStr, CString};
use std::ptr::null_mut;

use cudarc::driver::sys as cu;
use cudarc::nvrtc::{compile_ptx_with_opts, CompileOptions};

pub struct Cuda {
    ctx: cu::CUcontext,
    module: cu::CUmodule,
}

fn ok(r: cu::CUresult, what: &str) -> Result<(), String> {
    if r == cu::CUresult::CUDA_SUCCESS {
        Ok(())
    } else {
        Err(format!("{what}: {r:?}"))
    }
}

/// Compile the kernels to PTX for `arch` ("sm_86"). Needs NVRTC, but no GPU and no driver.
pub fn compile(src: &str, arch: &'static str) -> Result<String, String> {
    // fmad off: the Triton build runs without fused multiply-add, and the sums must round the same way
    let opts = CompileOptions { fmad: Some(false), arch: Some(arch), ..Default::default() };
    Ok(compile_ptx_with_opts(src, opts).map_err(|e| format!("NVRTC: {e:?}"))?.to_src())
}

impl Cuda {
    /// Compile `src` for GPU 0 and load it. Returns the driver and the architecture ("sm_86").
    pub fn new(src: &str) -> Result<(Cuda, String), String> {
        unsafe {
            ok(cu::cuInit(0), "cuInit")?;
            let mut dev: cu::CUdevice = 0;
            ok(cu::cuDeviceGet(&mut dev, 0), "cuDeviceGet")?;
            let (mut major, mut minor) = (0, 0);
            ok(cu::cuDeviceGetAttribute(&mut major, cu::CUdevice_attribute::CU_DEVICE_ATTRIBUTE_COMPUTE_CAPABILITY_MAJOR, dev), "major")?;
            ok(cu::cuDeviceGetAttribute(&mut minor, cu::CUdevice_attribute::CU_DEVICE_ATTRIBUTE_COMPUTE_CAPABILITY_MINOR, dev), "minor")?;
            let arch: &'static str = Box::leak(format!("sm_{major}{minor}").into_boxed_str());
            let ptx = compile(src, arch)?;
            let mut ctx: cu::CUcontext = null_mut();
            ok(cu::cuDevicePrimaryCtxRetain(&mut ctx, dev), "cuDevicePrimaryCtxRetain")?; // torch's context
            ok(cu::cuCtxSetCurrent(ctx), "cuCtxSetCurrent")?;
            // the module is never unloaded: keep its image as long, whether or not the driver makes a copy (as in hip.rs)
            let image: &'static CStr = Box::leak(CString::new(ptx).map_err(|e| e.to_string())?.into_boxed_c_str());
            let mut module: cu::CUmodule = null_mut();
            ok(cu::cuModuleLoadData(&mut module, image.as_ptr() as *const c_void), "cuModuleLoadData")?;
            Ok((Cuda { ctx, module }, arch.to_string()))
        }
    }

    pub fn function(&self, name: &str) -> Result<*mut c_void, String> {
        let mut f: cu::CUfunction = null_mut();
        let n = CString::new(name).unwrap();
        unsafe { ok(cu::cuModuleGetFunction(&mut f, self.module, n.as_ptr()), name)? };
        Ok(f as *mut c_void)
    }

    pub fn launch(&self, f: *mut c_void, g: [u32; 3], b: [u32; 3], stream: u64, args: &mut [*mut c_void]) -> Result<(), String> {
        unsafe {
            ok(cu::cuCtxSetCurrent(self.ctx), "cuCtxSetCurrent")?;
            let r = cu::cuLaunchKernel(f as cu::CUfunction, g[0], g[1], g[2], b[0], b[1], b[2], 0, stream as cu::CUstream,
                                       args.as_mut_ptr(), null_mut());
            ok(r, "cuLaunchKernel")
        }
    }

    /// Copy `n` bytes to the host and wait for everything queued on the stream. The buffer is our own, and an error leaks
    /// it: the driver could still write to it later (as in hip.rs).
    pub fn read(&self, dst: *mut c_void, src: u64, n: usize, stream: u64) -> Result<(), String> {
        let buf: *mut [u8] = Box::into_raw(vec![0u8; n].into_boxed_slice());
        unsafe {
            ok(cu::cuMemcpyDtoHAsync_v2(buf as *mut c_void, src, n, stream as cu::CUstream), "copy")?;
            ok(cu::cuStreamSynchronize(stream as cu::CUstream), "sync")?;
            let done = Box::from_raw(buf); // the write is done: ours again, freed at the end
            std::ptr::copy_nonoverlapping(done.as_ptr(), dst as *mut u8, n);
        }
        Ok(())
    }
}
