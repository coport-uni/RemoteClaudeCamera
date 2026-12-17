# Stage 6: remote access

Spec §6 stage 6. Date: 2026-12-17. Status: **passed**, all seven pass
criteria met (see the table at the end).

## Setup

| Item | Value |
|---|---|
| Laptop (server) | Windows 11, Wi-Fi `TP-Link_0624`, 192.168.1.185, reserved in the router by the user |
| Client | Docker container on 192.168.1.16, Ubuntu 22.04.5, Python 3.10.12, git 2.34.1, no ffmpeg |
| Server settings | `.env`: `CAM_HOST=192.168.1.185`, `CAM_PORT` default 8579 |
| Client code | `git clone` of this repository from GitHub, branch `feat/remote-access` at `1b7e859` |
| Test harness | The laptop session logs in to the container over SSH with a key (CLAUDE.md exception, user decision 2026-12-17) and runs `utils/scripts/e2e_remote.py` there. `CAM_TOKEN` is sent on the SSH session's stdin, never on a command line |

## Firewall

`utils/scripts/firewall.ps1 -RemoteAddress 192.168.1.16
-MakeNetworkPrivate`, run elevated (the user approved the UAC prompt):

```
Network 'TP-Link_0624' set to Private
Added rule 'wincam 8579'
  profile=Private protocol=TCP port=8579 remote=192.168.1.16
No other inbound allow rule for Python or this port.
```

The Private profile's default inbound action is `NotConfigured`, which
means block, so only this rule lets traffic in to port 8579.

## Round trip from the client

```
$ python3 utils/scripts/e2e_remote.py --out out/e2e      # on the container
output folder: out/e2e/20261217_002332
[PASS] health: exit 0, 0.202 s, ok: laptop wincam 0.1.0, idle
snap seconds: 2.123, 0.179, 0.189, 0.179, 0.168, 0.184, 0.180, 0.195, 0.191, 0.178
[PASS] snap: 10/10 ok, median 0.182 s, min 0.168 s, max 2.123 s
[PASS] record: 10.709 s round trip, out/e2e/20261217_002332/clip.mp4 6362045 bytes, rec_20261217_092335.mp4
[PASS] length: 10.000 s for 10 s requested (0.0% off)
[PASS] playback: skipped (no ffmpeg on PATH)
ALL PASSED
```

Each time is one whole `python3 tools/cam.py` process, start to exit.
The first snap opened the closed camera (about 2 s, as in stage 2); the
other nine took 0.17 to 0.20 s. The median of 0.182 s is well under the
spec's target of 1 s, so the `max_width` and `quality` defaults stay.

For comparison, the same script on the laptop against `127.0.0.1` gave
a median of 0.135 s; the network adds about 0.05 s per photo.

Playback: the user decided ffmpeg is not needed on the container
(2026-12-17). The length check reads the mp4 header on the container;
the same recording format decodes on the laptop with ffmpeg and Media
Foundation (stage 4).

## Failure found and fixed: token in a traceback

The first remote `cam.py health` failed with
`ValueError: Invalid header value b'Bearer <token>\r'`, and the
traceback printed the token. Cause: the token was piped from Windows in
text mode, which added `\r`; `http.client` refused the header and
quoted it. Fixes in `1b7e859`:

- `cam.py` strips whitespace around `CAM_TOKEN` and refuses other
  control characters with exit code 4 and a message without the token.
- A `ValueError` from building the request becomes a one-line error
  that never quotes a header.
- Two new tests: a token with `" "` and `"\r\n"` around it still works;
  a token with `\r` inside is refused and never echoed.
- The harness now sends the token as bytes.

The token was shown once in this session's output. It is valid only on
the private network; replacing it is recommended.

## Laptop IP change

The laptop was switched to the static address 192.168.1.186 with
`netsh` (elevated, approved by the user), and the server was started
with `CAM_HOST=192.168.1.186` from the environment; `.env` was not
edited. On the client only `CAM_URL` changed:

```
--- old CAM_URL (.185)
cam.py: cannot reach the camera server at http://192.168.1.185:8579: timed out
exit 3
--- new CAM_URL (.186), nothing else changed
ok: laptop wincam 0.1.0, idle
exit 0
out/ipchange/snap.jpg 135489 bytes
exit 0
```

The firewall rule matches the client's address, not the laptop's, so it
needed no change. Afterwards the laptop went back to DHCP and got
192.168.1.185 again from the router's reservation.

## Address not in the rule

No third machine was used. Instead the rule was pointed at an address
that is not the client (`firewall.ps1 -RemoteAddress 192.168.1.250`),
so the client became a machine outside the rule:

```
Updated rule 'wincam 8579'
  profile=Private protocol=TCP port=8579 remote=192.168.1.250
$ python3 tools/cam.py health                        # on the client
cam.py: cannot reach the camera server at http://192.168.1.185:8579: timed out
exit 3
$ curl http://192.168.1.185:8579/health              # on the laptop
200
```

The server was up (the laptop's own request got 200) and the client was
dropped by the firewall. After `firewall.ps1 -RemoteAddress
192.168.1.16` the client's `health` was exit 0 again. The server's
access log has one request from 192.168.1.16 in that run, the one after
the rule was restored.

## Pass criteria

| Criterion | Result |
|---|---|
| Laptop IP reserved in the router | Passed, done by the user |
| `firewall.ps1` limits port 8579 to the Private profile and the client's IP | Passed, output above |
| `cam.py health` from the client | Passed |
| Median of 10 `cam.py snap` runs recorded | Passed, 0.182 s |
| `cam.py record --seconds 10` round trip, file plays | Round trip and length passed; playback on the client skipped by user decision |
| A device not in the rule cannot connect | Passed, with the rule pointed at another address (no third machine) |
| After changing the laptop's IP, editing only `CAM_URL` works again | Passed, 192.168.1.186 |
