# ToDo

## 1. Repository setup (2026-12-16)

Request: create the public `RemoteClaudeCamera` repository following
`docs/reference/repo_setup/repo_setup_manual_2026_12_16.pdf`.

- [x] Create folders `external`, `utils`, `docs`, `tests`, `claude_test`, `.claude`
- [x] Add commonclaude as a submodule tracking `main`
- [x] Add `utils/scripts/sync_commonclaude.sh` and generate `.claude/settings.json`
- [x] Write root `CLAUDE.md` importing commonclaude rules
- [x] Add base files: READMEs, `ToDo.md`, `.gitignore`
- [x] Add reference repo `bkosciow/mcp_camera` pinned at e1ffd98
- [x] Move the two specification PDFs into `docs/design/` and `docs/reference/`
- [x] Run setup checks 1-6 of manual §7
- [x] Create the public GitHub repository and push `main`
- [x] Register this task as a GitHub issue (#1)

## 2. wincam stage 0 and stage 1 (2026-12-16)

Request: develop wincam following `docs/design/wincam_spec_2026_12_16.pdf`.
Stages run in order; each starts only after the previous one passes.

- [x] Stage 0: record tool versions and camera modes (`docs/verification/stage-0.md`)
- [x] Stage 0: capture `probe.jpg` with ffmpeg and check readability (large markings yes, ~1 cm text no)
- [x] Stage 1: add `pyproject.toml` (uv, FastAPI, OpenCV headless, pytest, ruff, mypy)
- [x] Stage 1: write `utils/scripts/probe_camera.py`; `--writer-only` run passes
- [x] Stage 1: run the probe on the webcam for dshow and msmf (msmf plugin missing from the headless wheel)
- [x] Stage 1: decode the clips through Windows Media Foundation (`claude_test/mf_playback_check.ps1`); user watched the mp4 in the Windows player
- [x] Stage 1: fix `CAM_BACKEND`, `CAM_WARMUP_FRAMES`, codec and extension from the measurements (`docs/verification/stage-1.md`)
- [x] Decide whether the built-in webcam is enough or an external USB webcam is needed (spec §9): built-in webcam, decided by the user on 2026-12-16

## 3. Setup checks 7-10 in a new session (2026-12-16)

Request: run setup manual §7 checks 7-10 in a new Claude Code session.

- [x] Check 7: common rules are loaded; the session states rule §1.1 No File Deletion
- [x] Check 8: writing `tests/debug_x.py` is blocked and points to `claude_test/`
- [x] Check 9: reading `.env` is blocked
- [x] Check 10: lint feedback reaches Claude (first run failed: `ruff` was not on `PATH`; passed after adding `%APPDATA%\Python\Python312\Scripts` to the user `PATH` and restarting VS Code)
- [x] Merge #2 (LF endings for the generated settings)

## 4. wincam stage 2: camera layer (2026-12-16)

Request: continue with spec §6 stage 2. The user allows opening the
webcam without asking first.

- [x] Update the webcam rule in `CLAUDE.md`
- [x] `wincam/config.py`: `CAM_` settings from environment and `.env`
- [x] `wincam/imaging.py`: zoom crop, resize, JPEG encoding (pure functions)
- [x] `wincam/camera.py`: capture thread, latest frame, idle close, reconnect, `CameraUnavailableError`
- [x] `wincam/snap.py`: `python -m wincam.snap out.jpg`
- [x] Unit tests with a fake capture and a fake clock; `uv run pytest tests/unit` passes
- [x] Synthetic coordinate frame: `zoom=2.0` equals the centre half
- [x] Hardware: 20 consecutive `python -m wincam.snap` runs succeed
- [x] Hardware: two photos 5 s apart show clock times 5 s apart (phone clock 5:33:14 and 5:33:19)
- [x] Hardware: another app holding the camera gives `CAMERA_UNAVAILABLE` without hanging (the webcam is shared, so exercised with a missing `CAM_INDEX`)
- [x] Hardware: after `CAM_IDLE_CLOSE_SECONDS` the camera closes (LED off) and the next snap works (LED reported off by the user)
- [x] Record capture time with the camera open and closed (`docs/verification/stage-2.md`)

## 5. wincam stage 3: REST server and photos (2026-12-16)

Request: continue with spec §6 stage 3. This entry and the issue were
written after the work had started; the branch was cut late too.

- [x] `wincam/security.py`: token check (64+ hex characters), constant-time Bearer comparison
- [x] `wincam/make_token.py`: add `CAM_AUTH_TOKEN` to `.env` without printing it
- [x] `wincam/app.py`: `/health`, `/camera`, `/capture`, `{"error", "code"}` errors, access log
- [x] `wincam/__main__.py`: `python -m wincam`, exits with a message without a token
- [x] `wincam/camera.py`: resolution probe on first `/camera`; fix the idle-close race
- [x] `uv run pytest tests/integration` passes
- [x] Server without `CAM_AUTH_TOKEN` exits with a message
- [x] `curl /health` 200; `/capture` 401 without token; 200 and `FF D8` with token
- [x] `max_width=640` gives width 640; `zoom=2` shows the centre; `zoom=9` gives 422
- [x] Record `docs/verification/stage-3.md`

## 6. wincam stage 4: recording and file management (2026-12-16)

Request: continue with spec §6 stage 4.

- [x] `wincam/storage.py`: name rules, list, size limit, archive, move unfinished files to `incomplete/`
- [x] `wincam/recorder.py`: recording thread that writes frames by elapsed time (stage 1 finding), auto stop at `max_seconds`
- [x] `wincam/app.py`: `/record/start`, `/record/stop`, `/record/status`, `/recordings`, `/recordings/{name}`, `/recordings/{name}/archive`; `/health` shows `recording`
- [x] Unit tests (storage, recorder timing with a fake clock) and integration tests for the six routes
- [x] Hardware: start 201, status recording true, stop after 10 s 200
- [x] Hardware: `ffprobe` length of that file is 9 to 11 s
- [x] Hardware: the downloaded file plays (laptop: Media Foundation decode; other machine in stage 6)
- [x] Hardware: `max_seconds=5` stops by itself
- [x] Hardware: `/capture` during recording is 200 and the file has no gap
- [x] Hardware: start while recording and stop while idle are 409
- [x] Hardware: `CAM_STORAGE_LIMIT_MB=1` gives 507
- [x] Hardware: `/recordings/..%2F.env` gives 400
- [x] Hardware: archive removes the file from the list and puts it in `archive/`
- [x] Hardware: killing the server while recording, then restarting, moves the unfinished file to `incomplete/`
- [x] Record `docs/verification/stage-4.md`
- [x] Answer the user's question on focus: fixed focus, no focus control in DirectShow

## 7. wincam stage 5: command-line client cam.py (2026-12-16)

Request: continue with spec §6 stage 5.

- [x] `tools/cam.py`: the 10 commands of spec §8 with the Python standard library only
- [x] `CAM_URL` and `CAM_TOKEN` from the environment; `--url` overrides once
- [x] Exit codes 0 to 7 of spec §8; one-line errors on stderr; 10 s connect timeout
- [x] Never overwrite an output file: save under a numbered new name
- [x] Tests against a real HTTP server with a fake camera; a check that only standard-library modules are imported
- [x] Laptop: the 10 commands end with exit code 0 and leave their result files
- [x] Laptop: server off gives exit code 3 and one line within 10 s
- [x] Laptop: wrong token gives exit code 4
- [x] Laptop: `record out/clip.mp4 --seconds 5` starts, waits, stops and downloads
- [x] Laptop: an existing output file is kept and the new one gets a numbered name
- [x] Record `docs/verification/stage-5.md`

## 8. wincam stage 6: remote access (2026-12-17, draft, awaiting confirmation)

Request: the user put the connection info for the other machine into
`.env`. It holds SSH details for a container at 192.168.1.16
(port 17040). The laptop is 192.168.1.185 (DHCP).

Open decisions for the user before work starts:
- Test path: A) a Claude Code session in the container runs
  `tools/cam.py` (spec, no SSH), or B) SSH from the laptop for
  verification only (needs a CLAUDE.md rule change)
