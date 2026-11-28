"""Deterministic fake source matching the v1 snapshot schema."""

from __future__ import annotations

import copy
import random
import threading
from typing import Any

from ..bus import SnapshotBus
from ..model import SCHEMA_VERSION, Snapshot
from ..protocol import snapshot_from_dict

BASE_TS = 1764000000.0
SCENARIOS = ("demo", "edge")


def _attribution(
    confidence: str = "high", shared: bool = False, reason: str | None = None
) -> dict[str, Any]:
    return {
        "confidence": confidence,
        "shared_process": shared,
        "reason": reason,
    }


def _node(
    node_id: str,
    fqn: str,
    pid: int | None,
    *,
    pid_source: str | None = "fake",
    is_local: bool = True,
    confidence: str = "high",
    shared: bool = False,
    reason: str | None = None,
    cpu_pct: float | None = None,
    rss_bytes: int | None = None,
    thread_count: int | None = None,
    last_seen_age_s: float = 0.2,
    stale: bool = False,
) -> dict[str, Any]:
    name = fqn.rsplit("/", 1)[-1]
    namespace = fqn.rsplit("/", 1)[0] or "/"
    return {
        "id": node_id,
        "fqn": fqn,
        "name": name,
        "namespace": namespace,
        "pid": pid,
        "pid_source": pid_source,
        "is_local": is_local,
        "attribution": _attribution(confidence, shared, reason),
        "cpu_pct": cpu_pct,
        "rss_bytes": rss_bytes,
        "thread_count": thread_count,
        "last_seen_age_s": last_seen_age_s,
        "stale": stale,
    }


def _qos(
    reliability: str = "reliable",
    durability: str = "volatile",
    history: str = "unknown",
    depth: int = 0,
) -> dict[str, Any]:
    return {
        "reliability": reliability,
        "durability": durability,
        "history": history,
        "depth": depth,
        "deadline_s": None,
        "lifespan_s": None,
        "liveliness": "automatic",
        "lease_duration_s": None,
    }


def _topic(
    name: str,
    type_: str,
    *,
    reliability: str = "reliable",
    durability: str = "volatile",
    rate_hz: float | None = None,
    received_bps: float | None = None,
    message_bytes: int | None = None,
    measurement: str = "measured",
    last_message_age_s: float | None = None,
    last_seen_age_s: float = 0.2,
    stale: bool = False,
) -> dict[str, Any]:
    return {
        "name": name,
        "type": type_,
        "qos": _qos(reliability, durability),
        "rate_hz": rate_hz,
        "received_bps": received_bps,
        "message_bytes": message_bytes,
        "measurement": measurement,
        "last_message_age_s": last_message_age_s,
        "last_seen_age_s": last_seen_age_s,
        "stale": stale,
    }


def _edge(node: str, topic: str, role: str) -> dict[str, Any]:
    return {"node": node, "topic": topic, "role": role}


def _system() -> dict[str, Any]:
    return {
        "cpu_count": 16,
        "load_avg": [0.4, 0.5, 0.6],
        "memory_total_bytes": 32212254720,
        "memory_used_bytes": 8589934592,
    }


def _demo_blueprint() -> dict[str, Any]:
    nodes = [
        _node(
            "/talker#4101",
            "/talker",
            4101,
            cpu_pct=3.2,
            rss_bytes=104857600,
            thread_count=8,
        ),
        _node(
            "/listener#4102",
            "/listener",
            4102,
            cpu_pct=1.1,
            rss_bytes=94371840,
            thread_count=6,
        ),
        _node(
            "/camera#4103",
            "/camera",
            4103,
            cpu_pct=12.4,
            rss_bytes=209715200,
            thread_count=12,
        ),
        _node(
            "/image_monitor#4104",
            "/image_monitor",
            4104,
            cpu_pct=4.5,
            rss_bytes=125829120,
            thread_count=7,
        ),
        _node(
            "/planner#4105",
            "/planner",
            4105,
            cpu_pct=7.8,
            rss_bytes=157286400,
            thread_count=9,
        ),
        _node(
            "/controller#4106",
            "/controller",
            4106,
            cpu_pct=9.1,
            rss_bytes=178257920,
            thread_count=10,
        ),
    ]
    topics = [
        _topic(
            "/chatter",
            "std_msgs/msg/String",
            rate_hz=10.0,
            received_bps=240.0,
            message_bytes=24,
            last_message_age_s=0.04,
        ),
        _topic(
            "/image",
            "sensor_msgs/msg/Image",
            reliability="best_effort",
            rate_hz=10.0,
            received_bps=2304000.0,
            message_bytes=230400,
            last_message_age_s=0.05,
        ),
        _topic(
            "/cmd_vel",
            "geometry_msgs/msg/Twist",
            rate_hz=20.0,
            received_bps=1000.0,
            message_bytes=50,
            last_message_age_s=0.03,
        ),
        _topic(
            "/joint_states",
            "sensor_msgs/msg/JointState",
            rate_hz=50.0,
            received_bps=10000.0,
            message_bytes=200,
            last_message_age_s=0.02,
        ),
    ]
    edges = [
        _edge("/talker#4101", "/chatter", "publisher"),
        _edge("/listener#4102", "/chatter", "subscriber"),
        _edge("/camera#4103", "/image", "publisher"),
        _edge("/image_monitor#4104", "/image", "subscriber"),
        _edge("/planner#4105", "/cmd_vel", "publisher"),
        _edge("/controller#4106", "/cmd_vel", "subscriber"),
        _edge("/controller#4106", "/joint_states", "publisher"),
    ]
    return {
        "v": SCHEMA_VERSION,
        "seq": 0,
        "ts": BASE_TS,
        "source": "fake",
        "host": "fake",
        "domain": None,
        "rmw": None,
        "partial": False,
        "errors": [],
        "nodes": nodes,
        "topics": topics,
        "edges": edges,
        "system": _system(),
    }


