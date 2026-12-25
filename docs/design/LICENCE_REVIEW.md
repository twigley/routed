# Licence review: is GPLv3 right for Copperway?

Status: design note, 2026-12-20. This is an engineering reading of the licences, not legal advice. Points that need a
lawyer carry the mark **[uncertain]**. The links to the GNU texts were not re-fetched when this note was written:
check the wording at the source before you act on it.

**Decision after this review (2026-12-20).** The owner chose the [PolyForm Shield License 1.0.0](../../LICENSE): free use
for your own boards, and no competing product or hosted service by others. The [impedance module](IMPEDANCE_SOURCES.md)
was written again without KiCad code. Versions published before the change stay GPL-3.0-or-later. The text below describes
the state before the decision. Its recommendation to stay on the GPL did not consider this aim.

**Update 2026-12-22.** The patch of the PCBWorld engine (`third_party/patches/`), the last KiCad-derived code in the
repository, is removed with the legacy router. Commit `938b28b` is the last version that has it. The
KiCad demo boards in `tests/fixtures/` are settled since 2026-12-22: KiCad's own `LICENSE.README` puts all demo files under CC BY-SA 4.0 (read on 2026-12-22), so they can stay with the notice in `THIRD_PARTY.md`.

## Answer

GPLv3 is not an insufficiency. It does not stop anyone from running Copperway or from selling the boards it routes. It
sets conditions only on people who give Copperway to others. For a hobbyist, a maker or a design office that uses the
tool, it costs nothing. It is a drawback in two cases: a company that wants to build Copperway into a closed product,
and an owner who wants to charge for a closed version.

Today, only three things force the GPL, and one of them is already optional:

1. The patch for the PCBWorld engine (`third_party/patches/`) is a change to GPL KiCad code. It must stay GPL.
2. `copperway/constraints/impedance.py` is ported from KiCad code. It is a derived work under GPL.
3. The KiCad demo boards in `tests/fixtures/` have no stated licence. They block a clean permissive release of the
   repository, not the code.

The engine process itself does not force the GPL on Copperway **[uncertain]**: Copperway starts it as a separate
program and talks to it over a socket. The owner is the only author in the git history, so the owner can change the
licence without asking anyone. We recommend that the owner stays on GPL-3.0-or-later now, fixes the small items in
section 5 and keeps the right to dual-license later.

## 1. What GPLv3-or-later means here

