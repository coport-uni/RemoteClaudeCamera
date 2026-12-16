# Stage 2 hardware check with a person: two photos of a seconds clock 5 s apart with the camera kept open, then the LED turning off at idle close.
import time
from pathlib import Path

from wincam.camera import Camera
from wincam.config import Settings
from wincam.imaging import encode_jpeg, render

PREPARE_SECONDS = 5.0
GAP_SECONDS = 5.0
IDLE = 8.0
OUT = Path("out/stage2")
OUT.mkdir(parents=True, exist_ok=True)

camera = Camera.from_settings(Settings(idle_close_seconds=IDLE))


def save(name: str) -> float:
    frame = camera.get_frame()
    (OUT / name).write_bytes(encode_jpeg(render(frame.image, 1.0, 1280), 90))
    print(
        f"{name}: captured_at {time.strftime('%H:%M:%S', time.localtime(frame.captured_at))}.{int(frame.captured_at % 1 * 1000):03d}"
    )
    return frame.captured_at


print(
    f"Hold the clock in front of the camera; first photo in {PREPARE_SECONDS:.0f} s.",
    flush=True,
)
camera.get_frame()
time.sleep(PREPARE_SECONDS)
first = save("clock_a.jpg")
time.sleep(GAP_SECONDS)
second = save("clock_b.jpg")
print(
    f"captured_at difference: {second - first:.3f} s (camera stayed open: {camera.is_open})"
)

print(
    f"Watch the camera LED now: it should turn off about {IDLE:.0f} s after the last photo.",
    flush=True,
)
time.sleep(IDLE + 2.0)
print(f"is_open after {IDLE + 2.0:.0f} s idle: {camera.is_open}")
save("after_idle.jpg")
print(f"next photo after idle close worked, is_open {camera.is_open}")
camera.close()
