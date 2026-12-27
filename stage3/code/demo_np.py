#!/usr/bin/env python3
"""
Milo demo with the neon pink X flags: walk straight, stop at every flag within
50 cm, wait, turn, then walk on to the next flag.

Run `stand` first, then:
  python3 demo_np.py                 # turn left 90 at every flag
  python3 demo_np.py right 90        # turn right instead
  python3 demo_np.py left 90 --once  # finish after the first flag
Ctrl+C goes back to stand. Tilts past 25 deg -> stops.

Uses walk2.py, walk_straight2.py, turn3.py and marker_np.py.
"""
import argparse, os, subprocess, sys, threading, time
from smbus2 import SMBus
import walk2 as w
import walk_straight2 as ws
from imu import IMU
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import cv2
from marker_np import FlagWatcher, STOP_CM, find_flag

PAUSE = 3             # s to wait at the flag before turning
MAX_WALK = 40.0       # s, give up if no flag is found
CAMERA_LOST = 1.0     # s without a camera picture -> stop, Milo would be walking blind
TURN_EXTRA = ["--back", "20", "--right", "5"]     # the tuned turn3.py settings for left
TURN3 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "turn3.py")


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


VIEW_PORT = 8080      # camera view in the browser while the demo runs
VIEW_FPS = 8


class CamView(FlagWatcher):
    """The flag watcher, plus a live view in the browser. Pictures are only
    prepared while someone is watching, so it hardly loads the walk."""
    jpg, viewers, server = None, 0, None

    def __init__(self):
        self.new = threading.Condition()
        super().__init__()
        view = self

        class Page(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.send_response(200)
                if self.path != "/stream":
                    self.send_header("Content-Type", "text/html")
                    self.end_headers()
                    self.wfile.write(b"<title>Milo</title><body style='margin:0;background:#111;text-align:center'>"
                                     b"<img src='/stream' style='height:98vh;max-width:100%;object-fit:contain'>")
                    return
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=f")
                self.end_headers()
                self.connection.settimeout(5)
                with view.new:
                    view.viewers += 1
                try:
                    while view._run:
                        with view.new:
                            view.new.wait(1.0)
                            jpg = view.jpg
                        if jpg:
                            self.wfile.write(b"--f\r\nContent-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n")
                except OSError:
                    pass                      # the browser tab was closed
                finally:
                    with view.new:
                        view.viewers -= 1

        try:
            ThreadingHTTPServer.daemon_threads = True
            self.server = ThreadingHTTPServer(("0.0.0.0", VIEW_PORT), Page)
            threading.Thread(target=self.server.serve_forever, daemon=True).start()
            print(f"Camera view: http://192.168.0.43:{VIEW_PORT}")
        except OSError as e:
            print(f"(No camera view: {e}. The demo still works.)")

    def _loop(self):
        drawn = 0.0
        while self._run:
            f = self.cam.frame()
            if f is None:
                time.sleep(0.02)
                continue
            self.cm, self.offset, box, mask = find_flag(f)
            self.close = self.check.update(self.cm)
            self.last_frame = time.time()
            if self.viewers and time.time() - drawn > 1.0 / VIEW_FPS:
                drawn = time.time()
                try:
                    self._draw(f.copy(), box, mask)
                except Exception:
                    pass                      # a view problem must never stop the walk

    def _draw(self, f, box, mask):
        found, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(f, [c for c in found if cv2.contourArea(c) > 80], -1, (0, 255, 255), 1)
        text, colour = "no flag", (255, 255, 255)
        if box:
            x, y, bw, bh = box
            colour = (0, 255, 0) if self.close else (255, 0, 255)
            cv2.rectangle(f, (x, y), (x + bw, y + bh), colour, 3)
            text = f"flag {self.cm:.0f} cm" + ("  STOP" if self.close else "")
        cv2.putText(f, text, (10, 35), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 0), 5)
        cv2.putText(f, text, (10, 35), cv2.FONT_HERSHEY_SIMPLEX, 1.0, colour, 2)
        ok, jpg = cv2.imencode(".jpg", f, [cv2.IMWRITE_JPEG_QUALITY, 70])
        if ok:
            with self.new:
                self.jpg = jpg.tobytes()
                self.new.notify_all()

    def stop(self):
        super().stop()
        if self.server:
            self.server.shutdown()
            self.server.server_close()


