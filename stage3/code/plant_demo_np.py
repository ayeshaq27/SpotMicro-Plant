#!/usr/bin/env python3
"""
Milo's full demo: walk the row to a neon pink X flag, turn to the plant, step
closer only if needed, scan the leaf, tell the farmer, back up by as much as it
moved in, turn back to the row and stop.

Run `stand` first, then:
  python3 plant_demo_np.py               # plant on Milo's left
  python3 plant_demo_np.py right         # plant on Milo's right
  python3 plant_demo_np.py --scan-only   # already facing the plant: no row walk, no turns
  add --no-send to any of them           # skip the WhatsApp message
Ctrl+C goes back to stand. Tilts past 25 deg -> stops.

Uses demo_np.py (row walk, camera view, LCD), scan_np.py (plant model, farmer
message), walk2.py, walk_straight2.py and turn3.py. None of them are changed.
"""
import argparse, math, os, subprocess, sys, threading, time
import cv2
import numpy as np
from smbus2 import SMBus
import walk2 as w
import walk_straight2 as ws
import demo_np as d
import scan_np as sc
from marker_np import find_flag, STOP_CM

ANGLE = 90.0        # deg, turn from the row to the plant
STEP_CM = 6.0       # roughly how far each step closer goes
MAX_STEPS = 3       # most steps closer
LEAF_OK = 150       # px, big enough to scan (the model looks at 160 x 160)
LEAF_BIG = 330      # px, bigger than this = too close, so step back before scanning
MOVE = False        # False = scan from where the turn ends, no small turns or steps
OFF_CENTRE = 12.0   # deg, turn towards the leaf if it is further off to the side than this
RIGHT_EXTRA = 5.0   # deg, right turns go about this much too far, so ask for less
sc.UNSURE_BELOW = 0.80      # only tell the farmer when the model is at least this sure
LEAF_MAX = 430      # px, never step closer than this
SAME_SIZE = 1.04    # backed up far enough once the leaf looks as small as it did at first
SHOW_RESULT = 3     # s the result stays up before Milo backs away


