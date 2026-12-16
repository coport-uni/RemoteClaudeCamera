# claude_test

Debug scripts and one-off experiments (common rules §3). Not part of CI.

| File | Purpose | What was learned |
|---|---|---|
| `lint_hook_check.py` | Fixture for setup check 10 | `post-write-lint.sh` warns and exits 0 when `ruff` is not on `PATH`, so Claude gets no lint feedback. With `%APPDATA%\Python\Python312\Scripts` on `PATH` it reports F401 back to Claude |
| `mf_playback_check.ps1` | Stage 1: decode one frame of each clip through Windows Media Foundation (`MediaComposition.GetThumbnailAsync`) | Windows PowerShell 5.1 hides `Add` on projected WinRT lists; call it through `ICollection[T]`. Check the script with a known-good H.264 clip first: the first version failed on every file |
| `stage2_timing_idle.py` | Stage 2: capture time with the camera closed and open, and idle close | Open-camera capture is about 0.013 s, closed about 2 s. DirectShow lets a second process read frames while this one holds the webcam, so "another process can open it" does not prove release; use `Camera.is_open` and the LED |
| `stage2_clock_led.py` | Stage 2: two photos of a seconds clock 5 s apart with the camera open, then the LED turning off at idle close | Needs a person holding a clock and watching the LED |
| `stage4_gap_check.py` | Stage 4: count runs of identical consecutive frames in a recording | Real frames differ by about 1.0 mean pixel value, repeated ones by about 0.001; the first version of the recorder froze the first 1.1 s while the camera opened |

## Rerunning check 10

`lint_hook_check.py` is kept ruff-clean. To rerun setup check 10, ask
Claude in a new session to add `import os` to it: the lint hook must
report F401 back to Claude. Then remove the import again.