- Move the five SSH lines out of `.env` into a gitignored file
  (they cause python-dotenv parse warnings)

Planned items:
- [x] User: reserve 192.168.1.185 for the laptop in the router
- [x] `utils/scripts/firewall.ps1`: allow TCP 8579 inbound from 192.168.1.16 only (user runs it as admin)
- [x] `CAM_HOST=192.168.1.185` in the server settings
- [x] Other machine: `cam.py health` and `snap` succeed over the network
- [x] Other machine: median time of 10 snaps
- [x] Other machine: record, fetch and play the file (deferred from stage 4; playback skipped by user decision)
- [x] A third host or a blocked address cannot reach port 8579
- [x] Record `docs/verification/stage-6.md`

Update (2026-12-17): the user chose B (SSH from the laptop for
verification only), asked for `.env` in `KEY=VALUE` form, and reserved
the laptop's IP in the router.

- [x] User: reserve 192.168.1.185 for the laptop in the router
- [x] `.env` rewritten: `CAM_AUTH_TOKEN`, `CAM_HOST`, `REMOTE_SSH_*`; no python-dotenv warnings
- [x] CLAUDE.md: SSH exception for the laptop-to-client test harness only
- [x] `utils/scripts/firewall.ps1` written (parses; not yet run)
- [x] `utils/scripts/e2e_remote.py` plus unit tests; passes against 127.0.0.1
- [x] Register the laptop's key on the client container (`claude_test/stage6_install_ssh_key.py`)
- [x] Run `firewall.ps1 -RemoteAddress 192.168.1.16 -MakeNetworkPrivate` elevated (user approved UAC)
- [x] Client container: clone the repo from GitHub, run `e2e_remote.py` (median snap 0.182 s, 10.000 s clip)
- [x] Laptop IP change check: edit only `CAM_URL` and succeed again (192.168.1.186, then back to DHCP)
- [x] Fix: `cam.py` strips the token and never echoes it (found in the first remote run)
- [x] Address not in the rule is refused (rule pointed at 192.168.1.250, then restored)
- [x] Playback on the client: skipped by user decision (no ffmpeg on the container)
- [x] Record `docs/verification/stage-6.md`

