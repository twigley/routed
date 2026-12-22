//! The AMD driver layer: the HIP runtime (amdhip64) and its run-time compiler (hiprtc), with our own declarations,
//! so that the build needs no ROCm. UNTESTED on AMD hardware (docs/platforms/AMD_ROCM_PLAN.md).
//!
//! The declarations follow hip/hip_runtime_api.h and hip/hiprtc.h of ROCm 10.2.0 (HIP 7.17, package rocm-sdk-core 10.2.0).
//! We use no HIP struct: hipDeviceProp_t has changed its layout, and the architecture name comes from PyTorch.
//!
//! PyTorch has loaded libamdhip64 already, and its stream and memory belong to that copy. We only ever take that copy
//! (RTLD_NOLOAD). A second HIP runtime in one process does not know PyTorch's handles.
//!
//! Windows has the same functions, in amdhip64_7.dll and hiprtc0717.dll (the names carry the version). PyTorch loads both from
//! the package rocm-sdk-core at its import. The Adrenalin driver can have other copies in System32: we never load those.

use std::ffi::{c_char, c_int, c_uint, c_void, CStr, CString};
use std::ptr::{null, null_mut};

type HipError = c_int; // enum hipError_t, 0 = hipSuccess
type RtcResult = c_int; // enum hiprtcResult, 0 = HIPRTC_SUCCESS
type P = *mut c_void; // hipStream_t, hipModule_t, hipFunction_t, hipDeviceptr_t, hiprtcProgram: all pointers

const PRELUDE: &str = include_str!("hip_prelude.h");

struct Rtc {
    create: unsafe extern "C" fn(*mut P, *const c_char, *const c_char, c_int, *const *const c_char, *const *const c_char) -> RtcResult,
    compile: unsafe extern "C" fn(P, c_int, *const *const c_char) -> RtcResult,
    destroy: unsafe extern "C" fn(*mut P) -> RtcResult,
    log_size: unsafe extern "C" fn(P, *mut usize) -> RtcResult,
    log: unsafe extern "C" fn(P, *mut c_char) -> RtcResult,
    code_size: unsafe extern "C" fn(P, *mut usize) -> RtcResult,
    code: unsafe extern "C" fn(P, *mut c_char) -> RtcResult,
    error: unsafe extern "C" fn(RtcResult) -> *const c_char,
}

struct Api {
    init: unsafe extern "C" fn(c_uint) -> HipError,
    version: unsafe extern "C" fn(*mut c_int) -> HipError,
    set_device: unsafe extern "C" fn(c_int) -> HipError,
    load: unsafe extern "C" fn(*mut P, *const c_void) -> HipError,
    function: unsafe extern "C" fn(*mut P, P, *const c_char) -> HipError,
    launch: unsafe extern "C" fn(P, c_uint, c_uint, c_uint, c_uint, c_uint, c_uint, c_uint, P, *mut *mut c_void, *mut *mut c_void) -> HipError,
    copy: unsafe extern "C" fn(*mut c_void, P, usize, P) -> HipError,
    sync: unsafe extern "C" fn(P) -> HipError,
    error: unsafe extern "C" fn(HipError) -> *const c_char,
}

pub struct Hip {
    api: Api,
    module: P,
    device: c_int,
}

fn text(p: *const c_char) -> String {
    if p.is_null() { "?".into() } else { unsafe { CStr::from_ptr(p) }.to_string_lossy().into_owned() }
}

/// What the two libraries are called: the start of the file name.
#[cfg(windows)]
const NAMES: (&str, &str) = ("amdhip64", "hiprtc");
#[cfg(not(windows))]
const NAMES: (&str, &str) = ("libamdhip64.so", "libhiprtc.so");

fn is_lib(path: &str, stem: &str) -> bool {
    let file = path.rsplit(['/', '\\']).next().unwrap_or("").to_ascii_lowercase();
    file.starts_with(stem) && !file.contains("builtins") && (!cfg!(windows) || file.ends_with(".dll"))
}

#[cfg(target_os = "linux")]
mod dl {
    use libloading::os::unix::{Library, RTLD_LOCAL, RTLD_NOW};
    const RTLD_NOLOAD: i32 = 4; // <bits/dlfcn.h>

    /// All files that are mapped into this process.
    pub fn loaded() -> Vec<String> {
        let maps = std::fs::read_to_string("/proc/self/maps").unwrap_or_default();
        maps.lines().filter_map(|l| l.find('/').map(|at| l[at..].to_string())).collect()
    }

