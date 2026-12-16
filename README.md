# RemoteClaudeCamera

Let a Claude Code session on one computer look through the webcam of a
Windows laptop on the same home or office network.

> Status: under development. See `ToDo.md` and
> `docs/verification/` for what is done and verified. A demo photo is
> added once the remote stage (stage 6) passes.

## Quick Start

Needs: Git for Windows (Git Bash), Python 3.12+, and
[uv](https://docs.astral.sh/uv/) (a Python package manager).

```bash
git clone --recurse-submodules https://github.com/coport-uni/RemoteClaudeCamera
cd RemoteClaudeCamera
bash utils/scripts/sync_commonclaude.sh
```

## How it works

- The laptop runs a small web server (`wincam`) that owns the webcam. It
  takes photos and records short videos when asked.
- The other computer runs `tools/cam.py`, a command-line tool that sends
  requests to that server and saves the photo or video it gets back.
- Claude Code reads the instructions in `CLAUDE.md`, runs `cam.py`, and
  then reads the saved photo.
- Every request needs a secret token, and the server only listens on the
  private network.

## Repository layout

| Path | Contents |
|---|---|
| `external/` | Git submodules: shared Claude rules and the reference project |
| `utils/` | Helper scripts and tools |
| `docs/` | Specification, references and verification records |
| `tests/` | Automated tests that run without a camera |
| `claude_test/` | Throwaway debug scripts |
