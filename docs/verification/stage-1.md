# Stage 1: OpenCV probe

Spec §6 stage 1. Script: `utils/scripts/probe_camera.py`.
Run on the laptop on 2026-12-16 with the user's approval, OpenCV 4.14.0
(`opencv-python-headless` 4.14.0.94), camera ASUS HD webcam, index 0.

## Command

```
uv run python utils/scripts/probe_camera.py --output out/probe
```

## Capture backends

| Backend | Opened | Open s | First frame s | Size | FPS |
|---|---|---|---|---|---|
| dshow | True | 0.566 | 0.640 | 1280x720 | 29.3 |
| msmf | False | 0.000 | - | - | - |

1920x1080 was requested; the camera returned 1280x720, its largest mode.

Brightness (mean pixel value) of the first 10 dshow frames:
142, 142, 142, 142, 142, 142, 142, 142, 142, 143. No black frames, no
exposure ramp under this lighting (ceiling fluorescent lights).

### Why msmf fails

The OpenCV debug log shows that the Media Foundation backend is a plugin
that cannot be loaded:

```
Found 2 plugin(s) for MSMF
load ...\.venv\Lib\site-packages\cv2\opencv_videoio_msmf4140_64.dll => FAILED
```

The `opencv-python-headless` 4.14.0.94 wheel ships only
`opencv_videoio_ffmpeg4140_64.dll`; the MSMF plugin DLL is not in the
package. The spec premise "OpenCV can choose DirectShow and Media
Foundation on Windows" holds only for DirectShow with this package.

## Video writer

Writer check with the 3 seconds of dshow frames (89 frames read):

| Format | Opened | Written | Read back | Bytes |
|---|---|---|---|---|
| mp4v in .mp4 | True | 89 | 89 | 3316932 |
| avc1 in .mp4 | False | 0 | 0 | 0 |
| MJPG in .avi | True | 89 | 89 | 10882366 |

avc1 (H.264) fails because `openh264-2.5.0-win64.dll` is not installed.
The same results with synthetic frames: mp4v and MJPG write and read back
45 of 45 frames, 3.000 s each.

### Playback

Checked with `claude_test/mf_playback_check.ps1`, which decodes a frame
through Windows Media Foundation, the stack the Windows player uses. An
H.264 clip made by ffmpeg served as the positive control first.

```
out\probe\control_h264.mp4: OK, duration 5.934 s, thumbnail 16582 bytes
out\probe\dshow_mp4v_mp4.mp4: OK, duration 5.934 s, thumbnail 16637 bytes
out\probe\dshow_mjpg_avi.avi: OK, duration 5.933 s, thumbnail 16636 bytes
out\probe\synthetic_mp4v_mp4.mp4: OK, duration 3.000 s, thumbnail 2454 bytes
out\probe\synthetic_mjpg_avi.avi: OK, duration 3.000 s, thumbnail 2437 bytes
```

`ffmpeg -v error -i <clip> -f null -` decodes both dshow clips with no
errors. The user then watched `dshow_mp4v_mp4.mp4` in the default
Windows player and confirmed that it plays.

### Finding: file length follows the written frame rate

The camera delivered about 30 frames per second, and the writer stored
them at 15 fps, so 3 seconds of capture became a 5.93 second file. This is
the spec §9 risk "real fps differs from file fps". Stage 4 must pick frames
by elapsed time, as spec §4 requires.

## Decisions

| Setting | Value | Evidence |
|---|---|---|
| `CAM_BACKEND` | `dshow` | Only working backend; msmf plugin missing |
| `CAM_WARMUP_FRAMES` | `5` (spec default kept) | Brightness was stable from the first frame, but only one lighting condition was measured; 5 frames cost about 0.17 s at 29.3 fps |
| `CAM_WIDTH`, `CAM_HEIGHT` | `1920`, `1080` requested | Camera falls back to 1280x720, as the spec expects |
| Recording codec | `mp4v` | Writes and reads back every frame, decodes in Media Foundation, 3.3 times smaller than MJPG |
| Recording extension | `.mp4` | Spec §4 file names (`rec_YYYYMMDD_HHMMSS.mp4`) stay unchanged |

## Status

Passed on 2026-12-16.
