# AMD (ROCm) support: state, test plan and risks

Status: 2026-12-22. **Copperway works on one AMD card on Linux:** a Radeon RX 6700 XT, in a short test on small boards. No other
AMD card, no large board and no run on Windows has been tested. See [the first run](#the-first-run-on-an-amd-card-2026-12-22).

- AMD has two paths. Triton is the default. The HIP core is the compiled path, as the Rust core is on Nvidia. It gives the same
  tracks, but it was not faster in the first run, so it stays off on Linux. `COPPERWAY_HIP_CORE=1` turns it on.
- To do the test, follow [Run the AMD test on a rented machine](#run-the-amd-test-on-a-rented-machine).
- The first version of this page was an audit of 2026-12-09. Each claim below was checked against the code or the
  installed Triton on 2026-12-22, or is marked "unconfirmed".

ROCm is AMD's GPU software. HIP is its programming interface, the counterpart of CUDA. The ROCm build of PyTorch reports an
AMD GPU as the device `cuda`. It sets `torch.version.hip`, and `torch.version.cuda` is None.

## The first run on an AMD card (2026-12-22)

A person outside the project ran the short session of the branch `amd-test` (`d35a3e3`) on their own PC.

| Item | Value |
|---|---|
| Card | Radeon RX 6700 XT, 12 GB (gfx1031, not on AMD's list for ROCm 10.2) |
| PC | Ryzen 7 5800X, Linux Mint 22.3, kernel 7.0 |
| Software | PyTorch 2.15.0+rocm10.2.0 with AMD's own files for gfx1031, Triton 3.8.0. No override, no Docker, no root |
| Result | 24 of 25 steps passed. No hang, no crash |

- **Right results.** Every Triton kernel and every kernel of the HIP core gave the same bits as the CPU. 200 repeats of three
  searches gave one result each. Both paths gave the same tracks on all four boards, and `si` has the tracks of the Linux CPU.
- **Boards.** Wall time of the router, without KiCad's check, because the PC has no KiCad:

| Board | Connections | Open | Triton | HIP core |
|---|---|---|---|---|
| `si` | 8 | 0 | 1.3 to 1.6 s | 1.6 to 1.7 s |
| `pic_programmer` | 125 | 0 | 11.5 s | 10.6 s |
| `multichannel` | 200 | 16, all without a way: the parts lie outside the board | 17.6 s | 20.6 s |

- **The HIP core is not faster on this card.** One big search took 94.2 ms with it and 63.9 ms with Triton. On `multichannel`, the
  search took 10.7 s against 7.2 s. The cost map is faster in the core (0.2 s against 0.8 s). So Triton stays the default on Linux.
  The core still matters for Windows, which has no Triton. A likely cause is below.
- **The failed step** was `pytest`, with 4 of 148 tests. The variables of the test session changed what the set-up tests saw. It is a
  fault of the tests, not of the card, and it is corrected.
- **Graph capture** passed its two steps. It stays off, because one small board is not enough proof.

**Not shown:** large and dense boards, memory use on them, KiCad's check of the result, other cards, Windows, and long sessions.
A normal set-up still refuses the cards that are not on AMD's list. `COPPERWAY_AMD_TRY=1 bash scripts/setup_env.sh` takes them.

### Why the HIP core can be slower: a likely cause, not proved

We compared the machine code of both paths for gfx1031 on 2026-12-23. Nobody has measured a corrected core on a card.

- **The diagonal scans wait four times for each step.** One step reads four values from memory. The core starts one read, waits for
  it, then starts the next. Triton starts all four, then waits once. In AMD's code the instruction `s_waitcnt vmcnt(0)` is this wait
  ([AMD's description of the counter](https://rocm.docs.amd.com/projects/llvm-project/en/latest/reference/AMDGPU/gfx11/gfx11_waitcnt.html)).
  Four of the eight scans of a round are diagonal. The compiler does the same for gfx1100 and gfx1201.
- **The straight scans are equal:** two reads and one wait for each step in both paths.
- **Other reasons that we checked and do not see:** both paths use wavefronts of 32 threads in the same processor mode. Both start about
  the same number of kernels in a round. The big search needs 11 rounds, and the core starts 12.

**The correction** is on the branch `core-scan-loads`. **Its gain on AMD is not measured:** we have no AMD card. It also waits for a
speed check on Nvidia.

- **Cause:** AMD's compiler moves the arithmetic on a loaded value into the branch of its load, and then waits there.
- **Change:** the four loads come first, and an empty instruction, `AFTER_LOADS`, uses all four values. So the arithmetic comes after
  them. HIP allows [assembly in kernels](https://rocm.docs.amd.com/projects/HIP/en/latest/how-to/kernel_language_cpp_support.html), and
  `v` is [LLVM's name for a vector register](https://llvm.org/docs/LangRef.html). It is defined for AMD only, in `hip_prelude.h`.
- **Result in the machine code:** one wait for each diagonal step in place of four, for gfx1031, gfx1100 and gfx1201, and fewer
  instructions. The test `test_real_hiprtc_compiles_every_kernel` checks it.
- **Nvidia (`sm_86`, RTX 3070):** all loops keep their number of instructions. The straight scans and all other kernels have the same
  instructions. In the diagonal scans one compare and one move of a constant differ.
- **Aliasing:** the kernel does not promise the compiler that `D` and `Wt` are apart (`__restrict__`), so
  [the compiler must keep the order of loads and stores](https://docs.nvidia.com/cuda/cuda-programming-guide/05-appendices/cpp-language-extensions.html)
  where they could overlap. The change needs no such promise: in each step all loads come before the one store, as before.

We rejected a first version that read a safe cell (index 0) without a branch:

- A lane outside the window would read `D[0]` while another lane can write it. The value is thrown away, but
  [CUDA calls each data race undefined behaviour](https://docs.nvidia.com/cuda/cuda-programming-guide/05-appendices/cuda-cpp-memory-model.html).
- Without that read of `D`, the diagonal loop for `sm_86` grew from 74 to 107 instructions.

The version in use reads the same cells as before under the same conditions. So a grid of one row, one column or one cell needs
no special case. The kernel comparison with the CPU now includes such grids.

To measure on Nvidia, run `python scripts/core_ab.py OLD.whl NEW.whl`. The rule for keeping the change is in the script: all tracks are
identical, and no time is above the old one by more than the spread of the old runs.

**Result on Nvidia, 2026-12-23 (RTX 3070 Laptop GPU, 6 repeats): keep.** All tracks are identical. The diagonal scans take 111.4 ms
(111.6 ms before), and four whole boards change by -0.9 to +1.4 %, within the spread. The gain on AMD is not measured yet.

## Run the AMD test on a rented machine

You need an AMD Instinct MI300X with Ubuntu 24.04 and root access by ssh, for example an AMD Developer Cloud or
DigitalOcean GPU droplet. You also need an ssh key that the provider knows.

**Warning: a machine that is switched off still costs money. Only "destroy" stops the cost.** Set an alarm before you start.

1. On your computer, pack the code. The GitHub repository can stay private. Run this in the Copperway folder:

       git bundle create copperway.bundle HEAD

2. For the long mode only, pack the 43 benchmark boards. `CORPUS` is the folder that holds `manifest.json`:

       python scripts/amd_session.py --pack-boards CORPUS boards.tar.gz

3. Pack the compiled core. Build the wheel on Linux x86-64, and check that it fits the code:

       cd rust/pcbroute-core && maturin build --release && cd ../..
       cp rust/pcbroute-core/target/wheels/pcbroute_core-*.whl .
       python scripts/amd_session.py --check-wheel pcbroute_core-*.whl

   If you skip this step, the machine builds the wheel itself. That needs about 5 minutes and a download of Rust.
4. Create the machine: one MI300X, an Ubuntu 24.04 image with ROCm and Docker, your ssh key. Note its address.
5. Copy the files. Replace `MACHINE` with the address:

       scp copperway.bundle pcbroute_core-*.whl root@MACHINE:
       scp boards.tar.gz root@MACHINE:          # long mode only

6. Unpack them on the machine:

       ssh root@MACHINE
       git clone copperway.bundle routed && cd routed
       mv ../pcbroute_core-*.whl .
       tar xzf ../boards.tar.gz                 # long mode only

7. Run one command. Start with `short`. Use `long` only after you read the summary of `short`:

       bash scripts/amd_run.sh short

   The session goes on when the ssh connection drops. The same command shows it again. After a failure, the same
   command runs only the steps that did not pass.
8. On your computer, copy the results back:

       scp "root@MACHINE:routed/amd-results/amd-*.tar.gz" .

9. Open the tar file and read `summary.md`. Make sure that the file is complete.
10. **Destroy the machine** in the control panel of the provider. Check that it is gone from the list.

### What the command does

`scripts/amd_run.sh` looks for a Python that has a ROCm PyTorch. If there is none, it starts AMD's container
`rocm/pytorch:rocm10.2.0_ubuntu24.04_py3.12_pytorch_release_2.15.0` (12.5 GB download). It then installs KiCad 10, a C
compiler and the libraries, keeps the PyTorch of the image, and starts `scripts/amd_session.py`.

Each step has its own process, a time limit and its own folder in `amd-results/`. A failed step does not stop the later
steps. The script uploads nothing.

| Step | What it proves | Expected time | Limit |
|---|---|---|---|
| Set-up, first start | The image, KiCad 10 and the libraries install | 5 to 15 min | none |
| `gpu`, `versions` | PyTorch sees the card, Triton starts, the CUDA core stays off | 2 min | 13 min |
| `kernels` | Each Triton kernel gives the same bits as the CPU | 1 min | 10 min |
| `ops` | The PyTorch operations of the router give the same values as the CPU | 1 min | 5 min |
| `smoke` | A small board is as complete as on the CPU | 2 min | 15 min |
| `conv` | How long MIOpen needs for each new input size | 1 min | 4 min |
| `route-...` | Four small and medium boards, one of them twice and on the CPU | 12 min | 7 to 11 min each |
| `pytest` | The router tests, with the GPU | 4 min | 7 min |
| `core-install`, `core-compile` | The wheel fits the code. AMD's compiler on the machine accepts the kernels, and the core passes its self-test | 1 min, 6 min with a build | 18 min |
| `core-kernels` | Each kernel of the HIP core gives the same bits as the CPU | 1 min | 10 min |
| `core-stress` | 200 repeats of three searches give one result each, equal to Triton's. The time of both | 2 min | 10 min |
| `route-pic_programmer-3rounds-1` and `-hip-1` | With a fixed number of rounds, no time limit decides. Triton and the HIP core must give the same tracks | 2 min | 10 min each |
| `route-...-hip-...` | The same boards with the HIP core. The summary compares tracks and times with Triton | 10 min | 7 to 11 min each |
| `graphs`, `route-si-graphs` | Graph capture. Last, because it can hang | 2 min | 5 min each |

The expected times are estimates. They come from CPU runs of the script and from the Nvidia test box. The whole short
session stops at 60 minutes, and the long session at 10 hours (`--minutes` changes this). The long mode adds the 43
benchmark boards with 300 seconds of search each, first with Triton and then with the HIP core. The Nvidia test box needs
2 hours for one round with one path. So 10 hours give about two rounds with both paths.

The core steps come after the Triton steps of the short mode, and the wheel is unpacked in a folder that only the core
steps see. A fault in the core cannot spoil a Triton result.

To see all steps, run `python scripts/amd_session.py short --list`. To try the script without a GPU, add `--device cpu`.

## What the code does on AMD

| Part | On AMD | Proof so far |
|---|---|---|
| Default device | `cuda` (PyTorch's name for the AMD GPU) | Test with a mocked PyTorch |
| Rust core (`rust/pcbroute-core`) | Off, with no message. `COPPERWAY_HIP_CORE=1` turns on its HIP back end. If that does not start: one warning, then Triton | See [the HIP core](#the-hip-core) |
| Search kernels (`router/sweep.py`) | Triton. If they do not start: a warning, then the slow plain relaxation | All kernels compile for gfx942, gfx1100 and gfx1201 on a computer without an AMD GPU |
| Graph capture (`GRAPHS` in `router/grid.py`) | Off. `COPPERWAY_GRAPHS=1` turns it on, `0` turns it off on any GPU | Test of the switch only |
| `copperway doctor`, `copperway check-env` | Name the card, its architecture, the ROCm version and the search path | Test with a mocked PyTorch |
| `scripts/setup_env.sh` | Installs the ROCm wheel for a supported card. Keeps the PyTorch of a ROCm image. No CuPy | Dry run with a mocked card |
| `copperway/bench/pod_run.sh` | Records the AMD card and does not install the Rust core | Syntax check only |
| `docker/rocm/Dockerfile` | An image for `pod_run.sh` | Never built |

### One thread for each lane

The scan kernel works on 128 lanes and lowers the distances in place. Triton starts 4 wavefronts by default. That is one
thread for each lane on Nvidia and on Radeon (4 x 32). On an Instinct card a wavefront has 64 threads, so two threads get
each lane. The compiled code shows this (`warpsPerCTA = [4]` with 64 threads). One of the two threads could then read a
distance that the other has already lowered, and miss the change. A lost change can stop a search too early.

This is inferred from the compiled layout. A test with two threads for each lane on an Intel GPU did not show it. The router
now asks for 2 wavefronts on a card with 64 threads. The step `kernels` counts lost changes with both settings.

### Float contraction

A fused multiply-add rounds once instead of twice, so distances could differ from the CPU in the last bit. The Triton 3.9.0
backend for AMD obeys `TRITON_DEFAULT_FP_FUSION=0`, which `sweep.py` sets. The compiled kernels have no fused operation
on our values. `tests/test_amd.py` checks this for three architectures. The older doubt about this variable is settled.

### Exit codes of the router

The router exits with 0 when the board is ready to order. It exits with 2 when the route is complete but the board has open
connections or rule errors. Both have a `report.json`. Until 2026-12-22 `scripts/amd_smoke.py` took 2 as a crash, and read
the last printed line as JSON, which it is not. Reading the source showed this, not a run on a GPU. The smoke and benchmark
scripts now share `scripts/_route_run.py`, which reads `report.json`. The smoke test prints the ready-to-order verdict as
information. It is not one of the checks.

### Not a problem

- **Memory queries, pinned memory, CuPy:** the router uses none of them. Only the Nvidia set-up installs CuPy.
- **Atomics:** the kernels use one integer maximum on a flag. It compiles to a hardware atomic on gfx942 and gfx1201, and to a
  compare-and-swap loop on gfx1100.

## Radeon RX 6000 on Linux (gfx1031 and others)

**Untested by us.** Facts, read on 2026-12-22 from the files themselves:

| Question | Answer |
|---|---|
| Is the RX 6700 XT on AMD's list? | No. The [compatibility matrix](https://rocm.docs.amd.com/en/latest/compatibility/compatibility-matrix.html) of ROCm 10.2.0 has only the PRO W6800 and V620 (gfx1030) of this family |
| Does AMD have files for gfx1031? | Yes, on `https://stable.repo.amd.com/rocm/whl-next/`: PyTorch's kernels (`torch_gfx1031.kpack`), rocBLAS, the FFT, solver, sparse and random libraries. The same for gfx1032 to gfx1036. AMD's build project marks them "sanity tested" and "release ready" on Linux ([list at tag therock-10.2](https://github.com/ROCm/TheRock/blob/therock-10.2/SUPPORTED_GPUS.md)) |
| MIOpen (convolutions)? | There is a library for gfx1031, but no database of ready-made kernels. gfx1030 has one of 745 MB. So the first convolution of each size compiles on the PC |
| PyTorch's own index? | Built for gfx1030, not for gfx1031 ([build script of 2.15.0](https://github.com/pytorch/pytorch/blob/v2.15.0/.ci/manywheel/build_rocm.sh)). It works on this card only with the override |
| The Docker image? | 12.5 GB. We did not look inside, so we do not know if it has gfx1031 |
| Triton? | **3.9.0 refuses all gfx103x chips** (`unsupported target`), in AMD's build, PyTorch's and the one on PyPI. That includes gfx1030, so the override does not help, and the PRO W6800 has the same problem. Triton 3.8.0 from PyPI compiles all our kernels for gfx1030, 1031, 1032 and 1034, and finds the functions that it needs in the runtime of ROCm 10.2. So `setup_env.sh` puts 3.8.0 in for this family, as its last pip step, because torch asks for 3.9 |
| Kernel driver? | ROCm asks for version 1 of the `/dev/kfd` interface, and for no minimum below that (`libhsakmt/src/version.c`). AMD tests Linux 6.8 and 7.0 on Ubuntu |

So `amd_run.sh` installs AMD's packages for the real chip, with no override. If the quick check fails, it adds the gfx1030 packages and
sets `HSA_OVERRIDE_GFX_VERSION=10.3.0`. The card then calls itself gfx1030 everywhere: PyTorch, Triton and our core all ask the
runtime for the name, so each compiles for the right one in both cases. Both chips have wavefronts of 32 threads. All our kernels
compile for both names, with Triton 3.8.0 and with AMD's hipRTC.

## Native Windows

**Untested on a card.** The only AMD card so far ran Linux. [Test Copperway on your AMD graphics card](AMD_TEST.md) tells a person with a card what to do.

Facts, read on 2026-12-22:

| Item | State |
|---|---|
| PyTorch | `2.15.0+rocm10.2.0` for Windows and Python 3.12, on AMD's own index `https://stable.repo.amd.com/rocm/whl-next/`. PyTorch's index has no ROCm build for Windows |
| Cards | AMD's [compatibility matrix](https://rocm.docs.amd.com/en/latest/compatibility/compatibility-matrix.html) lists the RX 7000 and RX 9000 series and Ryzen graphics, with Windows 11 25H2 and Adrenalin 26.11.2. RX 6000 is not on it, but the index has files for those chips |
| Size | 1.7 GB of download and 4.6 GB on disk for one card (gfx1100), without Python and the libraries |
| Libraries | The package `rocm-sdk-core` brings `amdhip64_7.dll`, `hiprtc0717.dll` and `amd_comgr.dll`. PyTorch loads them at its import |
| Triton | There is none for Windows. So the HIP core is the only fast path |

How it works: `hip.rs` lists the modules of the process and takes the `amdhip64` that PyTorch has loaded. It stops when it finds two,
because the driver can have its own copy. Without `COPPERWAY_HIP_CORE=1`, Copperway routes on the CPU on an AMD PC with Windows.

With the core, every search and every backtrace runs in the core. The cost maps of some batches stay in PyTorch on the GPU: those
with guides, the gap of a differential pair, or a second via level. This is the same on Linux and on Nvidia.

Proved without a card, on native Windows 11:

- AMD's PyTorch installs and starts. AMD's own hipRTC compiles all kernels for 12 Radeon and Ryzen architectures, with no fused
  multiply-add. AMD's runtime reports "no device" cleanly.
- On a pretend `amdhip64_7.dll`, every kernel gives the same bits as the CPU path, and each failing call gives one clear message
  (`tests/test_windows_amd.py`).
- `Test-AMD.cmd` installs everything from an empty folder with the real download, in 9 minutes. Without a card it stops with a clear
  message, and its results file holds no names (2026-12-23).

A risk that only Windows has: the system resets a graphics driver that does not answer for 2 seconds. Our kernels are much shorter
than that on the cards that we know, but nobody has measured it on AMD.

WSL is a possible second way, not prepared. ROCm reaches the card there through `/dev/dxg` and `librocdxg`, which the Linux package
`rocm-sdk-core` 10.2.0 contains. AMD's WSL page still lists ROCm 7.2.1. `amd_run.sh` and `setup_env.sh` need `/dev/kfd` today.

## Software versions

Read on 2026-12-22 from the pages of AMD, PyTorch, Docker Hub and DigitalOcean.

| Item | State |
|---|---|
| ROCm 10.2.0, released 2026-11-18, the newest | Confirmed, [AMD release list](https://rocm.docs.amd.com/en/latest/release/versions.html) |
| Image `rocm/pytorch:rocm10.2.0_ubuntu24.04_py3.12_pytorch_release_2.15.0`, 12.5 GB | Confirmed, [AMD install page](https://rocm.docs.amd.com/projects/ai-ecosystem/en/latest/frameworks/pytorch/install.html?rocm-ver=10.2.0) and Docker Hub |
| PyTorch 2.15.0 for ROCm 10.2.0 | From AMD's own package index only. PyTorch's index has 2.15.0 for ROCm 7.14 and 10.0, and 2.16.0 for ROCm 10.1 and 10.2 |
| Triton with PyTorch's 2.15.0 ROCm wheels | Confirmed from the wheel's metadata: `triton-rocm` 3.9 |
| Triton in AMD's image | Unconfirmed. AMD's index has `triton 3.9.0+git0a6e13e6.rocm10.2.0`, which fits. The step `gpu` records it |
| DigitalOcean's image "PyTorch 2.15.0 (ROCm 10.2)" | Ubuntu 24.04 with Docker. Its own container has Python 3.14 on Ubuntu 26.04 ([catalog page](https://docs.digitalocean.com/products/marketplace/catalog/pytorch-2-15-0-rocm-10-2/)). We use AMD's Python 3.12 image instead |

Triton 3.9.0 has a backend for AMD Instinct (64 threads in a wavefront) and Radeon from gfx10 (32 threads). This is read from its
source. AMD's page gives no list of features for each card.

`scripts/setup_env.sh` installs PyTorch 2.15 for ROCm 10.0 on a machine without a ROCm image. Set `COPPERWAY_ROCM_INDEX` to use
another package index.

## Risks, the most likely first

Each risk names the step that shows it.

| # | Risk | Step that shows it | What to do |
|---|---|---|---|
| 1 | Set-up: the container, the KiCad package source or a library does not install | First start; `versions` | Read `amd-results/apt.log`. Without KiCad the kernels are still tested |
| 2 | The HIP core does not start: the wheel, the library search or the compiler | `core-install`, `core-compile` | Read the warning. The Triton results are not affected |
| 3 | Triton is slower than the Rust core on Nvidia, because Python starts each round | `route-...`; round time in `kernels` | Compare with the HIP core |
| 4 | MIOpen compiles a kernel for each new window size, so boards with differential pairs lose time (`route._near_partner`) | `conv` | If it is slow, replace that `conv2d`, or turn MIOpen off for it |
| 5 | Graph capture of Triton kernels fails, hangs or gives wrong distances | `graphs`, `route-si-graphs` | Keep it off on AMD |
| 6 | The HIP core gives other results than the CPU, or hangs: memory order between kernels, or a compiler fault | `core-kernels`, `core-stress` | Keep it off. Compare the first case that differs |
| 7 | The HIP core is not faster than Triton: HIP needs longer for each launch, and one round has 13 | `core-stress`, `route-...-hip-...` | Put more work in each launch |
| 8 | Triton does not start: it finds no C compiler, or two different HIP libraries | `gpu`, `smoke` | Read the warning in `log.txt` |
| 9 | Results differ between runs of one board | `route-si-1` and `-2`; repeats in the long mode | Compare the `kernels` step. A board that uses its whole time budget can differ |
| 10 | Memory: the router has no recovery from an out-of-memory error. This matters for Radeon cards with 8 GB, not for the MI300X | Peak memory in the board table | Compare the peak with 8 GB before a Radeon test |
| 11 | The change flag is lost on cards with 64 threads in a wavefront (see above) | `kernels`: "lost flags" | The value for `used` must be 0 |
| 12 | A PyTorch operation gives wrong values, as on some Intel GPUs | `ops` | Add a work-around like `router/xpu_compat.py` |
| 13 | Compiled kernels give other bits than the CPU | `kernels` | Compare the first case that differs |

A Radeon card needs its own test. It has 32 threads in a wavefront and another compiler target. Cards outside
the list in `scripts/setup_env.sh` get no ROCm build. The variable `HSA_OVERRIDE_GFX_VERSION` can make some of them start, but that
is unofficial and can give wrong results.

## The HIP core

**The HIP core has run on one card,** a Radeon RX 6700 XT ([the first run](#the-first-run-on-an-amd-card-2026-12-22)). The rest of this
section comes from AMD's headers and compiler, and from a pretend GPU.

One wheel holds both back ends. `lib.rs` has the search logic. `cuda.rs` makes the CUDA calls, as before. `hip.rs` makes the
HIP calls. Both compile the same `kernels.cu` at the first use. AMD gets the small file `hip_prelude.h` in front of it, which
defines three rounding helpers. The build needs no ROCm.

To try it: `COPPERWAY_HIP_CORE=1`. `COPPERWAY_CORE=0` turns the core off on every GPU.

### Where HIP differs from CUDA

We compared each function, type and value in `hip.rs` with `hip/hip_runtime_api.h` and `hip/hiprtc.h` from AMD's package
[`rocm-sdk-core` 10.2.0](https://stable.repo.amd.com/rocm/whl-next/rocm-sdk-core/) (HIP 7.17).

| Topic | Difference | What `hip.rs` does |
|---|---|---|
| Library | A second HIP runtime in one process does not know PyTorch's handles | Takes only the `libamdhip64` that is already loaded. Stops when it finds none or two |
| Compiler | In ROCm 10.2 the `hiprtc` functions are only in `libhiprtc.so.7` | Takes the loaded copy, else the one beside the runtime |
| Context | HIP has no context to switch. Each host thread has a current device | Sets PyTorch's device before each launch |
| Stream | `cuda_stream` of PyTorch is a `hipStream_t`. 0 is the default stream | Passes it on |
| Device facts | `hipDeviceProp_t` changed its layout in ROCm 6, and both versions exist as symbols | Uses no HIP struct. The architecture name comes from PyTorch |
| Launch | The grid counts blocks, as in CUDA. Each direction must stay below 2^32 threads | Checks the limit |
| Code | hipRTC gives an ELF code object for one architecture. `hipModuleLoadData` keeps our pointer to it and makes no copy | Keeps the code object for the life of the process |
| Copy to the host | An asynchronous copy can write to the host buffer until `hipStreamSynchronize` succeeds | Uses its own buffer, and gives it up when a call fails |

The last two rows come from AMD's source, [clr at tag `therock-10.2`](https://github.com/ROCm/rocm-systems/tree/therock-10.2/projects/clr)
(`hip_fatbin.cpp`, `program.cpp`, `hip_memory.cpp`). It also shows that a launch copies the kernel arguments before it
returns, and that hipRTC copies its strings.

### The kernels on AMD

We compiled all 16 kernels with AMD's hipRTC 10.2.0 for gfx942, gfx1030, gfx1100, gfx1101 and gfx1201, and read the machine
code:

- **Options:** `-O3 -std=c++17 -ffp-contract=off`, and `-mno-wavefrontsize64` on Radeon.
- **Contraction:** there is no fused multiply-add on our values. The fused operations that remain belong to integer
  divisions.
- **Wavefronts:** 64 threads on gfx942 and 32 on Radeon. No kernel depends on this number. Each lane has one thread.
- **`__syncthreads_or`:** AMD's version reduces over the whole block, as CUDA's does. It needs 256 bytes of local memory.
- **Memory:** no kernel uses a stack. The largest use of local memory is 4224 bytes, for the transpose.
- **Atomics:** two integer operations at device scope. PyTorch allocates coarse-grained memory on the GPU, where they are
  valid.

### What the pretend GPU shows

`tests/fake_hip/mock_hip.cpp` is a pretend `libamdhip64` and `libhiprtc`. It executes the real `kernels.cu` on the CPU, with
barriers and atomics, behind the real Rust code. With it, every kernel gives the same bits as the CPU path
(`tests/test_hip_core.py`). Whole boards agree too: `ecc83`, and `pic_programmer` with a fixed number of rounds, get the
same tracks as without the core. This checks arguments, block sizes, the order of the calls and the arithmetic. Each of
the HIP and hipRTC calls was made to fail once, and each time the router went on with Triton.

It shows nothing about AMD's caches, wavefront scheduling, driver or speed.

### Check that Nvidia has not changed

`kernels.cu`, its compiler options and the order of the CUDA calls are the same as before. The calls moved to `cuda.rs`, which
now keeps the compiled image for the life of the process and copies to the host through its own buffer. To confirm this on an
Nvidia machine, compare the old and the new wheel with the same Python code. `OLD` and `NEW` are folders with an unpacked
wheel of each commit:

    PYTHONPATH=NEW:. python -m pytest -q tests/test_core.py tests/test_router.py
    for w in OLD NEW; do PYTHONPATH=$w:. python scripts/amd_session.py --child route $w.json --out out-$w --iters 3 \
        --budget 900 --board tests/fixtures/pic_programmer/pic_programmer.kicad_pcb; done
    grep -E '"(tracks|path|open|vias|wall_s)"' OLD.json NEW.json

`tracks` must be equal, and `path` must be `Rust core` in both.

### When to make it the default

Do this only after a run on AMD in which `core-kernels` and `core-stress` pass, no board has more open connections or
rule errors than with Triton, and the HIP core is faster. Radeon needs its own run.