    pub fn open(path: &str, only_if_loaded: bool) -> Result<Library, String> {
        let flags = RTLD_NOW | RTLD_LOCAL | if only_if_loaded { RTLD_NOLOAD } else { 0 };
        unsafe { Library::open(Some(path), flags) }.map_err(|e| format!("{path}: {e}"))
    }

    pub fn sym<T: Copy>(lib: &Library, name: &str) -> Result<T, String> {
        unsafe { lib.get::<T>(name.as_bytes()) }.map(|s| *s).map_err(|e| format!("{name}: {e}"))
    }
}

#[cfg(windows)]
mod dl {
    use libloading::os::windows::{Library, LOAD_WITH_ALTERED_SEARCH_PATH};
    use std::ffi::c_void;

    extern "system" {
        fn GetCurrentProcess() -> *mut c_void;
        fn K32EnumProcessModules(process: *mut c_void, modules: *mut *mut c_void, bytes: u32, needed: *mut u32) -> i32;
        fn GetModuleFileNameW(module: *mut c_void, name: *mut u16, chars: u32) -> u32;
    }

    /// The files of all modules in this process.
    pub fn loaded() -> Vec<String> {
        let mut mods = vec![std::ptr::null_mut::<c_void>(); 4096];
        let mut needed = 0u32;
        let bytes = std::mem::size_of_val(&mods[..]) as u32;
        if unsafe { K32EnumProcessModules(GetCurrentProcess(), mods.as_mut_ptr(), bytes, &mut needed) } == 0 {
            return vec![];
        }
        mods.truncate(needed as usize / std::mem::size_of::<*mut c_void>());
        mods.iter()
            .map(|&m| {
                let mut buf = [0u16; 2048];
                let n = unsafe { GetModuleFileNameW(m, buf.as_mut_ptr(), buf.len() as u32) } as usize;
                String::from_utf16_lossy(&buf[..n.min(buf.len())])
            })
            .collect()
    }

    pub fn open(path: &str, only_if_loaded: bool) -> Result<Library, String> {
        // altered: a library finds the ones that it needs in its own folder (hiprtc needs amd_comgr)
        let r = if only_if_loaded {
            Library::open_already_loaded(path)
        } else {
            unsafe { Library::load_with_flags(path, LOAD_WITH_ALTERED_SEARCH_PATH) }
        };
        r.map_err(|e| format!("{path}: {e}"))
    }

    pub fn sym<T: Copy>(lib: &Library, name: &str) -> Result<T, String> {
        unsafe { lib.get::<T>(name.as_bytes()) }.map(|s| *s).map_err(|e| format!("{name}: {e}"))
    }
}

#[cfg(not(any(target_os = "linux", windows)))]
mod dl {
    pub struct Lib;
    pub fn loaded() -> Vec<String> {
        vec![]
    }
    pub fn open(_: &str, _: bool) -> Result<Lib, String> {
        Err("the HIP core runs on Linux and Windows only".into())
    }
    pub fn sym<T: Copy>(_: &Lib, _: &str) -> Result<T, String> {
        Err("the HIP core runs on Linux and Windows only".into())
    }
}

/// The loaded files of one library, each once.
fn mapped(stem: &str) -> Vec<String> {
    let mut out: Vec<String> = vec![];
    for path in dl::loaded() {
        if is_lib(&path, stem) && !out.contains(&path) {
            out.push(path);
        }
    }
    out
}

/// The path of the HIP runtime that PyTorch loaded.
fn runtime_path() -> Result<String, String> {
    let mut found = mapped(NAMES.0);
    match found.len() {
        1 => Ok(found.remove(0)),
        0 => Err(format!("PyTorch has loaded no {}", NAMES.0.trim_end_matches(".so"))),
        _ => Err(format!("this process has {} HIP runtimes: {}", found.len(), found.join(", "))),
    }
}

fn load_api() -> Result<Api, String> {
    let lib = dl::open(&runtime_path()?, true)?;
    let api = Api {
        init: dl::sym(&lib, "hipInit")?,
        version: dl::sym(&lib, "hipRuntimeGetVersion")?,
        set_device: dl::sym(&lib, "hipSetDevice")?,
        load: dl::sym(&lib, "hipModuleLoadData")?,
        function: dl::sym(&lib, "hipModuleGetFunction")?,
        launch: dl::sym(&lib, "hipModuleLaunchKernel")?,
        copy: dl::sym(&lib, "hipMemcpyDtoHAsync")?,
        sync: dl::sym(&lib, "hipStreamSynchronize")?,
        error: dl::sym(&lib, "hipGetErrorName")?,
    };
    std::mem::forget(lib); // stays loaded for the life of the process
    Ok(api)
}

