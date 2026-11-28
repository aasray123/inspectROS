"""Source protocol shared by fake and real collectors."""

from __future__ import annotations

import threading
from typing import Protocol

from ..bus import SnapshotBus
from ..model import Snapshot


class Source(Protocol):
    """A snapshot producer that can be driven from a background thread."""

    name: str

    def snapshot(self) -> Snapshot:  # pyright: ignore[reportReturnType]
        """Produce one snapshot synchronously."""

    def start(self, bus: SnapshotBus, stop_event: threading.Event) -> None:
        """Publish snapshots until the stop event is set."""

    def stop(self) -> None:
        """Release source-specific resources."""
