"""Real ROS 2 collector: graph, process attribution, and bandwidth probes."""

from __future__ import annotations

import importlib
import importlib.util
import os
import socket
import threading
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import psutil

from ..bus import SnapshotBus
from ..model import (
    SCHEMA_VERSION,
    Attribution,
    Edge,
    Node,
    QoS,
    Snapshot,
    SnapshotError,
    System,
    Topic,
)
from .bandwidth import MAX_MESSAGE_BYTES, RateWindow

NODE_SAMPLE_S = 1.0
WARMUP_S = 3.0
STALE_AFTER_S = 20.0
PROBE_RECONCILE_S = 5.0
PROBE_WARMUP_S = 0.6
SYSTEM_TOPICS = {"/parameter_events", "/rosout"}
INSPECTROS_NAMESPACE = "/_inspectros"
FASTDDS_VENDOR = (0x01, 0x0F)


def rclpy_available() -> bool:
    return importlib.util.find_spec("rclpy") is not None


def decode_pid16(prefix: bytes) -> int:
    """Decode the low 16 PID bits from a Fast DDS GUID prefix."""
    return prefix[4] | (prefix[5] << 8)


def name_score(cmdline: list[str], fqn: str) -> int:
    """Score command-line evidence that a process hosts a node."""
    name = fqn.rsplit("/", 1)[-1]
    namespace = fqn.rsplit("/", 1)[0] or "/"
    text = " ".join(cmdline)
    score = 0
    if f"__node:={name}" in text:
        score += 4
    if any(Path(token).name == name for token in cmdline):
        score += 3
    if f"__ns:={namespace}" in text:
        score += 1
    return score


def _fqn(namespace: str, name: str) -> str:
    return (namespace.rstrip("/") or "") + "/" + name


def _prefix(gid: list[int] | tuple[int, ...]) -> str:
    return bytes(gid[:12]).hex()


def _short_prefix(prefix: str) -> str:
    return prefix[:16] if prefix else "0"


def _node_id(fqn: str, prefix: str) -> str:
    return f"{fqn}#{_short_prefix(prefix)}"


def _duration_s(duration: Any) -> float | None:
    nanoseconds = getattr(duration, "nanoseconds", None)
    if not nanoseconds:
        return None
    return float(nanoseconds) / 1e9


def _enum_name(value: Any) -> str:
    return getattr(value, "name", str(value)).lower()


def _qos_from_profile(profile: Any) -> QoS:
    history = {"keep_last": "keep_last", "keep_all": "keep_all"}.get(
        _enum_name(profile.history), "unknown"
    )
    reliability = {
        "reliable": "reliable",
        "best_effort": "best_effort",
    }.get(_enum_name(profile.reliability), "unknown")
    durability = {
        "volatile": "volatile",
        "transient_local": "transient_local",
    }.get(_enum_name(profile.durability), "unknown")
    liveliness = {
        "automatic": "automatic",
        "manual_by_topic": "manual_by_topic",
    }.get(_enum_name(profile.liveliness), "unknown")
    depth = (
        int(getattr(profile, "depth", 0) or 0)
        if history == "keep_last"
        else 0
    )
    return QoS(
        reliability=reliability,
        durability=durability,
        history=history,
        depth=depth,
        deadline_s=_duration_s(getattr(profile, "deadline", None)),
        lifespan_s=_duration_s(getattr(profile, "lifespan", None)),
        liveliness=liveliness,
        lease_duration_s=_duration_s(
            getattr(profile, "liveliness_lease_duration", None)
        ),
    )


def _unknown_qos() -> QoS:
    return QoS(
        reliability="unknown",
        durability="unknown",
        history="unknown",
        depth=0,
    )


def _domain() -> int | None:
    raw = os.environ.get("ROS_DOMAIN_ID")
    if raw is None:
        return 0
    try:
        return int(raw)
    except ValueError:
        return None


def _system() -> System:
    memory = psutil.virtual_memory()
    try:
        load: tuple[float, float, float] | None = tuple(os.getloadavg())  # pyright: ignore[reportAssignmentType]
    except OSError:
        load = None
    return System(
        cpu_count=os.cpu_count() or 0,
        load_avg=load,
        memory_total_bytes=int(memory.total),
        memory_used_bytes=int(memory.used),
    )


def _message_class(type_name: str) -> type:
    package, kind, class_name = type_name.split("/")
    if kind != "msg":
        raise ValueError(f"unsupported interface kind: {type_name}")
    module = importlib.import_module(f"{package}.msg")
    return getattr(module, class_name)


@dataclass
class _Probe:
    subscription: Any
    window: RateWindow
    type_name: str
