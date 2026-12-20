# Local UI: HTTP API

Status: current. This page describes the HTTP API of the local web page. It is reference text for developers. To use
the page, read the [user guide](USER_GUIDE.md).

## Server

Start the server with `pcbroute ui` or `python -m pcbroute.ui [--port 8765] [--no-browser]`. The server serves the page
at `GET /` and a JSON API under `/api`.

- The server listens on 127.0.0.1 only. The Host header must be `localhost`, `127.0.0.1` or `::1`.
- The server replaces `__TOKEN__` in the served HTML with a random token for each run. Every `/api` request must send
  this token in the header `X-Token`. The one exception is `GET /api/image`, so that `<img src>` works.
- If the port is busy, the server tries the next 20 ports.
- The server runs one job at a time. A job is `python -m pcbroute.cli auto ...` in its own process group.

## Calls

| Call | Result |
|---|---|
| `GET /api/doctor` | `{rows:[{name,status ok/warn/fail,detail,fix}], ready}`. `ready` is true when no row has the status fail. |
| `GET /api/ls?path=` | `{path,display,parent,entries:[{name,kind dir/sch/pcb/pro,path}],project}`. An empty `path` means the start folder (on Windows, `Documents/KiCad`, else the home folder). Windows paths are accepted. HTTP 400 if the path is not a folder. |
| `POST /api/run` `{path,router,budget,agent,out}` | `{ok:true,warnings,out,out_win}` or `{ok:false,error,warnings?}` (HTTP 400). |
| `GET /api/status` | `{state idle/running/done/failed/stopped, phase, elapsed_s, log (last 200 lines), warnings, project, out, out_win, result, image}`. |
| `POST /api/stop` | `{ok:true}`. |
| `GET /api/image` | A PNG of the top view (`kicad-cli pcb render`) when it exists. Otherwise HTTP 404. |
| `POST /api/open` `{what: folder/board}` | `{ok}`. Opens the output folder or the board in the file manager or the default app. |
| `POST /api/pick` `{kind: file/folder, start}` | `{ok, path}`. `path` is null when the user cancels. The call opens a native file dialog on the machine that runs pcbroute. |

## Details

- `path` in `/api/run` is one of three things:
  - a folder
  - a `.kicad_sch` file (its `<name>.kicad_pcb` sibling becomes `--frame`)
  - a `.kicad_pcb` file (route only)
- A schematic without a board file is placed on an outline that pcbroute sizes by itself (2 layers). To control the
  outline, draw your own in KiCad.
- The default output folder is `<project>/pcbroute-out/<name>-<YYYYmmdd-HHMMSS>`. The server refuses an explicit `out`
  that already has files or lies inside `.git`.
- `phase` while a job runs is `placing` (schematic jobs at the start), `routing`, `checking` or `working`.
- `result` has these fields: `{verdict, tone, headline, unrouted, drv, vias, size_mm, seconds, board, board_win, report,
  open_connections, open_hidden}`.
  `size_mm` is null for a run on a board only. `open_connections` holds up to 20 lines of text, one for each connection
  that KiCad reports as unconnected. `open_hidden` is the number of lines left out.
