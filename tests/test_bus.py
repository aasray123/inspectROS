from __future__ import annotations

import pytest

from inspectros.bus import SnapshotBus
from inspectros.sources.fake import FakeSource


def test_latest_returns_newest_and_drops_oldest() -> None:
    source = FakeSource(seed=7)
    first, second, third = (
        source.snapshot(),
        source.snapshot(),
        source.snapshot(),
    )
    bus = SnapshotBus(maxsize=1)
    assert bus.publish(first)
    assert bus.publish(second)
    assert bus.publish(third)
    assert bus.qsize() == 1
    assert bus.latest() == third
    assert bus.latest() is None


def test_close_prevents_publish() -> None:
    bus = SnapshotBus()
    bus.close()
    assert not bus.publish(FakeSource().snapshot())
    assert bus.latest() is None


def test_rejects_bad_maxsize() -> None:
    with pytest.raises(ValueError):
        SnapshotBus(0)
