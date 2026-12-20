# Third-party material

Status: draft, 2026-12-11. The owner must check the rows marked "unknown" before the repository goes public.

pcbroute is GPL-3.0-or-later (see [LICENSE](LICENSE)). This file lists everything in the repository that comes from
someone else, and everything that the tools download at run time.

## In the repository

| Item | Path | Source | Licence | Use | Redistribution OK |
|------|------|--------|---------|-----|-------------------|
| KiCad demo "ecc83" (KiCad 9 file) | `tests/fixtures/ecc83/` | [KiCad demos](https://gitlab.com/kicad/code/kicad/-/tree/master/demos/ecc83) | Unknown: the demo folder has no licence file. KiCad's source tree is GPL-3.0-or-later | Test fixture, benchmark board | Unknown (probably yes under GPL-3.0-or-later, not stated) |
| Same board, saved by KiCad 10 | `tests/fixtures/ecc83_k10/` | Same as above, re-saved with KiCad 10.0.6 | Same as above | Test fixture | Unknown |
| KiCad demo "pic_programmer" | `tests/fixtures/pic_programmer/` | [KiCad demos](https://gitlab.com/kicad/code/kicad/-/tree/master/demos/pic_programmer) | Same as ecc83 | Test fixture, benchmark board | Unknown |
| KiCad demo "multichannel" (unrouted PCB) | `tests/fixtures/multichannel/` | [KiCad demos](https://gitlab.com/kicad/code/kicad/-/tree/master/demos/multichannel) | Same as ecc83 | Test fixture | Unknown |
| SI test board | `tests/fixtures/si/` | Made for this project (`make_si_board.py`) | GPL-3.0-or-later | Test fixture | Yes |
| Clearance test board | `tests/fixtures/clearance/` | Made for this project (generator "pcbroute") | GPL-3.0-or-later | Test fixture | Yes |
| Patch for the PCBWorld engine | `third_party/patches/pcbworld-engine-0001-router-rules.patch` | Our change to `kicad-patches/rl/pns_rl_router.cpp` of [PCBWorld-Engine](https://github.com/LGAI-Research/PCBWorld-Engine) | The patch is a derivative of GPL-3.0 code, so it is GPL-3.0 | Applied to the engine at set-up | Yes, under GPL-3.0 |
| SES to kicad_pcb converter | `pcbroute/bench/ses_to_kicadpcb.py` | Vendored from [PCBWorld](https://github.com/LGAI-Research/PCBWorld) (`methods/baselines/rule_based/_converters/`) | BSD-3-Clause, Copyright (c) 2026 LG Management Development Institute Co., Ltd. (LG AI Research); full text below | Benchmark helper | Yes, keep the notice and the text below |
| Benchmark split lists | `pcbroute/bench/splits/d2a.json`, `d3.json` | [PCBWorld](https://github.com/LGAI-Research/PCBWorld) | BSD-3-Clause (as above) | Board ids for the benchmark | Yes, keep the notice and the text below |
| Impedance calculation | `pcbroute/constraints/impedance.py` | Own code: a field solution from first principles, and the published IPC-2141 formulas. See [the design note](docs/design/IMPEDANCE_SOURCES.md) | Project licence | Track impedance and width | Yes |
| Line-sweep shortest paths | `sweep_reference.py` | Own code (no source named in the file) | GPL-3.0-or-later | Reference and exactness test | Yes |
| Held-out board list | `pcbroute/bench/heldout.txt` | Names only, see the table "Benchmark corpus" | n/a (names) | Benchmark selection | Yes |
| UI screenshots | `docs/images/*.png` | Made for this project. They show the pcbroute UI and a placeholder board area. They show a KiCad demo file name (`ecc83-pp`) | GPL-3.0-or-later | Documentation | Yes |
| OpenESC dual_smd example scripts | `examples/openesc_dual_smd/` | Own scripts. They read the board from the OpenESC repository, which is not included | Scripts: GPL-3.0-or-later. The OpenESC board: unknown | Developer example | Scripts yes. Board: do not add it |
| Benchmark suite files | `examples/bench/*.yaml` | Own files. They name KiCad demo boards through `${KICAD_DEMOS}` and do not contain board data | GPL-3.0-or-later | Benchmark | Yes |
| Rust crate `pcbroute-core` | `rust/pcbroute-core/` | Own code. Its `Cargo.toml` says `license = "MIT"` | MIT in Cargo.toml (does not match the project: see the open points) | Compiled core | Yes, once the licence is settled |

## Downloaded at set-up or run time (not in the repository)

| Item | Where it is used | Source | Licence | Note |
|------|------------------|--------|---------|------|
| PCBWorld-Engine (KiCad router code) | `scripts/setup_env.sh` builds it | [LGAI-Research/PCBWorld-Engine](https://github.com/LGAI-Research/PCBWorld-Engine) | GPL-3.0 | The optional engine. It links KiCad, so a binary of it is GPL-3.0 |
| KiCad (kicad-cli, libraries) | Engine build, DRC, `docker/pod/Dockerfile` | [KiCad](https://www.kicad.org) | GPL-3.0-or-later, with some third-party parts under other licences | Installed from the KiCad PPA, not copied |
| PCBWorld scripts | `scripts/prepare_data.sh` | [LGAI-Research/PCBWorld](https://github.com/LGAI-Research/PCBWorld) | BSD-3-Clause | Pinned commit |
| PCBench boards | `scripts/prepare_data.sh` | [PCBench/PCBench](https://github.com/PCBench/PCBench) | Repository licence MIT. Each board has its own source: unknown | Not redistributed. Do not publish board files from it |
| Freerouting 2.1.0 | `scripts/prepare_data.sh`, `pcbroute/bench/freerouting_runner.py` | [freerouting/freerouting](https://github.com/freerouting/freerouting) | GPL-3.0 | Run as a separate program (baseline only) |
| askiff | `pyproject.toml`, setup scripts | [antmicro/askiff](https://github.com/antmicro/askiff) | Apache-2.0 | Compatible with GPL-3.0 |
| numpy, scipy, torch | `pyproject.toml`, setup scripts | PyPI | BSD-3-Clause | Compatible |
| pyyaml, jsonschema | `pyproject.toml` | PyPI | MIT | Compatible |
| matplotlib | Setup scripts, plots | PyPI | Matplotlib licence (PSF-style) | Compatible |
| numba (optional) | `pyproject.toml` extra `fast` | PyPI | BSD-2-Clause | Compatible |
| cupy (optional) | `scripts/setup_env.sh` | PyPI | MIT | Compatible. The CUDA runtime is NVIDIA's own licence and is not redistributed here |
| pyo3, cudarc | `rust/pcbroute-core/Cargo.toml` | crates.io | MIT or Apache-2.0 | Compatible |

Licences of the Python and Rust packages come from the maintainers' published licence fields as the author knew them
on 2026-12-11. They were not re-checked package by package. Run `pip-licenses` and `cargo license` before a release.

## Benchmark corpus (not in the repository)

The benchmark reads public KiCad designs from `.work/corpus`. The designs are not committed. Only their names appear
in `pcbroute/bench/heldout.txt`. The licences come from each design's `SOURCE.json` (a guess from its licence file).
Cite these designs when you publish results. Do not publish their board files without their licence terms.

| Design | Source | Licence |
|--------|--------|---------|
| antmicro-poe-usbc-pd | https://github.com/antmicro/poe-usb-c-pd-converter | Apache-2.0 |
| antmicro-sodimm-ddr5-tester | https://github.com/antmicro/sodimm-ddr5-tester | Apache-2.0 |
| anyshake-explorer | https://github.com/anyshake/explorer | AGPL-3.0 |
| axxsolder | https://github.com/AxxAxx/AxxSolder | GPL-3.0 |
| corne-cherry-hotswap | https://github.com/foostan/crkbd | CC-BY-4.0 and MIT |
| cynthion | https://github.com/greatscottgadgets/cynthion-hardware | CERN-OHL-P-2.0 |
| glasgow-revc3 | https://github.com/GlasgowEmbedded/glasgow | 0BSD and Apache-2.0 |
| libresolar-uext-esp32-c3 | https://github.com/LibreSolar/uext-esp32-c3 | CERN-OHL-W-2.0 |
| librevna | https://github.com/jankae/LibreVNA | GPL-3.0 |
| machdyne-blaustahl | https://github.com/machdyne/blaustahl | Unknown (licence file not recognised) |
| machdyne-kolsch | https://github.com/machdyne/kolsch | CERN-OHL-P-2.0 |
| machdyne-sechzig-mx2 | https://github.com/machdyne/sechzig | CERN-OHL-P-2.0 |
| moteus-x1 | https://github.com/mjbots/moteus | Apache-2.0 |
| olimex-gatemate-a1-evb | https://github.com/OLIMEX/GateMateA1-EVB | GPL-3.0 |
| olimex-rp2350-pico2-xxl | https://github.com/OLIMEX/RP2350-PICO2-XXL | GPL-3.0 |
| opentendo-motherboard | https://github.com/Redherring32/OpenTendo | TAPR-OHL-1.0 |
| piantor-left | https://github.com/beekeeb/piantor | GPL-3.0 |
| rootthecause-dcdc | https://github.com/Rootthecause/DCDC | CERN-OHL-W-2.0 |
| sparkfun-hstx-dvi | https://github.com/sparkfun/SparkFun_HSTX_to_DVI_Breakout | MIT |
| sparkfun-ideal-diode | https://github.com/sparkfun/SparkFun_Ideal_Diode_Breakout | MIT |
| starlighteye | https://github.com/will127534/StarlightEye | MIT |
| stm32-quadcopter | https://github.com/I-M-Robotics-Lab/STM32-Quadcopter | GPL-3.0 |
| tesla-m3du-logic | https://github.com/damienmaguire/Tesla-Model-3-Drive-Unit | GPL-3.0 |
| torvalds-1590a-compressor | https://github.com/torvalds/1590A | LGPL (version not recorded) |
| twistedfields-driver-module | https://github.com/Twisted-Fields/rp2040-motor-controller | CERN-OHL-S-2.0 |

Other designs named in the documents or in older reports: aioc ([skuep/AIOC](https://github.com/skuep/AIOC), MIT),
adsbee ([PantsForBirds/adsbee](https://github.com/PantsForBirds/adsbee), GPL-3.0), otter-iron
([Jana-Marie/Otter-Iron](https://github.com/Jana-Marie/Otter-Iron), GPL-3.0) and sparkfun-veml7700
([SparkFun](https://github.com/sparkfun/SparkFun_Ambient_Light_Sensor-VEML7700), MIT). The licence of OpenESC is not
recorded.

## Open points

- The KiCad demo boards (`ecc83`, `pic_programmer`, `multichannel`) carry no licence file. See the report of the
  licence check. Ask the KiCad project, or replace the boards with boards that have a stated licence.
- `rust/pcbroute-core/Cargo.toml` says MIT. The project says GPL-3.0-or-later. Set `license = "GPL-3.0-or-later"`
  unless the owner wants the crate to be MIT on purpose.
- `ses_to_kicadpcb.py` carries only the BSD-3-Clause copyright line. The full text below must travel with it.

## Dependency licences

Checked on 2026-12-11 with `pip-licenses` (Python, in the project's environment) and the crates.io record of each
crate in `rust/pcbroute-core/Cargo.lock`. All are compatible with GPL-3.0-or-later.

| Dependency | Licence | Use |
|---|---|---|
| numpy, scipy, networkx, numba | BSD-3-Clause family | Runtime |
| PyYAML, jsonschema, pytest | MIT | Runtime, tests |
| askiff | Apache-2.0 | Runtime |
| torch (CUDA, XPU or CPU build) | Apache-2.0, BSD and MIT components | GPU router |
| matplotlib | Matplotlib licence (PSF-based) | Optional plots |
| 18 Rust crates (pyo3, cudarc and their dependencies) | MIT or Apache-2.0, plus ISC (libloading) and Unicode-3.0 (unicode-ident) | Optional compiled core |

The Intel XPU build of torch installs Intel runtime packages (oneMKL, oneCCL, DPC++ runtime, TBB and others) under
Intel's own licences, which are not open source. The repository does not contain them. pip installs them on the
user's machine. If you publish a container image or an environment with them inside, the Intel terms apply to
that image.

Other packages in the development environment are not project dependencies and are not shipped: `mutagen`
(GPL-2.0-or-later) and `tqdm` (MPL-2.0 and MIT).

## BSD-3-Clause text (PCBWorld)

```
BSD 3-Clause License

Copyright (c) 2026, LG Management Development Institute Co., Ltd. (LG AI Research)
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this
   list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.

3. Neither the name of the copyright holder nor the names of its
   contributors may be used to endorse or promote products derived from
   this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```
