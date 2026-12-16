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
- [x] Stage 0: capture `probe.jpg` with ffmpeg (readability of the real target still open: camera faced the ceiling)
- [x] Stage 1: add `pyproject.toml` (uv, FastAPI, OpenCV headless, pytest, ruff, mypy)
- [x] Stage 1: write `utils/scripts/probe_camera.py`; `--writer-only` run passes
- [x] Stage 1: run the probe on the webcam for dshow and msmf (msmf plugin missing from the headless wheel)
- [x] Stage 1: decode the clips through Windows Media Foundation (`claude_test/mf_playback_check.ps1`)
- [x] Stage 1: fix `CAM_BACKEND`, `CAM_WARMUP_FRAMES`, codec and extension from the measurements (`docs/verification/stage-1.md`)

## 3. Setup checks 7-10 in a new session (2026-12-16)

Request: run setup manual §7 checks 7-10 in a new Claude Code session.

- [x] Check 7: common rules are loaded; the session states rule §1.1 No File Deletion
- [x] Check 8: writing `tests/debug_x.py` is blocked and points to `claude_test/`
- [x] Check 9: reading `.env` is blocked
- [x] Check 10: lint feedback reaches Claude (first run failed: `ruff` was not on `PATH`; passed after adding `%APPDATA%\Python\Python312\Scripts` to the user `PATH` and restarting VS Code)
- [x] Merge #2 (LF endings for the generated settings)
