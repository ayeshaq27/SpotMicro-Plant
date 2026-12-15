#!/usr/bin/env python3
"""
Milo demo: walk straight until a red marker flag is close, stop, wait a few
seconds, turn, and stop. The LCD shows what Milo is doing at every step.

Run `stand` first, then:
  python3 demo.py              # turn left 90 at the flag
  python3 demo.py right 90     # turn right 90 at the flag
Ctrl+C glides back to stand. Tilts past 25 deg -> stops.

Set STOP_AREA with `python3 marker.py`: put the flag where Milo should stop,
read the red area %, and use that number.

Reuses walk.py (IK, gait, tuned settings), walk_straight.py (heading
correction settings), turn.py (IMU turning) and marker.py (camera).
"""
import sys, time, threading
from smbus2 import SMBus
import walk as w
import walk_straight as ws
import turn as tr
from imu import IMU
from marker import MarkerWatcher

STOP_AREA = 4.0     # % of the picture the flag fills when Milo should stop (set with marker.py)
CONFIRM = 0.3       # s the flag must stay that big before stopping (ignores one-frame glitches)
PAUSE = 3           # s to wait at the flag before turning
MAX_WALK = 40.0     # s, give up if no flag is found
TURN_DIR, TURN_DEG = "left", 90.0


class LCD:
    """Writes to the 16x2 LCD from a background thread, only when the text
    changes, so the slow LCD never holds up the walking loop."""
    def __init__(self):
        self.want = None
        self.shown = None
        self.lcd = None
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
        time.sleep(0.8)   # let the last message reach the screen before exiting


def walk_to_flag(bus, imu, eye, lcd):
    """Walk straight (same heading correction as walk_straight.py) until the
    flag is close. Returns (reason, last servo angles); reason is
    'flag', 'timeout' or 'tilt'."""
    last = dict(w.STAND)
    yaw_f, integral, corr = imu.yaw, 0.0, 0.0
    close_since = None
    t0 = prev = time.time()
    while True:
        loop_start = time.time()
        t, dt = loop_start - t0, loop_start - prev
        prev = loop_start

        # --- decide whether to keep walking ---
        area = eye.area
        if area >= STOP_AREA:
            close_since = close_since or loop_start
            if loop_start - close_since >= CONFIRM:
                return "flag", last
        else:
            close_since = None
        if t >= MAX_WALK:
            return "timeout", last
        if imu.tilted():
            print(f"\nTILT! roll {imu.roll:.1f} pitch {imu.pitch:.1f}")
            return "tilt", last

        if area > 0:
            side = "L" if eye.offset < -0.3 else "R" if eye.offset > 0.3 else "C"
            lcd.show("Walking...", f"Flag {area:4.1f}% {side}")
        else:
            lcd.show("Walking...", "Looking for flag")

        # --- heading correction (settings from walk_straight.py) ---
        yaw_f += (imu.yaw - yaw_f) * min(1.0, dt / ws.SMOOTH)
        err = -yaw_f
        if t > w.RAMP:
            integral = ws.clamp(integral + err * dt, -ws.MAX_CORR / ws.KI, ws.MAX_CORR / ws.KI)
            corr = ws.clamp(ws.KP * err + ws.KI * integral, -ws.MAX_CORR, ws.MAX_CORR)
            if ws.FLIP:
                corr = -corr

        # --- one gait step for all four legs ---
        ramp = ws.clamp(t / w.RAMP, 0.0, 1.0)
        for leg in w.LEGS:
            x0, z0 = w.STAND_FOOT[leg[0]]
            z0 += ws.Z_TRIM.get(leg, 0)
            p = (t / w.PERIOD + w.PHASE[leg]) % 1.0
            base = w.STRIDE * w.STRIDE_SCALE[leg[1]]
            stride = (base + (corr if leg[1] == "R" else -corr)) * ramp
            lift = ((ws.LIFT_FRONT if leg[0] == "F" else w.LIFT) + ws.LIFT_EXTRA.get(leg, 0)) * ramp
            dx, dz = w.foot_offset(p, stride, lift)
            for name, ang in w.leg_servos(leg, x0 + dx, z0 + dz).items():
                w.write(bus, name, ang)
                last[name] = ang

        print(f"t {t:4.1f}s  flag {area:4.1f}%  yaw {imu.yaw:+5.1f}  corr {corr:+5.1f}  cam {eye.fps:4.1f} fps",
              end="\r")
        time.sleep(max(0.0, w.DT - (time.time() - loop_start)))


def main(turn_dir, turn_deg):
    lcd = LCD()
    lcd.show("Milo starting", "Camera on...")
    eye = MarkerWatcher()
    try:
        with SMBus(w.I2C_BUS) as bus:
            w.init(bus)
            for name, a in w.STAND.items():
                w.write(bus, name, a)
            lcd.show("Milo starting", "IMU: hold still")
            print("Calibrating IMU, keep Milo still...")
            imu = IMU()
            imu.yaw = 0.0

            print(f"Walking until the flag fills {STOP_AREA}% of the picture  (Ctrl+C to stop)")
            last = dict(w.STAND)
            try:
                reason, last = walk_to_flag(bus, imu, eye, lcd)
            except KeyboardInterrupt:
                reason = "ctrl-c"
            if reason == "flag":
                lcd.show("Flag spotted!", "Stopping")
                print(f"\nFlag spotted at {eye.area:.1f}% - stopping")
            w.glide(bus, last, w.STAND)
            time.sleep(0.3)

            if reason != "flag":
                msg = {"timeout": ("No flag found", "Stopped"),
                       "tilt": ("TILT! Stopped", "Check Milo"),
                       "ctrl-c": ("Stopped", "(Ctrl+C)")}[reason]
                lcd.show(*msg)
                print(f"\n{msg[0]} - {msg[1]}")
                return

        eye.stop()   # camera not needed for the turn; frees CPU
        try:
            for s in range(PAUSE, 0, -1):
                lcd.show("Stopped at flag", f"Turning in {s}s")
                time.sleep(1)
            lcd.show(f"Turning {turn_dir}", f"{turn_deg:.0f} deg")
            tr.turn(turn_dir, turn_deg)
            lcd.show("Done!", f"Turned {turn_dir} {turn_deg:.0f}")
        except KeyboardInterrupt:
            lcd.show("Stopped", "(Ctrl+C)")
    finally:
        try:
            eye.stop()
        except Exception:
            pass
        lcd.flush()


if __name__ == "__main__":
    args = sys.argv[1:]
    d = args[0] if args else TURN_DIR
    if d not in ("left", "right"):
        sys.exit(__doc__)
    main(d, float(args[1]) if len(args) > 1 else TURN_DEG)
