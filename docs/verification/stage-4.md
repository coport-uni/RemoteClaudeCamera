# Stage 4: recording and file management

Spec §6 stage 4. Modules: `wincam/recorder.py`, `wincam/storage.py`,
six routes in `wincam/app.py`. Laptop camera: ASUS HD webcam, DirectShow,
2026-12-16. The server listened on `127.0.0.1:8579`; recordings went to
`./recordings` (gitignored).

## Automated tests

```
$ uv run pytest -q
123 passed, 2 deselected in 5.67s
$ uv run pytest -m hardware -q
2 passed, 123 deselected in 4.83s
```

Unit tests drive the recorder with a fake clock: the file holds
`max_seconds * fps` frames after an automatic stop, also when each loop
takes three frame intervals; a stop writes `round(elapsed * fps)`
frames; a real OpenCV writer produces a file whose frame count, rate and
length match. Integration tests cover the six routes with the real
recorder and a fake camera, including 401, 409, 422, 400, 404, 503 and
507.

## Hardware checks

| Check | Result |
|---|---|
| Start 201, `recording` true, stop 200 after 10 s | Passed: start 201 in 1.958 s (camera closed), status `recording: true`, stop `{"seconds": 10.267, "frames": 154, "bytes": 5105296}` |
| `ffprobe` length 9 to 11 s | Passed: `duration=10.266667`, 154 frames at 15 fps |
| Downloaded file plays | Passed on the laptop: the download is byte-identical to the server file, `ffmpeg -f null` decodes it without errors, and Media Foundation (the Windows player's decoder) opens it: `OK, duration 10.267 s`. The other machine gets this check in stage 6 |
| `max_seconds=5` stops by itself | Passed: `recording: true` at 3.1 s, `false` at 6 s; file `duration=5.000000` |
| `/capture` during recording, no gap | Passed: 20 photos at 0.5 s intervals, all 200; the recording has 0 repeated frames |
| Start while recording, stop while idle | Passed: `ALREADY_RECORDING` 409 and `NOT_RECORDING` 409 |
| `CAM_STORAGE_LIMIT_MB=1` | Passed: `{"error":"recording folder reached 1 MB","code":"STORAGE_FULL"}` 507 |
| `/recordings/..%2F.env` | Passed: `INVALID_NAME` 400 (curl `--path-as-is`; the raw `../.env` also gives 400) |
| Archive | Passed: the file left the list and is in `recordings/archive/` |
| Kill during recording, restart | Passed: after the kill `rec_20261216_190952.part.mp4` (3.7 MB) was left; on restart the server logged `moved unfinished rec_20261216_190952.part.mp4 to incomplete/` and `/health` answered 200. `ffprobe` on the moved file says `moov atom not found`, confirming it was never closed |

Gaps were counted with `claude_test/stage4_gap_check.py`: consecutive
real frames differ by a mean pixel value of about 1.0 (minimum 0.92),
repeated frames by about 0.001, so the 0.5 threshold separates them.

## Defects found and fixed

1. **Frozen start.** The first version started the clock before the
   camera was open. The open time was filled with copies of the first
   frame: 17 identical frames (1.13 s) at the start of the first test
   file. `Recorder.start` now opens the camera first and starts the clock
   at the first live frame; the start request answers after the open
   (1.96 s with the camera closed). The same check afterwards: 0
   repeated frames.
2. **Endless loop from rounding.** The loop sleeps until
   `started + n / fps`; floating-point rounding could leave
   `elapsed * fps` a hair below `n`, so frame `n` never fell due and the
   loop spun on zero-length sleeps. Found by the fake-clock test, which
   hung; fixed with a 1 µs tolerance in `frames_due`. The recording
   thread is now a daemon, so a stuck thread can no longer keep the
   process alive.
3. **Default length above the limit.** Without `max_seconds` in the body,
   the 30 s default was refused when `CAM_RECORD_MAX_SECONDS` was lower.
   The default is now the smaller of the two.

## Camera focus

Asked by the user during this stage. DirectShow reports no focus
control on this webcam:

```
CAP_PROP_AUTOFOCUS get: -1.0
CAP_PROP_FOCUS get: -1.0
set AUTOFOCUS=1 accepted: False
set FOCUS=50 accepted: False -> -1.0
```

The lens is fixed focus, as spec §9 assumed. Objects at the workbench
distances of stage 0 (0.5 to 3 m) were sharp in the photos.

## Status

Passed on 2026-12-16.
