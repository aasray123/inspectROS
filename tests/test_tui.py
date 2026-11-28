from __future__ import annotations

import pytest
from textual.widgets import DataTable, Static

from inspectros.sources.fake import FakeSource
from inspectros.tui.app import InspectrosApp


@pytest.mark.asyncio
async def test_tui_populates_tables_and_detail() -> None:
    app = InspectrosApp(source=FakeSource(seed=7), refresh=0.05)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause(0.2)
        nodes = app.query_one("#nodes", DataTable)
        topics = app.query_one("#topics", DataTable)
        assert nodes.row_count == 6
        assert topics.row_count == 4

        first_topic = topics.get_row_at(0)
        assert any("/" in str(cell) for cell in first_topic)

        detail = app.query_one("#detail-content", Static)
        assert "Node" in str(detail.render())


@pytest.mark.asyncio
async def test_tui_partial_banner_and_stale_filter() -> None:
    app = InspectrosApp(
        source=FakeSource(scenario="edge"), refresh=0.05
    )
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause(0.2)
        banner = app.query_one("#banner", Static)
        assert banner.display

        nodes = app.query_one("#nodes", DataTable)
        assert nodes.row_count == 8

        await pilot.press("f", "f")
        await pilot.pause()
        assert app.filter_mode == "stale"
        assert nodes.row_count == 1
