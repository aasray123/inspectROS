#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PIDFILE="${INSPECTROS_DEMO_PID:-/tmp/inspectros-demo.pid}"
LOGFILE="${INSPECTROS_DEMO_LOG:-/tmp/inspectros-demo.log}"

require_ros() {
  if ! command -v ros2 >/dev/null 2>&1; then
    echo "ros2 is not on PATH. Run inside the ROS container with /opt/ros/jazzy/setup.bash sourced." >&2
    exit 1
  fi
}

start() {
  require_ros
  if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
    echo "demo graph already running (pid $(cat "$PIDFILE"))"
    return 0
  fi

  nohup python3 "$ROOT/scripts/demo_graph.py" >"$LOGFILE" 2>&1 &
  echo $! >"$PIDFILE"
  sleep 2

  if kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
    echo "demo graph started (pid $(cat "$PIDFILE")); log: $LOGFILE"
  else
    echo "demo graph failed to start; see $LOGFILE" >&2
    rm -f "$PIDFILE"
    return 1
  fi
}

stop() {
  if [ ! -f "$PIDFILE" ]; then
    echo "demo graph is not running"
    return 0
  fi

  pid="$(cat "$PIDFILE")"
  if kill -0 "$pid" 2>/dev/null; then
    kill -TERM "$pid"
    for _ in $(seq 1 80); do
      if ! kill -0 "$pid" 2>/dev/null; then break; fi
      sleep 0.2
    done
    if kill -0 "$pid" 2>/dev/null; then
      kill -KILL "$pid"
    fi
  fi

  rm -f "$PIDFILE"
  echo "demo graph stopped"
}

status() {
  if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
    echo "demo graph running (pid $(cat "$PIDFILE"))"
  else
    echo "demo graph not running"
  fi
}

logs() {
  tail -n "${1:-40}" "$LOGFILE"
}

case "${1:-}" in
  start) start ;;
  stop) stop ;;
  restart) stop; start ;;
  status) status ;;
  logs) shift; logs "${1:-40}" ;;
  *)
    echo "Usage: scripts/demo.sh {start|stop|restart|status|logs [lines]}" >&2
    exit 1
    ;;
esac
