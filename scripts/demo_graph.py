#!/usr/bin/env python3
"""Six-node demo graph for inspectROS.

Starts the stock talker/listener plus four small Python nodes:
camera, image monitor, planner, and controller. The four Python nodes run as
separate processes so process attribution has something interesting to show.

Run inside the ROS container with /opt/ros/jazzy/setup.bash sourced:

    python3 scripts/demo_graph.py

Use scripts/demo.sh start/stop/restart for background operation.
"""

from __future__ import annotations

import argparse
import math
import multiprocessing as mp
import os
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from typing import Any


def _spin_until_stopped(node: Any, stop_event: Any) -> None:
    import rclpy

    while not stop_event.is_set():
        rclpy.spin_once(node, timeout_sec=0.05)
    node.destroy_node()
    rclpy.shutdown()


def run_camera(stop_event: Any) -> None:
    import rclpy
    from rclpy.qos import HistoryPolicy, QoSProfile, ReliabilityPolicy
    from sensor_msgs.msg import Image

    rclpy.init()
    node = rclpy.create_node("camera")
    qos = QoSProfile(
        reliability=ReliabilityPolicy.BEST_EFFORT,
        history=HistoryPolicy.KEEP_LAST,
        depth=5,
    )
    publisher = node.create_publisher(Image, "/image", qos)
    width, height = 320, 240
    frame = bytearray(width * height * 3)

    def tick() -> None:
        for index in range(0, len(frame), 997):
            frame[index] = (frame[index] + 1) % 256
        message = Image()
        message.header.stamp = node.get_clock().now().to_msg()
        message.header.frame_id = "camera"
        message.height = height
        message.width = width
        message.encoding = "rgb8"
        message.is_bigendian = 0
        message.step = width * 3
        message.data = bytes(frame)
        publisher.publish(message)

    node.create_timer(0.1, tick)
    node.get_logger().info("camera: publishing /image at 10 Hz (best effort)")
    _spin_until_stopped(node, stop_event)


def run_image_monitor(stop_event: Any) -> None:
    import rclpy
    from rclpy.qos import HistoryPolicy, QoSProfile, ReliabilityPolicy
    from sensor_msgs.msg import Image

    rclpy.init()
    node = rclpy.create_node("image_monitor")
    qos = QoSProfile(
        reliability=ReliabilityPolicy.BEST_EFFORT,
        history=HistoryPolicy.KEEP_LAST,
        depth=5,
    )
    count = [0]

    def on_image(_message: Image) -> None:
        count[0] += 1
        if count[0] % 50 == 0:
            node.get_logger().info(f"image_monitor: {count[0]} frames")

    node.create_subscription(Image, "/image", on_image, qos)
    node.get_logger().info("image_monitor: subscribed to /image")
    _spin_until_stopped(node, stop_event)


def run_planner(stop_event: Any) -> None:
    import rclpy
    from geometry_msgs.msg import Twist

    rclpy.init()
    node = rclpy.create_node("planner")
    publisher = node.create_publisher(Twist, "/cmd_vel", 10)
    started = time.monotonic()

    def tick() -> None:
        elapsed = time.monotonic() - started
        message = Twist()
        message.linear.x = 0.2 + 0.1 * math.sin(elapsed)
        message.angular.z = 0.3 * math.sin(elapsed / 2.0)
        publisher.publish(message)

    node.create_timer(0.05, tick)
    node.get_logger().info("planner: publishing /cmd_vel at 20 Hz")
    _spin_until_stopped(node, stop_event)


def run_controller(stop_event: Any) -> None:
    import rclpy
    from geometry_msgs.msg import Twist
    from sensor_msgs.msg import JointState

    rclpy.init()
    node = rclpy.create_node("controller")
    node.create_subscription(Twist, "/cmd_vel", lambda _message: None, 10)
    publisher = node.create_publisher(JointState, "/joint_states", 10)
    started = time.monotonic()

    def tick() -> None:
        elapsed = time.monotonic() - started
        message = JointState()
        message.header.stamp = node.get_clock().now().to_msg()
        message.name = ["wheel_left", "wheel_right"]
        message.position = [math.sin(elapsed), -math.sin(elapsed)]
        message.velocity = [math.cos(elapsed), -math.cos(elapsed)]
        message.effort = []
        publisher.publish(message)

    node.create_timer(0.02, tick)
    node.get_logger().info("controller: publishing /joint_states at 50 Hz")
    _spin_until_stopped(node, stop_event)


NODE_FUNCTIONS: dict[str, Callable[[Any], None]] = {
    "camera": run_camera,
    "image_monitor": run_image_monitor,
    "planner": run_planner,
    "controller": run_controller,
}


def _stop_process(process: subprocess.Popen[Any]) -> None:
    if process.poll() is not None:
        return
    try:
        os.killpg(os.getpgid(process.pid), signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the inspectROS demo graph")
    parser.add_argument(
        "--node",
        choices=sorted(NODE_FUNCTIONS),
        help="Run only one custom node in the foreground",
    )
    args = parser.parse_args(argv)

    if args.node:
        stop_event = mp.Event()
        NODE_FUNCTIONS[args.node](stop_event)
        return 0

    if shutil.which("ros2") is None:
        print(
            "ros2 is not on PATH. Run inside the ROS container with "
            "/opt/ros/jazzy/setup.bash sourced.",
            file=sys.stderr,
        )
        return 2

    context = mp.get_context("spawn")
    stop_event = context.Event()

    stock: list[subprocess.Popen[Any]] = []
    for executable in ("talker", "listener"):
        stock.append(
            subprocess.Popen(
                ["ros2", "run", "demo_nodes_cpp", executable],
                start_new_session=True,
            )
        )

    children = [
        context.Process(target=function, args=(stop_event,), daemon=False)
        for function in NODE_FUNCTIONS.values()
    ]
    for child in children:
        child.start()

    def request_stop(_signum: int, _frame: Any) -> None:
        stop_event.set()

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)

    print(
        "demo graph running: /talker /listener /camera /image_monitor "
        "/planner /controller"
    )
    print("topics: /chatter /image /cmd_vel /joint_states")
    print("press Ctrl-C or send SIGTERM to stop")

    try:
        while not stop_event.is_set():
            time.sleep(0.2)
            if any(
                child.exitcode not in (None, 0) for child in children
            ):
                print("a demo node exited; stopping the graph", file=sys.stderr)
                stop_event.set()
    finally:
        stop_event.set()
        for process in stock:
            _stop_process(process)
        for child in children:
            child.join(timeout=3)
        for child in children:
            if child.is_alive():
                child.terminate()
        for child in children:
            child.join(timeout=1)
            if child.is_alive():
                child.kill()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
