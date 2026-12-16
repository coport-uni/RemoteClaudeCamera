# Stage 5: command-line client cam.py

Spec §6 stage 5 and §8. File: `tools/cam.py`. Tested on the laptop
against `python -m wincam` on `127.0.0.1:8579`, 2026-12-16. `cam.py` ran
with the system Python 3.12.10
(`C:\Users\USER1\AppData\Local\Programs\Python\Python312\python.exe`),
outside the project's virtual environment; `import fastapi` fails there,
so nothing but the standard library was available.

## Automated tests

```
$ uv run pytest -q
139 passed, 2 deselected in 11.88s
```

`tests/integration/test_cam_client.py` runs uvicorn in a thread with a
fake camera and calls `cam.main()`: all ten commands, no overwrite,
exit codes 2 (bad zoom, bad name, unknown command, missing `CAM_URL`),
3 (closed port, one stderr line, under the connect timeout), 4 (wrong
or missing token), 5 (camera cannot open), 6 (second start, stop while
idle), 7 (storage full), and `--url` overriding `CAM_URL`. One test
parses `tools/cam.py` and checks that every imported module is in
`sys.stdlib_module_names`.

## The ten commands

| # | Command | Output | Exit |
|---|---|---|---|
| 1 | `health` | `ok: laptop wincam 0.1.0, idle` | 0 |
| 2 | `snap out/stage5/snap.jpg` | `out\stage5\snap.jpg 113104 bytes` | 0 |
| 3 | `series out/stage5/series --count 3 --interval 1` | `series_1.jpg`, `series_2.jpg`, `series_3.jpg` | 0 |
| 4 | `record out/stage5/clip.mp4 --seconds 5` | `out\stage5\clip.mp4 2511553 bytes, rec_20261216_195419.mp4`; `ffprobe` `duration=5.000000` | 0 |
| 5 | `record-start --max-seconds 30` | `rec_20261216_195424.mp4` | 0 |
| 6 | `status` | `recording rec_20261216_195424.mp4: 0.156 s of 30 s, 3 frames` | 0 |
| 7 | `record-stop` | `rec_20261216_195424.mp4 2.467 s, 37 frames, 1265551 bytes` | 0 |
| 8 | `list` | six recordings, newest first, with size and length | 0 |
| 9 | `fetch rec_20261216_195424.mp4 out/stage5/fetched.mp4` | `out\stage5\fetched.mp4 1265551 bytes` | 0 |
| 10 | `archive rec_20261216_195424.mp4` | `archived rec_20261216_195424.mp4` | 0 |

`record --seconds S` starts a recording with `max_seconds=S`, waits until
the server reports that it stopped by itself, and downloads the file.
Waiting for the server's own stop, instead of sending a stop at second
`S`, keeps the two from racing.

## Error cases

| Check | Result |
|---|---|
| Output file exists | `snap out/stage5/snap.jpg` again wrote `out\stage5\snap_1.jpg`, exit 0; `snap.jpg` kept the same SHA-256 |
| Wrong token | `cam.py: UNAUTHORIZED: missing or wrong token`, exit 4, no file written |
| Server off | `cam.py: cannot reach the camera server at http://127.0.0.1:8579: [WinError 10061] ...`, exit 3, one line, 2.17 s |
| No host answers (`10.255.255.1`) | `cam.py: cannot reach the camera server at http://10.255.255.1:8579: timed out`, exit 3, one line, 10.11 s |

The 10 s limit applies to connecting. After the connection is made the
socket timeout rises to 30 s, because opening a closed camera takes
about 2 s and the first `/camera` call probes sizes for about 6 s. With
no host answering, the command ends at the connect timeout plus Python's
start-up time.

## Status

Passed on 2026-12-16.
