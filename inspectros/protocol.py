"""Serialization and validation for the v1 snapshot protocol."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from .model import (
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

MEASUREMENTS = {"measured", "no_data", "not_measured", "oversized"}
ROLES = {"publisher", "subscriber"}
SOURCES = {"ros", "fake"}


class ProtocolError(ValueError):
    """Raised when a snapshot does not match the v1 protocol."""


def _require(data: Mapping[str, Any], key: str, ctx: str) -> Any:
    if key not in data:
        raise ProtocolError(f"{ctx}: missing required field {key!r}")
    return data[key]


def _mapping(value: Any, ctx: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ProtocolError(f"{ctx}: expected object, got {type(value).__name__}")
    return value


def _sequence(value: Any, ctx: str) -> tuple[Any, ...]:
    if not isinstance(value, (list, tuple)):
        raise ProtocolError(f"{ctx}: expected array, got {type(value).__name__}")
    return tuple(value)


def _int(value: Any, ctx: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ProtocolError(f"{ctx}: expected integer, got {type(value).__name__}")
    return value


def _float(value: Any, ctx: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ProtocolError(f"{ctx}: expected number, got {type(value).__name__}")
    return float(value)


def _str(value: Any, ctx: str) -> str:
    if not isinstance(value, str):
        raise ProtocolError(f"{ctx}: expected string, got {type(value).__name__}")
    return value


def _bool(value: Any, ctx: str) -> bool:
    if not isinstance(value, bool):
        raise ProtocolError(f"{ctx}: expected boolean, got {type(value).__name__}")
    return value


def _opt_int(value: Any, ctx: str) -> int | None:
    return None if value is None else _int(value, ctx)


def _opt_float(value: Any, ctx: str) -> float | None:
    return None if value is None else _float(value, ctx)


def _opt_str(value: Any, ctx: str) -> str | None:
    return None if value is None else _str(value, ctx)


def _attribution_from_dict(data: Any, ctx: str) -> Attribution:
    data = _mapping(data, ctx)
    return Attribution(
        confidence=_str(_require(data, "confidence", ctx), f"{ctx}.confidence"),
        shared_process=_bool(
            _require(data, "shared_process", ctx), f"{ctx}.shared_process"
        ),
        reason=_opt_str(data.get("reason"), f"{ctx}.reason"),
    )


def _node_from_dict(data: Any, index: int) -> Node:
    ctx = f"nodes[{index}]"
    data = _mapping(data, ctx)
    return Node(
        id=_str(_require(data, "id", ctx), f"{ctx}.id"),
        fqn=_str(_require(data, "fqn", ctx), f"{ctx}.fqn"),
        name=_str(_require(data, "name", ctx), f"{ctx}.name"),
        namespace=_str(_require(data, "namespace", ctx), f"{ctx}.namespace"),
        pid=_opt_int(data.get("pid"), f"{ctx}.pid"),
        pid_source=_opt_str(data.get("pid_source"), f"{ctx}.pid_source"),
        is_local=_bool(_require(data, "is_local", ctx), f"{ctx}.is_local"),
        attribution=_attribution_from_dict(
            _require(data, "attribution", ctx), f"{ctx}.attribution"
        ),
        cpu_pct=_opt_float(data.get("cpu_pct"), f"{ctx}.cpu_pct"),
        rss_bytes=_opt_int(data.get("rss_bytes"), f"{ctx}.rss_bytes"),
        thread_count=_opt_int(data.get("thread_count"), f"{ctx}.thread_count"),
        last_seen_age_s=_float(
            _require(data, "last_seen_age_s", ctx), f"{ctx}.last_seen_age_s"
        ),
        stale=_bool(_require(data, "stale", ctx), f"{ctx}.stale"),
    )


def _qos_from_dict(data: Any, ctx: str) -> QoS:
    data = _mapping(data, ctx)
    return QoS(
        reliability=_str(
            _require(data, "reliability", ctx), f"{ctx}.reliability"
        ),
        durability=_str(_require(data, "durability", ctx), f"{ctx}.durability"),
        history=_str(_require(data, "history", ctx), f"{ctx}.history"),
        depth=_int(_require(data, "depth", ctx), f"{ctx}.depth"),
        deadline_s=_opt_float(data.get("deadline_s"), f"{ctx}.deadline_s"),
        lifespan_s=_opt_float(data.get("lifespan_s"), f"{ctx}.lifespan_s"),
        liveliness=_opt_str(data.get("liveliness"), f"{ctx}.liveliness"),
        lease_duration_s=_opt_float(
            data.get("lease_duration_s"), f"{ctx}.lease_duration_s"
        ),
    )


def _topic_from_dict(data: Any, index: int) -> Topic:
    ctx = f"topics[{index}]"
    data = _mapping(data, ctx)
    measurement = _str(
        _require(data, "measurement", ctx), f"{ctx}.measurement"
    )
    if measurement not in MEASUREMENTS:
        raise ProtocolError(
            f"{ctx}.measurement: expected one of {sorted(MEASUREMENTS)}, got {measurement!r}"
        )
    return Topic(
        name=_str(_require(data, "name", ctx), f"{ctx}.name"),
        type=_str(_require(data, "type", ctx), f"{ctx}.type"),
        qos=_qos_from_dict(_require(data, "qos", ctx), f"{ctx}.qos"),
        rate_hz=_opt_float(data.get("rate_hz"), f"{ctx}.rate_hz"),
        received_bps=_opt_float(
            data.get("received_bps"), f"{ctx}.received_bps"
        ),
        message_bytes=_opt_int(data.get("message_bytes"), f"{ctx}.message_bytes"),
        measurement=measurement,
        last_message_age_s=_opt_float(
            data.get("last_message_age_s"), f"{ctx}.last_message_age_s"
        ),
        last_seen_age_s=_float(
            _require(data, "last_seen_age_s", ctx), f"{ctx}.last_seen_age_s"
        ),
        stale=_bool(_require(data, "stale", ctx), f"{ctx}.stale"),
    )


def _edge_from_dict(data: Any, index: int) -> Edge:
    ctx = f"edges[{index}]"
    data = _mapping(data, ctx)
    role = _str(_require(data, "role", ctx), f"{ctx}.role")
    if role not in ROLES:
        raise ProtocolError(
            f"{ctx}.role: expected one of {sorted(ROLES)}, got {role!r}"
        )
    return Edge(
        node=_str(_require(data, "node", ctx), f"{ctx}.node"),
        topic=_str(_require(data, "topic", ctx), f"{ctx}.topic"),
        role=role,
    )


def _error_from_dict(data: Any, index: int) -> SnapshotError:
    ctx = f"errors[{index}]"
    data = _mapping(data, ctx)
    return SnapshotError(
        code=_str(_require(data, "code", ctx), f"{ctx}.code"),
        message=_str(_require(data, "message", ctx), f"{ctx}.message"),
    )


def _system_from_dict(data: Any) -> System:
    ctx = "system"
    data = _mapping(data, ctx)
    raw_load = data.get("load_avg")
    if raw_load is None:
        load_avg = None
    else:
        values = _sequence(raw_load, f"{ctx}.load_avg")
        if len(values) != 3:
            raise ProtocolError(f"{ctx}.load_avg: expected 3 values")
        load_avg = tuple(
            _float(value, f"{ctx}.load_avg[{index}]")
            for index, value in enumerate(values)
        )
    return System(
        cpu_count=_int(_require(data, "cpu_count", ctx), f"{ctx}.cpu_count"),
        load_avg=load_avg,  # pyright: ignore[reportArgumentType]
        memory_total_bytes=_int(
            _require(data, "memory_total_bytes", ctx),
            f"{ctx}.memory_total_bytes",
        ),
        memory_used_bytes=_int(
            _require(data, "memory_used_bytes", ctx),
            f"{ctx}.memory_used_bytes",
        ),
    )


def snapshot_from_dict(data: Mapping[str, Any]) -> Snapshot:
    data = _mapping(data, "snapshot")
    version = data.get("v")
    if isinstance(version, bool) or version != SCHEMA_VERSION:
        raise ProtocolError(
            f"unsupported snapshot version {version!r}; expected {SCHEMA_VERSION}"
        )

    source = _str(_require(data, "source", "snapshot"), "snapshot.source")
    if source not in SOURCES:
        raise ProtocolError(
            f"snapshot.source: expected one of {sorted(SOURCES)}, got {source!r}"
        )

    return Snapshot(
        v=version,
        seq=_int(_require(data, "seq", "snapshot"), "snapshot.seq"),
        ts=_float(_require(data, "ts", "snapshot"), "snapshot.ts"),
        source=source,
        host=_str(_require(data, "host", "snapshot"), "snapshot.host"),
        domain=_opt_int(data.get("domain"), "snapshot.domain"),
        rmw=_opt_str(data.get("rmw"), "snapshot.rmw"),
        partial=_bool(data.get("partial", False), "snapshot.partial"),
        errors=tuple(
            _error_from_dict(item, index)
            for index, item in enumerate(
                _sequence(data.get("errors", []), "snapshot.errors")
            )
        ),
        nodes=tuple(
            _node_from_dict(item, index)
            for index, item in enumerate(
                _sequence(_require(data, "nodes", "snapshot"), "snapshot.nodes")
            )
        ),
        topics=tuple(
            _topic_from_dict(item, index)
            for index, item in enumerate(
                _sequence(
                    _require(data, "topics", "snapshot"), "snapshot.topics"
                )
            )
        ),
        edges=tuple(
            _edge_from_dict(item, index)
            for index, item in enumerate(
                _sequence(_require(data, "edges", "snapshot"), "snapshot.edges")
            )
        ),
        system=_system_from_dict(_require(data, "system", "snapshot")),
    )


def _attribution_to_dict(attribution: Attribution) -> dict[str, Any]:
    return {
        "confidence": attribution.confidence,
        "shared_process": attribution.shared_process,
        "reason": attribution.reason,
    }


def _node_to_dict(node: Node) -> dict[str, Any]:
    return {
        "id": node.id,
        "fqn": node.fqn,
        "name": node.name,
        "namespace": node.namespace,
        "pid": node.pid,
        "pid_source": node.pid_source,
        "is_local": node.is_local,
        "attribution": _attribution_to_dict(node.attribution),
        "cpu_pct": node.cpu_pct,
        "rss_bytes": node.rss_bytes,
        "thread_count": node.thread_count,
        "last_seen_age_s": node.last_seen_age_s,
        "stale": node.stale,
    }


def _qos_to_dict(qos: QoS) -> dict[str, Any]:
    return {
        "reliability": qos.reliability,
        "durability": qos.durability,
        "history": qos.history,
        "depth": qos.depth,
        "deadline_s": qos.deadline_s,
        "lifespan_s": qos.lifespan_s,
        "liveliness": qos.liveliness,
        "lease_duration_s": qos.lease_duration_s,
    }


def _topic_to_dict(topic: Topic) -> dict[str, Any]:
    return {
        "name": topic.name,
        "type": topic.type,
        "qos": _qos_to_dict(topic.qos),
        "rate_hz": topic.rate_hz,
        "received_bps": topic.received_bps,
        "message_bytes": topic.message_bytes,
        "measurement": topic.measurement,
        "last_message_age_s": topic.last_message_age_s,
        "last_seen_age_s": topic.last_seen_age_s,
        "stale": topic.stale,
    }


def _edge_to_dict(edge: Edge) -> dict[str, Any]:
    return {"node": edge.node, "topic": edge.topic, "role": edge.role}


def _system_to_dict(system: System) -> dict[str, Any]:
    return {
        "cpu_count": system.cpu_count,
        "load_avg": list(system.load_avg) if system.load_avg is not None else None,
        "memory_total_bytes": system.memory_total_bytes,
        "memory_used_bytes": system.memory_used_bytes,
    }


def _error_to_dict(error: SnapshotError) -> dict[str, Any]:
    return {"code": error.code, "message": error.message}


def snapshot_to_dict(snapshot: Snapshot) -> dict[str, Any]:
    return {
        "v": snapshot.v,
        "seq": snapshot.seq,
        "ts": snapshot.ts,
        "source": snapshot.source,
        "host": snapshot.host,
        "domain": snapshot.domain,
        "rmw": snapshot.rmw,
        "partial": snapshot.partial,
        "errors": [_error_to_dict(error) for error in snapshot.errors],
        "nodes": [_node_to_dict(node) for node in snapshot.nodes],
        "topics": [_topic_to_dict(topic) for topic in snapshot.topics],
        "edges": [_edge_to_dict(edge) for edge in snapshot.edges],
        "system": _system_to_dict(snapshot.system),
    }


def dumps(snapshot: Snapshot, *, compact: bool = False) -> str:
    if compact:
        return json.dumps(
            snapshot_to_dict(snapshot), separators=(",", ":"), ensure_ascii=False
        )
    return json.dumps(snapshot_to_dict(snapshot), indent=2, ensure_ascii=False)


def loads(text: str) -> Snapshot:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ProtocolError(f"invalid JSON: {exc}") from exc
    return snapshot_from_dict(data)
