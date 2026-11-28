"""Command-line entry points."""

from __future__ import annotations

import argparse
import os
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from . import __version__
from .config import (
    DEFAULT_REFRESH_S,
    DEFAULT_SCENARIO,
    DEFAULT_SEED,
    DEFAULT_TOPIC_LIMIT,
    SCENARIOS,
)
from .protocol import dumps
from .sources.fake import FakeSource
from .sources.ros import rclpy_available


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="inspectros",
        description="A lightweight ROS 2 observability dashboard",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    tui = sub.add_parser("tui", help="Run the terminal dashboard")
    tui.add_argument(
        "--fake", action="store_true", help="Use the deterministic fake source"
    )
    tui.add_argument(
        "--refresh",
        type=float,
        default=DEFAULT_REFRESH_S,
        help="Render refresh interval in seconds",
    )
    tui.add_argument(
        "--seed", type=int, default=DEFAULT_SEED, help="Fake source seed"
    )
    tui.add_argument(
        "--scenario",
        choices=SCENARIOS,
        default=DEFAULT_SCENARIO,
        help="Fake source scenario",
    )
    tui.add_argument(
        "--topic-limit",
        type=int,
        default=DEFAULT_TOPIC_LIMIT,
        help="Bandwidth probe topic limit (real source)",
    )

    snapshot = sub.add_parser("snapshot", help="Print one JSON snapshot")
    snapshot.add_argument(
        "--fake", action="store_true", help="Use the deterministic fake source"
    )
    snapshot.add_argument(
        "--compact", action="store_true", help="Emit one-line JSON"
    )
    snapshot.add_argument(
        "--seed", type=int, default=DEFAULT_SEED, help="Fake source seed"
    )
    snapshot.add_argument(
        "--scenario",
        choices=SCENARIOS,
        default=DEFAULT_SCENARIO,
        help="Fake source scenario",
    )
    snapshot.add_argument(
        "--topic-limit",
        type=int,
        default=DEFAULT_TOPIC_LIMIT,
        help="Bandwidth probe topic limit (real source)",
    )

    sub.add_parser("doctor", help="Check the environment")
    return parser


def _rclpy_missing() -> int:
    print(
        "rclpy is not available. Use --fake for now, or run inside the ROS "
        "container.",
        file=sys.stderr,
    )
    return 2


def _cmd_tui(args: argparse.Namespace) -> int:
    try:
        from .tui.app import run_tui
    except ImportError:
        print(
            "Textual is not installed. Install the package with "
            "`pip install -e '.[dev]'`.",
            file=sys.stderr,
        )
        return 2

    if args.fake:
        run_tui(
            seed=args.seed,
            scenario=args.scenario,
            refresh=args.refresh,
        )
        return 0

    if not rclpy_available():
        return _rclpy_missing()

    from .sources.ros import RosSource

    run_tui(
        refresh=args.refresh,
        source=RosSource(topic_limit=args.topic_limit),
    )
    return 0


def _cmd_snapshot(args: argparse.Namespace) -> int:
    if args.fake:
        source = FakeSource(seed=args.seed, scenario=args.scenario)
    else:
        if not rclpy_available():
            return _rclpy_missing()
        from .sources.ros import RosSource

        source = RosSource(topic_limit=args.topic_limit)

    print(dumps(source.snapshot(), compact=args.compact))
    return 0


def _package_version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "missing"


def _cmd_doctor(_args: argparse.Namespace) -> int:
    in_container = (
        Path("/run/.containerenv").exists() or Path("/.dockerenv").exists()
    )
    ros_available = rclpy_available()

    print("inspectROS doctor")
    print(f"python: {sys.version.split()[0]}")
    print(f"textual: {_package_version('textual')}")
    print(f"psutil: {_package_version('psutil')}")
    print(f"rclpy: {'found' if ros_available else 'not found'}")
    print(f"ROS_DISTRO: {os.environ.get('ROS_DISTRO', '(unset)')}")
    print(f"ROS_DOMAIN_ID: {os.environ.get('ROS_DOMAIN_ID', '(unset)')}")
    print(
        "RMW_IMPLEMENTATION: "
        f"{os.environ.get('RMW_IMPLEMENTATION', '(unset)')}"
    )
    print(f"container: {'yes' if in_container else 'no'}")
    print("fake source: available")
    print(f"ros source: {'available' if ros_available else 'unavailable'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)

    if args.command == "tui":
        return _cmd_tui(args)
    if args.command == "snapshot":
        return _cmd_snapshot(args)
    if args.command == "doctor":
        return _cmd_doctor(args)

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
