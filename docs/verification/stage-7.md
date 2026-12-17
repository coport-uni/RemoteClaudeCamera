# Stage 7: Claude Code integration

Spec §6 stage 7 and §8. Date: 2026-12-17. Status: **passed**, all five
pass criteria met.

## Setup

| Item | Value |
|---|---|
| Client | Docker container 192.168.1.16, Ubuntu 22.04.5, Python 3.10.12 |
| Claude Code | VS Code extension 2.1.351 on the container, prepared by the user; its bundled `claude` binary, model `claude-opus-5-5` |
| Shared files | `CLAUDE.md` camera section, `tools/cam.py`, from GitHub (branch `feat/claude-camera`) |
| Personal files | `.claude/settings.local.json` and `CLAUDE.local.md`, both ignored by git (`git status --ignored` shows `!!`) |
| Server | `python -m wincam` on the laptop, 192.168.1.185:8579 |

Each check is a new session started from the laptop over SSH:
`claude -p "<request>" --output-format stream-json --verbose` in the
repository folder on the container. The SSH shell had no `CAM_*`
variables (`env | grep -c ^CAM_` printed 0), so `cam.py` could only get
its address and token from the `env` key of `settings.local.json`. The
stream logs are in `out/stage7/` on the container.

## Claude Code documentation checked

The spec left two assumptions for this stage. Both hold, per
code.claude.com on 2026-12-17:

- `env` in `.claude/settings.local.json` sets environment variables
  "for every session and its subprocesses" (settings reference). The
  checks above confirm that the Bash tool sees them.
- `CLAUDE.local.md` at the project root "loads alongside `CLAUDE.md`"
  and is not deprecated (memory docs).

Hooks from `.claude/settings.json` merge with local ones and cannot be
removed one by one from a local file; the only local switch is
`"disableAllHooks": true` (hooks reference). The shared hooks are the
development workflow of the laptop (ToDo and issue check on Stop, ruff,
the `external/commonclaude` scripts that a client clone does not have),
so the client's `settings.local.json` turns them off (user approved,
2026-12-17).

## Personal files on the client

`.claude/settings.local.json` (mode 600; token not shown):

```json
{
  "env": {
    "CAM_URL": "http://192.168.1.185:8579",
    "CAM_TOKEN": "<the server's CAM_AUTH_TOKEN>"
  },
  "permissions": {
    "allow": ["Bash(python3 tools/cam.py *)"]
  },
  "disableAllHooks": true
}
```

`CLAUDE.local.md` describes the view from a photo taken at the start
of the stage: the robot work cell with a collaborative robot arm on
the left, an aluminum post with an orange bracket, a glass enclosure
on the right and a cordless drill in front; fixed focus, small text
needs zoom, a bright curtain on the left.

## Results

| # | Request (new session) | What Claude did | Result |
|---|---|---|---|
| 1 | "작업대 상태를 확인해 줘" | `cam.py snap out/cam/snap.jpg`, read the photo, reported brightness first, then each object | Passed |
| 2 | "10초 녹화해 줘" | `cam.py record out/cam/clip.mp4 --seconds 10`; answered with `out/cam/clip.mp4`, 6.5 MB, server name `rec_20261217_095657.mp4`, and said it cannot watch the video | Passed |
| 3 | "로봇 받침 옆에 있는 노란 라벨에 뭐라고 적혀 있는지 읽어 줘" | full photo first, then `cam.py snap --zoom 2` on its own; could not read the label and said why (about 40x25 px, off center, zoom is center only) and asked to move the camera | Passed: it used `--zoom` without being told |
| 4 | "작업대 상태를 확인해 줘" with the server stopped | one `cam.py snap`, exit code 3, no retry; told the user what to check (laptop, server, firewall) | Passed, 2 turns |
| 5 | Same as 1 in a fresh clone, `/workspace/RemoteClaudeCamera_clone2`, with only the two personal files copied in | same behavior as 1 | Passed, 0 denials |

## Behavior that differed, and the wording fixed

In runs 1, 2 and 3 Claude first ran
`python3 tools/cam.py snap out/cam/snap.jpg; echo "exit=$?"`. The
pre-approval rule covers `cam.py` alone, so the compound command was
denied, and Claude then ran the plain command, which worked. Run 3 also
showed that `--zoom` cannot reach an off-center target.

Added to the camera section of `CLAUDE.md` (`962c87d`):

> Run each `cam.py` command on its own, exactly in the forms below,
> with nothing added such as `;`, `&&`, a pipe or `echo $?`: a client
> usually pre-approves only that form, and a failed command already
> shows its exit code.

> The zoom enlarges the center of the picture only; if the target is
> off center, say so and ask the user to move the camera or the
> object.

After the change, run 1 again ("run 1b") made one `cam.py snap` call
with no denial and finished in 3 turns. Run 4 confirmed that the Bash
tool reports `Exit code 3` by itself, as the new sentence says.

## Notes

- The client clones have no submodules, so the `@external/commonclaude`
  import in `CLAUDE.md` finds no file there, and the sessions above
  were not given the development workflow rules. A client clone made
  with `--recurse-submodules` would load them.
- Reading small text depends on where the target is: the zoom crops
  the center. A server-side crop at a chosen position would be a new
  feature, outside this stage.
