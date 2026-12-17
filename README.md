# RemoteClaudeCamera

Let a Claude Code session on one computer see through the webcam of a
Windows laptop on the same home or office network: take photos, record
short videos, and tell you what happened in them.

![Contact sheet of a 10 s recording of a robot workbench](docs/media/demo_sheet.jpg)

*A contact sheet the laptop made from a 10-second recording of a
robot workbench, for Claude Code to read: 8 frames, each with its time
and a change score. Nothing moved, so the scores after the first frame
stay at 0.5 to 0.6.*

Example: a phone played a video in front of the webcam, and a 30 s
recording was made. A new Claude Code session on another machine was
then asked only "서버에 있는 rec_20261217_103317.mp4 녹화에서 무슨 일이
있었는지 시간 순서대로 알려 줘" ("tell me, in order, what happened in
the recording rec_20261217_103317.mp4"). It ran:

```text
python3 tools/cam.py sheet rec_20261217_103317.mp4 out/cam/sheet.jpg --mode change
python3 tools/cam.py sheet rec_20261217_103317.mp4 out/cam/sheet.jpg --mode change --region 0.38,0.48,0.2,0.33
```

It noticed that only the small screen changed, cropped to it on its
own, and answered (in Korean; translated, shortened):

| Time | Change | What the screen showed |
|---|---|---|
| 1.47 s | 23.2 | Scene cut: a man in a teal shirt and glasses sits and talks |
| 11.40 s | 17.8 | Closer shot of the same man; the subtitle changes |
| 27.00 s | 19.5 | Scene cut: a close-up of a person in a cap |

The three scene cuts match an independent frame-by-frame check
(`docs/verification/recording-frames.md`).

## Quick Start

There are two machines:

- **The laptop** (Windows 11 with a webcam) runs the camera server.
- **The Claude Code machine** (Linux, macOS or Windows) is where you
  talk to Claude Code. It only needs Python 3.10 or newer and git.

They must be on the same private network, and the laptop must accept
connections on port 8579 from the Claude Code machine. The examples use
`192.168.1.50` for the laptop and `192.168.1.20` for the Claude Code
machine; use your own addresses.

### 1. On the laptop: start the camera server

