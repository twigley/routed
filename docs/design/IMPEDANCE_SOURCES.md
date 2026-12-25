# Impedance calculation: derivation, sources and accuracy

Status: design note, 2026-12-20.

`copperway/constraints/impedance.py` contains two models of the impedance of a track:

- **Simple model** (`microstrip_ipc` and the other `*_ipc` functions): the published IPC-2141 closed forms. They give
  the width for a target impedance.
- **Accurate model** (`microstrip_z0`, `microstrip_zdiff`, `stripline_z0`, `stripline_zdiff`): our own numerical field
  solution. It checks the simple model, and `copperway verify --critical-nets` uses it.

A microstrip is a track on an outer layer over one plane. A stripline is a track midway between two planes.

## Derivation in brief

1. In the quasi-static limit, a lossless line has `Z0 = 1 / (c * sqrt(C * C_air))`. `C` is its capacitance per length.
   `C_air` is the capacitance without the dielectric, and `c` is the speed of light.
2. The method of moments gives each capacitance. The surface of the rectangular track is divided into flat panels. Each
   panel has a constant charge. The panels are small near the corners, where the charge density has its peaks.
3. The potential at the centre of each panel must be 1 V. This gives a set of linear equations for the charges.
4. The planes and the dielectric have no panels. Image charges replace them.
5. For the microstrip, the reflection of a wave `exp(-k y)` from the slab on its plane is
   `R = (K - u) / (1 - K u)`, with `K = (1 - er) / (1 + er)` and `u = exp(-2 k h)`. The power series of `R` in `u` gives
   the image charges: `K` at the surface, then `-(1 - K^2) K^(n-1)` at each further depth of `2 n h`.
6. For the stripline, the images repeat with the period `2 b`. Their sum has a closed form with `cosh` and `cos`.
7. A pair in the odd mode has 0 V on its symmetry plane. One mirror track of opposite charge gives `Zodd`, and
   `Zdiff = 2 * Zodd`.

The integral of `ln(distance)` over a panel is exact for the near charges. For images at a depth of `4 h` or more, the
first two terms of its expansion are sufficient.

The module solves the equations with its own elimination and does not call BLAS (Basic Linear Algebra Subprograms). In
the Windows environment, torch and the numpy BLAS load two copies of the OpenMP runtime. The first BLAS call after
`import torch` then stops the process with "OMP: Error #15".

## Sources

Consulted for this module:

- Texas Instruments, [Transmission Line RAPIDESIGNER Operation and Applications Guide, SNLA035 (AN-905)][snla035],
  appendix A and the worked examples. It confirms the simple model for the microstrip, the stripline and the microstrip
  pair. It writes them with other constants: 4 / 0.67 = 5.97, 4 / (0.67 pi) = 1.90 and 60 / sqrt(0.475 er + 0.67).

Tried, but not read: Analog Devices tutorial MT-094. The site did not answer.

Not taken from a document that we opened: the general physics above, and the exact results used as references (conformal
maps with elliptic integrals, and the fringe capacitance of a thick stripline). These are textbook results. The tests
compare them with the numerical solution.

**One factor was corrected.** The task specified the stripline pair factor as 0.347, without a source. SNLA035 prints
`1 - 0.374 exp(-2.9 s/b)`. The module uses 0.374. It is also nearer to the field solution for w 0.15, b 0.5, t 0.0175 mm
and er 4.2 at gaps from 0.1 to 0.3 mm. No command uses the stripline pair form at present.

[snla035]: https://www.ti.com/lit/an/snla035b/snla035b.pdf

## Accuracy of the numerical solution

The deviation is for the default panels (`PANEL_GROWTH = 1.6`).

| Case | Reference | Deviation |
|---|---|---|
| Stripline, t = 0, w/b 0.05 to 10 | exact (elliptic integrals) | +0.01 to +0.02 % |
| Stripline pair, t = 0, s/b 0.05 to 2 | exact (elliptic integrals) | +0.01 to +0.04 % |
| Wide thick stripline, t/b 0.05 to 0.5 | plate capacitors plus exact fringe | +0.01 to +0.04 % |
| Microstrip in air, t = 0, w/h 0.09 to 6.3 | exact (conformal map) | +0.01 to +0.02 % |
| Microstrip, t = 0, er 4.3 to 14.9, w/h 0.1 to 5 | independent solution in the Fourier domain | +0.01 to +0.02 % |
| Pair on a dielectric, plane far away, t = 0 | exact (conformal map) | +0.02 to +0.05 % |
| Microstrip, t = 35 um, three sizes | independent finite-difference solution, finest grid | +0.05 to +0.14 % |
| Microstrip pair, t = 35 um, three sizes | independent finite-difference solution, finest grid | +0.14 to +0.29 % |

