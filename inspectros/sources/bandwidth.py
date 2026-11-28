"""Sliding-window math for raw topic bandwidth probes."""

from __future__ import annotations

MAX_MESSAGE_BYTES = 1_048_576
BUCKETS = 5
BUCKET_NS = 1_000_000_000


class RateWindow:
    """A 5-second ring of 1-second buckets.

    O(1) work per message, no per-message retention. ``rates`` returns
    ``(bytes_per_sec, messages_per_sec)`` or None when no message has ever
    been observed.
    """

    def __init__(self) -> None:
        self.epoch = [-1] * BUCKETS
        self.nbytes = [0] * BUCKETS
        self.nmsgs = [0] * BUCKETS
        self.first_ns: int | None = None
        self.last_ns = 0
        self.last_size = 0
        self.max_size = 0

    def add(self, ts_ns: int, size: int) -> None:
        if self.first_ns is None:
            self.first_ns = ts_ns
        self.last_ns = ts_ns
        self.last_size = size
        if size > self.max_size:
            self.max_size = size

        bucket = ts_ns // BUCKET_NS
        index = bucket % BUCKETS
        if self.epoch[index] != bucket:
            self.epoch[index] = bucket
            self.nbytes[index] = 0
            self.nmsgs[index] = 0
        self.nbytes[index] += size
        self.nmsgs[index] += 1

    def rates(self, now_ns: int) -> tuple[float, float] | None:
        if self.first_ns is None:
            return None

        now_bucket = now_ns // BUCKET_NS
        total_bytes = 0
        total_messages = 0
        for index in range(BUCKETS):
            epoch = self.epoch[index]
            if epoch < 0 or now_bucket - epoch > BUCKETS - 1:
                continue
            total_bytes += self.nbytes[index]
            total_messages += self.nmsgs[index]

        if now_bucket - self.first_ns // BUCKET_NS + 1 >= BUCKETS:
            span_s = float(BUCKETS)
        else:
            span_s = max((now_ns - self.first_ns) / 1e9, 0.25)

        return total_bytes / span_s, total_messages / span_s

    def last_message_age_s(self, now_ns: int) -> float | None:
        if self.last_ns == 0:
            return None
        return max(0.0, (now_ns - self.last_ns) / 1e9)
