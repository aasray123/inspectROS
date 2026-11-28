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

