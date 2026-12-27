#!/usr/bin/env python3
"""
Milo: find a neon pink flag with a black X on it, and measure how far away it is.

Pink alone is not enough, the black X has to be there too, so Milo's own red
servo or other pink things don't count. Distance comes from how tall the pink
note looks: the closer it is, the taller it gets.

  python3 marker_np.py                # live distance; prints when a flag is within 50 cm
  python3 marker_np.py calibrate 50   # flag exactly 50 cm from the camera: do this once
  python3 marker_np.py snap           # saves snap_np.jpg + snap_np_mask.jpg
Uses the camera and leaf finder from marker.py, which is not changed.
"""
import json, os, sys, time, threading
import numpy as np
import cv2
from marker import Camera, find_leaf

STOP_CM = 40.0        # a flag this close (cm) counts as detected
CONFIRM = 3           # close sightings needed within WINDOW before it counts
WINDOW = 0.6          # s
CAL_FILE = os.path.expanduser("~/marker_np_cal.json")
K = 2860.0            # note height in pixels x distance in cm (estimate: 7.6 cm tall note)
try:
    K = float(json.load(open(CAL_FILE))["k"])
    CALIBRATED = True
except (OSError, ValueError, KeyError):
    CALIBRATED = False

# neon pink (HSV). Warm light pushes it towards red, so the range wraps past 180
PINK1 = ((145, 70, 70), (180, 255, 255))
PINK2 = ((0, 90, 70), (5, 255, 255))
MIN_TALL = 18         # px, smaller blobs are ignored (about 1.5 m away)
X_SCORE = 0.45        # how X-like the black mark must be (0 to 1)

_X = np.zeros((32, 32), np.uint8)
cv2.line(_X, (3, 3), (28, 28), 255, 6)
cv2.line(_X, (28, 3), (3, 28), 255, 6)
_X = cv2.GaussianBlur(_X, (5, 5), 0).astype(np.float32)


def x_score(value, rect):
    """Straighten the note and compare its dark mark with an X. 0 = no X."""
    (cx, cy), (w, h), ang = rect
    s = 60.0 / min(w, h)
    W, H = int(round(w * s)), int(round(h * s))
    m = cv2.getRotationMatrix2D((cx, cy), ang, s)
    m[0, 2] += W / 2 - cx
    m[1, 2] += H / 2 - cy
    note = cv2.warpAffine(value, m, (W, H), flags=cv2.INTER_LINEAR)
    e = 6                                             # skip the note's edges
    note = note[e:H - e, e:W - e]
    dark = (note < 0.68 * np.percentile(note, 75)).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(dark, connectivity=8)
    if n < 2:
        return 0.0
    i = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
    x, y, bw, bh, area = st[i]
    if min(bw, bh) < 14 or not 0.03 < area / note.size < 0.5:
        return 0.0
    if abs(x + bw / 2 - note.shape[1] / 2) > 0.25 * note.shape[1] or \
       abs(y + bh / 2 - note.shape[0] / 2) > 0.25 * note.shape[0]:
        return 0.0
    mark = (lab[y:y + bh, x:x + bw] == i).astype(np.uint8) * 255
    mark = cv2.resize(mark, (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32)
    return max(0.0, float(np.corrcoef(mark.ravel(), _X.ravel())[0, 1]))


def find_flag(bgr):
    """Nearest pink flag with an X. Returns (cm, offset, box, mask).
    cm = None if there isn't one. offset: -1 left .. +1 right."""
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, *PINK1) | cv2.inRange(hsv, *PINK2)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    best = None
    for c in contours:
        rect = cv2.minAreaRect(c)
        short, tall = sorted(rect[1])
        if tall < MIN_TALL or short < 0.3 * tall:
            continue
        if cv2.contourArea(c) < 0.7 * short * tall:   # a note is a solid rectangle
            continue
        if best and tall <= best[0]:
            continue
        if x_score(hsv[:, :, 2], rect) >= X_SCORE:
            best = (tall, cv2.boundingRect(c))
    if best is None:
        return None, 0.0, None, mask
    tall, (x, y, w, h) = best
    return K / tall, (x + w / 2) / bgr.shape[1] * 2 - 1, (x, y, w, h), mask


class CloseCheck:
    """True once a flag was seen within STOP_CM a few times in a row (allows a blurry frame)."""
    def __init__(self):
        self.hits = []

    def update(self, cm):
        now = time.time()
        self.hits = [t for t in self.hits if now - t < WINDOW]
        if cm is not None and cm <= STOP_CM:
            self.hits.append(now)
        return len(self.hits) >= CONFIRM


class FlagWatcher:
    """Camera in the background, so walking never waits for it.
    .cm / .offset = latest flag, .close = confirmed within STOP_CM."""
    def __init__(self):
        self.cam = Camera()
        self.check = CloseCheck()
        self.cm, self.offset, self.close = None, 0.0, False
        self.last_frame = time.time()
        self._run = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self):
        while self._run:
            f = self.cam.frame()
            if f is None:
                time.sleep(0.02)
                continue
            self.cm, self.offset, _, _ = find_flag(f)
            self.close = self.check.update(self.cm)
            self.last_frame = time.time()

    def stop(self):
        if self._run:
            self._run = False
            self._thread.join(timeout=1.0)
            self.cam.close()


def calibrate(cam, cm):
    tall = []
    end = time.time() + 10
    while len(tall) < 20 and time.time() < end:
        f = cam.frame()
        if f is not None:
            d = find_flag(f)[0]
            if d:
                tall.append(K / d)
    if len(tall) < 20:
        sys.exit("Couldn't see the flag steadily. Run snap and check the pictures.")
    k = float(np.median(tall)) * cm
    json.dump({"k": k}, open(CAL_FILE, "w"))
    print(f"Saved: the note is {np.median(tall):.0f} px tall at {cm:.0f} cm")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "live"
    if mode not in ("live", "snap", "calibrate"):
        sys.exit(__doc__)
    cam = Camera()
    try:
        if mode == "calibrate":
            calibrate(cam, float(sys.argv[2]) if len(sys.argv) > 2 else 50.0)
        elif mode == "snap":
            f = cam.frame()
            if f is None:
                sys.exit("No frame from camera")
            cm, off, box, mask = find_flag(f)
            if box:
                x, y, w, h = box
                cv2.rectangle(f, (x, y), (x + w, y + h), (0, 255, 0), 2)
            cv2.imwrite("snap_np.jpg", f)
            cv2.imwrite("snap_np_mask.jpg", mask)
            print("Saved snap_np.jpg / snap_np_mask.jpg  ", f"flag at {cm:.0f} cm" if cm else "no flag found")
        else:
            if not CALIBRATED:
                print("Distance is an estimate until you run: python3 marker_np.py calibrate 50")
            print("Ctrl+C to stop.")
            check, was = CloseCheck(), False
            while True:
                f = cam.frame()
                if f is None:
                    continue
                cm, off, _, _ = find_flag(f)
                close = check.update(cm)
                if close and not was:
                    print(f"\nFlag detected within {STOP_CM:.0f} cm")
                was = close
                print(f"flag {cm:5.0f} cm  ({off:+.2f})   " if cm else "no flag              ", end="\r")
    except KeyboardInterrupt:
        print()
    finally:
        cam.close()
