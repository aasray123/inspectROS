from __future__ import annotations

import subprocess
import time

import pytest

pytest.importorskip("rclpy")

from textual.widgets import DataTable  # noqa: E402

from inspectros.sources.ros import RosSource  # noqa: E402
from inspectros.tui.app import InspectrosApp  # noqa: E402


@pytest.mark.ros
@pytest.mark.asyncio
async def test_tui_with_real_source_and_demo_graph() -> None:
    root = "/workspace"
    subprocess.run(
        ["scripts/demo.sh", "stop"],
        cwd=root,
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    subprocess.run(
        ["scripts/demo.sh", "start"],
        cwd=root,
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        time.sleep(3.0)
        app = InspectrosApp(source=RosSource(warmup_s=2.0), refresh=0.2)
        async with app.run_test(size=(120, 40)) as pilot:
            nodes = app.query_one("#nodes", DataTable)
            topics = app.query_one("#topics", DataTable)
            for _ in range(40):
                await pilot.pause(0.2)
                if nodes.row_count >= 6 and topics.row_count >= 4:
                    break
            assert nodes.row_count == 6
            assert topics.row_count == 4
    finally:
        subprocess.run(
            ["scripts/demo.sh", "stop"],
            cwd=root,
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