def _edge_blueprint() -> dict[str, Any]:
    data = _demo_blueprint()
    data["partial"] = True
    data["errors"] = [
        {
            "code": "probe_limit",
            "message": "topic cap reached; /big_data not measured",
        }
    ]

    for node in data["nodes"]:
        if node["fqn"] == "/planner":
            node["pid"] = 4105
            node["id"] = "/planner#4105"
            node["attribution"] = _attribution(
                "medium", True, "shared process with /controller"
            )
        elif node["fqn"] == "/controller":
            node["pid"] = 4105
            node["id"] = "/controller#4105"
            node["attribution"] = _attribution(
                "medium", True, "shared process with /planner"
            )

    for edge in data["edges"]:
        if edge["node"].startswith("/planner#"):
            edge["node"] = "/planner#4105"
        elif edge["node"].startswith("/controller#"):
            edge["node"] = "/controller#4105"

    data["nodes"].extend(
        [
            _node(
                "/remote_agent#remote",
                "/remote_agent",
                None,
                pid_source=None,
                is_local=False,
                confidence="none",
                reason="remote node: no local PID",
                last_seen_age_s=0.4,
            ),
            _node(
                "/old_talker#4199",
                "/old_talker",
                4199,
                confidence="low",
                reason="process exited; awaiting lease expiry",
                last_seen_age_s=22.0,
                stale=True,
            ),
        ]
    )

    data["topics"].extend(
        [
            _topic(
                "/big_data",
                "std_msgs/msg/ByteMultiArray",
                message_bytes=2_000_000,
                measurement="oversized",
                last_seen_age_s=0.4,
            ),
            _topic(
                "/old_topic",
                "std_msgs/msg/String",
                rate_hz=0.0,
                received_bps=0.0,
                measurement="no_data",
                last_message_age_s=30.0,
                last_seen_age_s=22.0,
                stale=True,
            ),
        ]
    )

    data["edges"].extend(
        [
            _edge("/remote_agent#remote", "/big_data", "publisher"),
            _edge("/old_talker#4199", "/old_topic", "publisher"),
        ]
    )
    return data


class FakeSource:
    """Deterministic fake source for development without ROS."""

    name = "fake"

    def __init__(
        self, seed: int = 7, scenario: str = "demo", host: str = "fake"
    ) -> None:
        if scenario not in SCENARIOS:
            raise ValueError(
                f"unknown scenario {scenario!r}; expected one of {SCENARIOS}"
            )
        self.seed = seed
        self.scenario = scenario
        self.host = host
        self._rng = random.Random(seed)
        self._seq = 0
        self._blueprint = (
            _edge_blueprint() if scenario == "edge" else _demo_blueprint()
        )
        self._blueprint["host"] = host

    def snapshot(self) -> Snapshot:
        self._seq += 1
        data = copy.deepcopy(self._blueprint)
        data["seq"] = self._seq
        data["ts"] = BASE_TS + float(self._seq)

        for node in data["nodes"]:
            if node["stale"] or node["cpu_pct"] is None:
                continue
            node["cpu_pct"] = round(
                max(
                    0.0,
                    min(
                        100.0,
                        node["cpu_pct"] + self._rng.uniform(-0.3, 0.3),
                    ),
                ),
                1,
            )

        for topic in data["topics"]:
            if topic["measurement"] != "measured" or topic["rate_hz"] is None:
                continue
            topic["rate_hz"] = round(
                max(0.0, topic["rate_hz"] + self._rng.uniform(-0.2, 0.2)), 1
            )
            if topic["received_bps"] is not None:
                topic["received_bps"] = round(
                    topic["received_bps"]
                    * (1.0 + self._rng.uniform(-0.01, 0.01)),
                    1,
                )

        return snapshot_from_dict(data)

    def start(self, bus: SnapshotBus, stop_event: threading.Event) -> None:
        while not stop_event.is_set():
            bus.publish(self.snapshot())
            stop_event.wait(1.0)

    def stop(self) -> None:
        return None
