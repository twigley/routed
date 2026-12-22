// A pretend libamdhip64.so.7 and libhiprtc.so.7 for tests: the real calls of rust/pcbroute-core/src/hip.rs, and the real
// kernels.cu, but executed on the CPU. Each block runs with one fiber per thread, so barriers and block-wide memory work
// as on a GPU; blocks run in parallel, so atomics are real. This checks arguments, grids, block sizes, the order of the
// calls and the arithmetic. It proves nothing about AMD's compiler, wavefronts, caches or drivers.
//
//   g++ -O2 -std=c++20 -fPIC -shared -fopenmp -ffp-contract=off -DKERNELS='"kernels.cu"' -Wl,-soname,libamdhip64.so.7 ...
//
// With -DMOCK_CUDA it is a pretend Nvidia driver instead: nvcuda.dll on Windows (built by cl), libcuda.so.1 on Linux.
//
// It is strict about lifetimes, as the real one is: it keeps the pointer to the code object and reads it again at each use,
// and it refuses an asynchronous copy to the stack of the caller.
//
// MOCK_HIP_FAIL=name[:n] makes the n-th call (default the first) of that function fail. MOCK_HIP_VERSION sets the version.
// MOCK_HIP_ORDER=1 runs the threads of a block backwards. MOCK_HIP_LOG=file appends the options and each launch.
#ifdef _WIN32
#define NOMINMAX
#include <windows.h>
#define API extern "C" __declspec(dllexport)
#else
#include <pthread.h>
#include <ucontext.h>
#define API extern "C" __attribute__((visibility("default")))
#endif

#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <memory>
#include <mutex>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

// ---- the part of CUDA C that kernels.cu uses
struct Dim { unsigned x, y, z; };
static thread_local Dim blockIdx, threadIdx, blockDim;
#define __device__
#define __global__
#define __forceinline__ inline
#define __shared__ static thread_local  // (one OS thread runs one block at a time)
#define __fmul_rn(a, b) ((a) * (b))
#define __fadd_rn(a, b) ((a) + (b))
#define __fsub_rn(a, b) ((a) - (b))
static inline float __int_as_float(int i) { float f; std::memcpy(&f, &i, 4); return f; }
static inline int max(int a, int b) { return a > b ? a : b; }
static inline int min(int a, int b) { return a < b ? a : b; }
static inline int atomicMax(int *p, int v) {
    std::atomic_ref<int> a(*p);
    int old = a.load(std::memory_order_relaxed);
    while (old < v && !a.compare_exchange_weak(old, v, std::memory_order_relaxed)) {}
    return old;
}
static inline int atomicAnd(int *p, int v) { return std::atomic_ref<int>(*p).fetch_and(v, std::memory_order_relaxed); }

#ifdef _WIN32
struct Fibers {
    void *main = nullptr, *ctx[1024] = {};  // (made once for each OS thread: each one runs block after block)
    bool done[1024];
    int now = 0, red = 0, red_out = 0;
    void (*body)(void *) = nullptr;
    void *arg = nullptr;
};
static thread_local std::unique_ptr<Fibers> fib;
static void barrier() { SwitchToFiber(fib->main); }
static void WINAPI fiber_main(void *) {
    for (Fibers *f = fib.get();;) { f->body(f->arg); f->done[f->now] = true; SwitchToFiber(f->main); }
}
static void fiber_start(Fibers &f, int t) {
    if (!f.main) f.main = IsThreadAFiber() ? GetCurrentFiber() : ConvertThreadToFiber(nullptr);
    if (!f.ctx[t]) f.ctx[t] = CreateFiber(64 * 1024, fiber_main, nullptr);
}
static void fiber_go(Fibers &f, int t) { SwitchToFiber(f.ctx[t]); }
#else
struct Fibers {
    static constexpr size_t STACK = 64 * 1024;
    ucontext_t main, ctx[1024];
    std::unique_ptr<char[]> stacks{new char[1024 * STACK]};
    bool done[1024];
    int now = 0, red = 0, red_out = 0;
    void (*body)(void *) = nullptr;
    void *arg = nullptr;
};
static thread_local std::unique_ptr<Fibers> fib;
static void barrier() { swapcontext(&fib->ctx[fib->now], &fib->main); }
static void fiber_main() { Fibers *f = fib.get(); f->body(f->arg); f->done[f->now] = true; swapcontext(&f->ctx[f->now], &f->main); }
static void fiber_start(Fibers &f, int t) {
    getcontext(&f.ctx[t]);
    f.ctx[t].uc_stack.ss_sp = f.stacks.get() + t * Fibers::STACK;
    f.ctx[t].uc_stack.ss_size = Fibers::STACK;
    f.ctx[t].uc_link = nullptr;
    makecontext(&f.ctx[t], fiber_main, 0);
}
static void fiber_go(Fibers &f, int t) { swapcontext(&f.main, &f.ctx[t]); }
#endif
static void __syncthreads() { barrier(); }
static int __syncthreads_or(int v) { fib->red |= v != 0; barrier(); return fib->red_out; }