## 9. wincam stage 7: Claude Code integration (2026-12-17)

Request: run stage 7 on the client container, where the user has set
up Claude Code (VS Code extension 2.1.351).

- [x] Check the Claude Code docs: `env` in `.claude/settings.local.json`, `CLAUDE.local.md`, hooks in a client clone
- [x] CLAUDE.md: camera section of spec §8 (in English)
- [x] Client: `.claude/settings.local.json` with `CAM_URL` and `CAM_TOKEN`; `CLAUDE.local.md` with the camera's position and target
- [x] New session: "check the workbench" runs `cam.py snap` and describes the photo
- [x] New session: "record 10 seconds" saves the file and gives the path
- [x] New session: reading small text makes it use `--zoom` on its own
- [x] New session with the server off: no repeated retries, tells the user
- [x] Clone into another folder, add only the two personal files, same behavior
- [x] Record `docs/verification/stage-7.md`
- [x] Fix the CLAUDE.md wording: run `cam.py` alone (no `; echo $?`), zoom is center only; rerun check 1 with 0 denials

## 10. Let Claude Code see recordings: frames and contact sheet (2026-12-17)

Request: Claude Code cannot read video. Implement option A (the server
extracts frames from a recording with OpenCV) and verify from Claude
Code session transcripts that it understands a recording as intended.

- [x] `wincam/frames.py`: pick frames by time (uniform) or by change, within an optional time range; contact sheet with time labels
- [x] API: `GET /recordings/{name}/sheet` (one JPEG) and `GET /recordings/{name}/frames` (zip of JPEGs); 400/404/409/422 like the download
- [x] `cam.py`: `sheet <name> <file>` and `frames <name> <folder>`, stdlib only, never overwrite
- [x] Unit and integration tests without a camera
- [x] CLAUDE.md: how to review a recording
- [x] Hardware: frames and sheet from a real recording; timing of the extraction
- [x] Client sessions: Claude reviews recordings of a static scene and of a scene with a known change; compare its account with what happened, from the transcripts
- [x] Record `docs/verification/recording-frames.md`
- [x] Add `--zoom` and `--region` to sheet and frames after S2 showed the small screen gets lost
- [x] Fix: a change right after the start was dropped by the minimum gap (found in S3)
- [x] Fix the flaky recorder stop test (1 in 15 failures, half-frame race)
- [ ] Open: replies in English to Korean requests in 3 of 5 runs; the language rule worked in 1 of 2 runs