/// hipRTC: the copy that is loaded, else the one beside the HIP runtime. Older ROCm has it inside the runtime.
fn load_rtc() -> Result<Rtc, String> {
    let mut names = mapped(NAMES.1);
    let loaded = names.len();
    if loaded == 0 {
        let rt = runtime_path()?;
        let dir = std::path::Path::new(&rt).parent().map(|p| p.to_path_buf()).unwrap_or_default();
        if let Ok(files) = std::fs::read_dir(dir) {
            names = files.flatten().map(|f| f.path().to_string_lossy().into_owned()).filter(|f| is_lib(f, NAMES.1)).collect();
        }
        names.sort();
        names.reverse(); // the longest version first: libhiprtc.so.7.2, libhiprtc.so.7, libhiprtc.so
        names.push(rt);
    }
    let mut why = vec![];
    for (k, name) in names.iter().enumerate() {
        let got = dl::open(name, k < loaded).and_then(|lib| {
            let r = Rtc {
                create: dl::sym(&lib, "hiprtcCreateProgram")?,
                compile: dl::sym(&lib, "hiprtcCompileProgram")?,
                destroy: dl::sym(&lib, "hiprtcDestroyProgram")?,
                log_size: dl::sym(&lib, "hiprtcGetProgramLogSize")?,
                log: dl::sym(&lib, "hiprtcGetProgramLog")?,
                code_size: dl::sym(&lib, "hiprtcGetCodeSize")?,
                code: dl::sym(&lib, "hiprtcGetCode")?,
                error: dl::sym(&lib, "hiprtcGetErrorString")?,
            };
            std::mem::forget(lib);
            Ok(r)
        });
        match got {
            Ok(r) => return Ok(r),
            Err(e) => why.push(e),
        }
    }
    Err(format!("no usable hipRTC: {}", why.join("; ")))
}

/// The options for `arch`, a name such as "gfx942:sramecc+:xnack-" or "gfx1100".
fn options(arch: &str) -> Result<Vec<String>, String> {
    let gfx = arch.split(':').next().unwrap_or("");
    let digits = gfx.strip_prefix("gfx").unwrap_or("");
    if digits.len() < 3 || !arch.chars().all(|c| c.is_ascii_alphanumeric() || ":+-_".contains(c)) {
        return Err(format!("unknown GPU architecture '{arch}'"));
    }
    let mut o = vec![format!("--offload-arch={arch}"), "-O3".into(), "-std=c++17".into(),
                     "-ffp-contract=off".into()]; // no fused multiply-add: the sums must round as on the CPU
    if digits.len() >= 4 {
        o.push("-mno-wavefrontsize64".into()); // Radeon (gfx10 and newer): 32 threads in a wavefront. Instinct always has 64
    }
    Ok(o)
}

/// Compile the kernels to a code object. Needs hipRTC but no GPU.
pub fn compile(src: &str, arch: &str) -> Result<Vec<u8>, String> {
    let opts = options(arch)?;
    let rtc = load_rtc()?;
    let c = |s: &str| CString::new(s).map_err(|e| e.to_string());
    let (full, name) = (c(&format!("{PRELUDE}{src}").replace('\r', ""))?, c("kernels.cu")?);
    let copts = opts.iter().map(|o| c(o)).collect::<Result<Vec<_>, _>>()?;
    let ptrs: Vec<*const c_char> = copts.iter().map(|o| o.as_ptr()).collect();
    unsafe {
        let ok = |r: RtcResult, what: &str| if r == 0 { Ok(()) } else { Err(format!("{what}: {}", text((rtc.error)(r)))) };
        let mut prog: P = null_mut();
        ok((rtc.create)(&mut prog, full.as_ptr(), name.as_ptr(), 0, null(), null()), "hiprtcCreateProgram")?;
        let done = (|| {
            let r = (rtc.compile)(prog, ptrs.len() as c_int, ptrs.as_ptr());
            if r != 0 {
                let mut n = 0usize;
                let mut log = String::new();
                if (rtc.log_size)(prog, &mut n) == 0 && n > 0 {
                    let mut buf = vec![0u8; n + 1];
                    if (rtc.log)(prog, buf.as_mut_ptr() as *mut c_char) == 0 {
                        log = text(buf.as_ptr() as *const c_char).chars().take(2000).collect();
                    }
                }
                return Err(format!("hiprtcCompileProgram for {arch}: {}\n{log}", text((rtc.error)(r))));
            }
            let mut n = 0usize;
            ok((rtc.code_size)(prog, &mut n), "hiprtcGetCodeSize")?;
            let mut code = vec![0u8; n];
            ok((rtc.code)(prog, code.as_mut_ptr() as *mut c_char), "hiprtcGetCode")?;
            if n == 0 { Err("hiprtcGetCode: empty".into()) } else { Ok(code) }
        })();
        (rtc.destroy)(&mut prog);
        done
    }
}

