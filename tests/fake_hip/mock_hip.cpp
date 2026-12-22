// A pretend libamdhip64.so.7 and libhiprtc.so.7 for tests: the real calls of rust/pcbroute-core/src/hip.rs, and the real
// kernels.cu, but executed on the CPU. Each block runs with one fiber per thread, so barriers and block-wide memory work
// as on a GPU; blocks run in parallel, so atomics are real. This checks arguments, grids, block sizes, the order of the
// calls and the arithmetic. It proves nothing about AMD's compiler, wavefronts, caches or drivers.
//
//   g++ -O2 -std=c++17 -fPIC -shared -fopenmp -ffp-contract=off -DKERNELS='"kernels.cu"' -Wl,-soname,libamdhip64.so.7 ...
//
// It is strict about lifetimes, as the real one is: it keeps the pointer to the code object and reads it again at each use,
// and it refuses an asynchronous copy to the stack of the caller.
//
// MOCK_HIP_FAIL=name[:n] makes the n-th call (default the first) of that function fail. MOCK_HIP_VERSION sets the version.
// MOCK_HIP_ORDER=1 runs the threads of a block backwards. MOCK_HIP_LOG=file appends the options and each launch.
#include <pthread.h>
#include <ucontext.h>

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <memory>
#include <mutex>
#include <string>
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
    int old = __atomic_load_n(p, __ATOMIC_RELAXED);
    while (old < v && !__atomic_compare_exchange_n(p, &old, v, true, __ATOMIC_RELAXED, __ATOMIC_RELAXED)) {}
    return old;
}
static inline int atomicAnd(int *p, int v) { return __atomic_fetch_and(p, v, __ATOMIC_RELAXED); }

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
static void __syncthreads() { barrier(); }
static int __syncthreads_or(int v) { fib->red |= v != 0; barrier(); return fib->red_out; }
static void fiber_main() { Fibers *f = fib.get(); f->body(f->arg); f->done[f->now] = true; swapcontext(&f->ctx[f->now], &f->main); }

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
    auto at = [&](int t) { threadIdx = {t % bd.x, t / bd.x % bd.y, t / bd.x / bd.y}; };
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
        getcontext(&f.ctx[t]);
        f.ctx[t].uc_stack.ss_sp = f.stacks.get() + t * Fibers::STACK;
        f.ctx[t].uc_stack.ss_size = Fibers::STACK;
        f.ctx[t].uc_link = nullptr;
        makecontext(&f.ctx[t], fiber_main, 0);
    }
    for (int left = n; left > 0;) {  // each pass runs every thread to its next barrier or its end
        const int before = left;
        f.red = 0;
        for (int s = 0; s < n; ++s) {
            const int t = backwards ? n - 1 - s : s;
            if (f.done[t]) continue;
            f.now = t;
            at(t);
            swapcontext(&f.main, &f.ctx[t]);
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

#define API extern "C" __attribute__((visibility("default")))
#ifndef RTC_ONLY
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
    if (!f || !gx || !gy || !gz || !bx || !by || !bz || shared || extra || (stream && stream != reinterpret_cast<void *>(0x57)) ||
        bx * by * bz > 1024 || (unsigned long long)gx * bx >> 32 || (unsigned long long)gy * by >> 32) return 1;
    const Kernel k = *static_cast<Kernel *>(f);
    static const bool backwards = getenv("MOCK_HIP_ORDER") != nullptr;
    const long long n = (long long)gx * gy * gz;
#pragma omp parallel for schedule(dynamic, 4) if (n > 1)
    for (long long q = 0; q < n; ++q) {
        const long long b = backwards ? n - 1 - q : q;
        one_block(k, params, {unsigned(b % gx), unsigned(b / gx % gy), unsigned(b / gx / gy)}, {bx, by, bz}, backwards);
    }
    return 0;
}
API int hipMemcpyDtoHAsync(void *dst, void *src, size_t n, void *) {
    if (fails("hipMemcpyDtoHAsync")) return 1;
    pthread_attr_t at;
    void *lo = nullptr;
    size_t size = 0;
    pthread_getattr_np(pthread_self(), &at);
    pthread_attr_getstack(&at, &lo, &size);
    pthread_attr_destroy(&at);
    if (dst >= lo && dst < static_cast<char *>(lo) + size) { log("asynchronous copy to the stack of the caller"); return 17; }
    std::lock_guard<std::mutex> g(mu);
    pending.push_back({dst, src, n});
    return 0;
}
API int hipStreamSynchronize(void *) {
    if (fails("hipStreamSynchronize")) return 709;
    std::lock_guard<std::mutex> g(mu);
    for (auto &c : pending) std::memcpy(c.dst, c.src, c.n);
    pending.clear();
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
