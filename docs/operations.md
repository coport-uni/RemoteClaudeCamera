# Running the camera server unattended

How the laptop keeps `wincam` running without anyone starting it, and
the Windows settings that this depends on (spec stage 8). Checked on the
development laptop on 2026-12-17; see `verification/stage-8.md`.

## Start at logon

```powershell
uv sync
powershell -ExecutionPolicy Bypass -File utils\scripts\install_task.ps1 -StartNow
```

`install_task.ps1` registers a Task Scheduler task named `wincam` for
the current user. It needs no administrator rights. The task:

- runs `.venv\Scripts\pythonw.exe -m wincam` in the repository folder,
  so `.env` and `logs\` are found and no console window opens;
- starts at logon of that user and runs only while the user is logged
  on, because the webcam belongs to the interactive session;
- restarts every minute if it fails (up to 999 times), has no time
  limit, and keeps running on battery;
- never runs twice: a second start while it runs is ignored.

Running the script again replaces the task with the same settings.
`-StartNow` also starts it at once instead of at the next logon.

At logon the Wi-Fi may not have its address yet. The server then waits
for `CAM_HOST` for up to `CAM_BIND_WAIT_SECONDS` (default 300) and logs
`waiting for ...` every 5 s, then starts as soon as the address exists.

To pause or stop the server without removing anything:

```powershell
Stop-ScheduledTask -TaskName wincam      # stop it now
Disable-ScheduledTask -TaskName wincam   # do not start at logon
Enable-ScheduledTask -TaskName wincam    # start at logon again
```

## Logs

The server writes everything to `logs\wincam.log`: startup, every
request with the client's address, camera open and close, errors. When
the file reaches `CAM_LOG_MAX_MB` (default 10) it is moved to
`logs\archive\wincam_YYYYMMDD_HHMMSS.log` and a new one starts. The
server never deletes a log; move or clear `logs\archive\` by hand when
it grows. One check a minute (health and a photo) writes 5 lines, about
400 bytes, so about 0.6 MB a day.

## Recording storage

Recordings are saved in `recordings\` (`CAM_RECORD_DIR`). A new
recording is refused with `STORAGE_FULL` (`cam.py` exit 7) once the
`.mp4` files directly in that folder, the running recording included,
reach `CAM_STORAGE_LIMIT_MB`. The
default is 2000; the server counts 1 MB as 1,048,576 bytes. Files moved
to `recordings\archive\` (`cam.py archive <name>`) no longer count, and
the server never deletes a recording.

The development laptop reached the limit on 2026-12-22 with 2,029 MB of
recordings and 410.5 GB free on drive C, so its `.env` now sets 100 GB:

```
CAM_STORAGE_LIMIT_MB=102400
```

Restart the server after changing `.env` (`Stop-ScheduledTask` and
`Start-ScheduledTask -TaskName wincam`). Keep the limit well below the
free space of the drive.

## Camera opening time

The server closes the webcam after `CAM_IDLE_CLOSE_SECONDS` (default 30)
without a request, so a client that takes one photo a minute makes it
open the camera every time. The log shows each open as `camera opened in
... s`. On the development laptop it usually takes about 2 s, but in the
first stage 8 run 2 of 441 opens took 5.3 s and 11.9 s. Opening therefore
has its own limit, `CAM_OPEN_TIMEOUT_SECONDS` (default 20), and the 5 s
wait for a frame starts only after the camera is open. Together they
stay under the 30 s that `tools/cam.py` waits for an answer.

## Network

- **Fixed address.** The router gives the laptop the same address every
  time (a DHCP reservation), and `CAM_HOST` in `.env` names it.
- **The right Wi-Fi first.** If the laptop knows several Wi-Fi
  networks, it may join another one after a reboot; the server then
  waits for an address that does not come, and exits after
  `CAM_BIND_WAIT_SECONDS`. The task is set to start it again a minute
  later, but that restart has not been observed yet. On the development laptop,
  after the first reboot it joined an institutional network and got
  10.64.150.85. Put the camera network first:

  ```powershell
  netsh wlan set profileorder name="<camera Wi-Fi>" interface="Wi-Fi" priority=1
  netsh wlan set profileparameter name="<other Wi-Fi>" connectionmode=manual
  ```

- **Firewall.** `utils\scripts\firewall.ps1` (README, Quick Start)
  admits the Claude Code machine only, on Private networks only.

## Power settings

The server can only answer while the laptop is awake. On the
development laptop (power plan "Balanced", plugged in):

| Setting | AC (plugged in) | Battery | How to read it |
|---|---|---|---|
| Sleep after | Never (0) | Never (0) | `powercfg /query SCHEME_CURRENT SUB_SLEEP STANDBYIDLE` |
| Hibernate after | Never (0) | 0x7fffffff s, about 68 years | `powercfg /query SCHEME_CURRENT SUB_SLEEP HIBERNATEIDLE` |
| Lid close action | Not offered by this power plan | | `powercfg /query SCHEME_CURRENT SUB_BUTTONS LIDACTION` |

Sleep on this laptop is Modern Standby ("S0 low power idle, network
connected", `powercfg /a`). Keep the lid open and do not choose Sleep
from the Start menu: recovery after sleep was not verified (the user
decided to keep the laptop on, 2026-12-17).

To set the same on another laptop:

```powershell
powercfg /change standby-timeout-ac 0
powercfg /change hibernate-timeout-ac 0
powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 0
powercfg /setactive SCHEME_CURRENT
```

`LIDACTION 0` means "do nothing" when the lid closes; skip that line on
a laptop that does not offer the setting.
