# Local UI: HTTP API

Status: current. This page describes the HTTP API of the local web page. It is reference text for developers. To use
the page, read the [user guide](USER_GUIDE.md).

## Server

Start the server with `copperway ui` or `python -m copperway.ui [--port 8765] [--no-browser]`. The server serves the page
at `GET /` and a JSON API under `/api`.

- The server listens on 127.0.0.1 only. The Host header must be `localhost`, `127.0.0.1` or `::1`.
- The server replaces `__TOKEN__` in the served HTML with a random token for each run. Every `/api` request must send
  this token in the header `X-Token`. The one exception is `GET /api/image`, so that `<img src>` works.
- If the port is busy, the server tries the next 20 ports.
- The server runs one job at a time. A job is `python -m copperway.cli auto ...` in its own process group.

## Calls

| Call | Result |
|---|---|
| `GET /api/doctor` | `{rows:[{name,status ok/warn/fail,detail,fix}], ready}`. `ready` is true when no row has the status fail. |
| `GET /api/ls?path=` | `{path,display,parent,entries:[{name,kind dir/sch/pcb/pro,path}],project}`. An empty `path` means the start folder (on Windows, `Documents/KiCad`, else the home folder). Windows paths are accepted. HTTP 400 if the path is not a folder. |
| `POST /api/run` `{path,router,budget,fab,keep_tracks,agent,out}` | `keep_tracks` is `all` (default) or `locked`. It applies to a board without a schematic that has tracks, and the job gets `--keep-tracks`. Result: `{ok:true,warnings,out,out_win}` or `{ok:false,error,warnings?}` (HTTP 400). |
| `GET /api/status` | `{state idle/running/done/failed/stopped, phase, stopping, progress, elapsed_s, log (last 200 lines), warnings, project, out, out_win, result, image}`. |
| `POST /api/stop` | `{ok:true}`. The first call asks the job to end its search and to keep its result. A second call ends the job at once. |
| `GET /api/image` | A PNG of the top view (`kicad-cli pcb render`) when it exists. Otherwise HTTP 404. |
| `POST /api/open` `{what: folder/board}` | `{ok}`. Opens the output folder or the board in the file manager or the default app. |
| `POST /api/pick` `{kind: file/folder, start}` | `{ok, path}`. `path` is null when the user cancels. The call opens a native file dialog on the machine that runs Copperway. |

## Details

- `path` in `/api/run` is one of three things:
  - a folder
  - a `.kicad_sch` file (its `<name>.kicad_pcb` sibling becomes `--frame`)
  - a `.kicad_pcb` file (route only)
- A schematic without a board file is placed on an outline that Copperway sizes by itself (2 layers). To control the
  outline, draw your own in KiCad.
- The default output folder is `<project>/copperway-out/<name>-<YYYYmmdd-HHMMSS>`. The server refuses an explicit `out`
  that already has files or lies inside `.git`.
- `phase` while a job runs is `reading` (board jobs at the start), `placing` (schematic jobs at the start), `routing`,
  `resolving`, `finishing` or `checking`. A schematic job can return to `placing` for another attempt.
- `stopping` is true from the first `/api/stop` until the job ends. The server makes the file that it named in the
  environment variable `COPPERWAY_STOP_FILE` of the job. The job looks for it five times a second.
- `state` is `stopped` if the user stopped the job. `result` is then the routed board so far, or null if there was none. A
  job that ended before it saw the stop is `done`.
- `progress` is the last progress event of the job, or null before the first event and when no job runs:
  `{stage, title, message, next, settled, total, competing, no_path, tried, elapsed_s, budget_s, attempt, attempts}`.
  - `stage` is the same word as `phase`. `title`, `message` and `next` are plain text for the user.
  - The four counts are connections. `settled` + `competing` + `no_path` = `total`. They are null before the first
    round.
  - `tried` is the number of connections that the first pass has tried, or null in other stages. Tried is not settled.

### Progress events

The server starts the job with the environment variable `COPPERWAY_PROGRESS=json`. The job then writes each event to
stdout (to stderr with `--json`) as one line: `@copperway-progress ` and a JSON object. The server reads these lines and
keeps them out of `log`. Other programs can use the same variable. There are at most about two events in a second.
- `result` has these fields: `{verdict, tone, headline, unrouted, drv, vias, size_mm, seconds, board, board_win, report,
  open_connections, open_hidden, stopped}`. `stopped` is a sentence for the user, or null for a run that ended by itself.
  `size_mm` is null for a run on a board only. `open_connections` holds up to 20 lines of text, one for each connection
  that KiCad reports as unconnected. `open_hidden` is the number of lines left out.
