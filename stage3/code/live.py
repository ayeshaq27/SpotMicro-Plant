#!/usr/bin/env python3
"""
Milo live camera view in your browser.

  python3 live.py
  then open  http://192.168.0.43:8080  on your Mac

Shows exactly what scan.py / demo.py see (it uses marker.py's camera):
  - green box  = the leaf it found; this is exactly what scan.py sends to the plant model
  - grey box   = no leaf found, scan.py would use the centre of the picture
  - red outline = what counts as the red flag, with its area %
Ctrl+C to stop. Close it before running scan.py or demo.py (only one program can use the camera).
"""
import threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import cv2
from marker import Camera, find_red, find_leaf

PORT = 8080
CROP = 0.6          # same fallback as scan.py

latest = None
lock = threading.Lock()


def grab_loop(cam):
    global latest
    while True:
        f = cam.frame()
        if f is None:
            time.sleep(0.02)
            continue
        area, off, mask = find_red(f)
        view = f.copy()
        # red flag outline
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(view, contours, -1, (0, 0, 255), 2)
        # scan box: the leaf if found, else the centre (same as scan.py)
        box = find_leaf(f)
        if box:
            x0, y0, side = box
            colour, label = (0, 255, 0), "leaf"
        else:
            h, w = f.shape[:2]
            side = int(min(h, w) * CROP)
            x0, y0 = (w - side) // 2, (h - side) // 2
            colour, label = (160, 160, 160), "no leaf"
        cv2.rectangle(view, (x0, y0), (x0 + side, y0 + side), colour, 2)
        cv2.putText(view, label, (x0 + 5, y0 + 25), cv2.FONT_HERSHEY_SIMPLEX, 0.7, colour, 2)
        cv2.putText(view, f"red {area:.1f}%", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
        ok, jpg = cv2.imencode(".jpg", view, [cv2.IMWRITE_JPEG_QUALITY, 75])
        if ok:
            with lock:
                latest = jpg.tobytes()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/stream":
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.end_headers()
            try:
                while True:
                    with lock:
                        jpg = latest
                    if jpg:
                        self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n")
                    time.sleep(0.07)
            except (BrokenPipeError, ConnectionResetError):
                return
        else:
            page = (b"<html><body style='margin:0;background:#111;text-align:center'>"
                    b"<img src='/stream' style='max-height:100vh;max-width:100vw'></body></html>")
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(page)


if __name__ == "__main__":
    cam = Camera()
    threading.Thread(target=grab_loop, args=(cam,), daemon=True).start()
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"Live view: open http://<Milo's IP>:{PORT} on your Mac. Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        server.shutdown()
        cam.close()
