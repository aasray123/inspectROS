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


@dataclass(frozen=True)
class Snapshot:
    v: int
    seq: int
    ts: float
    source: str
    host: str
    domain: int | None
    rmw: str | None
    partial: bool
    errors: tuple[SnapshotError, ...]
    nodes: tuple[Node, ...]
    topics: tuple[Topic, ...]
    edges: tuple[Edge, ...]
    system: System

    def node_by_id(self, node_id: str) -> Node | None:
        return next((node for node in self.nodes if node.id == node_id), None)

    def topic_by_name(self, name: str) -> Topic | None:
        return next((topic for topic in self.topics if topic.name == name), None)

    def edges_for(
        self, *, node_id: str | None = None, topic: str | None = None
    ) -> tuple[Edge, ...]:
        edges = self.edges
        if node_id is not None:
            edges = tuple(edge for edge in edges if edge.node == node_id)
        if topic is not None:
            edges = tuple(edge for edge in edges if edge.topic == topic)
        return edges
