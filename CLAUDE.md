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

The camera section for client machines is written in stage 7
(spec §8). Until then, the camera is not available to Claude Code.
