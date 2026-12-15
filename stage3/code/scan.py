#!/usr/bin/env python3
"""
Milo, standing still: watch for the red flag, and when it's close, scan the
printed plant photo in the middle of the picture with the disease model.
The LCD shows every step. No servos move, so it's quiet.

  python3 scan.py            # flag triggers the scan (like the real demo)
  python3 scan.py now        # scan right away, no flag needed (to test photos)
  add --no-send to either    # skip the WhatsApp/Telegram message to the farmer

Needs marker.py next to it, and the model files in ~/plant
(plant_resnet18_160_bayese_nv12.bin + classes.txt). Use --plant DIR if they're elsewhere.
Finds the leaf by its green colour and scans just that (centre of the picture if none found).
Each scan saves what the model saw and where it looked, named with the time and result,
e.g. scan_1215_010612_Grape_Black_rot.jpg and ..._box.jpg (nothing gets overwritten).
"""
import argparse, os, sys, time, threading
import numpy as np
import cv2
from marker import Camera, find_red, find_leaf

try:
    import alert                      # WhatsApp/Telegram + Uplift voice note to the farmer (alert.py + farmer_msgs.py)
except ImportError:
    alert = None

try:
    from hobot_dnn import pyeasy_dnn as dnn
except ImportError:
    from hobot_dnn_rdkx5 import pyeasy_dnn as dnn

STOP_AREA = 4.0     # % of the picture the flag fills to count as "close" (same as demo.py)
CONFIRM = 0.3       # s the flag must stay close before scanning
CROP = 0.6          # fallback: middle 60% of the picture, used only if no leaf is found
FRAMES = 5          # frames averaged per scan (steadier answer)
UNSURE_BELOW = 0.60
SHOW_RESULT = 6     # s the result stays on the LCD
SIZE = 160


class LCD:
    """Same as in demo.py: writes in the background, only when the text changes."""
    def __init__(self):
        self.want = self.shown = self.lcd = None
        try:
            from RPLCD.i2c import CharLCD
            self.lcd = CharLCD(i2c_expander="PCF8574", address=0x27, port=5, cols=16, rows=2)
            self.lcd.clear()
        except Exception as e:
            print(f"(LCD not available: {e})")
        threading.Thread(target=self._loop, daemon=True).start()

    def show(self, line1, line2=""):
        self.want = (line1[:16].ljust(16), line2[:16].ljust(16))

    def _loop(self):
        while True:
            want = self.want
            if self.lcd and want and want != self.shown:
                try:
                    self.lcd.cursor_pos = (0, 0)
                    self.lcd.write_string(want[0])
                    self.lcd.cursor_pos = (1, 0)
                    self.lcd.write_string(want[1])
                    self.shown = want
                except Exception:
                    pass
            time.sleep(0.3)

    def flush(self):
        time.sleep(0.8)


