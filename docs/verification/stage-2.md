# Stage 2: camera layer

Spec §6 stage 2. Modules: `wincam/config.py`, `wincam/imaging.py`,
`wincam/camera.py`, `wincam/snap.py`. Laptop camera: ASUS HD webcam,
DirectShow, 2026-12-16.

## Automated tests

```
$ uv run pytest tests/unit -q
31 passed in 1.07s
```

The run was repeated three times with the same result. The fake capture
and fake clock in `tests/fakes.py` cover: fresh frame after warm-up,
newer frame per request, open failure without waiting, factory
exception, recovery on the next request, one reopen after read
failures, error after a second run of failures, frame timeout, idle
close and reopen, requests keeping the camera open, `idle 0` never
closing, and `close()` releasing the device.

`zoom=2.0` on a synthetic frame whose pixels hold their own column and
row equals the centre half exactly
(`test_zoom_two_keeps_the_centre_half`,
`test_zoom_two_render_at_crop_width_is_the_exact_centre`).

```
$ uv run pytest -m hardware -q
2 passed, 31 deselected in 4.66s
```

## Hardware checks

| Check | Result |
|---|---|
| 20 consecutive `python -m wincam.snap out/stage2/snap_NN.jpg` | 20 of 20 succeeded, 1280x720 each, about 106 KB |
| Capture time, camera closed (new process each time, includes open and 5 warm-up frames) | min 2.020 s, median 2.057 s, max 2.105 s over the 20 runs |
| Capture time, camera open (render and JPEG included) | median 0.013 s, max 0.035 s over 10 runs |
| First capture after idle close | 1.612 s |
| Idle close, `CAM_IDLE_CLOSE_SECONDS=10` | `is_open` was `False` 11.5 s after the last request; the next capture worked |
| Camera LED off after idle close | Script side passed with `CAM_IDLE_CLOSE_SECONDS=8`: `is_open` was `False` 10 s after the last photo, and the next photo worked. LED: the user saw it light while the camera was active and reported that it seemed to go off at idle close ("꺼진 것 같네") |
| Photos 5 s apart show clock times 5 s apart | Passed with the camera kept open: the phone clock reads 5:33:14 and 5:33:19; `captured_at` 17:33:13.845 and 17:33:18.875, 5.030 s apart (`claude_test/stage2_clock_led.py`) |
| Another app holding the camera | See below |
| USB webcam replug | Not applicable: built-in webcam |

### The webcam is shared between applications

While `Camera` held the webcam, a second Python process opened it with
DirectShow and read a frame (control step of
`claude_test/stage2_timing_idle.py`). With the Windows Camera app
running, `python -m wincam.snap` also succeeded:

```
out\stage2\snap_with_camera_app.jpg 1280x720 from 1280x720, 107085 bytes, 2.072 s
exit=0 elapsed=2.51 s
```

Nobody watched the screen, so it is not confirmed that the Camera app
was showing its preview at that moment.

On this laptop another application does not block wincam, so the spec
check "another app using the camera gives `CAMERA_UNAVAILABLE`" cannot
be produced this way. The same error path was exercised on the real
driver with a camera number that does not exist:

```
$ CAM_INDEX=5 python -m wincam.snap out/stage2/snap_bad_index.jpg
CAMERA_UNAVAILABLE: cannot open the camera: it is missing, blocked by the Windows camera privacy setting, or held by another app
exit=5 elapsed=0.45 s file_exists=False
```

It ends with exit code 5 in under half a second and does not hang.

## Status

Passed on 2026-12-16. The LED observation is the user's report, given
with slight uncertainty; `Camera.is_open` turning `False` is the
measured evidence that the device was released.

At this camera position the battery label "DEWALT 20V XR 5Ah" is
readable, closer than the targets judged in stage 0.