class StopWalking(Exception):
    pass


class WatchingIMU(IMU):
    """walk_straight2 asks tilted() on every loop, so the flag is checked there too."""
    eye = lcd = None
    armed = True

    def tilted(self, limit=25):
        if super().tilted(limit):
            raise StopWalking("tilt")
        if self.eye:
            if time.time() - self.eye.last_frame > CAMERA_LOST:
                raise StopWalking("camera")
            if not self.eye.close:
                self.armed = True             # the last flag is out of the way
            elif self.armed:
                raise StopWalking("flag")
            cm = self.eye.cm
            self.lcd.show("Walking...", f"Flag {cm:.0f} cm" if cm else "Looking for flag")
        return False


def walk_to_flag(bus, imu, eye):
    ws.lean_in(bus)
    last = w.ready_pose()
    imu.yaw = 0.0
    imu.eye = eye
    try:
        ws.walk_straight(bus, imu, MAX_WALK, -ws.AIM, True, last)
        return "timeout"
    except StopWalking as e:
        return str(e)
    finally:
        imu.eye = None
        ws.back_to_stand(bus, last)


def main(direction, angle, once):
    lcd = LCD()
    lcd.show("Milo starting", "Camera on...")
    eye = CamView()
    n = 0
    try:
        with SMBus(w.I2C_BUS) as bus:
            w.init(bus)
            lcd.show("Milo starting", "IMU: hold still")
            print("Calibrating IMU, keep Milo still...")
            for name, a in w.STAND.items():
                w.write(bus, name, a)
            time.sleep(0.5)
            imu = WatchingIMU()
            imu.lcd = lcd
            while True:
                print(f"\nWalking until a flag is within {STOP_CM:.0f} cm  (Ctrl+C to stop)")
                reason = walk_to_flag(bus, imu, eye)
                if reason != "flag":
                    msg = {"timeout": ("No flag found", "Stopped"),
                           "tilt": ("TILT! Stopped", "Check Milo"),
                           "camera": ("Camera lost", "Stopped")}[reason]
                    lcd.show(*msg)
                    print(f"\n{msg[0]} - {msg[1]}  ({n} flags reached)")
                    return
                n += 1
                print(f"\nFlag detected within {STOP_CM:.0f} cm   (flag {n})")
                for s in range(PAUSE, 0, -1):
                    lcd.show(f"Flag {n} detected", f"Turning in {s}s")
                    time.sleep(1)
                lcd.show(f"Turning {direction}", f"{angle:.0f} deg")
                extra = TURN_EXTRA if direction == "left" else []
                if subprocess.call([sys.executable, TURN3, direction, str(angle + (ws.AIM if direction == "left" else -ws.AIM))] + extra) != 0:
                    lcd.show("Turn failed", "Stopped")
                    print("turn3.py had an error - stopping")
                    return
                if once:
                    lcd.show("Done!", f"Turned {direction} {angle:.0f}")
                    return
                imu.armed = False             # don't stop again for the flag we just turned from
    except KeyboardInterrupt:
        lcd.show("Stopped", "(Ctrl+C)")
        print(f"\nStopped  ({n} flags reached)")
    finally:
        eye.stop()
        lcd.flush()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("direction", nargs="?", default="left", choices=["left", "right"])
    ap.add_argument("angle", nargs="?", type=float, default=90.0)
    ap.add_argument("--once", action="store_true")
    o = ap.parse_args()
    main(o.direction, o.angle, o.once)