## 11. README Quick Start for both machines (2026-12-17)

Request: in the GitHub README, the Quick Start must cover how to set up
this laptop as the camera server and how to connect a local Claude Code
machine to it.

- [x] README: summary, demo media, Quick Start part 1 (laptop: install, token, CAM_HOST, firewall, start, check)
- [x] README: Quick Start part 2 (Claude Code machine: clone, `.claude/settings.local.json`, `CLAUDE.local.md`, first request)
- [x] README: how it works, cam.py commands, troubleshooting by exit code, layout, status
- [x] Check every command on a fresh clone: laptop part on the laptop, client part on the container
- [x] Demo image chosen with the user (the repository is public): option 1, the robot workbench contact sheet

## 12. wincam stage 8: operations (2026-12-17)

Request: continue with spec §6 stage 8.

- [x] Logs: `logs/wincam.log`, rotated by size; old files moved (never deleted) to `logs/archive/`; works without a console (`pythonw`)
- [x] Startup: wait for the `CAM_HOST` address to exist (Wi-Fi may come up after logon)
- [x] `utils/scripts/install_task.ps1`: Task Scheduler task at logon, hidden, restarts on failure
- [x] `utils/scripts/monitor_remote.py`: stdlib client-side monitor, one CSV line per check (health, snap)
- [x] Reboot, log in, `/health` 200 with no manual step (user reboots)
- [x] Resume from sleep: `/capture` succeeds within 1 min (user sleeps the laptop) -- skipped by user decision (laptop stays on)
- [ ] 8 h, one snap per minute from the client: failures out of 480
- [x] Power settings documented (no sleep on AC power)
- [x] Record `docs/verification/stage-8.md`
- [x] Fix the Wi-Fi order after the first reboot joined another network (TP-Link_0624 priority 1, user approved)
- [x] Hardware: log rotation in a real server process (1 MB limit, 14,000 requests, no line lost)
- [x] 8 h run 1 (from 11:43): stopped at 441 checks with 2 failures; both were camera opens of 11.9 s and 5.3 s against the 5 s frame timeout (median open 2.2 s)
- [x] Fix: opening the camera gets its own time limit (20 s); the 5 s frame timeout starts once the camera is open (#24)
- [x] 4 h run, one snap per minute (240 checks) with the fix; user decision to shorten from 8 h -- 240 of 240 passed
- [x] Slow open on the real camera: 200 warm-up frames, open 8.6 s, photo 200 with the default limit; 503 after 3.0 s with `CAM_OPEN_TIMEOUT_SECONDS=3`
- [x] Record the user's decision (2026-12-17) to skip both remaining checks: resume from sleep, and the task's restart after the 300 s address wait

## 13. Record the work and a Quick Start for a Claude Code machine on the same network (2026-12-17)

Request: record the work done so far in the docs, and write in the Quick
Start what a Claude Code session on the same network must do to use the
camera.

- [x] `docs/verification/stage-8.md` and PR #25: the user skipped the two unverified checks
- [x] README status: stages 0 to 8 done, with the user's stage 8 decisions
- [x] README Quick Start part 2: what to get from the laptop, finding the address the laptop sees (Docker container: the host's address), checking `/health` with curl, clone, `.claude/settings.local.json`, `CLAUDE.local.md`, first `cam.py health` from Claude Code, example requests
- [x] README: one Claude Code machine at a time (the firewall rule names one address)
- [x] Check each command of part 2 on the client container

## 14. Raise the recording storage limit to 100 GB (2026-12-22)

Request: raise `CAM_STORAGE_LIMIT_MB` from 2 GB to 100 GB. The recording
folder held 2,029 MB against the 2,000 MB limit, so new recordings were
refused (exit 7). Drive C had 410.5 GB free.

- [x] `.env` on the laptop: `CAM_STORAGE_LIMIT_MB=102400` (the server counts 1 MB as 1,048,576 bytes); the code default stays 2,000
- [x] Restart the `wincam` task and check from the client that a recording starts again -- before: exit 7 STORAGE_FULL; after: 2 s recording, exit 0
- [x] `docs/operations.md`: recording storage, the limit and how to set it
