#!/usr/bin/env python3
"""
ROS 2 node /farmer_alert: waits for a diagnosis, then tells the farmer
(WhatsApp photo + text + Urdu voice note, using alert.py).

  listens to /milo/diagnosis     publishes /milo/alert_result

  python3 milo_ros_alert.py      Ctrl+C to stop
"""
import json, threading
import rclpy
from rclpy.node import Node
from std_msgs.msg import String
import alert


class FarmerAlert(Node):
    def __init__(self):
        super().__init__("farmer_alert")
        self.pub = self.create_publisher(String, "/milo/alert_result", 10)
        self.create_subscription(String, "/milo/diagnosis", self.on_diagnosis, 10)
        self.get_logger().info("Ready, waiting for a diagnosis from Milo")

    def on_diagnosis(self, msg):
        m = json.loads(msg.data)
        self.get_logger().info(f"Got {m['class']} ({m['confidence']:.0%})")
        threading.Thread(target=self.tell_farmer, args=(m,), daemon=True).start()

    def tell_farmer(self, m):
        if not m["send"]:
            ok, info = True, "test run, nothing sent"
        else:
            try:
                ok, info = alert.send(m["class"], m["confidence"], m["image"] or None)
            except Exception as e:
                ok, info = False, str(e)
        self.pub.publish(String(data=json.dumps({"ok": bool(ok), "info": str(info)})))
        (self.get_logger().info if ok else self.get_logger().error)(info)


def main():
    rclpy.init()
    node = FarmerAlert()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, rclpy.executors.ExternalShutdownException):
        pass
    rclpy.try_shutdown()


if __name__ == "__main__":
    main()