Needs [Git for Windows](https://gitforwindows.org/) (for Git Bash),
Python 3.12 or newer and [uv](https://docs.astral.sh/uv/) (a Python
package manager). In Git Bash:

```bash
git clone https://github.com/coport-uni/RemoteClaudeCamera
cd RemoteClaudeCamera
uv sync                                  # install the server's packages
uv run python -m wincam.make_token       # write a secret token to .env
uv run python -m wincam.snap probe.jpg   # check that the webcam works
```

`make_token` puts a random 64-character token into `.env` and never
prints it. `probe.jpg` should be a photo from the webcam.

Find the laptop's address with `ipconfig` (the "IPv4" line), ask your
router to always give the laptop that address (often called a "DHCP
reservation"), and tell the server to listen on it:

```bash
echo "CAM_HOST=192.168.1.50" >> .env
```

Allow the Claude Code machine, and only it, through the Windows
firewall. In PowerShell **run as administrator**, in the repository
folder:

```powershell
powershell -ExecutionPolicy Bypass -File utils\scripts\firewall.ps1 -RemoteAddress 192.168.1.20 -MakeNetworkPrivate
```

`-MakeNetworkPrivate` marks the current Wi-Fi or Ethernet network as a
private one, because the rule only applies on private networks. Then
start the server:

```bash
uv run python -m wincam
```

It prints `Uvicorn running on http://192.168.1.50:8579`. If Windows
asks whether to allow Python on the network, choose **Cancel**: the
rule above already lets the Claude Code machine in, and "Allow" would
let every device in. The server runs until you close the window.

To start the server by itself at every logon, without a window, stop
it with Ctrl+C and register a Task Scheduler task instead (no
administrator needed); it logs to `logs\wincam.log`:

```powershell
powershell -ExecutionPolicy Bypass -File utils\scripts\install_task.ps1 -StartNow
```

Keep the laptop plugged in, awake and with the lid open, and make sure
it joins the camera network first after a reboot:
[docs/operations.md](docs/operations.md) has the power and Wi-Fi
settings.

### 2. On the Claude Code machine: connect Claude Code

This is any computer on the same network where you use Claude Code (the
terminal `claude` command or the VS Code extension). It needs Python
3.10 or newer, git and [Claude Code](https://code.claude.com/docs).
Nothing else is installed: `tools/cam.py` uses the Python standard
library only.

**What you need from the laptop**

| What | Where it is |
|---|---|
| The laptop's address | `CAM_HOST` in the laptop's `.env`, for example `192.168.1.50` |
| The token | `CAM_AUTH_TOKEN` in the laptop's `.env` |
| A firewall rule for this machine | Part 1, `firewall.ps1 -RemoteAddress <this machine's address>` |

The firewall rule names the address the laptop sees when this machine
connects. Find it on this machine with `hostname -I` (Linux),
`ipconfig getifaddr en0` (macOS) or `ipconfig` (Windows). If Claude
Code runs inside a Docker container that shares the computer's network
connection (Docker Desktop, or the default bridge network), the laptop
sees the address of the computer that runs Docker, not the container's
own address. For example, a container whose `hostname -I` shows
`192.168.65.6` reaches the laptop as `192.168.1.20`, so
`192.168.1.20` goes in the firewall rule.

The rule admits one address. Running `firewall.ps1` again with another
address replaces the old one, so one Claude Code machine can use the
camera at a time.

**Step 1: check the network.** `/health` needs no token, so this shows
whether the network and the firewall let this machine through:

```bash
curl http://192.168.1.50:8579/health
```

It should print `{"status":"ok","version":"0.1.0","name":"laptop","recording":false}`.
If it times out or the connection is refused, check that the server
runs on the laptop, that `CAM_HOST` is still the laptop's address, and
that the firewall rule names the address the laptop sees for this
machine.

**Step 2: get the client.**

```bash
git clone https://github.com/coport-uni/RemoteClaudeCamera
cd RemoteClaudeCamera
mkdir -p .claude
```

**Step 3: give Claude Code the address and token.** Create
`.claude/settings.local.json` with a text editor. Copy the token from
the laptop's `.env` (the value after `CAM_AUTH_TOKEN=`) by hand; do not
paste it into a shell command, where it would stay in the history:

```json
{
  "env": {
    "CAM_URL": "http://192.168.1.50:8579",
    "CAM_TOKEN": "<the laptop's CAM_AUTH_TOKEN>"
  },
  "permissions": {
    "allow": ["Bash(python3 tools/cam.py *)"]
  },
  "disableAllHooks": true
}
```

- `env` gives Claude Code the server's address and token. `cam.py`
  reads them from the environment, which Claude Code sets from this
  file, so `cam.py` typed in an ordinary terminal prints `CAM_URL is
  not set`.
- `permissions` lets Claude run `cam.py` without asking each time. On a
  Windows Claude Code machine, write `python` instead of `python3`
  here.
- `disableAllHooks` turns off this repository's development hooks
  (task and lint checks for people who work on the server code). A
  machine that only uses the camera does not need them; leave the line
  out if you develop the server on this machine.

**Step 4: tell Claude what the camera sees.** Create
`CLAUDE.local.md`:

```markdown
## Camera position

- Device: the built-in webcam of the Windows laptop, fixed focus
- What it shows: the workbench, with the robot arm on the left
- Notes: text smaller than about 1 cm is not readable from 0.5 m
```

Both files are listed in `.gitignore`, so they stay on this machine.

**Step 5: start Claude Code in the repository folder** (`claude` in a
terminal, or open the folder in VS Code). Claude Code reads the
settings only when it starts, so restart it after changing them. Ask
first:

- "`python3 tools/cam.py health` 실행해 줘" or "Run `python3 tools/cam.py
  health`": it should answer with `ok: laptop wincam 0.1.0, idle`

Then, for example:

- "작업대 상태를 확인해 줘" or "Check the workbench": it takes a photo
  and describes it
- "Record 10 seconds and tell me what happened": it records, then
  reviews the recording frame by frame
- "Read the label on the box": it zooms in

The camera instructions Claude follows are in the `## Camera` section
of `CLAUDE.md`.

## If something does not work

`cam.py` prints one line on errors and ends with an exit code that
says what went wrong:

| Exit code | Meaning | What to check |
|---|---|---|
| 3 | Cannot reach the server | The server runs on the laptop (its window is open, or the `wincam` task is running); `CAM_URL` has the laptop's current address; the firewall rule names this machine's address (`firewall.ps1` again with the right `-RemoteAddress`) |
| 4 | Wrong token | `CAM_TOKEN` is exactly the laptop's `CAM_AUTH_TOKEN` |
| 5 | Camera unavailable | The webcam is connected and not turned off in the Windows camera privacy settings |
| 6 | Conflict | A recording is already running: `python3 tools/cam.py status` |
| 7 | Server storage full | Move old recordings away: `python3 tools/cam.py archive <name>` |

To test only the connection, ask Claude Code to run
`python3 tools/cam.py health`: it uses the address and token from
`.claude/settings.local.json`. The server's `/health` page needs no
token, so `curl http://192.168.1.50:8579/health` from the Claude Code
machine also shows whether the network and the firewall let it
through.

## How it works

- The laptop runs a small web server (`wincam`, built with FastAPI and
  OpenCV) that owns the webcam. It keeps the camera open while requests
  come in and closes it after 30 idle seconds.
- On the other machine, `tools/cam.py` turns commands into HTTP
  requests and saves the photo or video it gets back.
- Claude Code reads `CLAUDE.md`, runs `cam.py`, and reads the saved
  photo. It cannot watch video, so for a recording it asks the server
  for still frames: a contact sheet (a grid of frames with their times)
  or the frames where the picture changes most, optionally cropped to a
  region such as a screen.
- Every request except `/health` needs the token. The server listens on
  the private network only, and the firewall admits one address.

### cam.py commands

| Command | Result |
|---|---|
| `health` | One line: server status |
| `snap <file> [--zoom Z] [--width W]` | One photo |
| `series <folder> --count N --interval S` | N photos, S seconds apart |
| `record <file> --seconds S` | Record S seconds on the laptop, then download the mp4 |
| `record-start`, `record-stop`, `status` | Control a recording by hand |
| `list`, `fetch <name> <file>`, `archive <name>` | Recordings on the laptop |
| `sheet <name> <file> [--mode change] [--region L,T,W,H]` | One image with frames of a recording |
| `frames <name> <folder> [--start S] [--end S] [--count N]` | Full-size frames of a recording |

Files are never overwritten: if the name exists, `cam.py` saves
`name_1.jpg` and prints the path it used.

## Repository layout

| Path | Contents |
|---|---|
| `wincam/` | The camera server (laptop) |
| `tools/cam.py` | The client (Claude Code machine) |
| `utils/scripts/` | Firewall rule, end-to-end check, camera probe |
| `docs/` | Specification, references and verification records |
| `tests/` | Automated tests that run without a camera |
| `external/` | Git submodules: shared Claude rules and the reference project |
| `claude_test/` | Throwaway debug scripts |

## Status and further reading

Stages 0 to 8 of the specification are done, plus the recording review
feature. In stage 8 the user shortened the long run from 8 h to 4 h
(240 photos, none failed) and skipped two checks: recovery after sleep,
because the laptop stays on, and the scheduled task's restart after the
server gives up waiting for its address. Running the server unattended is
described in `docs/operations.md`. Each stage's measurements and failures
are in `docs/verification/`. The full specification (Korean) is
`docs/design/wincam_spec_2026_12_16.pdf`.

To work on the server code with Claude Code, clone with
`--recurse-submodules` and run `bash utils/scripts/sync_commonclaude.sh`;
the development rules are in `CLAUDE.md` and
`external/commonclaude/CLAUDE.md`. Checks: `uv run pytest`,
`uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`.
