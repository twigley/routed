# AMD (ROCm) support: state, test plan and risks

Status: 2026-12-22. **AMD is untested. Nothing in pcbroute has run on an AMD GPU yet.** The code is ready for a first test
on a rented machine. Do not tell a user that AMD works until that test is done and its results are in this file.

- To do the test, follow [Run the AMD test on a rented machine](#run-the-amd-test-on-a-rented-machine).
- The first version of this page was an audit of 2026-12-09. Each claim below was checked against the code or the
  installed Triton on 2026-12-22, or is marked "unconfirmed".

ROCm is AMD's GPU software. HIP is its programming interface, the counterpart of CUDA. The ROCm build of PyTorch reports an
AMD GPU as the device `cuda`. It sets `torch.version.hip`, and `torch.version.cuda` is None.

## Run the AMD test on a rented machine

You need an AMD Instinct MI300X with Ubuntu 24.04 and root access by ssh, for example an AMD Developer Cloud or
DigitalOcean GPU droplet. You also need an ssh key that the provider knows.

**Warning: a machine that is switched off still costs money. Only "destroy" stops the cost.** Set an alarm before you start.

1. On your computer, pack the code. The GitHub repository can stay private. Run this in the pcbroute folder:

       git bundle create pcbroute.bundle HEAD

2. For the long mode only, pack the 43 benchmark boards. `CORPUS` is the folder that holds `manifest.json`:

       python scripts/amd_session.py --pack-boards CORPUS boards.tar.gz

3. Create the machine: one MI300X, an Ubuntu 24.04 image with ROCm and Docker, your ssh key. Note its address.
4. Copy the files. Replace `MACHINE` with the address:

       scp pcbroute.bundle root@MACHINE:
       scp boards.tar.gz root@MACHINE:          # long mode only

5. Unpack them on the machine:

       ssh root@MACHINE
       git clone pcbroute.bundle routed && cd routed
       tar xzf ../boards.tar.gz                 # long mode only

6. Run one command. Start with `short`. Use `long` only after you read the summary of `short`:

       bash scripts/amd_run.sh short

   The session goes on when the ssh connection drops. The same command shows it again. After a failure, the same
   command runs only the steps that did not pass.
7. On your computer, copy the results back:

       scp "root@MACHINE:routed/amd-results/amd-*.tar.gz" .

8. Open the tar file and read `summary.md`. Make sure that the file is complete.
9. **Destroy the machine** in the control panel of the provider. Check that it is gone from the list.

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
| `graphs`, `route-si-graphs` | Graph capture. Last, because it can hang | 2 min | 5 min each |

The expected times are estimates. They come from CPU runs of the script and from the Nvidia test box. The whole short
session stops at 45 minutes, and the long session at 10 hours (`--minutes` changes this). The long mode adds the 43
benchmark boards with 300 seconds of search each. The Nvidia test box needs 2 hours for one round. The long mode does up
to three rounds.

To see all steps, run `python scripts/amd_session.py short --list`. To try the script without a GPU, add `--device cpu`.

## What the code does on AMD

| Part | On AMD | Proof so far |
|---|---|---|
| Default device | `cuda` (PyTorch's name for the AMD GPU) | Test with a mocked PyTorch |
| Rust core (`rust/pcbroute-core`) | Never loaded, with no warning. It is CUDA only | Test with a mocked PyTorch |
| Search kernels (`router/sweep.py`) | Triton. If they do not start: a warning, then the slow plain relaxation | All kernels compile for gfx942, gfx1100 and gfx1201 on a computer without an AMD GPU |
| Graph capture (`GRAPHS` in `router/grid.py`) | Off. `PCBROUTE_GRAPHS=1` turns it on, `0` turns it off on any GPU | Test of the switch only |
| `pcbroute doctor`, `pcbroute check-env` | Name the card, its architecture, the ROCm version and the search path | Test with a mocked PyTorch |
| `scripts/setup_env.sh` | Installs the ROCm wheel for a supported card. Keeps the PyTorch of a ROCm image. No CuPy | Dry run with a mocked card |
| `pcbroute/bench/pod_run.sh` | Records the AMD card and does not install the Rust core | Syntax check only |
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
- **Stream handles:** `cuda_stream` goes only to the Rust core, which does not load on AMD.
- **Atomics:** the kernels use one integer maximum on a flag. It compiles to a hardware atomic on gfx942 and gfx1201, and to a
  compare-and-swap loop on gfx1100.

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

`scripts/setup_env.sh` installs PyTorch 2.15 for ROCm 10.0 on a machine without a ROCm image. Set `PCBROUTE_ROCM_INDEX` to use
another package index.

## Risks, the most likely first

Each risk names the step that shows it.

| # | Risk | Step that shows it | What to do |
|---|---|---|---|
| 1 | Set-up: the container, the KiCad package source or a library does not install | First start; `versions` | Read `amd-results/apt.log`. Without KiCad the kernels are still tested |
| 2 | Routing is slower than on Nvidia: there is no Rust core, and Python starts each round | `route-...`; round time in `kernels` | Record it. Then decide on graphs or a HIP core |
| 3 | MIOpen compiles a kernel for each new window size, so boards with differential pairs lose time (`route._near_partner`) | `conv` | If it is slow, replace that `conv2d`, or turn MIOpen off for it |
| 4 | Graph capture of Triton kernels fails, hangs or gives wrong distances | `graphs`, `route-si-graphs` | Keep it off on AMD |
| 5 | Triton does not start: it finds no C compiler, or two different HIP libraries | `gpu`, `smoke` | Read the warning in `log.txt` |
| 6 | Results differ between runs of one board | `route-si-1` and `-2`; repeats in the long mode | Compare the `kernels` step. A board that uses its whole time budget can differ |
| 7 | Memory: the router has no recovery from an out-of-memory error. This matters for Radeon cards with 8 GB, not for the MI300X | Peak memory in the board table | Compare the peak with 8 GB before a Radeon test |
| 8 | The change flag is lost on cards with 64 threads in a wavefront (see above) | `kernels`: "lost flags" | The value for `used` must be 0 |
| 9 | A PyTorch operation gives wrong values, as on some Intel GPUs | `ops` | Add a work-around like `router/xpu_compat.py` |
| 10 | Compiled kernels give other bits than the CPU | `kernels` | Compare the first case that differs |

A Radeon card needs its own test. It has 32 threads in a wavefront and another compiler target. Cards outside
the list in `scripts/setup_env.sh` get no ROCm build. The variable `HSA_OVERRIDE_GFX_VERSION` can make some of them start, but that
is unofficial and can give wrong results.

## Later: a HIP build of the Rust core

Do not start this before the Triton path works on AMD and its speed is known. The core uses the CUDA driver interface and
compiles `kernels.cu` for Nvidia at run time. A HIP build needs these parts:

1. HIP calls in place of the CUDA driver calls, loaded from `libamdhip64.so` at run time.
2. HIPRTC in place of NVRTC, with `-ffp-contract=off`.
3. A Cargo feature that selects the backend.
4. A check of `kernels.cu` for 64 threads in a wavefront. The transpose tile (32 x 33) does not depend on it.
