from __future__ import annotations

from inspectros.sources.fake import FakeSource


def test_deterministic() -> None:
    left = FakeSource(seed=7)
    right = FakeSource(seed=7)
    assert left.snapshot() == right.snapshot()
    assert left.snapshot() == right.snapshot()


def test_demo_shape() -> None:
    snapshot = FakeSource(scenario="demo").snapshot()
    assert snapshot.source == "fake"
    assert len(snapshot.nodes) == 6
    assert len(snapshot.topics) == 4
    assert len(snapshot.edges) == 7
    assert not snapshot.partial


def test_edge_shape() -> None:
    snapshot = FakeSource(scenario="edge").snapshot()
    assert snapshot.partial
    assert snapshot.errors[0].code == "probe_limit"
    assert any(node.stale for node in snapshot.nodes)
    assert any(topic.stale for topic in snapshot.topics)
    assert any(topic.measurement == "oversized" for topic in snapshot.topics)
    assert any(node.attribution.shared_process for node in snapshot.nodes)
    assert any(not node.is_local for node in snapshot.nodes)
