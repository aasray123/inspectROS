from __future__ import annotations

import pytest

from inspectros.protocol import (
    ProtocolError,
    dumps,
    loads,
    snapshot_from_dict,
    snapshot_to_dict,
)
from inspectros.sources.fake import FakeSource


def test_round_trip() -> None:
    snapshot = FakeSource(seed=7).snapshot()
    data = snapshot_to_dict(snapshot)
    assert data["v"] == 1
    assert snapshot_from_dict(data) == snapshot


def test_json_round_trip() -> None:
    snapshot = FakeSource(seed=7, scenario="edge").snapshot()
    assert loads(dumps(snapshot)) == snapshot


def test_compact_json() -> None:
    snapshot = FakeSource().snapshot()
    text = dumps(snapshot, compact=True)
    assert "\n" not in text


def test_rejects_unknown_version() -> None:
    data = snapshot_to_dict(FakeSource().snapshot())
    data["v"] = 2
    with pytest.raises(ProtocolError):
        snapshot_from_dict(data)


def test_rejects_missing_nodes() -> None:
    data = snapshot_to_dict(FakeSource().snapshot())
    del data["nodes"]
    with pytest.raises(ProtocolError):
        snapshot_from_dict(data)


def test_ignores_unknown_fields() -> None:
    data = snapshot_to_dict(FakeSource().snapshot())
    data["future"] = True
    data["nodes"][0]["future"] = 1
    snapshot = snapshot_from_dict(data)
    assert snapshot.v == 1
