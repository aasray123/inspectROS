"""A one-slot, drop-oldest handoff between the collector and the UI."""

from __future__ import annotations

import queue

from .model import Snapshot


class SnapshotBus:
    """Thread-safe latest-snapshot bus.

    The queue is deliberately tiny. A dashboard should show the freshest
    snapshot, not a backlog, so a full queue drops the oldest item before
    inserting the new one.
    """

    def __init__(self, maxsize: int = 1) -> None:
        if maxsize < 1:
            raise ValueError("maxsize must be at least 1")
        self._queue: queue.Queue[Snapshot] = queue.Queue(maxsize=maxsize)
        self._closed = False

    def publish(self, snapshot: Snapshot) -> bool:
        """Publish a snapshot. Returns False when the bus is closed."""
        if self._closed:
            return False
        try:
            self._queue.put_nowait(snapshot)
            return True
        except queue.Full:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                pass
            try:
                self._queue.put_nowait(snapshot)
                return True
            except queue.Full:
                return False

    def latest(self) -> Snapshot | None:
        """Return and remove the newest snapshot, or None when empty."""
        try:
            return self._queue.get_nowait()
        except queue.Empty:
            return None

    def close(self) -> None:
        self._closed = True

    @property
    def closed(self) -> bool:
        return self._closed

    def qsize(self) -> int:
        return self._queue.qsize()
