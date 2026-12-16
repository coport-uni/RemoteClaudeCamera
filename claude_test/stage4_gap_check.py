# Stage 4 hardware check: find gaps in a recording, i.e. runs of identical consecutive frames (the recorder repeats the newest frame when no new one arrives).
import sys

import cv2
import numpy as np

path = sys.argv[1]
capture = cv2.VideoCapture(path)
fps = capture.get(cv2.CAP_PROP_FPS)
previous = None
run = 1
longest = 1
repeats = 0
frames = 0
differences = []
while True:
    ok, frame = capture.read()
    if not ok:
        break
    frames += 1
    if previous is not None:
        # mp4v re-encodes repeated frames, so allow a tiny difference.
        difference = float(
            np.abs(frame.astype(np.int16) - previous.astype(np.int16)).mean()
        )
        differences.append(difference)
        same = difference < 0.5
        if same:
            repeats += 1
            run += 1
            longest = max(longest, run)
        else:
            run = 1
    previous = frame
capture.release()
print(f"{path}: {frames} frames at {fps:.0f} fps = {frames / fps:.2f} s")
print(
    f"repeated frames: {repeats}, longest run of identical frames: {longest} ({longest / fps:.2f} s)"
)
if differences:
    ordered = sorted(differences)
    print(
        f"frame-to-frame mean difference: min {ordered[0]:.3f}, 10th pct {ordered[len(ordered) // 10]:.3f}, median {ordered[len(ordered) // 2]:.3f}, max {ordered[-1]:.3f}"
    )
