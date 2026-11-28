from __future__ import annotations

from inspectros.sources.bandwidth import BUCKET_NS, RateWindow


def test_empty_window_returns_none() -> None:
    assert RateWindow().rates(0) is None


def test_rates_and_idle_rolloff() -> None:
    window = RateWindow()
    base = 1_000 * BUCKET_NS
    for index in range(10):
        window.add(base + index * 100_000_000, 100)

    rates = window.rates(base + BUCKET_NS)
    assert rates is not None
    bytes_per_sec, messages_per_sec = rates
    assert bytes_per_sec > 0
    assert messages_per_sec > 0

    idle = window.rates(base + 6 * BUCKET_NS)
    assert idle == (0.0, 0.0)


def test_last_message_age_and_max_size() -> None:
    window = RateWindow()
    base = 5_000 * BUCKET_NS
    window.add(base, 24)
    window.add(base + BUCKET_NS, 2_000_000)
    assert window.max_size == 2_000_000
    assert window.last_size == 2_000_000
    assert window.last_message_age_s(base + BUCKET_NS) == 0.0
    assert window.last_message_age_s(base + 3 * BUCKET_NS) == 2.0
