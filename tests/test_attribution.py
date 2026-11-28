from __future__ import annotations

from inspectros.sources.ros import decode_pid16, name_score


def test_decode_pid16() -> None:
    prefix = bytes([0x01, 0x0F, 0x00, 0x00, 0x34, 0x12, 0, 0, 0, 0, 0, 0])
    assert decode_pid16(prefix) == 0x1234


def test_name_score_prefers_explicit_node_argument() -> None:
    assert (
        name_score(
            ["node", "--ros-args", "-r", "__node:=camera"],
            "/camera",
        )
        >= 4
    )


def test_name_score_uses_executable_basename() -> None:
    assert (
        name_score(
            ["/opt/ros/jazzy/lib/demo_nodes_cpp/talker"],
            "/talker",
        )
        >= 3
    )


def test_name_score_is_zero_for_generic_python_spawn() -> None:
    assert name_score(["python3", "-c", "spawn_main"], "/camera") == 0
