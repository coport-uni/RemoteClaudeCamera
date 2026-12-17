# Stage 8: operations

Spec §6 stage 8. Date: 2026-12-17. Status: **passed with changes the
user decided**. The long run was 4 h instead of 8 h. Two checks were
skipped and stay unverified: recovery after sleep, and the scheduled
task's restart after the server gives up waiting for its address. The
table at the end lists each criterion.

## Setup

| Item | Value |
|---|---|
| Laptop (server) | Windows 11, Wi-Fi `TP-Link_0624`, 192.168.1.185, plugged in, lid open |
| Server | Task Scheduler task `wincam` from `utils/scripts/install_task.ps1`, `.venv\Scripts\pythonw.exe -m wincam` in the working copy on branch `feat/operations` |
| Client | Docker container on 192.168.1.16, clone of this repository from GitHub, `utils/scripts/monitor_remote.py` |
| Monitor | Every interval: `cam.py health`, then `cam.py snap`; one CSV row per check, flushed at once. The monitor runs on the container, so its record goes on while the laptop reboots |

## Start at logon

`install_task.ps1 -StartNow` registered the task for the current user
without administrator rights. The task runs only while the user is
logged on (the webcam belongs to the interactive session), restarts
every minute on failure, and has no time limit. `pythonw.exe` opens no
console window; all output goes to `logs/wincam.log`.

## Reboot 1: the laptop joined another Wi-Fi

The monitor on the container checked every 10 s. After the user's
reboot the laptop joined `WUNIST_AAA` (10.64.150.85) instead of
`TP-Link_0624`. The server did what it was built to do: it logged
`waiting for 192.168.1.185 ...` every 5 s instead of exiting. Checks
failed from 11:21:37 to 11:25. The user switched the Wi-Fi back to
`TP-Link_0624` at 11:26:00; the server bound 215.4 s after it started
waiting, and the next check passed (62 checks in all).

Fix, approved by the user: `netsh wlan set profileorder
name="TP-Link_0624" interface="Wi-Fi" priority=1` succeeded. Running
`netsh wlan set profileparameter` on `WUNIST_AAA` answered "not found",
because that profile was no longer stored; the stored profiles are
`TP-Link_0624` and `CNERG5G`. `docs/operations.md` explains how to do
this on another laptop.

## Reboot 2: no manual step

| Event (KST) | Time |
|---|---|
| Restart | 11:28:55 |
| User logged on | 11:29:37 |
| Server started (log), address already present, no wait | 11:29:47 |
| First passing check from the container | 11:29:50, 13 s after logon |

The monitor recorded 93 checks; the 3 failures all fell inside the
reboot. Nobody touched the laptop between logon and the first passing
check.

