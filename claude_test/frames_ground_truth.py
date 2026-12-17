# One-off (recording review check): independent ground truth for a recording,
# without wincam.frames. Reads the mp4 with plain OpenCV, crops a region (the
# phone screen), writes a 1 s grid of 3x crops with times, and prints the
# frames where the crop changes most (scene cuts), one frame apart.
# Usage: uv run python claude_test/frames_ground_truth.py <mp4> <out.jpg> x y w h
import sys

import cv2
import numpy as np

path, out = sys.argv[1], sys.argv[2]
x, y, w, h = (int(v) for v in sys.argv[3:7])
capture = cv2.VideoCapture(path)
fps = capture.get(cv2.CAP_PROP_FPS)
crops, diffs, previous, index = [], [], None, 0
while True:
    ok, frame = capture.read()
    if not ok:
        break
    crop = frame[y : y + h, x : x + w]
    grey = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY).astype(np.float32)
    if previous is not None:
        diffs.append((float(np.mean(np.abs(grey - previous))), index))
    previous = grey
    if index % round(fps) == 0:
        big = cv2.resize(crop, (w * 3, h * 3), interpolation=cv2.INTER_CUBIC)
        cv2.rectangle(big, (0, 0), (110, 26), (0, 0, 0), cv2.FILLED)
        cv2.putText(
            big,
            f"t={index / fps:.1f}s",
            (4, 19),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            (255, 255, 255),
            1,
        )
        crops.append(big)
    index += 1
print(f"{index} frames at {fps} fps = {index / fps:.2f} s")
print("largest crop changes (score, time):")
for score, at in sorted(diffs, reverse=True)[:10]:
    print(f"  {score:6.1f} at t={at / fps:6.2f}s")
columns = 6
while len(crops) % columns:
    crops.append(np.zeros_like(crops[0]))
rows = [
    np.hstack(crops[i : i + columns]) for i in range(0, len(crops), columns)
]
cv2.imwrite(out, np.vstack(rows))
print("grid:", out)