def find_print(bgr):
    """Finds the printed photo: a dark square with lighter paper all around it. Works in any
    light, unlike looking for green. Returns (4 corners, paper colour) or None."""
    h, w_ = bgr.shape[:2]
    grey = cv2.GaussianBlur(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    best = None
    for level in range(50, 215, 10):
        dark = cv2.morphologyEx((grey < level).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
        for c in cv2.findContours(dark, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0]:
            hull = cv2.convexHull(c)
            area = cv2.contourArea(hull)
            if not 0.01 * h * w_ < area < 0.7 * h * w_ or cv2.contourArea(c) < 0.8 * area:
                continue
            q = cv2.approxPolyDP(hull, 0.05 * cv2.arcLength(hull, True), True).reshape(-1, 2).astype(np.float32)
            if len(q) != 4:
                continue
            add, sub = q.sum(1), q[:, 0] - q[:, 1]
            q = np.float32([q[add.argmin()], q[sub.argmax()], q[add.argmax()], q[sub.argmin()]])
            edge = [np.linalg.norm(q[i] - q[(i + 1) % 4]) for i in range(4)]
            if min(edge) < 0.55 * max(edge) or q.min() < 3 or q[:, 0].max() > w_ - 4 or q[:, 1].max() > h - 4:
                continue
            mid, ring = q.mean(0), []
            for lo, hi in ((1.05, 1.12), (0.88, 0.96)):     # just outside and just inside the square
                r = np.zeros((h, w_), np.uint8)
                cv2.fillConvexPoly(r, np.int32(mid + (q - mid) * hi), 1)
                cv2.fillConvexPoly(r, np.int32(mid + (q - mid) * lo), 0)
                ring.append(r > 0)
            score = np.percentile(grey[ring[0]], 20) - np.percentile(grey[ring[1]], 70)
            if score > 15 and (best is None or score > best[0]):
                best = (score, q, np.median(bgr[ring[0]], axis=0))
    return best and best[1:]


def find_leaf(bgr):
    """Square box around the printed photo, or None."""
    r = find_print(bgr)
    if r is None:
        return None
    h, w_ = bgr.shape[:2]
    (x0, y0), (x1, y1) = r[0].min(0), r[0].max(0)
    side = int(min(max(x1 - x0, y1 - y0), h, w_))
    return (int(np.clip((x0 + x1 - side) / 2, 0, w_ - side)), int(np.clip((y0 + y1 - side) / 2, 0, h - side)), side)


def cut_print(bgr, box):
    """The printed photo straightened, with the room light's colour taken out (paper = white)."""
    r = find_print(bgr)
    if r is None:
        x, y, s = box
        return bgr[y:y + s, x:x + s]
    q, paper = r
    m = cv2.getPerspectiveTransform(q, np.float32([[0, 0], [320, 0], [320, 320], [0, 320]]))
    flat = cv2.warpPerspective(bgr, m, (320, 320))
    return np.clip(flat * (235.0 / np.maximum(paper, 40)), 0, 255).astype(np.uint8)


sc.find_leaf, sc.cut = find_leaf, cut_print   # for this demo only: it scans printed photos

one_look = sc.PlantModel.probs


def clear_probs(self, crop):
    """Sharpen, leave 4% more room around the leaf, then average the normal and mirrored view."""
    x = cv2.addWeighted(crop, 2.0, cv2.GaussianBlur(crop, (0, 0), 3), -1.0, 0)
    p = int(x.shape[0] * 0.04)
    x = cv2.copyMakeBorder(x, p, p, p, p, cv2.BORDER_REFLECT_101)
    return (one_look(self, x) + one_look(self, x[:, ::-1].copy())) / 2


sc.PlantModel.probs = clear_probs


class PlantView(d.CamView):
    """The demo's camera and browser view. After the turn it looks for the leaf, not the flag."""
    plant, note, shot, count = False, "", None, 0

    def _loop(self):
        drawn = 0.0
        while self._run:
            f = self.cam.frame()
            if f is None:
                time.sleep(0.02)
                continue
            box = mask = None
            if not self.plant:
                self.cm, self.offset, box, mask = find_flag(f)
                self.close = self.check.update(self.cm)
            self.last_frame = time.time()
            with self.new:
                self.shot, self.count = f, self.count + 1
            if self.viewers and time.time() - drawn > 1.0 / d.VIEW_FPS:
                drawn = time.time()
                try:
                    if self.plant:
                        self._draw_plant(f.copy())
                    else:
                        self._draw(f.copy(), box, mask)
                except Exception:
                    pass                      # a view problem must never stop the walk

    def _draw_plant(self, f):
        (x, y, s), found = sc.leaf_box(f)
        if found:
            cv2.rectangle(f, (x, y), (x + s, y + s), (0, 255, 0), 3)
        text = self.note or ("leaf found" if found else "no leaf")
        cv2.putText(f, text, (10, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 5)
        cv2.putText(f, text, (10, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 255, 0), 2)
        ok, jpg = cv2.imencode(".jpg", f, [cv2.IMWRITE_JPEG_QUALITY, 70])
        if ok:
            with self.new:
                self.jpg = jpg.tobytes()
                self.new.notify_all()

    def frame(self):
        """The next new picture, so scan_np can use this like its own camera."""
        seen, end = self.count, time.time() + 1.0
        while time.time() < end:
            with self.new:
                if self.count > seen:
                    return self.shot.copy()
            time.sleep(0.005)
        return None


def leaf_size(eye):
    """Typical leaf size in px over 5 pictures, or None if there's no steady leaf."""
    time.sleep(0.8)                           # let Milo stop swaying
    sizes = []
    for _ in range(5):
        f = eye.frame()
        if f is not None:
            box, found = sc.leaf_box(f)
            if found:
                sizes.append(box[2])
    return sorted(sizes)[len(sizes) // 2] if len(sizes) >= 3 else None


def face_leaf(eye, lcd):
    """If the leaf is off to one side, turn towards it (twice at most)."""
    for _ in range(2):
        time.sleep(0.8)
        xs = []
        for _ in range(5):
            f = eye.frame()
            box = find_leaf(f) if f is not None else None
            if box:
                xs.append(box[0] + box[2] / 2 - f.shape[1] / 2)
        if len(xs) < 3:
            return
        off = math.degrees(math.atan(sorted(xs)[len(xs) // 2] / 349.0))      # 349 px = lens focal length
        print(f"Leaf is {abs(off):.0f} deg to the {'right' if off > 0 else 'left'}")
        if abs(off) < OFF_CENTRE:
            return
        turn("right" if off > 0 else "left", abs(off), lcd)


def confidence(eye, model):
    """How sure the model is right now, 0 to 1 (average of 5 pictures)."""
    total, n = 0, 0
    for _ in range(5):
        f = eye.frame()
        if f is not None:
            total, n = total + model.probs(sc.cut(f, sc.leaf_box(f)[0])), n + 1
    return float((total / n).max()) if n else 0.0


def creep(bus, imu, cm):
    """Walk about `cm` forward (or back if negative), holding the heading."""
    ease, secs = w.PERIOD, 3 * w.PERIOD
    base = cm * 10 * w.DUTY * w.PERIOD / (secs - ease)      # mm of foot travel per step
    ws.lean_in(bus)
    last = w.ready_pose()
    heading = yaw_f = imu.yaw
    t0 = prev = time.time()
    try:
        while True:
            now = time.time()
            t, dt, prev = now - t0, now - prev, now
            if t >= secs:
                return
            imu.tilted()                                    # stops the demo if Milo tips
            yaw_f += (imu.yaw - yaw_f) * min(1.0, dt / ws.SMOOTH)
            corr = ws.clamp(ws.KP * (heading - yaw_f), -10.0, 10.0)
            ramp = ws.clamp(min(t, secs - t) / ease, 0.0, 1.0)
            for leg in w.LEGS:
                x0, z0 = w.STAND_FOOT[leg[0]]
                stride = (base * w.STRIDE_SCALE[leg[1]] + (corr if leg[1] == "R" else -corr)) * ramp
                lift = ((w.LIFT_FRONT if leg[0] == "F" else w.LIFT) + w.LIFT_EXTRA[leg]) * ramp
                dx, dz = w.foot_offset((t / w.PERIOD + w.PHASE[leg]) % 1.0, stride, lift)
                for name, ang in w.leg_servos(leg, x0 + dx, z0 + w.Z_TRIM[leg] + dz).items():
                    w.write(bus, name, ang)
                    last[name] = ang
            time.sleep(max(0.0, w.DT - (time.time() - now)))
    finally:
        ws.back_to_stand(bus, last)


LIVE_SECS = 35      # s Milo watches the leaf before deciding (0 = off, quick scan only)


def live_watch(eye, model, lcd):
    """Milo stands still and runs the plant model on the live camera, nonstop, while the
    camera view keeps updating in its own thread. Returns the average of every look at the
    leaf, so one blurry or badly lit picture can't decide the answer."""
    real, draw, line = model.model, eye._draw_plant, [""]
    ms, runs, total, looks, said = 0.0, 0, 0, 0, 0.0

    class Timed:                              # measures only the time on the BPU
        def forward(self, x):
            nonlocal ms, runs
            t = time.perf_counter()
            r = real.forward(x)
            ms, runs = ms + (time.perf_counter() - t) * 1000, runs + 1
            return r

    def draw_live(f):                         # adds the live numbers to the camera view
        for colour, thick in (((0, 0, 0), 5), ((255, 255, 255), 2)):
            cv2.putText(f, line[0], (10, f.shape[0] - 15), cv2.FONT_HERSHEY_SIMPLEX, 0.8, colour, thick)
        draw(f)

    print(f"\nWatching the leaf live for {LIVE_SECS} s (plant model on the BPU)")
    model.model, eye._draw_plant, start = Timed(), draw_live, time.time()
    try:
        while time.time() - start < LIVE_SECS:
            f = eye.frame()
            if f is None:
                continue
            box, found = sc.leaf_box(f)
            if found:                         # only when there is a leaf to look at
                p = model.probs(sc.cut(f, box))
                total, looks = total + p, looks + 1
                crop, disease = sc.pretty(model.classes[int(p.argmax())])
                eye.note = f"{crop}: {disease} {p.max():.0%}"
            else:
                eye.note = "no leaf"
            t = time.time() - start
            line[0] = f"LIVE {t:.0f} s   BPU {ms / max(runs, 1):.1f} ms   {looks / t:.1f} looks/s"
            if t - said >= 1:
                said = t
                lcd.show(crop if found else "Watching", f"{disease[:11]} {p.max():.0%}" if found else "no leaf")
                print(f"  {t:3.0f} s  {eye.note:36s} BPU {ms / max(runs, 1):4.1f} ms  {looks / t:4.1f} looks/s")
    finally:
        model.model, eye._draw_plant, eye.note = real, draw, ""
    print(f"Looked at the leaf {looks} times in {time.time() - start:.0f} s")
    return total / looks if looks else None


def scan_here(eye, model, lcd, send):
    """Scan without moving. Looks up to 3 times for a clear view first."""
    for i in range(3):
        lcd.show("Looking at leaf", f"try {i + 1} of 3")
        size = leaf_size(eye)
        sure = confidence(eye, model) if size else 0.0
        print(f"Leaf {size} px, {sure:.0%} sure" if size else "No leaf seen")
        if sure >= sc.UNSURE_BELOW:
            break
    sending = None
    if size:
        average = live_watch(eye, model, lcd) if LIVE_SECS else None
        if average is not None:
            model.probs = lambda crop: average      # the final answer is the average of all looks
        try:
            sending = sc.scan(eye, model, lcd, 1, send)
        finally:
            model.__dict__.pop("probs", None)
        eye.note = "scanned, " + ("telling the farmer" if sending else "no message sent")
    else:
        lcd.show("No leaf found", "Not scanned")
        eye.note = "no leaf, not scanned"
        print("No leaf found, so nothing was scanned or sent.")
    time.sleep(SHOW_RESULT)
    return sending


def visit_plant(bus, imu, eye, model, lcd, send):
    """Step closer if needed, scan, then back up to where it started.
    Returns the thread that is sending the farmer's message, or None."""
    eye.plant, eye.note = True, ""
    if not MOVE:
        yaw = imu.yaw
        sending = scan_here(eye, model, lcd, send)
        imu.yaw = yaw                         # Milo stood still, so drop any gyro drift
        return sending
    face_leaf(eye, lcd)
    steps, start, blind, sending = 0, None, 0, None
    while True:
        lcd.show("Looking at leaf", f"moved {steps:+d}" if steps else "")
        size = leaf_size(eye)
        sure = confidence(eye, model) if size else 0.0
        if size and not start:
            start, blind = size, steps        # first sight of the leaf, after this many steps
        print(f"Leaf {size} px, {sure:.0%} sure" if size else "No leaf seen")
        if size and size > LEAF_BIG and -MAX_STEPS < steps <= 0:
            steps -= 1
            print(f"Too close, stepping back ({-steps} of {MAX_STEPS} at most)")
            lcd.show("Too close", "Stepping back")
            creep(bus, imu, -STEP_CM)
            continue
        if steps < 0 or (size and size >= LEAF_OK and sure >= sc.UNSURE_BELOW):
            break
        if steps >= MAX_STEPS or (size and size >= LEAF_MAX) or (not size and steps):
            break
        steps += 1
        print(f"Stepping closer ({steps} of {MAX_STEPS} at most)")
        lcd.show("Going closer", f"step {steps}")
        creep(bus, imu, STEP_CM)

    if size:
        sending = sc.scan(eye, model, lcd, 1, send)
        eye.note = "scanned, " + ("telling the farmer" if sending else "no message sent")
    else:
        lcd.show("No leaf found", "Not scanned")
        eye.note = "no leaf, not scanned"
        print("No leaf found, so nothing was scanned or sent.")
    time.sleep(SHOW_RESULT)

    if steps < 0:                             # it stepped back to scan, so go in again
        print("Moving back in...")
        lcd.show("Moving back in", "")
        for _ in range(-steps):               # never more steps in than it took out
            now = leaf_size(eye)
            if not now or now >= start / SAME_SIZE:
                break
            creep(bus, imu, STEP_CM)
        print(f"Leaf was {start} px at first, {leaf_size(eye)} px now")
    elif steps:
        print("Backing up...")
        lcd.show("Backing up", "")
        if start:                             # until the leaf looks as small as when first seen
            for i in range(steps - blind + 2):              # 2 spare steps in case the feet slip
                now = leaf_size(eye)
                if (now and now <= start * SAME_SIZE) or (not now and i >= steps - blind):
                    break
                creep(bus, imu, -STEP_CM)
            print(f"Leaf was {start} px at first, {leaf_size(eye)} px now")
        for _ in range(blind if start else steps):          # steps taken before the leaf was seen
            creep(bus, imu, -STEP_CM)
    return sending


def turn(direction, angle, lcd):
    lcd.show(f"Turning {direction}", f"{angle:.0f} deg")
    extra = d.TURN_EXTRA if direction == "left" else []
    if direction == "right":
        angle = max(5.0, angle - RIGHT_EXTRA)
    if subprocess.call([sys.executable, d.TURN3, direction, f"{angle:.0f}"] + extra) != 0:
        raise d.StopWalking("turn")


def main(side, scan_only, send):
    lcd = d.LCD()
    lcd.show("Milo starting", "Loading model...")
    if send and (sc.alert is None or not sc.alert.ready(sc.alert.load_config())):
        print("(The farmer message isn't set up, so nothing will be sent.)")
    model = sc.PlantModel(os.path.expanduser("~/plant"))
    lcd.show("Milo starting", "Camera on...")
    eye = PlantView()
    sending = None
    try:
        with SMBus(w.I2C_BUS) as bus:
            w.init(bus)
            lcd.show("Milo starting", "IMU: hold still")
            print("Calibrating IMU, keep Milo still...")
            for name, a in w.STAND.items():
                w.write(bus, name, a)
            time.sleep(0.5)
            imu = d.WatchingIMU()
            imu.lcd = lcd
            if scan_only:
                sending = visit_plant(bus, imu, eye, model, lcd, send)
            else:
                print(f"\nWalking until a flag is within {STOP_CM:.0f} cm  (Ctrl+C to stop)")
                reason = d.walk_to_flag(bus, imu, eye)
                if reason != "flag":
                    raise d.StopWalking(reason)
                print(f"\nFlag detected within {STOP_CM:.0f} cm")
                lcd.show("Flag detected", f"Turning {side}")
                time.sleep(d.PAUSE)
                sign = 1 if side == "left" else -1
                turn(side, ANGLE + sign * ws.AIM, lcd)      # Milo walks pointing AIM deg right
                sending = visit_plant(bus, imu, eye, model, lcd, send)
                # turn back by what the IMU says it is off the row, if that looks sensible
                off = sign * imu.yaw
                back = off if 45 <= off <= 135 else ANGLE
                print(f"Turning back to the row ({back:.0f} deg)")
                turn("right" if side == "left" else "left", back, lcd)
        if sending:
            lcd.show("Back at the row" if not scan_only else "Scan done", "Sending...")
            sending.join(timeout=60)
        lcd.show("Done!", "Back at the row" if not scan_only else "")
        print("\nDone.")
    except d.StopWalking as e:
        msg = {"timeout": ("No flag found", "Stopped"), "tilt": ("TILT! Stopped", "Check Milo"),
               "camera": ("Camera lost", "Stopped"), "turn": ("Turn failed", "Stopped")}[str(e)]
        lcd.show(*msg)
        print(f"\n{msg[0]} - {msg[1]}")
    except KeyboardInterrupt:
        lcd.show("Stopped", "(Ctrl+C)")
        print("\nStopped.")
    finally:
        eye.stop()
        lcd.flush()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("side", nargs="?", default="left", choices=["left", "right"])
    ap.add_argument("--scan-only", action="store_true")
    ap.add_argument("--no-send", action="store_true")
    o = ap.parse_args()
    main(o.side, o.scan_only, not o.no_send)
