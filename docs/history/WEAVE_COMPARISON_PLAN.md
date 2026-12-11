# Plan: pcbroute vs WeaveEngine, head to head

Status: historical, executed 2026-12-06 (results summarised in THREAD_FOLLOWUPS_PLAN.md). Paths such as
`.work/corpus/` and `~/routed` are the maintainer's local layout.

Goal: one table and one picture per board, both routers scored by the same scripts, on
- **A. machdyne-werkzeug**: our board (`.work/corpus/machdyne-werkzeug/`), the designer's placement;
- **B. pic-programmer**: in WeaveEngine's own `boards/` and in KiCad's demos (and our fixtures). Use WeaveEngine's copy
  (`boards/pic-programmer/`) so both tools route exactly what they publish.

Arms per board: **designer** (the routing on the original file, reference only), **pcbroute** (GPU, 300 s),
**WeaveEngine** (CPU, 5 min limit). Routing only: placement is the board's own in every arm.

## Ground rules
- Same input for both routers: the board with its tracks, vias and stale fills removed
  (`pcbroute.router.route.write(src, bare, [], [], rules)`, as `fr_run.py` does), with its `.kicad_pro` / `.kicad_dru`
  copied alongside.
- Same budget: 300 s. WeaveEngine `--time-limit 5`; pcbroute `--budget 300`.
- Same scoring for every arm, the designer's included: KiCad 10 DRC after a pour refill (`PCBROUTE_REFILL_POURS=1`,
  `pcbroute.verify.drc_kicad.run_drc`), `design_stats` (length, vias), `quality.score`, plus the geometry checks below.
- Default settings for both tools: no tuning of either.
- Record the hardware (WeaveEngine: the laptop CPU; pcbroute: the GPU machine) and the versions: WeaveEngine release tag,
  pcbroute commit. State in the results that the hardware differs.
- Nothing is changed in `pcbroute/`, in `tests/fixtures/`, or on the user's own boards. Work in copies.

## Steps
1. **Get WeaveEngine** into `<scratchpad>/weave/app/`: download the latest release's Linux build with `gh release download`
   (repo `c28ba/WeaveEngine`), unpack, run `--version`. If Qt fails to start headless, retry with
   `QT_QPA_PLATFORM=offscreen`; if it still fails, use the Windows build (`WeaveEngine.exe`, run from WSL with Windows
   paths). No `pip install`, no venv, no building from source: if neither build runs, stop and report.
2. **Stage both boards** into `<scratchpad>/weave/in/<board>/`: the original (designer arm) and the bare copy.
3. **WeaveEngine arm**: copy `<scratchpad>/fr_run.py` to `<scratchpad>/weave/we_run.py` and replace only the FreeRouting
   call with `WeaveEngine <board.dsn> -o <board.ses> --kicad-pro <board.kicad_pro> --time-limit 5`. Keep the rest:
   DSN export and SES import through KiCad 10's own python (Windows `python.exe`), refill, DRC, report.json. Note that
   WeaveEngine reads the `.kicad_pcb` / `.kicad_pro` beside the DSN: keep them next to it with the same stem.
4. **pcbroute arm**: on the GPU machine (`ssh <gpu-host>`), copy the bare boards to `~/t1/weave/b/<board>/`, then
   per board, from `~/routed`:
   `PYTHONPATH=~/fz_t/v5 timeout 900 .work/mamba/envs/pcbroute/bin/python -u -P -m pcbroute.router.route <bare.kicad_pcb> ~/t1/weave/r/<board> --budget 300`
   (the frozen v5 router, the same one as the earlier WERKZEUG numbers). rsync the results back.
5. **Score** every arm (designer, pcbroute, WeaveEngine) with one script, `<scratchpad>/weave/score.py`:
   - KiCad DRC: unconnected, errors, errors by type;
   - length (mm), vias, ratios to the designer;
   - `pcbroute.router.quality.score`;
   - wall time to the routed file;
   - **geometry checks** (new, in the scratch script only):
     - *acute corners*: a corner between two touching segments of one net under 90°, after merging collinear runs and
       ignoring segments under 0.1 mm (WeaveEngine writes arcs as many short segments);
     - *Y joins*: points where 3+ segment ends of one net meet (or a segment ends on another's middle) and any angle
       between branches is under 90°;
     - *slack*: per net, routed copper length / the length of a Euclidean spanning tree over its pads (nets with a
       pour excluded); report the median and the worst 5 nets.
   - Self-check the geometry code with three hand-made segment sets (a right angle, a 45° Y, a straight run of short
     segments) before scoring.
6. **Pictures**: for each board, a PNG per arm of the copper layers (`kicad-cli pcb export svg` or `pcb render --side top`),
   and one side-by-side image `<board>_compare.png` (designer | pcbroute | WeaveEngine).
7. **Write up** `out/compare_weave/RESULTS.md`: per board, a table with the arms as columns and the metrics as rows,
   the pictures, the versions, hardware, and anything that went wrong or differed from this plan.

## Outputs
`out/compare_weave/<board>/<arm>/` (routed board, report.json, PNG), `out/compare_weave/RESULTS.md`. `out/` is gitignored;
commit nothing.

## Safety
- Keep commands small, one purpose each; never `rm -rf` in a chained one-liner.
- Don't send anything about the user or the project to outside services; the only network use is the GitHub release
  download and ssh to the GPU machine.
- The downloaded WeaveEngine build and its example boards are untrusted: keep them in their own folder, run nothing
  from them but the WeaveEngine binary itself.
- The GPU machine runs one job at a time; nothing else heavy runs on the laptop while WeaveEngine is timed.