def bgr_to_nv12(bgr):
    h, w = bgr.shape[:2]
    yuv = cv2.cvtColor(bgr, cv2.COLOR_BGR2YUV_I420).reshape(h * w * 3 // 2)
    y = yuv[:h * w]
    uv = yuv[h * w:].reshape(2, h * w // 4).transpose(1, 0).reshape(h * w // 2)
    return np.concatenate([y, uv])


def center_box(img, frac=CROP):
    h, w = img.shape[:2]
    side = int(min(h, w) * frac)
    return (w - side) // 2, (h - side) // 2, side


def leaf_box(img):
    """Square box around the leaf, or the centre box if no leaf is found."""
    box = find_leaf(img)
    return (box, True) if box else (center_box(img), False)


def cut(img, box):
    x, y, s = box
    return img[y:y + s, x:x + s]


def pretty(name):
    crop, disease = name.split("___")
    crop = crop.replace("_", " ").replace(",", "").replace("(maize)", "").strip()
    return crop, disease.replace("_", " ").strip()


class PlantModel:
    def __init__(self, folder):
        self.classes = [c for c in open(os.path.join(folder, "classes.txt")).read().splitlines() if c]
        self.model = dnn.load(os.path.join(folder, "plant_resnet18_160_bayese_nv12.bin"))[0]

    def probs(self, crop):
        small = cv2.resize(crop, (SIZE, SIZE), interpolation=cv2.INTER_AREA)
        logits = self.model.forward(bgr_to_nv12(small))[0].buffer.reshape(-1).astype(np.float32)
        p = np.exp(logits - logits.max())
        return p / p.sum()


def scan(cam, model, lcd, n, send=True):
    lcd.show("Scanning plant", "hold still...")
    print("\nScanning...")
    total, shots, last, found = None, 0, None, 0
    for _ in range(FRAMES * 3):          # a few spare tries in case a frame drops
        f = cam.frame()
        if f is None:
            continue
        box, is_leaf = leaf_box(f)
        p = model.probs(cut(f, box))
        total = p if total is None else total + p
        last, shots, found = (f, box), shots + 1, found + is_leaf
        if shots == FRAMES:
            break
    if total is None:
        lcd.show("Camera error", "no frame")
        print("No frame from camera")
        return
    p = total / shots
    top = p.argsort()[::-1][:3]
    best = p[top[0]]
    crop, disease = pretty(model.classes[top[0]])

    f, box = last
    crop_name, disease_name = pretty(model.classes[top[0]])
    tag = f"{crop_name}_{disease_name}" if best >= UNSURE_BELOW else "unsure"
    tag = "".join(ch if ch.isalnum() else "_" for ch in tag).strip("_")[:30]
    name = f"scan_{time.strftime('%m%d_%H%M%S')}_{tag}"
    view = f.copy()
    x, y, s = box
    cv2.rectangle(view, (x, y), (x + s, y + s), (0, 255, 0) if found else (160, 160, 160), 3)
    cv2.imwrite(f"{name}.jpg", cut(f, box))
    cv2.imwrite(f"{name}_box.jpg", view)
    if found:
        print(f"Leaf found in {found}/{shots} frames.")
    else:
        print("No leaf found - used the centre of the picture instead.")
    print(f"Scan {n} ({name}.jpg = what the model saw, {name}_box.jpg = where):")
    for i in top:
        c, d = pretty(model.classes[i])
        print(f"  {p[i]:5.1%}  {c}: {d}")

    if best < UNSURE_BELOW:
        lcd.show("Unsure", f"{crop} {best:.0%}?")
        print(f"-> Unsure (best guess {crop}: {disease}, {best:.0%}) - not sent to the farmer")
        return None
    lcd.show(crop, f"{disease[:12]} {best:.0%}")
    print(f"-> {crop}: {disease} ({best:.0%})")
    if not send or alert is None or not alert.ready(alert.load_config()):
        return None
    print("Sending to the farmer...")

    def done(ok, info):
        lcd.show("Farmer notified" if ok else "Message failed", f"{disease[:12]} {best:.0%}")
    return alert.send_in_background(model.classes[top[0]], float(best), image=f"{name}.jpg", on_done=done)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", nargs="?", default="flag", choices=["flag", "now"])
    ap.add_argument("--plant", default=os.path.expanduser("~/plant"))
    ap.add_argument("--no-send", action="store_true", help="don't send the message to the farmer")
    args = ap.parse_args()

    lcd = LCD()
    lcd.show("Milo scanner", "Loading model...")
    model = PlantModel(args.plant)
    lcd.show("Milo scanner", "Camera on...")
    cam = Camera()
    n = 1
    try:
        send = not args.no_send
        if send and (alert is None or not alert.ready(alert.load_config())):
            print("(Farmer message off: needs alert.py, farmer_msgs.py and WhatsApp or Telegram keys in ~/milo_secrets.env)")
        if args.mode == "now":
            t = scan(cam, model, lcd, n, send)
            if t:
                t.join(timeout=60)      # wait for the message to send before exiting
            return

        print(f"Watching for the flag (close = {STOP_AREA}% of picture). Ctrl+C to stop.")
        close_since, armed = None, True
        while True:
            f = cam.frame()
            if f is None:
                continue
            area, off, _ = find_red(f)
            now = time.time()
            side = "L" if off < -0.3 else "R" if off > 0.3 else "C"
            print(f"flag {area:5.1f}% {side if area else '-'}   ", end="\r")

            if not armed:                     # wait for the flag to leave before scanning again
                if area < STOP_AREA / 2:
                    armed = True
                    lcd.show("Looking for flag", "")
                continue

            if area >= STOP_AREA:
                close_since = close_since or now
                if now - close_since >= CONFIRM:
                    lcd.show("Flag spotted!", "Stopping")
                    print(f"\nFlag spotted at {area:.1f}%")
                    time.sleep(1.0)
                    scan(cam, model, lcd, n, send)
                    n += 1
                    time.sleep(SHOW_RESULT)
                    lcd.show("Done. Move flag", "away to rescan")
                    close_since, armed = None, False
                    continue
            else:
                close_since = None

            if area > 0:
                lcd.show("Looking for flag", f"Flag {area:4.1f}% {side}")
            else:
                lcd.show("Looking for flag", "")
    except KeyboardInterrupt:
        print()
        lcd.show("Scanner stopped", "")
    finally:
        cam.close()
        lcd.flush()


if __name__ == "__main__":
    main()