#include KERNELS

// ---- launching
template <class... A, size_t... I>
static void call(void (*f)(A...), void **p, std::index_sequence<I...>) { f(*static_cast<std::remove_const_t<A> *>(p[I])...); }
struct Kernel { void (*run)(void **); bool barriers; };
#define K(NAME, BARRIERS) {#NAME, {[](void **p) { []<class... A>(void (*f)(A...), void **q) { call(f, q, std::index_sequence_for<A...>{}); }(NAME, p); }, BARRIERS}}
static const std::map<std::string, Kernel> TABLE = {
    K(scan_p0, true), K(scan_m0, true), K(scan_pp, true), K(scan_pm, true), K(scan_mp, true), K(scan_mm, true), K(via, false),
    K(transpose, true), K(targets, false), K(round_begin, false), K(round_end, false), K(trace, false), K(own_mark, false),
    K(others, false), K(costs_i16, false), K(costs_i32, false)};

static void one_block(const Kernel &k, void **args, Dim bi, Dim bd, bool backwards) {
    blockIdx = bi;
    blockDim = bd;
    const int n = bd.x * bd.y * bd.z;
    auto at = [&](int t) { threadIdx = {unsigned(t) % bd.x, unsigned(t) / bd.x % bd.y, unsigned(t) / bd.x / bd.y}; };
    if (!k.barriers) {
        for (int t = 0; t < n; ++t) { at(backwards ? n - 1 - t : t); k.run(args); }
        return;
    }
    if (!fib) fib.reset(new Fibers);
    Fibers &f = *fib;
    struct Job { const Kernel *k; void **a; } job{&k, args};
    f.body = [](void *j) { static_cast<Job *>(j)->k->run(static_cast<Job *>(j)->a); };
    f.arg = &job;
    for (int t = 0; t < n; ++t) {
        f.done[t] = false;
        fiber_start(f, t);
    }
    for (int left = n; left > 0;) {  // each pass runs every thread to its next barrier or its end
        const int before = left;
        f.red = 0;
        for (int s = 0; s < n; ++s) {
            const int t = backwards ? n - 1 - s : s;
            if (f.done[t]) continue;
            f.now = t;
            at(t);
            fiber_go(f, t);
            left -= f.done[t];
        }
        f.red_out = f.red;
        if (left > 0 && left != n && before == n) { fprintf(stderr, "mock HIP: not every thread reached the barrier\n"); abort(); }
    }
}

// ---- the HIP and hipRTC calls
static std::mutex mu;
static std::map<std::string, int> calls;
static bool fails(const char *name) {
    std::lock_guard<std::mutex> g(mu);
    const int n = ++calls[name];
    const char *e = getenv("MOCK_HIP_FAIL");
    if (!e) return false;
    const std::string s = e;
    const size_t c = s.find(':');
    return s.substr(0, c) == name && n == (c == std::string::npos ? 1 : atoi(s.c_str() + c + 1));
}
static void log(const std::string &line) {
    if (const char *f = getenv("MOCK_HIP_LOG")) {
        std::lock_guard<std::mutex> g(mu);
        if (FILE *h = fopen(f, "a")) { fprintf(h, "%s\n", line.c_str()); fclose(h); }
    }
}
struct Copy { void *dst; const void *src; size_t n; };
static std::vector<Copy> pending;  // an async copy lands at the synchronize, not before
static thread_local int device = 0;
static const char CODE[] = "MOCKHIP code object";

