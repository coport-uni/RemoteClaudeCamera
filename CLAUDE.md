@external/commonclaude/CLAUDE.md

# RemoteClaudeCamera

Project rules below take precedence over the imported common rules
(common rules §1). The No File Deletion rule (§1.1) is never relaxed.

## Project

`wincam` turns the webcam of a Windows laptop into an HTTP service that a
Claude Code session on another machine in the same private network can use
through `tools/cam.py`. The full specification is
`docs/design/wincam_spec_2026_12_16.pdf` (Korean); read
`docs/README.md` first and open only the documents you need.

## Development model

- Server code is written and verified on the laptop itself, by the
  Claude Code session running on the laptop. Nobody connects to the
  laptop over SSH; do not install OpenSSH Server on it.
- Exception (user decision, 2026-12-17): for stage 6 and later checks,
  the laptop session may log in to the client machine (a Docker
  container) over SSH with the key `~/.ssh/remoteclaudecamera_ed25519`
  and run `tools/cam.py` there. This SSH session is only a test
  harness: the camera traffic still goes from the client to the laptop
  on HTTP port 8579, and the client gets its code from GitHub. The
  login details are in `.env` (`REMOTE_SSH_*`); never print them.
- The only network path from the client machine to the laptop is HTTP
  port 8579.
- Code moves between machines through the GitHub remote only.
- Work proceeds in the spec's stages 0 to 8. A stage starts only after
  every pass criterion of the previous stage is met. Record each stage in
  `docs/verification/stage-N.md` with date, measurements and failures.
- The user allows opening the webcam for development checks (photos,
  probes, hardware tests, recordings) without asking first
  (2026-12-16). Checks that need human eyes, such as the camera LED or a
  clock held in front of the lens, still need the user at the laptop.

## Environment

- Windows 11, run bash tools from Git Bash.
- Python 3.12+, dependencies managed with `uv` (`uv sync`, `uv run`).
- Quality gate: `uv run pytest`, `uv run ruff check .`,
  `uv run ruff format --check .`, `uv run mypy` (strict). All clean.
- Tests under `tests/` never need a camera; real-device tests are marked
  `hardware` and are excluded by default.

## Secrets

- The server token lives in `.env` (`CAM_AUTH_TOKEN`), the client token in
  `.claude/settings.local.json` (`CAM_TOKEN`). Never commit either file.
  Never print a token in a command line; hooks block it.

## Camera

A remote camera watches the workbench. Use it whenever you need to see
the state of the hardware. Run the commands from the repository root
with `python3` (on Windows, `python`). Run each `cam.py` command on its
own, exactly in the forms below, with nothing added such as `;`, `&&`,
a pipe or `echo $?`: a client usually pre-approves only that form, and
a failed command already shows its exit code. Each command prints the
path it saved; read that path, because an existing file is never
overwritten and the new one may be named `snap_1.jpg`.

- Photo: `python3 tools/cam.py snap out/cam/snap.jpg`, then read the
  file
- Small objects or text: add `--zoom 2` first, and go up to `--zoom 4`.
  The zoom enlarges the center of the picture only; if the target is
  off center, say so and ask the user to move the camera or the object
- Watching a change: `python3 tools/cam.py series out/cam/series
  --count 5 --interval 2`, then read the photos in order. You cannot
  watch video, so judge changes from photos
- Recording: `python3 tools/cam.py record out/cam/clip.mp4 --seconds 10`
- Status: `python3 tools/cam.py health`

Reviewing a recording. You cannot watch the mp4, so look at frames
the server picks from it. Use the server name that `record` printed
(`rec_YYYYMMDD_HHMMSS.mp4`) or one from `python3 tools/cam.py list`:

- Overview: `python3 tools/cam.py sheet <name> out/cam/sheet.jpg`, then
  read the sheet: 8 evenly spaced frames in a grid, the time of each
  frame in its corner
- What changed and when: add `--mode change`. The sheet then shows the
  first frame and the moments of most change, each with a `change=`
  score; a still scene stays under about 2, movement scores clearly
  more
- Something small or off center, such as a screen or a label: find it
  on the sheet first, then add `--region left,top,width,height` to
  `sheet` or `frames`, as fractions of the picture (for example
  `--region 0.4,0.55,0.2,0.25` for a screen a little below the
  middle). The frames show only that part, larger, and the change
  scores are measured inside it. `--zoom 2` crops the center instead
- Details: `python3 tools/cam.py frames <name> out/cam/frames --start 3
  --end 5 --count 6` saves full-size frames of that time range and
  prints one line per frame with its time; read those files
- Say which frames and times your account is based on, and that the
  frames are samples: something shorter than the gap between two
  frames can be missed

Rules

- You do not need to ask the user before taking a photo.
- Record only when the user asks for a recording.
- Exit code 3 (server unreachable) or 4 (authentication failed): do
  not retry; tell the user.
- Exit code 2 (usage error): fix the command and run it once more.
- Exit code 5 (camera unavailable): retry once, then tell the user.
- Exit code 6 (conflict, such as already recording): check
  `python3 tools/cam.py status` before deciding.
- Exit code 7 (server storage full) or 1 (other error): tell the user.
- If a photo is dark or blurry, say so first.
- Answer in the language the user writes in, even though these notes
  are in English.
- Never delete files, on the server or locally. To tidy the server, use
  `python3 tools/cam.py archive <name>`.
- The camera's position and what it shows are in `CLAUDE.local.md`.
