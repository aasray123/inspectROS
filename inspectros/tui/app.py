"""Full Textual dashboard for inspectROS."""

from __future__ import annotations

import threading
import time
from typing import Any, ClassVar

from rich.text import Text
from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import DataTable, Footer, Header, Static

from ..bus import SnapshotBus
from ..model import Node, QoS, Snapshot, Topic
from ..sources.base import Source
from ..sources.fake import FakeSource

STALE_DATA_S = 5.0
STALLED_AFTER_S = 3.0


def fmt_bytes(value: int | None) -> str:
    if value is None:
        return "—"
    if value < 1024:
        return f"{value} B"
    if value < 1024**2:
        return f"{value / 1024:.1f} KiB"
    if value < 1024**3:
        return f"{value / 1024**2:.1f} MiB"
    return f"{value / 1024**3:.2f} GiB"


def fmt_bps(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{fmt_bytes(int(value))}/s"


def fmt_rate(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:.1f} Hz"


def fmt_cpu(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:.1f}%"


def fmt_qos(qos: QoS) -> str:
    reliability = {"reliable": "R", "best_effort": "BE"}.get(
        qos.reliability, "?"
    )
    durability = {"volatile": "V", "transient_local": "TL"}.get(
        qos.durability, "?"
    )
    history = {"keep_last": "KL", "keep_all": "KA"}.get(qos.history, "?")
    if qos.depth:
        history = f"{history}:{qos.depth}"
    return f"{reliability}/{durability}/{history}"


def fmt_measurement(value: str) -> str:
    return value.replace("_", " ")


class InspectrosApp(App[None]):
    """Node/topic tables, detail pane, topology, and stale/partial states."""

    TITLE = "inspectROS"
    CSS = """
    Screen {
        layout: vertical;
    }

    #banner {
        height: auto;
        padding: 0 1;
        background: $warning;
        color: $text;
        display: none;
    }

    #tables {
        height: 1fr;
    }

    #top {
        height: 3fr;
    }

    #bottom {
        height: 2fr;
    }

    DataTable {
        height: 1fr;
    }

    #nodes {
        width: 3fr;
    }

    #topics {
        width: 2fr;
    }

    #detail {
        width: 3fr;
        border: round $primary;
        padding: 0 1;
    }

    #topology {
        width: 2fr;
        border: round $secondary;
        padding: 0 1;
    }
    """

    BINDINGS: ClassVar[list[Binding]] = [
        Binding("q", "quit", "Quit"),
        Binding("f", "cycle_filter", "Filter"),
        Binding("s", "cycle_sort", "Sort"),
        Binding("r", "refresh", "Refresh"),
    ]

    def __init__(
        self,
        seed: int = 7,
        scenario: str = "demo",
        refresh: float = 1.0,
        source: Source | None = None,
    ) -> None:
        super().__init__()
        self.bus = SnapshotBus()
        self.source: Any = source or FakeSource(seed=seed, scenario=scenario)
        self.stop_event = threading.Event()
        self.refresh_interval = max(0.1, refresh)
        self.snapshot: Snapshot | None = None
        self.filter_mode = "all"
        self.sort_mode = "name"
        self.selected_node: str | None = None
        self.selected_topic: str | None = None
        self._thread: threading.Thread | None = None
        self._last_rx = 0.0

    # -- layout ------------------------------------------------------------

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield Static(id="banner")
        with Vertical(id="tables"):
            with Horizontal(id="top"):
                yield DataTable(id="nodes", zebra_stripes=True, cursor_type="row")
                yield DataTable(id="topics", zebra_stripes=True, cursor_type="row")
            with Horizontal(id="bottom"):
                with VerticalScroll(id="detail"):
                    yield Static(id="detail-content")
                with VerticalScroll(id="topology"):
                    yield Static(id="topology-content")
        yield Footer()

    def on_mount(self) -> None:
        nodes = self.query_one("#nodes", DataTable)
        nodes.add_columns("Node", "PID", "CPU", "RSS", "Thr", "Scope", "Stale")

        topics = self.query_one("#topics", DataTable)
        topics.add_columns("Topic", "QoS", "Rate", "Recv", "Msg", "Meas", "Stale")

        self._thread = threading.Thread(
            target=self.source.start,
            args=(self.bus, self.stop_event),
            daemon=True,
        )
        self._thread.start()
        self.set_interval(self.refresh_interval, self._consume)
        self.query_one("#nodes", DataTable).focus()
        self._update_layout()

    def on_resize(self, _event: Any) -> None:
        self._update_layout()

    def _update_layout(self) -> None:
        try:
            width = self.size.width
        except Exception:
            width = 120
        self.query_one("#topology").display = width >= 100

    # -- snapshot consumption ---------------------------------------------

    def _consume(self) -> None:
        now = time.monotonic()
        snapshot = self.bus.latest()
        if snapshot is not None:
            self.snapshot = snapshot
            self._last_rx = now
            self._populate()
            self._render_banner()
            self._render_detail()
            self._render_topology()
            self.sub_title = (
                f"{snapshot.source} · seq {snapshot.seq} · "
                f"filter={self.filter_mode} sort={self.sort_mode}"
            )
            return

        if self.snapshot is None:
            self._show_banner("CONNECTING", "waiting for the first snapshot")
        elif now - self._last_rx > STALLED_AFTER_S:
            self._show_banner(
                "STALLED",
                f"no snapshot for {now - self._last_rx:.1f}s",
            )

    def _show_banner(self, title: str, message: str) -> None:
        banner = self.query_one("#banner", Static)
        banner.display = True
        banner.update(
            Text.from_markup(f"[bold]{title}[/bold] · {message}")
        )

    def _render_banner(self) -> None:
        banner = self.query_one("#banner", Static)
        snapshot = self.snapshot
        if snapshot is None:
            self._show_banner("CONNECTING", "waiting for the first snapshot")
            return
        if not snapshot.partial and not snapshot.errors:
            banner.display = False
            return
        parts = []
        if snapshot.partial:
            parts.append("[bold]PARTIAL[/bold]")
        for error in snapshot.errors:
            parts.append(f"{error.code}: {error.message}")
        banner.display = True
        banner.update(Text.from_markup(" · ".join(parts)))

    # -- filtering and tables ---------------------------------------------

    def _filtered_nodes(self) -> list[Node]:
        if self.snapshot is None:
            return []
        nodes = list(self.snapshot.nodes)
        if self.filter_mode == "local":
            nodes = [node for node in nodes if node.is_local]
        elif self.filter_mode == "stale":
            nodes = [node for node in nodes if node.stale]
        if self.sort_mode == "metric":
            nodes.sort(
                key=lambda node: (
                    node.cpu_pct is None,
                    -(node.cpu_pct or 0.0),
                )
            )
        else:
            nodes.sort(key=lambda node: node.fqn)
        return nodes

    def _filtered_topics(self) -> list[Topic]:
        if self.snapshot is None:
            return []
        topics = list(self.snapshot.topics)
        if self.filter_mode == "stale":
            topics = [topic for topic in topics if topic.stale]
        elif self.filter_mode == "local":
            local_ids = {
                node.id for node in self.snapshot.nodes if node.is_local
            }
            topics = [
                topic
                for topic in topics
                if any(
                    edge.topic == topic.name and edge.node in local_ids
                    for edge in self.snapshot.edges
                )
            ]
        if self.sort_mode == "metric":
            topics.sort(
                key=lambda topic: (
                    topic.received_bps is None,
                    -(topic.received_bps or 0.0),
                )
            )
        else:
            topics.sort(key=lambda topic: topic.name)
        return topics

    def _populate(self) -> None:
        node_table = self.query_one("#nodes", DataTable)
        topic_table = self.query_one("#topics", DataTable)
        node_cursor = max(node_table.cursor_row, 0)
        topic_cursor = max(topic_table.cursor_row, 0)

        nodes = self._filtered_nodes()
        node_table.clear(columns=False)
        for node in nodes:
            node_table.add_row(
                node.fqn,
                str(node.pid) if node.pid is not None else "—",
                fmt_cpu(node.cpu_pct),
                fmt_bytes(node.rss_bytes),
                str(node.thread_count) if node.thread_count is not None else "—",
                "local" if node.is_local else "remote",
                "yes" if node.stale else "no",
                key=node.id,
            )

        topics = self._filtered_topics()
        topic_table.clear(columns=False)
        for topic in topics:
            topic_table.add_row(
                topic.name,
                fmt_qos(topic.qos),
                fmt_rate(topic.rate_hz),
                fmt_bps(topic.received_bps),
                fmt_bytes(topic.message_bytes),
                fmt_measurement(topic.measurement),
                "yes" if topic.stale else "no",
                key=topic.name,
            )

        if nodes:
            keys = [node.id for node in nodes]
            index = (
                keys.index(self.selected_node)
                if self.selected_node in keys
                else min(node_cursor, len(keys) - 1)
            )
            node_table.move_cursor(row=index, column=0, animate=False)
        else:
            self.selected_node = None

        if topics:
            keys = [topic.name for topic in topics]
            index = (
                keys.index(self.selected_topic)
                if self.selected_topic in keys
                else min(topic_cursor, len(keys) - 1)
            )
            topic_table.move_cursor(row=index, column=0, animate=False)
        else:
            self.selected_topic = None

        self._sync_selection(node_table, topic_table)

    def _sync_selection(
        self, node_table: DataTable, topic_table: DataTable
    ) -> None:
        if node_table.row_count:
            index = min(
                max(node_table.cursor_row, 0), node_table.row_count - 1
            )
            self.selected_node = str(
                node_table.ordered_rows[index].key.value
            )
        if topic_table.row_count:
            index = min(
                max(topic_table.cursor_row, 0), topic_table.row_count - 1
            )
            self.selected_topic = str(
                topic_table.ordered_rows[index].key.value
            )

    # -- detail and topology ----------------------------------------------

    def _render_detail(self) -> None:
        detail = self.query_one("#detail-content", Static)
        if self.snapshot is None:
            detail.update(Text.from_markup("[dim]Connecting…[/dim]"))
            return

        node_table = self.query_one("#nodes", DataTable)
        topic_table = self.query_one("#topics", DataTable)
        if node_table.has_focus or not topic_table.has_focus:
            node = (
                self.snapshot.node_by_id(self.selected_node)
                if self.selected_node
                else None
            )
            if node is not None:
                detail.update(Text.from_markup(self._node_detail(node)))
                return
        topic = (
            self.snapshot.topic_by_name(self.selected_topic)
            if self.selected_topic
            else None
        )
        if topic is not None:
            detail.update(Text.from_markup(self._topic_detail(topic)))
            return
        detail.update(Text.from_markup("[dim]No selection.[/dim]"))

    def _node_detail(self, node: Node) -> str:
        attribution = node.attribution
        edges = self.snapshot.edges_for(node_id=node.id) if self.snapshot else ()
        publishes = [edge.topic for edge in edges if edge.role == "publisher"]
        subscribes = [
            edge.topic for edge in edges if edge.role == "subscriber"
        ]
        stale = "[red]yes[/red]" if node.stale else "no"
        shared = "yes" if attribution.shared_process else "no"
        reason = attribution.reason or "—"
        pid_source = node.pid_source or "—"
        return "\n".join(
            [
                f"[bold]Node {node.fqn}[/bold]",
                f"id: {node.id}",
                f"pid: {node.pid if node.pid is not None else '—'} "
                f"({pid_source})",
                f"scope: {'local' if node.is_local else 'remote'}",
                f"attribution: {attribution.confidence} · "
                f"shared process: {shared}",
                f"reason: {reason}",
                f"cpu: {fmt_cpu(node.cpu_pct)} (one core)",
                f"rss: {fmt_bytes(node.rss_bytes)}",
                f"threads: {node.thread_count if node.thread_count is not None else '—'}",
                f"last seen: {node.last_seen_age_s:.1f}s",
                f"stale: {stale}",
                "",
                f"[bold]Publishes[/bold]: {', '.join(publishes) or '—'}",
                f"[bold]Subscribes[/bold]: {', '.join(subscribes) or '—'}",
            ]
        )

    def _topic_detail(self, topic: Topic) -> str:
        edges = (
            self.snapshot.edges_for(topic=topic.name) if self.snapshot else ()
        )
        publishers = [edge.node for edge in edges if edge.role == "publisher"]
        subscribers = [
            edge.node for edge in edges if edge.role == "subscriber"
        ]
        qos = topic.qos
        stale = "[red]yes[/red]" if topic.stale else "no"
        last_message = (
            f"{topic.last_message_age_s:.2f}s"
            if topic.last_message_age_s is not None
            else "—"
        )
        return "\n".join(
            [
                f"[bold]Topic {topic.name}[/bold]",
                f"type: {topic.type}",
                f"qos: {qos.reliability} · {qos.durability} · "
                f"history={qos.history} depth={qos.depth}",
                f"rate: {fmt_rate(topic.rate_hz)}",
                f"received: {fmt_bps(topic.received_bps)}",
                f"message: {fmt_bytes(topic.message_bytes)}",
                f"measurement: {fmt_measurement(topic.measurement)}",
                f"last message: {last_message}",
                f"last seen: {topic.last_seen_age_s:.1f}s",
                f"stale: {stale}",
                "",
                f"[bold]Publishers[/bold]: {', '.join(publishers) or '—'}",
                f"[bold]Subscribers[/bold]: {', '.join(subscribers) or '—'}",
            ]
        )

    def _render_topology(self) -> None:
        topology = self.query_one("#topology-content", Static)
        if self.snapshot is None:
            topology.update(Text.from_markup("[dim]No snapshot.[/dim]"))
            return
        lines = [
            "[bold]Topology[/bold]",
            "[dim]QoS: R=reliable BE=best_effort · V=volatile "
            "TL=transient_local · ?=unknown history[/dim]",
            "",
        ]
        if not self.snapshot.topics:
            lines.append("[dim]No topics.[/dim]")
        for topic in self.snapshot.topics:
            edges = self.snapshot.edges_for(topic=topic.name)
            publishers = [
                edge.node for edge in edges if edge.role == "publisher"
            ]
            subscribers = [
                edge.node for edge in edges if edge.role == "subscriber"
            ]
            stale = " [red](stale)[/red]" if topic.stale else ""
            lines.append(
                f"[bold]{topic.name}[/bold] [dim]{topic.type}[/dim]{stale}"
            )
            lines.append(
                f"  pub: {', '.join(publishers) or '(none)'}"
            )
            lines.append(
                f"  sub: {', '.join(subscribers) or '(none)'}"
            )
            lines.append("")
        topology.update(Text.from_markup("\n".join(lines)))

    # -- events and actions ------------------------------------------------

    @on(DataTable.RowHighlighted, "#nodes")
    def _node_highlighted(self, event: DataTable.RowHighlighted) -> None:
        self.selected_node = str(event.row_key.value)
        if self.query_one("#nodes", DataTable).has_focus:
            self.selected_topic = None
        self._render_detail()

    @on(DataTable.RowHighlighted, "#topics")
    def _topic_highlighted(self, event: DataTable.RowHighlighted) -> None:
        self.selected_topic = str(event.row_key.value)
        if self.query_one("#topics", DataTable).has_focus:
            self.selected_node = None
        self._render_detail()

    def action_cycle_filter(self) -> None:
        modes = ["all", "local", "stale"]
        self.filter_mode = modes[(modes.index(self.filter_mode) + 1) % len(modes)]
        self._populate()
        self._render_detail()
        if self.snapshot is not None:
            self.sub_title = (
                f"{self.snapshot.source} · seq {self.snapshot.seq} · "
                f"filter={self.filter_mode} sort={self.sort_mode}"
            )

    def action_cycle_sort(self) -> None:
        modes = ["name", "metric"]
        self.sort_mode = modes[(modes.index(self.sort_mode) + 1) % len(modes)]
        self._populate()
        self._render_detail()
        if self.snapshot is not None:
            self.sub_title = (
                f"{self.snapshot.source} · seq {self.snapshot.seq} · "
                f"filter={self.filter_mode} sort={self.sort_mode}"
            )

    def action_refresh(self) -> None:
        self._consume()

    def on_unmount(self) -> None:
        self.source.stop()
        self.stop_event.set()
        self.bus.close()
        if self._thread is not None:
            self._thread.join(timeout=2.0)


def run_tui(
    seed: int = 7,
    scenario: str = "demo",
    refresh: float = 1.0,
    source: Source | None = None,
) -> None:
    InspectrosApp(
        seed=seed, scenario=scenario, refresh=refresh, source=source
    ).run()
