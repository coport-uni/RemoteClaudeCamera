# Stage 0: environment and camera check

Spec §6 stage 0. Run on the laptop.

## 2026-12-16, Claude Code session on the laptop

### Tools

| Check | Result |
|---|---|
| `python --version` | Python 3.12.10 |
| `uv --version` | uv 0.13.16, installed with `pip install --user uv`; `%APPDATA%\Python\Python312\Scripts` is not on `PATH` yet |
| `ffmpeg -version` | 9.1 full build, installed with `winget install Gyan.FFmpeg`; winget registered the `ffmpeg` alias, not yet checked in a new shell. Full path: `%LOCALAPPDATA%\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.1-full_build\bin` |
| `git --version` | 2.56.1.windows.2 |
| `claude --version` | Not on `PATH`; Claude Code runs as the VS Code extension |

### Camera

| Check | Result |
|---|---|
| Windows privacy: camera access, desktop apps | `Allow` (registry `ConsentStore\webcam\NonPackaged`) |
| `ffmpeg -list_devices true -f dshow -i dummy` | `"ASUS HD webcam" (video)` |
| `ffmpeg -f dshow -list_options true -i video="ASUS HD webcam"` | See table below |
| `ffmpeg -f dshow -i video="ASUS HD webcam" -frames:v 1 probe.jpg` | Not run yet: needs a person at the laptop |
| Target readable at working distance | Not checked yet: needs a person at the laptop |

Supported modes reported by DirectShow:

| Pixel format | Size | FPS |
|---|---|---|
| nv12 | 1280x720 | 15 to 30 |
| nv12 | 640x480 | 15 to 30 |
| yuyv422 | 1280x720 | 15 to 30 |
| yuyv422 | 640x480 | 15 to 30 |

The camera has no 1920x1080 mode, so the spec default `CAM_WIDTH=1920`,
`CAM_HEIGHT=1080` falls back to 1280x720 on this laptop.

### Status

Not passed. The photo capture and the readability check remain.