impl Hip {
    /// Compile `src` for `arch` and load it on PyTorch's GPU number `device`.
    pub fn new(src: &str, arch: &str, device: i32) -> Result<Hip, String> {
        let mut h = Hip { api: load_api()?, module: null_mut(), device };
        unsafe {
            h.ok((h.api.init)(0), "hipInit")?;
            let mut v = 0;
            h.ok((h.api.version)(&mut v), "hipRuntimeGetVersion")?;
            if v < 60_000_000 {
                return Err(format!("HIP {}.{} is too old: 6.0 is the oldest that we accept", v / 10_000_000, v / 100_000 % 100));
            }
            h.ok((h.api.set_device)(device), "hipSetDevice")?;
            // HIP keeps this pointer as long as the module lives and makes no copy (clr, tag therock-10.2: hip_fatbin.cpp
            // AddDevProgram calls addDeviceProgram with make_copy = false). The module is never unloaded: leak the code
            let code: &'static [u8] = compile(src, arch)?.leak();
            let mut m: P = null_mut();
            h.ok((h.api.load)(&mut m, code.as_ptr() as *const c_void), "hipModuleLoadData")?;
            h.module = m;
        }
        Ok(h)
    }

    fn ok(&self, r: HipError, what: &str) -> Result<(), String> {
        if r == 0 { Ok(()) } else { Err(format!("{what}: {}", text(unsafe { (self.api.error)(r) }))) }
    }

    pub fn function(&self, name: &str) -> Result<*mut c_void, String> {
        let mut f: P = null_mut();
        let n = CString::new(name).unwrap();
        unsafe { self.ok((self.api.function)(&mut f, self.module, n.as_ptr()), &format!("hipModuleGetFunction {name}"))? };
        Ok(f)
    }

    /// HIP has no contexts to switch: the current device of this host thread must be PyTorch's (stream 0 means its
    /// default stream). The grid counts blocks, as in CUDA.
    pub fn launch(&self, f: *mut c_void, g: [u32; 3], b: [u32; 3], stream: u64, args: &mut [*mut c_void]) -> Result<(), String> {
        for k in 0..3 {
            if g[k] as u64 * b[k] as u64 >= 1 << 32 {
                return Err(format!("grid {g:?} of blocks {b:?}: HIP allows less than 2^32 threads in each direction"));
            }
        }
        unsafe {
            self.ok((self.api.set_device)(self.device), "hipSetDevice")?;
            let r = (self.api.launch)(f, g[0], g[1], g[2], b[0], b[1], b[2], 0, stream as P, args.as_mut_ptr(), null_mut());
            self.ok(r, "hipModuleLaunchKernel")
        }
    }

    /// Copy `n` bytes to the host and wait for everything queued on the stream. HIP can write to the host buffer until the
    /// synchronize succeeds. After an error it could still write later, so the buffer is our own, and an error leaks it.
    pub fn read(&self, dst: *mut c_void, src: u64, n: usize, stream: u64) -> Result<(), String> {
        let buf: *mut [u8] = Box::into_raw(vec![0u8; n].into_boxed_slice());
        unsafe {
            self.ok((self.api.copy)(buf as *mut c_void, src as P, n, stream as P), "hipMemcpyDtoHAsync")?;
            self.ok((self.api.sync)(stream as P), "hipStreamSynchronize")?;
            let done = Box::from_raw(buf); // the write is done: ours again, freed at the end
            std::ptr::copy_nonoverlapping(done.as_ptr(), dst as *mut u8, n);
        }
        Ok(())
    }
}
