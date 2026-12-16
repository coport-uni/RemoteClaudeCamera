# Stage 2 hardware check: capture time with the camera open and closed, and idle close releasing the device.
import statistics
import subprocess
import sys
import time

import cv2

from wincam.camera import Camera
from wincam.config import Settings
from wincam.imaging import encode_jpeg, render

IDLE = 10.0
settings = Settings(idle_close_seconds=IDLE)
camera = Camera.from_settings(settings)


def snap_seconds() -> float:
    started = time.perf_counter()
    frame = camera.get_frame()
    encode_jpeg(render(frame.image, 1.0, 1280), 85)
    return time.perf_counter() - started


closed = snap_seconds()
open_times = []
for _ in range(10):
    time.sleep(0.2)
    open_times.append(snap_seconds())
print(f"closed-camera capture: {closed:.3f} s")
print(
    f"open-camera capture, 10 runs: median {statistics.median(open_times):.3f} s, max {max(open_times):.3f} s"
)

# A second process reads a frame only if this process does not hold the webcam.
probe = "import cv2,sys; c=cv2.VideoCapture(0, cv2.CAP_DSHOW); ok,_=c.read(); c.release(); sys.exit(0 if ok else 1)"


def other_process_reads() -> bool:
    return (
        subprocess.run([sys.executable, "-c", probe], timeout=60).returncode
        == 0
    )


camera.get_frame()
print(f"is_open before idle: {camera.is_open}")
control_started = time.perf_counter()
control = other_process_reads()
control_seconds = time.perf_counter() - control_started
print(
    f"control, other process read a frame while held: {control} ({control_seconds:.1f} s, idle limit {IDLE} s, still open {camera.is_open})"
)
time.sleep(IDLE + 1.5)
print(f"is_open {IDLE + 1.5:.1f} s after the last request: {camera.is_open}")
print(f"other process read a frame after idle close: {other_process_reads()}")

after = snap_seconds()
print(f"capture after idle close: {after:.3f} s, is_open {camera.is_open}")
camera.close()
print(f"cv2 {cv2.__version__}")
