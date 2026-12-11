# Local UI: HTTP API (as built)

`pcbroute ui` / `python -m pcbroute.ui [--port 8765] [--no-browser]` serves a page at `GET /` and a JSON API under `/api`.
127.0.0.1 only, Host header must be localhost / 127.0.0.1 / ::1. The served HTML has `__TOKEN__` replaced by a per-run
random token; every `/api` request must send it as header `X-Token` (except `GET /api/image`, so `<img src>` works).
Port busy: the next 20 ports are tried. One job at a time; a job is `python -m pcbroute.cli auto ...` in its own process group.

| Call | Result |
|---|---|
| `GET /api/doctor` | `{rows:[{name,status ok/warn/fail,detail,fix}], ready}` (ready = no fail row) |
| `GET /api/ls?path=` | `{path,display,parent,entries:[{name,kind dir/sch/pcb/pro,path}],project}`; `''` = start folder (Windows `Documents/KiCad`, else home); Windows paths accepted; 400 if not a folder |
| `POST /api/run` `{path,router,budget,agent,out}` | `{ok:true,warnings,out,out_win}` or `{ok:false,error,warnings?}` (HTTP 400) |
| `GET /api/status` | `{state idle/running/done/failed/stopped, phase, elapsed_s, log (last 200), warnings, project, out, out_win, result, image}` |
| `POST /api/stop` | `{ok:true}` |
| `GET /api/image` | PNG (kicad-cli `pcb render`, top view) once rendered, else 404 |
| `POST /api/open` `{what: folder/board}` | `{ok}` (Explorer / default app) |
| `POST /api/pick` `{kind: file/folder, start}` | `{ok, path}` (`path` is null when the user cancels): opens a native file dialog on the machine that runs pcbroute |

`path` is a folder, a `.kicad_sch` (its `<name>.kicad_pcb` sibling becomes `--frame`) or a `.kicad_pcb` (route only).
A schematic without a board file is placed with an auto-sized 2-layer outline (draw your own in KiCad for control). Default output:
`<project>/pcbroute-out/<name>-<YYYYmmdd-HHMMSS>`; an explicit `out` that already has files, or lies inside `.git`, is refused.
`phase` while running: `placing` (schematic jobs at start), `routing`, `checking`, else `working`.
`result`: `{verdict, tone, headline, unrouted, drv, vias, size_mm (null for a board-only run), seconds, board, board_win, report}`.
