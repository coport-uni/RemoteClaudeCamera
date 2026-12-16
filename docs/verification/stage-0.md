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
| `ffmpeg -f dshow -video_size 1280x720 -i video="ASUS HD webcam" -frames:v 1 probe.jpg` | Saved, MJPEG 1280x720, opens. The command took 35.8 s wall time; OpenCV opens the same camera in 0.57 s (stage 1), so the delay is in ffmpeg's DirectShow setup |
| Target readable at working distance | See "Readability" below |

Supported modes reported by DirectShow:

| Pixel format | Size | FPS |
|---|---|---|
| nv12 | 1280x720 | 15 to 30 |
| nv12 | 640x480 | 15 to 30 |
| yuyv422 | 1280x720 | 15 to 30 |
| yuyv422 | 640x480 | 15 to 30 |

The camera has no 1920x1080 mode, so the spec default `CAM_WIDTH=1920`,
`CAM_HEIGHT=1080` falls back to 1280x720 on this laptop.

### Readability

First photo: the lid was tilted back and the camera showed the ceiling,
so the user moved the laptop to face the workbench. Second photo, taken
with OpenCV DirectShow at 1280x720 after 5 warm-up frames:

| Target | Approximate distance | Readable |
|---|---|---|
| "XR" marking on the impact driver, letters about 3 cm tall | 0.5 m | Yes |
| "UR" logo on the robot arm joint | 1.5 m | Yes |
| "APP" wall sign | 3 m | Yes |
| Brand text on the driver battery, letters about 1 cm tall | 0.5 m | No |
| Small print on the yellow sticker and box labels | 1 m | No |

A 4x crop and resize of the small text (the same as `zoom=4`) adds no
detail: 720p is the limit, and digital zoom cannot recover it. The
built-in webcam identifies objects, their positions and large markings;
it cannot read text of about 1 cm or smaller at 0.5 m or more.

Spec §9 decision "is the built-in webcam sufficient": the user chose the
built-in webcam on 2026-12-16. Text of about 1 cm stays out of reach; if
that becomes necessary later, an external USB webcam needs only a new
`CAM_INDEX`.

### Status

Passed on 2026-12-16: the photo was saved, and the maximum size and frame
rate are recorded above (spec pass criterion). Photos were taken with the
user's approval; the user moved the laptop for the second one.
