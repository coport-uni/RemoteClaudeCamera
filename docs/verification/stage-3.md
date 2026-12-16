# Stage 3: REST server and photos

Spec §6 stage 3. Modules: `wincam/app.py`, `wincam/security.py`,
`wincam/__main__.py`, `wincam/make_token.py`. Laptop camera: ASUS HD
webcam, DirectShow, 2026-12-16. The server listened on `127.0.0.1:8579`
only.

## Automated tests

```
$ uv run pytest tests/integration -q
20 passed in 0.98s
$ uv run pytest -q
69 passed, 2 deselected in 1.97s
```

`tests/integration/test_api.py` drives every route with a camera built on
the fake device of `tests/fakes.py`: 401 without and with a wrong token,
`/health` without a token and without device details, JPEG with
`Cache-Control: no-store`, `X-Frame-Size` and `X-Captured-At`,
`max_width`, `zoom=2` against `render()` of the same background, 422 for
out-of-range arguments, 503 `CAMERA_UNAVAILABLE`, `/camera` sizes, and
the refusal to start without a valid token.

## Server start without a token

Run from an empty folder, so no `.env` was read:

```
$ env -u CAM_AUTH_TOKEN python -m wincam
error: CAM_AUTH_TOKEN is not set; refusing to start without authentication. Generate one with `python -m wincam.make_token` and put it in .env.
exit=1
```

The message was then reworded to "Run `python -m wincam.make_token` to
add one to .env.", because that command writes `.env` itself.

The token for the checks below was created with
`python -m wincam.make_token`; it stays in `.env`, which git ignores, and
was never printed.

## curl checks

```
1 health: {"status":"ok","version":"0.1.0","name":"laptop","recording":false} 200
2 capture, no token: {"error":"missing or wrong token","code":"UNAUTHORIZED"} 401
3 capture, wrong token: {"error":"missing or wrong token","code":"UNAUTHORIZED"} 401
4 capture, token: 200 image/jpeg 1.965996s
  first 2 bytes:  ff d8
cache-control: no-store
x-captured-at: 2026-12-16T18:39:15.756+09:00
x-frame-size: 1280x720
5 max_width=640: 200
6 zoom=2: 200
7 zoom=9: ...,"msg":"Input should be less than or equal to 4","input":"9","ctx":{"le":4.0}}]} 422
  capture.jpg: 1280x720
  capture_640.jpg: 640x360
  capture_zoom2.jpg: 1280x720
```

The `zoom=2` photo shows the centre of the default photo enlarged (the
red pipe and the dome camera in the middle of the ceiling view).

## Timing

| Request | Time |
|---|---|
| First `/capture`, camera closed | 1.966 s |
| `/capture`, camera open, 10 runs | min 0.009 s, median 0.025 s, max 0.481 s |
| First `/camera` (resolution probe) | 5.598 s |
| Second `/camera` (stored result) | 0.021 s |

`/camera` reported `supported_sizes` 640x480 and 1280x720, the same as
DirectShow listed in stage 0. The probe takes about 5 s on this webcam,
so it runs only on the first `/camera` call and never on a photo request.

Every `/capture` wrote an access log line with time, caller IP and
arguments:

```
2026-12-16 18:39:36,076 INFO wincam.access: capture from 127.0.0.1 max_width=1280 zoom=1.00 quality=85
```

## Fix found during this stage

A request that arrived while the capture thread was closing for
idleness waited until its timeout, because the thread ended without
publishing a frame. `Camera` now restarts the thread in that case.
`test_request_during_idle_close_still_gets_a_frame` holds the thread in a
slow `release()`; it fails without the fix (`CameraUnavailableError`
after the timeout) and passes with it.

## Status

Passed on 2026-12-16.
