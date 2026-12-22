# Package check: what must not ship

Status: draft, 2026-12-22. We checked the 326 files that git tracks, at the head of `integrate-2026-12-21`. A release ZIP
file made with `git archive` holds only these files. It holds no `.git` folder and no history. A GitHub "Download ZIP" of
a branch holds the same files.

Method: searches of the tracked files for paths, names, addresses, keys and large files, then a read of each hit. This is
not a legal review.

## Result

| Check | Result |
|---|---|
| Personal paths (`C:\Users\<name>`, `/home/<name>`) | None. All paths in the text are examples (`C:\Users\you`, `/home/u`) |
| E-mail addresses | None in the files. The git history holds one GitHub "noreply" address as the author. It is in the commit data, not in the files |
| Names | The licensor name and the GitHub name appear in `LICENSE`, `README.md`, `docs/INSTALL.md` and two design notes (links to the repository). This is intended. `docs/design/LEGACY_AND_RULES.md` says that the history has two author names |
| Addresses of the home network | None (no private IP addresses, no host names) |
| Keys, passwords, tokens | None. `.github/workflows/pod-image.yml` uses `secrets.GITHUB_TOKEN`, which GitHub gives each run. `docker/pod/Dockerfile` and `pcbroute/bench/pod_run.sh` mention ssh in general terms |
| Machine names | The nickname of the GPU test box ("RAZER", with its GPU and memory) appears in 4 design notes: `BENCHMARK_2026-12-21.md`, `CONFIRM_2026-12-21.md`, `CORPUS_COVERAGE.md`, `DENSE_BOARD_SPEED.md`. It is harmless. Replace it with "the GPU test laptop" if you prefer |
| Private notes | `CLAUDE.md` (notes for AI agents) and `docs/history/` (reports of earlier work) are in the repository. They hold no secrets. They are internal, so the owner decides whether they ship. To leave them out, add `export-ignore` lines to `.gitattributes` |
| Large files | The largest file is 2.0 MB (`tests/fixtures/multichannel/multichannel_mixer-unrouted.kicad_pcb`). The working tree is 24 MB. No binary other than three PNG screenshots in `docs/images/` |
| Licence text | `LICENSE` is the PolyForm Shield License 1.0.0. We compared it with the text in the PolyForm repository (tag `1.0.0`, file `PolyForm-Shield-1.0.0.md`): identical, character for character. The `Required Notice:` line comes first, as the licence asks. `pyproject.toml` names it (`LicenseRef-PolyForm-Shield-1.0.0`) and lists `LICENSE` and `THIRD_PARTY.md` as licence files |
| `THIRD_PARTY.md` | Now right for what ships, with two changes on 2026-12-22: the licence note for `multichannel`, and rows for the conda-forge packages that the Windows setup downloads (Intel MKL under the Intel Simplified Software License, the Microsoft runtime, micromamba). The Python and Rust licence list is from 2026-12-11. Run `pip-licenses` and `cargo license` before the release (the Windows setup installed 35 Python packages on 2026-12-22. Their licence fields are permissive: BSD, MIT, Apache, PSF. `kiwisolver`, `scipy`, `cycler` and `matplotlib` give a long text and not an identifier, but they are known BSD or PSF-style licences) |

## Boards without a clear licence

These boards are in `tests/fixtures/` and ship in the ZIP file.

| Board | Folder | Used by | Licence |
|---|---|---|---|
| KiCad demo ecc83 (KiCad 9 file) | `tests/fixtures/ecc83/` | Tests, benchmark | None stated |
| KiCad demo ecc83, saved by KiCad 10 | `tests/fixtures/ecc83_k10/` | Tests, `pcbroute check-env` | None stated |
| KiCad demo pic_programmer | `tests/fixtures/pic_programmer/` | Tests, `pcbroute check-env` | None stated |
| KiCad demo multichannel (unrouted) | `tests/fixtures/multichannel/` | Tests | None stated for the board. The footprints inside it carry a CC-BY-SA 4.0 note from the footprint libraries |

The KiCad source tree is GPL-3.0-or-later, and these demos probably fall under it, but no file says so.

Boards with a clear status: `tests/fixtures/si/` and `tests/fixtures/clearance/` (made for this project, under the
project licence). `examples/openesc_dual_smd/` holds scripts only. The OpenESC board is not in the repository, and its
licence is not recorded.

**Options for the owner:**

1. Remove the four demo folders from the release with `export-ignore` in `.gitattributes`. Two things then need work:
   `pcbroute check-env` uses `ecc83_k10` and `pic_programmer` (`pcbroute/check_env.py`), and 7 test files use the
   demo boards. Point `check-env` at `si`, and let those tests skip when the board is missing.
2. Ask the KiCad project for the licence of the demos, and note the answer in `THIRD_PARTY.md`.
3. Ship them as they are, and accept the risk. The boards are test data, not code, and the KiCad project publishes them.

We recommend option 1 or 2 before the release. This is not legal advice.

## Other things to decide

- **Repository address.** `README.md`, `docs/INSTALL.md` and `docs/release/QUICK_START.md` link to
  `github.com/twigley/routed` and to `main.zip`. A reader can use these links only after the owner publishes the
  repository. Change them to the link of the tagged release.
- **The test boards in a ZIP.** The ZIP holds `tests/` (3.8 MB). The quick start uses `tests/fixtures/si/`. If you move
  the sample, change the quick start and the clean-PC test.
- **History.** If you publish the whole git history, it holds the removed KiCad-derived patch, the GPL versions and
  about 420 commits with the author names above. Commit `938b28b` is the last one with the KiCad-derived code.
  The licence of that code is GPL-3.0. Decide whether to publish history or only a clean tree.
