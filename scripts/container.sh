#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE="${INSPECTROS_IMAGE:-inspectros-ros:jazzy}"
CONTAINER="${INSPECTROS_CONTAINER:-inspectros}"
DOMAIN="${ROS_DOMAIN_ID:-42}"
ROS_SETUP="source /opt/ros/jazzy/setup.bash"

usage() {
  cat <<'EOF'
Usage: scripts/container.sh <command>

Commands:
  build   Build the ROS 2 Jazzy image
  start   Start the long-lived container and create /opt/venv
  smoke   Start talker/listener and print nodes/topics
  shell   Open a shell inside the container
  exec    Run a command inside the container (after --)
  stop    Stop the container
  rm      Remove the container

Environment overrides:
  INSPECTROS_IMAGE, INSPECTROS_CONTAINER, ROS_DOMAIN_ID
EOF
}

require_podman() {
  if ! command -v podman >/dev/null 2>&1; then
    echo "podman is not installed. On CachyOS: sudo pacman -Syu --needed podman" >&2
    exit 1
  fi
}

cmd_build() {
  require_podman
  podman build -t "$IMAGE" "$ROOT/containers/ros-jazzy"
}

cmd_start() {
  require_podman
  if podman container exists "$CONTAINER"; then
    podman start "$CONTAINER" >/dev/null
  else
    podman run -d --init --name "$CONTAINER" \
      --shm-size=512m \
      -e ROS_DOMAIN_ID="$DOMAIN" \
      -v "$ROOT:/workspace" \
      -w /workspace \
      "$IMAGE" sleep infinity >/dev/null
  fi

  # Keep the venv outside the bind mount so host Python never sees it.
  podman exec "$CONTAINER" bash -lc '
    set -e
    if [ ! -x /opt/venv/bin/python ]; then
      python3 -m venv --system-site-packages /opt/venv
      /opt/venv/bin/pip install --upgrade pip
    fi
  '
  echo "container $CONTAINER is running"
}

cmd_smoke() {
  cmd_start
  echo "starting demo talker/listener for 12 seconds..."
  podman exec -d "$CONTAINER" bash -lc \
    "$ROS_SETUP; exec timeout 12 ros2 run demo_nodes_cpp talker"
  podman exec -d "$CONTAINER" bash -lc \
    "$ROS_SETUP; exec timeout 12 ros2 run demo_nodes_cpp listener"
  sleep 3
  podman exec -it "$CONTAINER" bash -lc \
    "$ROS_SETUP; echo '--- nodes ---'; ros2 node list; echo '--- topics ---'; ros2 topic list"
}

cmd_shell() {
  podman exec -it "$CONTAINER" bash -lc "$ROS_SETUP; exec bash"
}

cmd_exec() {
  podman exec -it -e TERM="${TERM:-xterm-256color}" "$CONTAINER" \
    bash -lc "$ROS_SETUP; cd /workspace; $*"
}

cmd_stop() {
  podman stop "$CONTAINER" >/dev/null 2>&1 || true
}

cmd_rm() {
  podman rm -f "$CONTAINER" >/dev/null 2>&1 || true
}

case "${1:-}" in
  build) cmd_build ;;
  start) cmd_start ;;
  smoke) cmd_smoke ;;
  shell) cmd_shell ;;
  exec) shift; cmd_exec "$@" ;;
  stop) cmd_stop ;;
  rm) cmd_rm ;;
  *) usage; exit 1 ;;
esac
