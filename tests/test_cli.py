from __future__ import annotations

import json

from inspectros.cli import main


def test_snapshot_fake(capsys) -> None:
    assert main(["snapshot", "--fake", "--compact"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["v"] == 1
    assert data["source"] == "fake"
    assert data["nodes"]


def test_snapshot_requires_fake(capsys) -> None:
    assert main(["snapshot"]) == 2
    assert "Use --fake" in capsys.readouterr().err


def test_doctor(capsys) -> None:
    assert main(["doctor"]) == 0
    out = capsys.readouterr().out
    assert "python:" in out
    assert "fake source: available" in out
