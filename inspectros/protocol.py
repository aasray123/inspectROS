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