static bool on_my_stack(void *p) {  // an asynchronous copy to the stack of the caller can land after it returned
#ifdef _WIN32
    ULONG_PTR lo, hi;
    GetCurrentThreadStackLimits(&lo, &hi);
    const bool yes = (ULONG_PTR)p >= lo && (ULONG_PTR)p < hi;
#else
    pthread_attr_t at;
    void *lo = nullptr;
    size_t size = 0;
    pthread_getattr_np(pthread_self(), &at);
    pthread_attr_getstack(&at, &lo, &size);
    pthread_attr_destroy(&at);
    const bool yes = p >= lo && p < static_cast<char *>(lo) + size;
#endif
    if (yes) log("asynchronous copy to the stack of the caller");
    return yes;
}
static int launch(const Kernel &k, unsigned gx, unsigned gy, unsigned gz, unsigned bx, unsigned by, unsigned bz, void **params) {
    if (!gx || !gy || !gz || !bx || !by || !bz || bx * by * bz > 1024 || (unsigned long long)gx * bx >> 32 ||
        (unsigned long long)gy * by >> 32) return 1;
    static const bool backwards = getenv("MOCK_HIP_ORDER") != nullptr;
    const long long n = (long long)gx * gy * gz;
#pragma omp parallel for schedule(dynamic, 4) if (n > 1)
    for (long long q = 0; q < n; ++q) {
        const long long b = backwards ? n - 1 - q : q;
        one_block(k, params, {unsigned(b % gx), unsigned(b / gx % gy), unsigned(b / gx / gy)}, {bx, by, bz}, backwards);
    }
    return 0;
}
static int copy_later(void *dst, const void *src, size_t n) {
    if (on_my_stack(dst)) return 17;
    std::lock_guard<std::mutex> g(mu);
    pending.push_back({dst, src, n});
    return 0;
}
static void copies_land() {
    std::lock_guard<std::mutex> g(mu);
    for (auto &c : pending) std::memcpy(c.dst, c.src, c.n);
    pending.clear();
}