Not observed: the server exits after `CAM_BIND_WAIT_SECONDS` (300 s) if
the address never appears, and the task should start it again one
minute later. In reboot 1 the Wi-Fi came back before the 300 s ran out,
so that restart never happened. Testing it would have meant pointing
`CAM_HOST` in `.env` at a missing address for about 10 minutes; the
user decided to skip it (2026-12-17, "1,2번 테스트를 생략해도 될 것
같아"), so it is **not verified**.

## Log rotation

A second server on 127.0.0.1:8580 ran with `CAM_LOG_DIR=out/logtest`
and `CAM_LOG_MAX_MB=1`, and received 14,000 `/health` requests in
7.6 s:

| File | Size |
|---|---|
| `out/logtest/archive/wincam_20261217_114454.log` | 1,048,503 bytes |
| `out/logtest/wincam.log` | 226,044 bytes |

All 14,000 request lines were in the two files: rotation moved the
full file and dropped nothing. The test server was stopped afterwards.

In normal operation, one check a minute writes 5 lines, about
400 bytes. The 4 h run below wrote 1,205 lines and 101,284 bytes,
about 0.6 MB a day, so the default 10 MB limit rotates about every
16 days.

## Power settings

Read with `powercfg` on the laptop, power plan "Balanced", on AC power,
battery at 100 %:

| Setting | AC | Battery |
|---|---|---|
| Sleep after (`STANDBYIDLE`) | 0 (never) | 0 (never) |
| Hibernate after (`HIBERNATEIDLE`) | 0 (never) | 0x7fffffff s |
| Lid close action (`LIDACTION`) | not offered by this plan | |

The laptop uses Modern Standby (S0). Documented in
`docs/operations.md`.

## Resume from sleep: skipped

The user decided not to test it, because the laptop stays on
("절전은 노트북을 계속 킨상태로 유지할거라 괜찮을 것 같아",
2026-12-17). Recovery after sleep is therefore **not verified**, and
`docs/operations.md` says so.

## Long run 1: 8 h, stopped at 441 checks with 2 failures

Started 11:43:02 KST, one check a minute, 480 planned. Stopped by hand
at 19:03 after 441 checks, because two had already failed:

| Time (KST) | Check | Result | Server log |
|---|---|---|---|
| 13:30:02 | 108 | snap exit 5, `CAMERA_UNAVAILABLE: no frame from the camera within 5.0 s` | `/capture` 503 at 13:30:07, then `camera opened in 11.860 s` |
| 18:02:01 | 380 | the same | `/capture` 503 at 18:02:06, then `camera opened in 5.285 s` |

`health` passed in all 441 checks, and the check after each failure
passed. With one check a minute and a 30 s idle close, every snap
opened the camera. Of 441 opens, the median was 2.205 s, the 99th
percentile 2.826 s, and only these two took 4 s or more.

Cause: `Camera.get_frame` counted its 5 s timeout from the request, so
an open slower than 5 s used up the whole wait.

Fix (#24): opening has its own limit, `CAM_OPEN_TIMEOUT_SECONDS`
(default 20 s), and the 5 s frame timeout starts once the camera is
open. 20 + 5 s stays under the 30 s that `tools/cam.py` waits. Two
unit tests cover a slow open that still succeeds and one that exceeds
the limit.

The full test runs while fixing this showed a second, older problem:
`test_server_exits_with_a_message_without_token` calls `main()`, which
calls `configure_logging`, and left handlers on the root logger with a
closed stream. Camera threads of later tests then printed
`--- Logging error ---` tracebacks, in 5 of 10 runs. The fixture that
restores the root logger moved to `tests/conftest.py` and now also
covers that test; 10 of 10 runs were then clean.

## Long run 2: 4 h with the fix, 0 failures

The user shortened the rerun to 4 h. The server task was restarted at
19:19:06 KST with the fix; the monitor started at 19:19:39 KST.

```
$ python3 utils/scripts/monitor_remote.py --out out/stage8/soak4h --interval 60 --minutes 240
240 checks every 60 s into out/stage8/soak4h/20261217_101939/checks.csv
240 checks, 0 failed
```

| Measure (240 checks) | Min | Median | 95 % | Max |
|---|---|---|---|---|
| `health`, whole `cam.py` process | 0.168 s | 0.278 s | 0.331 s | 0.636 s |
| `snap`, whole `cam.py` process, camera opening included | 2.328 s | 2.492 s | 2.675 s | 2.954 s |
| Camera open (server log) | 2.130 s | 2.209 s | | 2.681 s |

Photos averaged 135,649 bytes. The server log for the run (19:19 to
23:19) holds 240 `/health` 200, 240 `/capture` 200 and 240 camera
opens, and no line at `WARNING`, `ERROR` or with a 4xx or 5xx status.

No open took longer than 5 s in this run, so the slow-open path was
checked separately below.

## Slow open on the real camera

A second server on 127.0.0.1:8580 (the task server kept running on
8579) used `CAM_WARMUP_FRAMES=200`. Reading 200 frames at 30 fps
makes every open take more than 5 s. It ran with
`CAM_LOG_DIR=out/slowopen`, and each case used one `python
tools/cam.py snap` on the laptop:

| Case | Server log | `cam.py` |
|---|---|---|
| Default open limit (20 s) | `camera opened in 8.615 s`, `/capture` 200 | exit 0, `out\slowopen\snap.jpg 165262 bytes`, a normal photo |
| `CAM_OPEN_TIMEOUT_SECONDS=3` | `/capture` 503 at 3.0 s, then `camera opened in 8.402 s` | exit 5, `CAMERA_UNAVAILABLE: the camera did not open within 3.0 s` |

Before the fix, the first case would have failed after 5 s, like
checks 108 and 380 of run 1.

## Pass criteria

| Criterion (spec §6, stage 8) | Result |
|---|---|
| Server starts by itself at logon | **Passed**, reboot 2: started 10 s after logon |
| After a reboot, `/health` 200 with no manual step | **Passed**, reboot 2: 13 s after logon. Reboot 1 needed the Wi-Fi fix |
| Resume from sleep, `/capture` within 1 min | **Skipped** by user decision; not verified |
| 8 h, one snap per minute, no failure | **Changed** by user decision to 4 h: **passed**, 240 of 240. The first 8 h run, before the fix, failed 2 of 441; the fix was also checked with a forced 8.6 s open |
| Restart by the task after the server gives up waiting (not a spec criterion; part of the design) | **Skipped** by user decision; not verified |
| Logs rotate and are kept | **Passed**, 1 MB limit, 14,000 lines, none lost |
| Power settings documented | **Done**, `docs/operations.md` |