"Or later" means a recipient may choose GPLv3 or any later version of the GPL. The full text is the
[GNU GPL version 3](https://www.gnu.org/licenses/gpl-3.0.html). The
[GNU GPL FAQ](https://www.gnu.org/licenses/gpl-faq.html) explains the common cases. The table below gives the short
reading for Copperway.

| Who and what | Effect under GPLv3 |
|--------------|--------------------|
| A person who runs the tool | None. Running is free for any purpose. Nothing is sent back to us. |
| The boards, `.kicad_pcb` files and Gerbers that the tool outputs | Not covered. The FAQ entry "Is there some way that I can GPL the output my program generates?" says that output is not covered unless it contains parts of the program. A routed board contains no Copperway code. Gerbers come from `kicad-cli`, not from Copperway. The owner of the board owns the board. |
| A company that uses it inside the company, with or without changes | No duty to publish. Giving copies to staff of the same company is not distribution to others. The duty to give source starts when you give a copy to another legal person. **[uncertain]** for contractors and subsidiaries: ask a lawyer. |
| A company that modifies it and gives it to customers (a product, a plug-in, an installer) | The whole combined program must be offered as GPLv3 source, with the changes. The company must keep the notices and may not add other restrictions. |
| A company that ships it inside a closed product | Not allowed, if the product and Copperway form one program. A product that only starts Copperway as a separate program, and only collects its output, is a separate work **[uncertain]**: the line depends on how closely the two share data. |
| A company that offers it as a hosted service (a web site that routes boards) | Allowed with no duty to publish changes. GPLv3 has no network clause. Only a copy that goes to a user triggers the source duty. The Affero licence (AGPL) closes this gap: see section 3. |

Two further facts:

- A GPL grant cannot be taken back for copies that people already have. A later licence change affects new releases only.
- The licence needs no registration and no fee. It applies from the first copy you give out.

## 2. What forces the GPL today

Copying or linking code from a GPL source makes a derived work. Starting a separate program does not, as a rule. The
FAQ calls the second case "mere aggregation" and discusses the limit under pipes and sockets. We separate the ties on
that basis.

| Tie | Kind | Forces GPL on Copperway? |
|-----|------|-------------------------|
| PCBWorld engine (optional, built by `scripts/setup_env.sh --with-engine` from [PCBWorld-Engine](https://github.com/LGAI-Research/PCBWorld-Engine)) | Separate process. `copperway/executor/engine_client.py` starts it with `subprocess.Popen` and sends length-prefixed pickles over a Unix socket. The client does not import engine code: it builds its record types from the handshake. | No, by the usual reading **[uncertain]**. The FAQ says that a program which exchanges complex internal data structures with a GPL program may form one program. Our client sends calls such as `start_route` and gets plain data back. Nothing here is a legal ruling. The risk is low, and it goes away when the engine goes. |
| Patch for the engine, `pcbworld-engine-0001-router-rules.patch` | Our change to a GPL file (`pns_rl_router.cpp`) | The patch itself must be GPL. It does not make the rest of Copperway GPL, because the repository only stores a patch file. It is aggregation. |
| `copperway/constraints/impedance.py` | Ported from KiCad `pcb_calculator/transline` (the file says so). About 40 lines of the file are the port: `microstrip_hj`, `stripline_kicad` and their helpers. The IPC-2141 formulas above them are published formulas. | Yes for that file, and so for any release that includes it. KiCad's code is GPL-3.0-or-later, so the port is a derived work. See [KiCad licences](https://www.kicad.org/about/licenses/). |
| Other code ported from GPL sources | We searched the Python and Rust code for "ported", "adapted", "derived" and "GPL", and the git history for "GPL". The only hit in code is `impedance.py`. `sweep_torch.py` is a port of our own `sweep_reference.py`. | No other tie found. This is a search, not an audit. Ask the author to confirm that no other snippet was copied from a forum, a book or another router. |
| `kicad-cli` (the final check, schematic export, Gerber output) | Separate process, called by name. The Dockerfile installs KiCad from the KiCad package archive. | No. The Docker image does contain KiCad. If you publish the image, you also give out KiCad, and KiCad's source offer applies to that part. |
| askiff ([antmicro/askiff](https://github.com/antmicro/askiff)) | Python library, imported. Licence Apache-2.0. | No. Apache-2.0 code can sit in a GPLv3 program, and also in a permissive one. See the [Apache note on GPL compatibility](https://www.apache.org/licenses/GPL-compatibility.html). |
| `copperway/bench/ses_to_kicadpcb.py` and `bench/splits/` | Copied from PCBWorld. BSD-3-Clause. | No. It needs the BSD notice kept. It can move into any licence. |
| Freerouting 2.1.0 | Separate Java program, benchmark baseline only | No. |
| KiCad demo boards `ecc83`, `ecc83_k10`, `pic_programmer`, `multichannel` | Data in `tests/fixtures/` | They are not code. They have no licence file, so we cannot show that we may redistribute them. The KiCad source tree is GPL-3.0-or-later **[uncertain]** for the demos. |
| Rust crate `pcbroute-core` | Our code. Dependencies pyo3 and cudarc are MIT or Apache-2.0. | No. |

**The MIT against GPL mismatch is fixed.** `THIRD_PARTY.md` still says that `rust/pcbroute-core/Cargo.toml` has
`license = "MIT"`. That is out of date. The file now says `license = "GPL-3.0-or-later"` (commit a1ca1fc). Update the
row and the "Open points" item in `THIRD_PARTY.md`.

Other facts from the checked files:

- Python dependencies (numpy, scipy, pyyaml, jsonschema, askiff, torch) are BSD, MIT or Apache-2.0. Nothing in the
  required set is GPL.
- `pyproject.toml` has a comment that says the executor "talks to the PCBWorld engine (GPLv3, links KiCad)" as the
  reason for the GPL. That is not true as a reason: a socket client does not need GPL, so the comment reads too
  strongly. See section 5.

## 3. Options

Who must agree: copyright belongs to the people who wrote the code. The git history has one author, shown under two
spellings of the same name (246 commits). No one else has contributed. So the owner decides alone for the code in
the repository. Three checks first:

- Does an employer or a client hold rights to the work? The owner knows. We do not.
- Parts of the code were written with AI help (the commits carry a co-author line). Who owns such code is not
  settled in law **[uncertain]**. It does not change what the owner may choose.
- Material from others stays under its own licence: the BSD files, the engine patch, the ported impedance code and
  the fixtures.

| Option | What it needs technically | Whose consent | Comment |
|--------|---------------------------|---------------|---------|
| Stay on GPL-3.0-or-later | Nothing. Fix `THIRD_PARTY.md` and the comments (section 5). | None. | Matches KiCad, the engine and Freerouting. |
| [AGPL-3.0](https://www.gnu.org/licenses/agpl-3.0.html) | Replace `LICENSE`, set `license` in `pyproject.toml` and `Cargo.toml`, update the README. Code from GPLv3-or-later sources may be combined with AGPL (GPLv3 section 13 allows it), so the ported impedance code is not a block. | The owner. | Closes the hosted-service gap: anyone who runs a changed version as a network service must offer its source to the users. Many companies ban AGPL tools outright, so it lowers use in industry. |
| LGPL core | Split the code into a library (the Rust and Python router core) and the tools. Give the library the LGPL. | The owner. | The LGPL lets closed programs link to the library. This helps only if third parties want to embed the router core. Copperway is a tool, and the core is a Python module and a CUDA library, so the benefit is small today. |
| [MPL-2.0](https://www.mozilla.org/en-US/MPL/2.0/) | Put MPL headers on files. | The owner. | Copyleft per file: changes to our files stay open, but a closed product can use them. The MPL has a clause for combining with GPL code, so the ported file still works. |
| Permissive (MIT, BSD, Apache-2.0) | Remove or rewrite `impedance.py`. Remove the KiCad demo boards from the repository, or get a licence for them. Keep the engine patch as a separate GPL file in `third_party/` with its own notice. Keep the BSD notice for the vendored files. | The owner. | Wide use, including closed products. Others may also close their changes. A hosted competitor needs to share nothing. |
| Dual licensing (GPL for all, plus a paid or custom licence) | Same as the permissive case, because the owner must be able to license every file to others. Add a rule for outside contributions first (a signed contributor licence or a Developer Certificate of Origin), or the owner loses the right to relicense new code. | The owner, and every later contributor. | Works well with a sole owner. It needs one decision before the first outside patch is merged. |

To drop a copyleft ported file, a clean rewrite from the published papers (Hammerstad and Jensen for microstrip,
Wheeler for stripline) is the usual route. Formulas themselves are not owned. Keep one person who has not read the
KiCad code write it, and keep a note of the sources **[uncertain]**: a lawyer should confirm this approach.

### What remains if the legacy router goes

Another study looks at removing the legacy router. That would remove the engine client, the engine build, the patch
and the engine Docker steps. After that, these ties remain:

- `impedance.py`, ported from KiCad. A rewrite or a GPL file is still needed.
- The KiCad demo fixtures without a licence file.
- `kicad-cli` and Freerouting as separate programs. They are not ties.
- The BSD and Apache-2.0 material, which is compatible with any choice.

So removing the engine makes a permissive release possible after two small jobs: one rewrite and one fixture
replacement. It does not by itself change the licence that applies today.

## 4. When GPLv3 hurts, when it helps, and what we recommend

GPLv3 is a drawback when:

- A company wants to embed the router in a closed EDA product or a paid plug-in. It cannot do so.
- Company policy bans GPL code for legal-review reasons, even for internal tools. Some firms do this by rule. For a
  separate command-line tool that only produces boards, the ban is stricter than the licence needs, but it still
  happens.
- The owner wants to sell a closed version. Dual licensing fixes this and needs the sole-owner position that exists
  now.

GPLv3 is an advantage when:

- KiCad users, KiCad itself and the tools around it are GPL. The community accepts the licence and shares code back.
- The project wants others to publish improvements to the router. A permissive licence lets a larger firm take the
  code and give nothing back.
- It fits the ties we cannot easily remove: the engine patch, and ported KiCad code in future.

**Recommendation.** Stay on GPL-3.0-or-later for the first public release. It has no real cost for users, it matches
KiCad and it leaves every later option open, because the owner is the only author. Do not add an outside contribution
without a contributor licence or Developer Certificate of Origin. Revisit the licence when one of these happens: a
company asks to embed the router, someone offers a hosted service built on it, or the legacy router and the ported
file are gone.

**Questions only the owner can answer.**

1. Does an employer, client or school hold any rights to the code written so far?
2. Is it acceptable that a company runs a changed Copperway as a hosted service and publishes nothing (GPL), or does
   that need AGPL?
3. Is a commercial or closed version a goal now or later? If yes, add the contributor rule today.
4. Was any code copied from a source outside the repository, such as a forum, a book or a different router?
5. Is the repository still private? A first public release fixes the licence of the copies that people take.

## 5. Small clean-ups worth doing anyway

These changes are outside this note. The owner of each file should make them.

1. `THIRD_PARTY.md`: change the Rust crate row and the "Open points" item to say GPL-3.0-or-later (fixed in a1ca1fc).
2. `pyproject.toml` line 10: change the comment so that it names the real ties (the engine patch and the ported
   impedance file) and does not say that the socket client forces the GPL.
3. `copperway/constraints/impedance.py`: add a header that names the KiCad source file, its copyright holders and the
   GPL-3.0-or-later licence, so that the port is clear to a reader.
4. Add one short licence header (or an SPDX line, `SPDX-License-Identifier: GPL-3.0-or-later`) to each source file.
   None exists today.
5. KiCad demo boards: ask the KiCad project for a statement, or replace them with a board of known licence. Keep the
   `THIRD_PARTY.md` row until then.
6. Run `pip-licenses` and `cargo license` before the first release, as `THIRD_PARTY.md` already says.
7. Put the licence in the Docker image: if you publish an image, say that it contains KiCad and, for the Intel build
   of torch, Intel runtime files under Intel's own terms.
8. Add this note to the document index in `docs/README.md`.

## Sources

- [GNU GPL version 3, full text](https://www.gnu.org/licenses/gpl-3.0.html)
- [GNU GPL FAQ](https://www.gnu.org/licenses/gpl-faq.html): see "mere aggregation", "output", "pipes, sockets and
  command-line arguments" and "internal use"
- [GNU AGPL version 3](https://www.gnu.org/licenses/agpl-3.0.html)
- [GNU list of licences and their GPL compatibility](https://www.gnu.org/licenses/license-list.html)
- [KiCad licences](https://www.kicad.org/about/licenses/)
- [Apache Software Foundation: Apache 2.0 and GPL compatibility](https://www.apache.org/licenses/GPL-compatibility.html)
- [Mozilla Public License 2.0](https://www.mozilla.org/en-US/MPL/2.0/)
- [PCBWorld-Engine](https://github.com/LGAI-Research/PCBWorld-Engine),
  [PCBWorld](https://github.com/LGAI-Research/PCBWorld),
  [askiff](https://github.com/antmicro/askiff),
  [Freerouting](https://github.com/freerouting/freerouting)
