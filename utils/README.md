# utils

Helper programs that are not part of the product (setup manual §4).

| Folder | Contents |
|---|---|
| `bin/` | Executables downloaded from official sources |
| `scripts/` | Helper scripts written for this repository |

## Files

| File | Version | Source | License | SHA-256 | Received | Purpose |
|---|---|---|---|---|---|---|
| `scripts/sync_commonclaude.sh` | - | This repository | - | - | 2026-12-16 | Update commonclaude to latest `main` and regenerate `.claude/settings.json` |
| `scripts/probe_camera.py` | - | This repository | - | - | 2026-12-16 | Stage 1: measure OpenCV capture backends and video writer formats on the webcam |
| `scripts/firewall.ps1` | - | This repository | - | - | 2026-12-17 | Stage 6: allow inbound TCP 8579 on Private networks from the client's IP only (run as administrator) |
| `scripts/e2e_remote.py` | - | This repository | - | - | 2026-12-17 | Stages 6 and 8: health, 10 timed snaps and a 10 s record round trip through `tools/cam.py`, run on the client machine |

Ask the user before running any file in `utils/bin` for the first time.
