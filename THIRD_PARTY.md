# Third-party material

Status: draft, 2026-12-22 (checked again for the first release). The owner must still settle the rows marked "unknown".

Copperway is under the [PolyForm Shield License 1.0.0](LICENSE). That licence covers only our own work. It does not
cover the material below that has another licence. This file lists everything in the repository that comes from
someone else, and everything that the tools download at run time.

## In the repository

| Item | Path | Source | Licence | Use | Redistribution OK |
|------|------|--------|---------|-----|-------------------|
| KiCad demo "ecc83" (KiCad 9 file) | `tests/fixtures/ecc83/` | [KiCad demos](https://gitlab.com/kicad/code/kicad/-/tree/master/demos/ecc83) | CC BY-SA 4.0. KiCad's [`LICENSE.README`](https://gitlab.com/kicad/code/kicad/-/blob/10.0.8/LICENSE.README) names it for "All the demo files provided in demos/*" (read on 2026-12-22) | Test fixture, benchmark board | Yes, with attribution (see [Notices](#notices-for-the-kicad-demo-boards)). A changed board stays under CC BY-SA 4.0 |
| Same board, saved by KiCad 10 | `tests/fixtures/ecc83_k10/` | Same as above, re-saved with KiCad 10.0.6 | CC BY-SA 4.0, as above | Test fixture | Yes, as above |
| KiCad demo "pic_programmer" | `tests/fixtures/pic_programmer/` | [KiCad demos](https://gitlab.com/kicad/code/kicad/-/tree/master/demos/pic_programmer) | CC BY-SA 4.0, as above | Test fixture, benchmark board | Yes, as above |
| KiCad demo "multichannel" (unrouted PCB) | `tests/fixtures/multichannel/` | [KiCad demos](https://gitlab.com/kicad/code/kicad/-/tree/master/demos/multichannel) | CC BY-SA 4.0, as above | Test fixture | Yes, as above |
| SI test board (the sample of the quick start) | `tests/fixtures/si/` | Made for this project (`make_si_board.py`) | As Copperway | Test fixture | As Copperway |
| Clearance test board | `tests/fixtures/clearance/` | Made for this project (generator "copperway") | As Copperway | Test fixture | As Copperway |
| Impedance calculation | `copperway/constraints/impedance.py` | Own code: a field solution from first principles, and the published IPC-2141 formulas. See [the design note](docs/design/IMPEDANCE_SOURCES.md) | As Copperway | Track impedance and width | As Copperway |
| Held-out board list | `copperway/bench/heldout.txt` | Names only, see the table "Benchmark corpus" | n/a (names) | Benchmark selection | Yes |
| UI screenshots | `docs/images/*.png` | Made for this project. They show the Copperway UI and a placeholder board area. They show a KiCad demo file name (`ecc83-pp`) | As Copperway | Documentation | As Copperway |
| OpenESC dual_smd example scripts | `examples/openesc_dual_smd/` | Own scripts. They read the board from the OpenESC repository, which is not included | Scripts: As Copperway. The OpenESC board: unknown | Developer example | Scripts as Copperway. Board: do not add it |
| Benchmark suite files | `examples/bench/*.yaml` | Own files. They name KiCad demo boards through `${KICAD_DEMOS}` and do not contain board data | As Copperway | Benchmark | As Copperway |
| Example boards | `examples/boards/*/` | Made for this project (`make_board.py` in each folder, `examples/boards/tools/kgen.py`). The circuits and layouts are our own. Each schematic and board file holds copies of symbols and footprints from the KiCad standard libraries (see the next row) | The designs: as Copperway. See the note in `examples/boards/README.md` | Examples for users, test boards | As Copperway |
| KiCad library symbols and footprints, embedded in the example boards | `examples/boards/*/*.kicad_sch`, `*.kicad_pcb` | [KiCad libraries](https://www.kicad.org/libraries/license/) of KiCad 10.0.6 | CC-BY-SA 4.0 with the KiCad exception: the copyright holder waives article 3 of the licence for electronic designs that use the libraries and for files generated from them. The licence page says that KiCad does not want to force users to attribute the libraries in a design (read 2026-12-22) | Part data inside the example designs | Yes, as part of a design. Do not ship the parts as a library collection: a collection must keep CC-BY-SA 4.0, its attribution and its licence files |
| Rust crate `pcbroute-core` | `rust/pcbroute-core/` | Own code | As Copperway | Compiled core | As Copperway |

## Downloaded at set-up or run time (not in the repository)

| Item | Where it is used | Source | Licence | Note |
|------|------------------|--------|---------|------|
| KiCad (kicad-cli, libraries) | DRC, import, `docker/pod/Dockerfile` | [KiCad](https://www.kicad.org) | GPL-3.0-or-later, with some third-party parts under other licences | Installed from the KiCad PPA, not copied |
| askiff | `pyproject.toml`, setup scripts | [antmicro/askiff](https://github.com/antmicro/askiff) | Apache-2.0 | Permissive. Keep the notice |
| numpy, scipy, torch | `pyproject.toml`, setup scripts | PyPI | BSD-3-Clause | Permissive |
| pyyaml | `pyproject.toml` | PyPI | MIT | Permissive |
| matplotlib | Setup scripts, plots | PyPI | Matplotlib licence (PSF-style) | Permissive |
| numba (optional) | `pyproject.toml` extra `fast` | PyPI | BSD-2-Clause | Permissive |
| Intel oneMKL (`mkl`), oneTBB (`tbb`), `tcm`, `libhwloc` | `scripts/env-lite.yml` (numpy and scipy of conda-forge on Windows) | conda-forge | `mkl`: Intel Simplified Software License (Oct 2022), a proprietary binary licence. `tbb`: Apache-2.0. `libhwloc`: BSD-3-Clause | The setup downloads them to the user's PC (checked 2026-12-22). Copperway does not redistribute them. If you publish an installer or an image with them inside, read the Intel terms |
| Microsoft Visual C++ runtime (`vc14_runtime`, `vcomp14`) and `ucrt` | `scripts/env-lite.yml` | conda-forge | Microsoft licences for redistributable runtime files | Downloaded by the setup. Not redistributed here |
| micromamba | `scripts/setup_env.ps1` | [micro.mamba.pm](https://micro.mamba.pm) | BSD-3-Clause | The setup downloads it. It runs it on the user's PC to make the environment |
| cupy (optional) | `scripts/setup_env.sh` | PyPI | MIT | Permissive. The CUDA runtime is NVIDIA's own licence and is not redistributed here |
| pyo3, cudarc, libloading | `rust/pcbroute-core/Cargo.toml` | crates.io | MIT or Apache-2.0; libloading ISC | Permissive |

Licences of the Python and Rust packages come from the maintainers' published licence fields as the author knew them
on 2026-12-11. They were not re-checked package by package. Run `pip-licenses` and `cargo license` before a release.

## Benchmark corpus (not in the repository)

The benchmark reads public KiCad designs from `.work/corpus`. The designs are not committed. Only their names appear
in `copperway/bench/heldout.txt`. The licences come from each design's `SOURCE.json` (a guess from its licence file).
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

- The KiCad demo boards are settled: CC BY-SA 4.0, with the notice below (2026-12-22).

## Dependency licences

Checked on 2026-12-11 with `pip-licenses` (Python, in the project's environment) and the crates.io record of each
crate in `rust/pcbroute-core/Cargo.lock`. None is GPL. Their terms allow use in a program
under another licence, if the notices stay.

| Dependency | Licence | Use |
|---|---|---|
| numpy, scipy, networkx, numba | BSD-3-Clause family | Runtime |
| PyYAML, pytest | MIT | Runtime, tests |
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

## Removed code from other projects

On 2026-12-22 the repository dropped all code that came from KiCad or from PCBWorld. The last version that has it is
commit `938b28b`. What that commit holds, and what left:

- The patch `third_party/patches/pcbworld-engine-0001-router-rules.patch` and its GPL-3.0 text. The patch was a
  derivative of GPL-3.0 code in PCBWorld-Engine (KiCad's router). It was the only KiCad-derived code in the repository.
- The set-up steps that built PCBWorld-Engine, and the engine client that ran it.
- `copperway/bench/ses_to_kicadpcb.py` and `copperway/bench/splits/`, copied from PCBWorld under BSD-3-Clause, and the
  script that downloaded the PCBWorld benchmark data, the PCBench boards and Freerouting 2.1.0.

The KiCad demo boards in `tests/fixtures/` are still here. Their licence is CC BY-SA 4.0, see the notice below.

## Notices for the KiCad demo boards

The boards `ecc83`, `ecc83_k10`, `pic_programmer` and `multichannel` in `tests/fixtures/` come from the folder `demos` of
[KiCad](https://gitlab.com/kicad/code/kicad), by the KiCad developers and contributors. Their licence is
[Creative Commons Attribution-ShareAlike 4.0 International](https://creativecommons.org/licenses/by-sa/4.0/). The PolyForm
Shield licence of Copperway does not apply to them.

Changes: `ecc83_k10` is `ecc83` saved again by KiCad 10. The board files of the other three are identical to those of KiCad
10.0.8 (compared on 2026-12-22). KiCad does not endorse Copperway.
