// Goes in front of kernels.cu on AMD (hip.rs). hipRTC includes the HIP headers by itself: they give blockIdx, atomics,
// __syncthreads_or and __int_as_float. Only the round-to-nearest helpers of CUDA are missing. The plain operators round the
// same way as long as the compiler does not fuse them: hip.rs passes -ffp-contract=off.
#define __fmul_rn(a, b) ((a) * (b))
#define __fadd_rn(a, b) ((a) + (b))
#define __fsub_rn(a, b) ((a) - (b))
#line 1 "kernels.cu"