The finite-difference values were still rising by about 0.1 % at the finest grid, so part of that deviation is theirs.
That check was a one-time script and is not in the repository. The other references are in `tests/test_m1_formulas.py`.

Convergence, as the deviation from the solution with `PANEL_GROWTH = 1.08`:

| Line (mm) | 2.2 | 1.6 (default) | 1.3 | 1.15 |
|---|---|---|---|---|
| Microstrip w 0.3, h 0.2, t 0.035, er 4.3 | 0.078 % | 0.040 % | 0.016 % | 0.005 % |
| Microstrip pair w 0.1, s 0.05, h 0.1, t 0.035, er 4.3 | 0.241 % | 0.151 % | 0.067 % | 0.019 % |
| Stripline w 0.15, b 0.5, t 0.0175, er 4.2 | 0.031 % | 0.015 % | 0.005 % | 0.002 % |
| Stripline w 0.1, b 0.2, t 0.1, er 4.2 | 0.215 % | 0.165 % | 0.059 % | 0.021 % |

For a gap much smaller than the copper thickness the error grows: 0.6 % at s = 0.005 mm with t = 0.035 mm.

One new solution takes about 5 to 9 ms for a microstrip and 3 to 4 ms for a stripline on the development laptop. A
repeated solution comes from a cache and takes about 1.5 us. Very wide tracks (w/h above about 20) are slower.

## Accuracy of the simple model

This is the deviation of the IPC-2141 forms from the numerical solution, for er 4.3.

| Line | Range | Deviation |
|---|---|---|
| Microstrip, t = 0.035, h = 1.6 mm | w/h 0.15 to 1.9 | -2 to +2 % |
| Microstrip, t = 0.035, h = 0.2 mm | w/h 0.15 to 1.9 | -7 to -1 % |
| Microstrip, t = 0.035, h = 0.1 mm | w/h 0.15 to 1.9 | -14 to -6 % |
| Microstrip pair, h 0.1 to 1.6 mm | w/h 0.15 to 1.9, s/h 0.5 to 2 | -12 to +5 % |
| Stripline, t = 0.0175, b 0.3 to 1 mm | w/(b - t) 0.1 to 0.3 | -2 to 0 % |
| Stripline pair, t = 0.0175, b 0.3 to 1 mm | s/b 0.2 | +6 to +20 % |
| Stripline pair, t = 0.0175, b 0.3 to 1 mm | s/b 0.5 to 1 | -2 to +4 % |

The numerical solution is thus better for a pair also, and `verify/critical.py` uses it for both cases. The checks in
`verify/si_rules.py` keep the simple model, because the width was calculated with it.

## Known limits

- No solder mask. A mask over a microstrip lowers the real impedance.
- No frequency dependence and no loss: the solution is electrostatic, and er is one constant.
- The track is a rectangle. An etched track is a trapezoid.
- The planes are infinite and have no slots. A stripline is midway between its planes, in one dielectric.
- No coplanar copper. A pour near the track on the same layer lowers the real impedance.
- The two tracks of a pair have equal widths.

## Provenance

- The previous module was a port of KiCad code (GPL-3.0-or-later). It was deleted in commit `e4e641a` before this work
  started.
- A Claude agent wrote this module on 2026-12-20. It started from the equations in the section "Derivation in brief" and
  from the IPC-2141 forms in its task text.
- The agent did not open the previous module in any form, and did not open KiCad, Qucs or other GPL calculator source.
  It did not use a web search.
- The agent did read the callers, the tests and the project documents. They named the previous functions and their
  method (Hammerstad-Jensen), and contained no equations from them.
- The module does not use the Hammerstad-Jensen or Wheeler approximations.
- An earlier attempt by another agent was stopped before it wrote anything, because a search summary showed it KiCad
  code. None of its findings about KiCad were passed on to this work.
