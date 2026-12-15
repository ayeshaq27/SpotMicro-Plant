#!/usr/bin/env python3
"""
Milo: find a red marker flag in the camera image and estimate how close it is.

How close = how much of the picture the red blob fills (area %). A flag that
fills more of the frame is closer. You set the stopping distance by placing a
flag where you want Milo to stop and reading the number in test mode.

Test it on its own first (stop any ROS camera node, it locks the camera):
  python3 marker.py            # live: prints area % and where the flag is
  python3 marker.py snap       # also saves snap.jpg + snap_mask.jpg to check the colour filter
"""
import sys, time, threading
import numpy as np
import cv2

try:
    from hobot_vio import libsrcampy as srcampy
except ImportError:
    from hobot_vio_rdkx5 import libsrcampy as srcampy

W, H = 640, 480            # size the camera hardware scales each frame to
SENSOR_W, SENSOR_H = 1088, 1280   # GS130W SC132GS sensor (portrait)
ROTATE = cv2.ROTATE_90_CLOCKWISE  # frame comes out sideways; flip to COUNTERCLOCKWISE if upside down
# The camera scales the 1088x1280 sensor picture to 640x480, a different shape, which squashes it.
# After rotating, stretch the width back so things keep their real shape (480 -> 753 wide).
TRUE_W = round(W * SENSOR_H / SENSOR_W)   # 640 * 1280/1088 = 753

# red in HSV wraps around 0, so two hue ranges
RED1 = ((0, 120, 70), (10, 255, 255))
RED2 = ((170, 120, 70), (180, 255, 255))
MIN_AREA = 0.3             # % of frame: smaller blobs are ignored as noise

# leaf colour (HSV): greenish hue, a little colour, not too dark
LEAF_LO = (40, 12, 60)
LEAF_HI = (95, 150, 255)


class Camera:
    def __init__(self):
        self.cam = srcampy.Camera()
        tries = [
            lambda: self.cam.open_cam(0, -1, -1, [W], [H], SENSOR_H, SENSOR_W),
            lambda: self.cam.open_cam(0, -1, -1, W, H, SENSOR_H, SENSOR_W),
            lambda: self.cam.open_cam(0, -1, 30, [W], [H]),
            lambda: self.cam.open_cam(0, -1, 30, W, H),
        ]
        for i, t in enumerate(tries):
            try:
                if t() == 0:
                    print(f"Camera open (method {i + 1})")
                    t_end = time.time() + 3.0
                    while time.time() < t_end:
                        self.frame()   # let exposure + white balance settle
                    return
            except TypeError:
                pass
        raise RuntimeError("Could not open the MIPI camera. Is a ROS camera node still running?")

    def frame(self):
        raw = self.cam.get_img(2, W, H)
        if raw is None:
            return None
        nv12 = np.frombuffer(raw, dtype=np.uint8)
        if nv12.size != W * H * 3 // 2:
            return None
        bgr = cv2.cvtColor(nv12.reshape(H * 3 // 2, W), cv2.COLOR_YUV2BGR_NV12)
        if ROTATE is not None:
            bgr = cv2.rotate(bgr, ROTATE)
        return cv2.resize(bgr, (TRUE_W, bgr.shape[0]), interpolation=cv2.INTER_LINEAR)

    def close(self):
        try:
            self.cam.close_cam()
        except Exception:
            pass


def find_red(bgr):
    """Returns (area %, x offset -1..1 left..right, mask). Area 0 = nothing found."""
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, *RED1) | cv2.inRange(hsv, *RED2)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return 0.0, 0.0, mask
    c = max(contours, key=cv2.contourArea)
    area = 100.0 * cv2.contourArea(c) / (bgr.shape[0] * bgr.shape[1])
    if area < MIN_AREA:
        return 0.0, 0.0, mask
    x, y, w, h = cv2.boundingRect(c)
    offset = ((x + w / 2) / bgr.shape[1]) * 2 - 1
    return area, offset, mask


def find_leaf(bgr, min_area=1.0, pad=0.08):
    """Finds the leaf by its green colour. Returns a square box (x, y, side) around it,
    or None if no leaf-sized green area is in view."""
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, LEAF_LO, LEAF_HI)
    k = max(3, bgr.shape[1] // 100) | 1
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((k, k), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((4 * k + 1, 4 * k + 1), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    c = max(contours, key=cv2.contourArea)
    h, w = bgr.shape[:2]
    if 100.0 * cv2.contourArea(c) / (h * w) < min_area:
        return None
    x, y, bw, bh = cv2.boundingRect(c)
    side = min(int(max(bw, bh) * (1 + 2 * pad)), h, w)
    x0 = int(np.clip(x + bw // 2 - side // 2, 0, w - side))
    y0 = int(np.clip(y + bh // 2 - side // 2, 0, h - side))
    return x0, y0, side


class MarkerWatcher:
    """Runs the camera in the background so the walking loop never waits on it.
    .area / .offset always hold the latest result."""
    def __init__(self):
        self.cam = Camera()
        self.area = 0.0
        self.offset = 0.0
        self.fps = 0.0
        self._run = True
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        n, t0 = 0, time.time()
        while self._run:
            f = self.cam.frame()
            if f is None:
                time.sleep(0.02)
                continue
            self.area, self.offset, _ = find_red(f)
            n += 1
            if time.time() - t0 >= 1.0:
                self.fps, n, t0 = n / (time.time() - t0), 0, time.time()

    def stop(self):
        self._run = False
        time.sleep(0.1)
        self.cam.close()


if __name__ == "__main__":
    cam = Camera()
    try:
        if len(sys.argv) > 1 and sys.argv[1] == "snap":
            f = cam.frame()
            if f is None:
                sys.exit("No frame from camera")
            area, off, mask = find_red(f)
            cv2.imwrite("snap.jpg", f)
            cv2.imwrite("snap_mask.jpg", mask)
            print(f"Saved snap.jpg / snap_mask.jpg   red area {area:.1f}%  offset {off:+.2f}")
        else:
            print("Ctrl+C to stop. Put the flag where Milo should stop and note the area %.")
            while True:
                f = cam.frame()
                if f is None:
                    continue
                area, off, _ = find_red(f)
                side = "none" if area == 0 else ("left" if off < -0.3 else "right" if off > 0.3 else "centre")
                print(f"red area {area:5.1f}%   flag: {side:6s} ({off:+.2f})   ", end="\r")
    except KeyboardInterrupt:
        print()
    finally:
        cam.close()
