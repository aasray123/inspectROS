"""Frozen data model for the v1 snapshot protocol."""

from __future__ import annotations

from dataclasses import dataclass

SCHEMA_VERSION = 1


@dataclass(frozen=True)
class Attribution:
    confidence: str
    shared_process: bool
    reason: str | None = None


@dataclass(frozen=True)
class Node:
    id: str
    fqn: str
    name: str
    namespace: str
    pid: int | None
    pid_source: str | None
    is_local: bool
    attribution: Attribution
    cpu_pct: float | None
    rss_bytes: int | None
    thread_count: int | None
    last_seen_age_s: float
    stale: bool


@dataclass(frozen=True)
class QoS:
    reliability: str
    durability: str
    history: str
    depth: int
    deadline_s: float | None = None
    lifespan_s: float | None = None
    liveliness: str | None = None
    lease_duration_s: float | None = None


@dataclass(frozen=True)
class Topic:
    name: str
    type: str
    qos: QoS
    rate_hz: float | None
    received_bps: float | None
    message_bytes: int | None
    measurement: str
    last_message_age_s: float | None
    last_seen_age_s: float
    stale: bool


@dataclass(frozen=True)
class Edge:
    node: str
    topic: str
    role: str


@dataclass(frozen=True)
class System:
    cpu_count: int
    load_avg: tuple[float, float, float] | None
    memory_total_bytes: int
    memory_used_bytes: int


@dataclass(frozen=True)
class SnapshotError:
    code: str
    message: str