#ifdef MOCK_CUDA
// ---- a pretend driver (nvcuda.dll, libcuda.so.1): the calls of cuda.rs. The PTX comes from the real NVRTC. It must hold each
// kernel that is asked for, and stay in place. The error numbers are those of CUresult.
static const char *ptx = nullptr;
static size_t ptx_size = 0, ptx_hash = 0;
static size_t hash(const char *p, size_t n) { return std::hash<std::string_view>{}(std::string_view(p, n)); }
static bool ptx_moved() {  // (the length was read at the load: a freed image can have no end mark)
    if (hash(ptx, ptx_size) == ptx_hash) return false;
    log("the code object was freed while its module is in use");
    return true;
}
API int cuGetExportTable(const void **t, const void *) { *t = nullptr; return 500; }  // (NVRTC asks the driver, unchecked)
API int cuInit(unsigned) { return fails("cuInit") ? 100 : 0; }
API int cuDeviceGet(int *d, int k) { *d = k; return fails("cuDeviceGet") || k ? 101 : 0; }
API int cuDeviceGetAttribute(int *v, int a, int) { *v = a == 75 ? 8 : a == 76 ? 6 : 0; return fails("cuDeviceGetAttribute") ? 1 : 0; }
API int cuDevicePrimaryCtxRetain(void **c, int) { *c = &ptx; return fails("cuDevicePrimaryCtxRetain") ? 2 : 0; }
API int cuCtxSetCurrent(void *c) { return fails("cuCtxSetCurrent") || c != &ptx ? 201 : 0; }
API int cuModuleLoadData(void **m, const void *image) {
    ptx = static_cast<const char *>(image);
    ptx_size = std::strlen(ptx);
    ptx_hash = hash(ptx, ptx_size);
    if (fails("cuModuleLoadData")) return 222;  // CUDA_ERROR_UNSUPPORTED_PTX_VERSION, as from an old driver
    if (!std::strstr(ptx, ".target sm_86")) return 218;
    *m = &ptx_size;
    return 0;
}
API int cuModuleGetFunction(void **f, void *m, const char *name) {
    auto it = TABLE.find(name);
    if (fails("cuModuleGetFunction") || m != &ptx_size || ptx_moved() || it == TABLE.end() ||
        !std::strstr(ptx, (std::string(".entry ") + name + "(").c_str())) return 500;
    *f = const_cast<Kernel *>(&it->second);
    return 0;
}
API int cuLaunchKernel(void *f, unsigned gx, unsigned gy, unsigned gz, unsigned bx, unsigned by, unsigned bz, unsigned shared,
                       void *, void **params, void **extra) {
    if (fails("cuLaunchKernel")) return 719;
    if (!f || shared || extra || ptx_moved() || gy > 65535 || gz > 65535) return 1;
    return launch(*static_cast<Kernel *>(f), gx, gy, gz, bx, by, bz, params);
}
API int cuMemcpyDtoHAsync_v2(void *dst, unsigned long long src, size_t n, void *) {
    return fails("cuMemcpyDtoHAsync_v2") ? 1 : copy_later(dst, reinterpret_cast<const void *>(src), n);
}
API int cuStreamSynchronize(void *) { if (fails("cuStreamSynchronize")) return 709; copies_land(); return 0; }
#elif !defined(RTC_ONLY)
API int hipInit(unsigned) { return fails("hipInit") ? 100 : 0; }
API int hipRuntimeGetVersion(int *v) {
    const char *e = getenv("MOCK_HIP_VERSION");
    *v = e ? atoi(e) : 71726434;
    return fails("hipRuntimeGetVersion") ? 1 : 0;
}
API int hipSetDevice(int d) { if (fails("hipSetDevice") || d != 0) return 101; device = d; return 0; }
static const void *image_kept = nullptr;
static bool image_dead() {
    if (!std::memcmp(image_kept, CODE, sizeof CODE)) return false;
    log("the code object was freed while its module is in use");
    return true;
}
API int hipModuleLoadData(void **m, const void *image) {
    if (fails("hipModuleLoadData") || std::memcmp(image, CODE, sizeof CODE)) return 209;
    image_kept = image;
    *m = const_cast<char *>(CODE);
    return 0;
}
API int hipModuleGetFunction(void **f, void *m, const char *name) {
    auto it = TABLE.find(name);
    if (fails("hipModuleGetFunction") || m != CODE || image_dead() || it == TABLE.end()) return 500;
    *f = const_cast<Kernel *>(&it->second);
    return 0;
}
API int hipModuleLaunchKernel(void *f, unsigned gx, unsigned gy, unsigned gz, unsigned bx, unsigned by, unsigned bz, unsigned shared,
                              void *stream, void **params, void **extra) {
    if (fails("hipModuleLaunchKernel")) return 719;
    if (image_dead()) return 98;
    if (!f || shared || extra || (stream && stream != reinterpret_cast<void *>(0x57))) return 1;
    return launch(*static_cast<Kernel *>(f), gx, gy, gz, bx, by, bz, params);
}
API int hipMemcpyDtoHAsync(void *dst, void *src, size_t n, void *) {
    return fails("hipMemcpyDtoHAsync") ? 1 : copy_later(dst, src, n);
}
API int hipStreamSynchronize(void *) {
    if (fails("hipStreamSynchronize")) return 709;
    copies_land();
    return 0;
}
API const char *hipGetErrorName(int e) { static thread_local char b[40]; snprintf(b, sizeof b, "mockHipError%d", e); return b; }
#else
struct Prog { std::string src, log; };
API int hiprtcCreateProgram(void **p, const char *src, const char *, int, const char *const *, const char *const *) {
    if (fails("hiprtcCreateProgram")) return 2;
    *p = new Prog{src, ""};
    return 0;
}
API int hiprtcCompileProgram(void *p, int n, const char *const *o) {
    std::string all;
    for (int i = 0; i < n; ++i) all += std::string(o[i]) + " ";
    log("options " + all);
    Prog &g = *static_cast<Prog *>(p);
    const bool good = g.src.find("#define __fmul_rn") < g.src.find("scan_dir") && g.src.find('\r') == std::string::npos &&
                      all.find("--offload-arch=gfx") == 0 && all.find("-ffp-contract=off ") != std::string::npos;
    if (fails("hiprtcCompileProgram") || !good) { g.log = "kernels.cu:1:1: error: a pretend error"; return 6; }
    return 0;
}
API int hiprtcDestroyProgram(void **p) { delete static_cast<Prog *>(*p); *p = nullptr; log("destroyed"); return 0; }
API int hiprtcGetProgramLogSize(void *p, size_t *n) { *n = static_cast<Prog *>(p)->log.size() + 1; return 0; }
API int hiprtcGetProgramLog(void *p, char *b) { std::strcpy(b, static_cast<Prog *>(p)->log.c_str()); return 0; }
API int hiprtcGetCodeSize(void *, size_t *n) { *n = sizeof CODE; return fails("hiprtcGetCodeSize") ? 4 : 0; }
API int hiprtcGetCode(void *, char *b) { std::memcpy(b, CODE, sizeof CODE); return fails("hiprtcGetCode") ? 4 : 0; }
API const char *hiprtcGetErrorString(int e) { static thread_local char b[40]; snprintf(b, sizeof b, "MOCK_RTC_ERROR_%d", e); return b; }
#endif
