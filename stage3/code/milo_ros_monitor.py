#!/usr/bin/env python3
"""
ROS 2 node /milo_monitor: prints everything the other nodes say, live.

  python3 milo_ros_monitor.py    Ctrl+C to stop
"""
import json, time
import rclpy
from rclpy.node import Node
from std_msgs.msg import String


class Monitor(Node):
    def __init__(self):
        super().__init__("milo_monitor")
        self.create_subscription(String, "/milo/status", lambda m: self.line("status", m.data), 10)
        self.create_subscription(String, "/milo/diagnosis", self.on_diagnosis, 10)
        self.create_subscription(String, "/milo/alert_result", self.on_result, 10)
        print("Listening to /milo/status, /milo/diagnosis, /milo/alert_result", flush=True)

    def line(self, topic, text):
        print(f"{time.strftime('%H:%M:%S')}  /milo/{topic:13s} {text}", flush=True)

    def on_diagnosis(self, msg):
        m = json.loads(msg.data)
        self.line("diagnosis", f"{m['class'].replace('___', ': ').replace('_', ' ')}  {m['confidence']:.0%}")

    def on_result(self, msg):
        m = json.loads(msg.data)
        self.line("alert_result", ("OK: " if m["ok"] else "FAILED: ") + m["info"])


def main():
    rclpy.init()
    try:
        rclpy.spin(Monitor())
    except (KeyboardInterrupt, rclpy.executors.ExternalShutdownException):
        pass
    rclpy.try_shutdown()


if __name__ == "__main__":
    main()
