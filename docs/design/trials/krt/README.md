# Sealed comparison with KiCadRoutingTools

**Stopped after the first order on 2026-12-23. The [results](RESULTS.md) say where KRT is better, why, and what we can take.**

Protocol, written on 2026-12-23 before the first counted run. It fixes the boards, the settings, the judge and the
conclusions. Results go into a separate section or file later. Do not change the rules below after the first result: add a dated note.

- **KRT** is [KiCadRoutingTools](https://github.com/drandyhaas/KiCadRoutingTools) (MIT licence), commit
  `d16e4e5d8f86fb740b46997ff8afe8e6cf770cec`. Its Rust core is built from source.
- **Copperway** is commit `4b9da303` of the branch `integrate-2026-12-21`, with the Rust core.
- The machine is a laptop with an RTX 3070 Ti (8 GB), an i7-12800HX and 13 GB of memory for WSL2 (Ubuntu 26.04).
- KiCad is 10.0.9 for Linux, from the official container image, unpacked into a folder. Both tools and the judge use it.

## The seal

Code of KRT runs only through [`seal.sh`](seal.sh), also the build. The seal gives it:

- no network, and no sockets to the Windows host (`AF_VSOCK`), which a network namespace alone does not stop;
- an empty `/home`, `/mnt` and `/run`, a read-only system, a read-only input folder and one output folder;
- its own process list, a fixed environment, no privileges, and a filter for system calls;
- a private, empty list of program types, so that the kernel does not hand a Windows program to WSL;
- limits on memory (4 GB), processes (200), time, and the size of a file. A watcher stops a run whose output passes 6 GB. The
  watcher looks every 3 seconds, so a run can pass that limit for a moment.

[`probe.py`](probe.py) tries each way out from inside, and [`limits.sh`](limits.sh) tests the limits. Both ran before any code of
KRT, and all ways were closed. The seal relies on the Linux kernel: it is not a virtual machine of its own.

The parts came in a step that runs no code of KRT: a clone, binary Python packages with recorded hashes, and the Rust packages of
its lock file. The build ran in the seal, offline.

## The input

[`prep.py`](prep.py) makes one input for all arms from the designer's project:

1. Remove the tracks, arcs, vias, teardrops, tuning patterns and groups. This includes the stitching vias.
2. Keep the placement, the outline, the pours and the keep-outs.
3. Let KiCad 10.0.9 fill the pours again and save the board.
4. Put the original `.kicad_pro` and `.kicad_dru` next to it. No schematic goes along.

All 14 boards have a project file. So no board needs a substitute for missing rules.

**Orders.** Neither tool has a seed for the routing of a placed board. A second input has the same content, but the footprints
are in another order in the file. A router should not care, but the result of a dense board moves
([why one run is not evidence](../../ROUTER_VARIATION.md#one-run-is-not-evidence)). Each arm runs on both orders. If a tool sorts its input, the
two results are equal, and the spread is then not measured for it.

## The boards

| Group | Boards |
|---|---|
| Fresh: we find no sign that either tool was tuned on them | `loadshed`, `atmos-sense`, `sparkfun-gnss-zed-x20p`, `racer`, `tinygo-keyboard-sgh60`, `arduinonmr-arduino-nmr-5-2`, `falera`, `espuino` |
| Seen: in the collections of both tools | `bitaxe-ultra`, `starlighteye`, `ottercast-audio-v2`, `cynthion`, `zynq-som-pinguz`, `cm4-baseboard` |

The fresh boards follow from a rule, not from a result. From our [corpus table](../../corpus_sets/corpus_table.csv), take the
boards that are eligible, have a project file, are in no used list, are not named in our repository and are not in our held-out
part. Leave out boards whose repository, folder or file name occurs in KRT's files, and boards with a sister board in our held-out part. Take the
eight with the most connections. Our held-out part stays unused.

This rule gives small and medium boards (189 to 360 connections) without ball grid arrays. The hard boards are all in the group
"seen". Report the two groups apart.

## The arms

| Arm | Command | Why |
|---|---|---|
| `krt-default` | `autoroute.py IN OUT` | The way that its README recommends for a whole board without an agent. It starts at the standard fab sizes, can go down to the fab minimum, and writes the lowered rules into the project. It may move some parts (capacitors near a fan-out, fine-pitch parts onto the grid). |
| `krt-project` | `autoroute.py IN OUT --board-rules --keep-placement` | Its own options for "route to the board's own rules" and "move no part". This is the same task as ours. |
| `copperway` | `copperway auto IN -o OUT --budget T` | The command that our guide recommends, with its default settings. |

No option is tuned for a board. KRT's other recommended way uses an AI agent and is not part of this test. KRT says that a
missing KiCad is not a supported mode, so the seal contains KiCad with its Python module.

## Time

The time limit is equal for both tools: **1800 seconds** (the default budget of `copperway auto`), and 300 seconds as a second
reading. Copperway runs once for each limit. Its budget covers the search, and its set-up and checks can go past it. So for each board the
limit of KRT is the real time of Copperway where that is longer.

KRT has no time option. The queue takes the board that its chain held at the limit: the last finished and kept step.
KRT's other steps are then not counted. For the first order, KRT may go on up to 3 hours. That result has its own column, and it
only shows what more time gives.

The loads differ. Copperway uses the GPU and runs alone. KRT uses the processor and runs three boards at once on 24 threads, so its
times are a little longer than alone. If KRT dies early, the queue runs it once more, alone, with 11 GB.

## The judge

[`judge.py`](judge.py) does the same for each result. First it checks that the file is a plain board of a sane size.

1. **KiCad's check with the original project rules**, with the pours filled again. This is the main table. It counts the errors on tracks and
   vias, and the errors that the input did not have ("routing errors").
2. **KiCad's check with the rules that the tool wrote.** This is the second table.
3. **Open connections**, by our own count ([`count.py`](count.py)): for each net, the number of separate groups of pads, minus one.
   KiCad stops its list at 499, this count does not. On the 14 finished boards of the designers it finds the same
   number as KiCad.
4. Nets that are complete, vias, track length, the smallest track, via and drill, and the parts that moved.

KiCad's check does not test the track width of a net class, only the smallest width of the board. Both tools can go below the class width.
The smallest track in the results shows it.

A run without a board counts with the open connections of the input. A KRT chain that places its board in a shifted frame can give a
shifted board at a time limit. All old errors then look new, so for such a board use only the errors on copper.

## What we conclude from which result

A board is **finished** if it has no open connection and no routing error at the original rules. **Faults** are the open connections plus
the routing errors at the original rules. For each board, an arm wins if both of its orders have fewer faults than both orders of
the other arm. Otherwise the board is a draw.

The main comparison is `krt-project` against `copperway` at 1800 seconds.

| Result | Conclusion |
|---|---|
| One tool wins at least 5 more boards than the other, and finishes at least as many | That tool is clearly better on this set. If it is KRT, we say so in our documents. We then study which of its steps gives the gain. We do not tune Copperway on these boards and run again to turn the result round. |
| The difference is 2 to 4 boards | A sign, not a proof. Name the boards and the type of board. |
| The difference is 0 or 1 | No difference shown. |
| The two groups disagree | Report both, and trust the fresh group more for small boards. It says nothing about ball grid arrays. |
| `krt-default` finishes boards that no arm finishes at the project's rules | Lower rules give the gain, not the search. An option for lower rules is then worth a study for Copperway. This is not a win of the algorithm. |
| KRT gets much better between 1800 seconds and 3 hours | KRT needs more time. It does not change the main result. |
| KRT fails on boards for a technical reason of the seal | Leave those boards out for both tools, and list them. |

Vias, length and time are reported, but they do not decide. Do not compare the length of boards that are not complete.
No claim about the best tool in general follows from 14 boards.

## Limits of this test

- We tried the whole chain on one small board of our own, `usbc_uart`, before we fixed this text. It is not counted. There,
  Copperway finished the board, `krt-project` left 1 connection open, and `krt-default` was complete with errors at the project's rules.
- We chose the boards from our own collection, and we wrote the judge. Both are in this folder for others to check.
- Two orders show only a large difference for a dense board.
- KRT's strength may be the use with an agent or in the KiCad window. We test neither.
- The removal of stitching vias and teardrops makes the task a little different from the designer's.

## Files

`runq.py` is the queue and can start again after a stop. `summary.py` prints the tables so far. `stop.sh` stops it. `ours.sh` starts Copperway without the network and without the Windows
drive. `kicad-cli` starts KiCad from its folder. `build_krt.sh` is the build in the seal. All use the folder `~/krt_test`.
