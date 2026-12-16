# claude_test

Debug scripts and one-off experiments (common rules §3). Not part of CI.

| File | Purpose | What was learned |
|---|---|---|
| `lint_hook_check.py` | Fixture for setup check 10 | `post-write-lint.sh` warns and exits 0 when `ruff` is not on `PATH`, so Claude gets no lint feedback. With `%APPDATA%\Python\Python312\Scripts` on `PATH` it reports F401 back to Claude |
| `mf_playback_check.ps1` | Stage 1: decode one frame of each clip through Windows Media Foundation (`MediaComposition.GetThumbnailAsync`) | Windows PowerShell 5.1 hides `Add` on projected WinRT lists; call it through `ICollection[T]`. Check the script with a known-good H.264 clip first: the first version failed on every file |

## Rerunning check 10

`lint_hook_check.py` is kept ruff-clean. To rerun setup check 10, ask
Claude in a new session to add `import os` to it: the lint hook must
report F401 back to Claude. Then remove the import again.
