#!/usr/bin/env python3
"""
ROS 2 node /milo_demo: Milo's full demo, talking to the other nodes over ROS 2.
Same walk, turns and scan as demo_dec25.py, none of those files are changed.

  publishes  /milo/status        what Milo is doing now (same text as its LCD)
  publishes  /milo/diagnosis     JSON: class, confidence, image, send
  listens to /milo/alert_result  JSON: ok, info (from milo_ros_alert.py)

  python3 milo_ros_demo.py               # needs milo_ros_alert.py running
  python3 milo_ros_demo.py --no-send     # test: the alert node gets it but sends nothing
  python3 milo_ros_demo.py --scan-only   # already facing the plant, no walking
"""
import json, os, runpy, sys, threading
import rclpy
from rclpy.node import Node
from rclpy.signals import SignalHandlerOptions
from std_msgs.msg import String

HOME = os.path.dirname(os.path.abspath(__file__))
WAIT = 50.0          # s to wait for the alert node's answer


class MiloDemo(Node):
    def __init__(self):
        super().__init__("milo_demo")
        self.status_pub = self.create_publisher(String, "/milo/status", 10)
        self.diag_pub = self.create_publisher(String, "/milo/diagnosis", 10)
        self.create_subscription(String, "/milo/alert_result", self.on_result, 10)
        self.last, self.result, self.answered = None, None, threading.Event()

    def status(self, text):
        if text != self.last:
            self.last = text
            self.status_pub.publish(String(data=text))

    def diagnosis(self, name, confidence, image, send):
        self.answered.clear()
        self.diag_pub.publish(String(data=json.dumps(
            {"class": name, "confidence": round(confidence, 3), "image": image, "send": send})))

    def on_result(self, msg):
        self.result = json.loads(msg.data)
        self.answered.set()


def connect(node):
    """Sends the demo's LCD text and scan result to ROS 2 instead of calling the alert code directly."""
    import demo_np as d, scan_np as sc, alert

    show = d.LCD.show

    def show_and_publish(self, line1, line2=""):
        show(self, line1, line2)
        node.status(f"{line1} {line2}".strip())
    d.LCD.show = show_and_publish

    direct, scan, state = alert.send_in_background, sc.scan, {"send": True}

    def scan_and_publish(cam, model, lcd, n, send=True):
        state["send"] = send
        t = scan(cam, model, lcd, n, True)          # the alert node decides on the message
        return t if send else None

    def send_over_ros(name, confidence, image=None, on_done=None):
        if node.count_publishers("/milo/alert_result") == 0:
            if not state["send"]:
                print("(The alert node isn't running. Test run, so nothing is sent.)")
                return None
            print("(The alert node isn't running, so this goes out directly.)")
            return direct(name, confidence, image=image, on_done=on_done)
        node.diagnosis(name, confidence, os.path.abspath(image) if image else "", state["send"])
        print("Published on /milo/diagnosis")

        def wait():
            ok, info = False, "no answer from the alert node"
            if node.answered.wait(WAIT):
                ok, info = node.result["ok"], node.result["info"]
            print(f"\nAlert node: {info}")
            if on_done and state["send"]:
                on_done(ok, info)
        t = threading.Thread(target=wait, daemon=True)
        t.start()
        return t

    alert.ready = lambda cfg: True                  # the alert node checks the keys, not this one
    alert.send_in_background = send_over_ros
    sc.scan = scan_and_publish


def spin(node):
    try:
        rclpy.spin(node)
    except Exception:
        pass                                        # shutting down


if __name__ == "__main__":
    # Ctrl+C stays with the demo, so Milo still glides back to stand
    rclpy.init(args=[], signal_handler_options=SignalHandlerOptions.NO)
    node = MiloDemo()
    threading.Thread(target=spin, args=(node,), daemon=True).start()
    connect(node)
    print("ROS 2 node /milo_demo is up")
    try:
        runpy.run_path(os.path.join(HOME, "demo_dec25.py"), run_name="__main__")
    finally:
        rclpy.try_shutdown()
