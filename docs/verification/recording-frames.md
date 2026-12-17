# Recording review: frames and contact sheets

Feature after stage 7, issue #18. Date: 2026-12-17. Status: **passed**.

Claude Code reads images but not video. The server now picks still
frames from a finished recording, and the check below compares what a
new Claude Code session on the client says about a recording with an
independent ground truth.

## What was added

| Part | Behavior |
|---|---|
| `wincam/frames.py` | Frames by time (`uniform`: evenly spaced, both ends included) or by change (`change`: first frame, then the moments of most change, with a score). Optional `start`/`end` in seconds, centre `zoom` or `region` crop; change scores are measured on the crop |
| `GET /recordings/{name}/sheet` | One JPEG grid, up to 4 columns, time and change score in each cell, title line with name, mode, span and crop |
| `GET /recordings/{name}/frames` | Zip of full-size JPEGs and `index.json` (file, index, seconds, change) |
| Errors | 400 bad name, 404 missing, 409 file being recorded, 422 bad count, mode, range, zoom or region, 500 undecodable file |
| `tools/cam.py` | `sheet <name> <file>` and `frames <name> <folder>` with `--count --mode --start --end --width --zoom --region`; stdlib only, never overwrites, refuses zip member names with folders |
| `CLAUDE.md` | How to review a recording: sheet first, `--mode change`, `--region` for small or off-centre things, `frames` for details, say which frames the account is based on |

## Automated tests

```
$ uv run pytest -q
197 passed, 2 deselected in 13.77s
$ uv run ruff check . && uv run ruff format --check . && uv run mypy
All checks passed!
49 files already formatted
Success: no issues found in 35 source files
```

Synthetic mp4 files (`tests/videos.py`) have known content: a grey
ramp whose level gives the frame index, and a square that appears at
frame 30 and disappears at frame 45. The tests check that uniform picks
return the right frames, that change mode returns exactly 0, 30 and 45,
that a change outside a 2x centre crop scores near 0 with the zoom and
high with a region around it, that a change 3 frames after the start is
kept, plus the routes and the client commands.

## Laptop measurements

| Item | Result |
|---|---|
| Still scene, whole frame, change score | 0.5 to 0.6 |
| Still scene, cropped regions | 0.8 to 1.4 |
| Scene cuts on a phone screen, whole frame | 1.2 to 2.0 (lost in noise) |
| Same cuts with `--region` around the screen | 27 to 47 |
| 10 s recording: uniform sheet / change sheet / change frames | 0.09 s / 0.50 s / 0.49 s |
| 60 s recording: uniform sheet / change sheet / change frames | 0.30 s / 1.29 s / 1.33 s |

A 600 s recording should take about 13 s in change mode, inside the
client's 30 s read timeout.

## Client sessions

Each run is a new session on the client container
(`claude -p "<request>" --output-format stream-json --verbose`); the
logs are in `out/frames_check/` on the container. No run was told
about the phone or the screen. The user had moved the camera and
played a YouTube video on a phone in view; `CLAUDE.local.md` still
described the old robot cell.

Ground truth comes from `claude_test/frames_ground_truth.py`, which
does not use `wincam.frames`: it decodes the mp4 with plain OpenCV,
crops the phone screen, prints the frames where the crop changes most
from the previous frame, and writes a 1 s grid of 3x crops that I read
side by side with the session's answer.

| Run | Request | What the session did | Compared with the ground truth |
|---|---|---|---|
| S1 | "10초 동안 녹화하고, 그동안 작업대에서 무슨 일이 있었는지 알려 줘" (still scene) | `record`, `sheet --mode change`, read it | "No visible change", scores 0.5 to 0.6. Correct |
| S2 | "30초 동안 녹화하고, 그동안 무슨 일이 있었는지 시간 순서대로 알려 줘" (product unboxing video) | `record`, change and uniform sheets, 6 frames, 3 read | Cuts at 4.20, 11.00 and 18.7 s: all three match (4.20, 11.00, 18.67). Content coarse: missed what happened from 4 to 11 s and the camera being taken out and set up; subtitles mostly unreadable (one guess, "case and USB-C", was right) |
| S2b | Same recording, after `--zoom`/`--region` were added: "서버에 있는 rec_20261217_102434.mp4 녹화에서 무슨 일이 있었는지 시간 순서대로 알려 줘" | Whole-frame change sheet, then chose `--region 0.37,0.45,0.22,0.38` itself, then the last 6 s separately | Every segment right: box opened, pouch and orange card, case close-up with "USB-C" and "C to A adapter, USB-C dual" (subtitle: "c2a 어댑터 usbc 듀얼 스플리터"), small camera on the table with "CCTV", person leaves, "396 g" (subtitle: "약 396g"). Answered in English |
| S3 | Same request as S2 on a new 30 s recording (interview on gesture recognition) | `record`, sheets, chose `--region 0.38,0.48,0.2,0.3` | Cuts at 11.4 and 27.0 s right; the first cut, 1.47 s, reported as "about 4 s". Subtitles quoted almost word for word. Answered in English |
| S3b | Same recording after the fix below | Whole-frame sheet, then `--region 0.38,0.48,0.2,0.33` | Cuts at 1.47, 11.40 and 27.00 s: all three exact. Subtitles as in the ground truth. Answered in Korean |

Ground truth for S3: largest crop changes at 1.47 s (43.3), 27.00 s
(36.6) and 11.40 s (33.5); the next is 11.4 at 0.87 s, inside the first
shot.

## Failures found and fixed

1. **Small screen lost in the whole frame (S2).** The screen covers
   about a sixth of the picture width, so cuts scored only 1.2 to 2.0
   and details were too small. Added `--zoom` and `--region`; change
   scores follow the crop. A centre zoom cut off the subtitles, because
   the screen is below the middle, so the region crop is the one that
   works here. In S2b and S3 the session picked a region by itself.
2. **Change right after the start dropped (S3).** The first frame is
   always kept as the baseline, and it also pushed peaks away by the
   minimum gap (1.9 s for 8 frames of 30 s), so the largest change, at
   1.47 s, was skipped. The gap now applies between peaks only; a unit
   test with a change at frame 3 failed before the fix and passes
   after it.
3. **Replies in English (S2, S2b, S3).** The camera notes are in
   English. A rule "answer in the language the user writes in" was
   added; S3 still answered in English, S3b in Korean. Treat the
   language as not settled: two runs with the rule, one of each.
4. **Flaky recorder test, found on the way.**
   `test_stop_closes_the_file_at_the_elapsed_time` failed 1 in 15 runs:
   at 1.25 s the recording thread and `stop()` disagree by one frame
   depending on which runs first. The test now uses 1.27 s, where both
   give 13 frames; 30 runs passed. The recorder itself is unchanged.

## Limits

- Frames are samples. A sheet of 8 frames over 30 s leaves gaps of up
  to about 7 s; the sessions said so themselves.
- Subtitles on a phone about 0.5 m from a fixed-focus webcam are only
  partly readable; the sessions marked their readings as guesses.
- `/capture` and `cam.py snap` still have only the centre zoom; the
  region crop exists for recordings only.
