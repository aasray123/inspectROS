from __future__ import annotations

import os
import signal
import subprocess
import time

import pytest

pytest.importorskip("rclpy")

from inspectros.sources.ros import RosSource  # noqa: E402


@pytest.mark.ros
def test_collects_talker_listener() -> None:
    previous_domain = os.environ.get("ROS_DOMAIN_ID")
    os.environ["ROS_DOMAIN_ID"] = "77"
    env = os.environ.copy()

    processes = [
        subprocess.Popen(
            ["ros2", "run", "demo_nodes_cpp", name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
            start_new_session=True,
        )
        for name in ("talker", "listener")
    ]
    try:
        time.sleep(3.0)
        snapshot = RosSource(warmup_s=2.0).snapshot()
        names = {node.fqn for node in snapshot.nodes}
        topics = {topic.name for topic in snapshot.topics}
        assert "/talker" in names
        assert "/listener" in names
        assert "/chatter" in topics
        assert any(
            edge.topic == "/chatter" and edge.role == "publisher"
            for edge in snapshot.edges
        )

        talker = next(node for node in snapshot.nodes if node.fqn == "/talker")
        assert talker.pid is not None
        assert talker.attribution.confidence in {"high", "medium"}
        assert talker.cpu_pct is not None
        assert talker.rss_bytes is not None
        assert talker.thread_count is not None

        chatter = next(
            topic for topic in snapshot.topics if topic.name == "/chatter"
        )
        assert chatter.measurement == "measured"
        assert chatter.rate_hz is not None and chatter.rate_hz > 0
        assert chatter.received_bps is not None
        assert chatter.received_bps > 0
        assert chatter.message_bytes is not None
    finally:
        for process in processes:
            if process.poll() is None:
                try:
                    os.killpg(os.getpgid(process.pid), signal.SIGTERM)
                except ProcessLookupError:
                    pass
        for process in processes:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(os.getpgid(process.pid), signal.SIGKILL)
                except ProcessLookupError:
                    pass
        if previous_domain is None:
            os.environ.pop("ROS_DOMAIN_ID", None)
        else:
            os.environ["ROS_DOMAIN_ID"] = previous_domain
