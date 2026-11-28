# inspectROS

A lightweight ROS 2 observability dashboard for the terminal: live node/topic
topology, per-node CPU and memory, and received topic throughput without
opening RViz.

![inspectROS TUI](docs/tui.svg)

`inspectROS` is a shared collector core with a Textual TUI. It ships with a
deterministic fake source for development on a machine without ROS, and a real
`rclpy` collector for a ROS 2 Jazzy graph in a container.

> Status: vertical slice complete. The collector, fake source, TUI, demo graph,
> and tests are in place. The web UI is deliberately deferred.

## What you get

- **Node table** — fully qualified name, PID, CPU, RSS, threads, local/remote,
  stale state.
- **Topic table** — name, compact QoS, message rate, received payload
  throughput, message size, measurement status, stale state.
- **Detail pane** — attribution confidence, shared-process flag, reason, full
  QoS, and publisher/subscriber edges.
- **Topology pane** — topic-centric publisher/subscriber adjacency.
- **Real collector** — `rclpy` graph discovery, Fast DDS GUID → PID
  attribution, `psutil` process stats, and capped raw-subscription bandwidth
  probes.
- **Fake source** — deterministic `demo` and `edge` scenarios with no ROS
  dependency.
- **Versioned snapshots** — one v1 JSON contract shared by the TUI, the CLI,
  and the future web bridge.

## Quickstart — no ROS required

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'

inspectros tui --fake
inspectros snapshot --fake --compact
inspectros doctor
```

The fake `edge` scenario exercises partial snapshots, stale nodes/topics,
shared-process nodes, a remote node, and an oversized topic:

```bash
inspectros tui --fake --scenario edge
```

## Real ROS 2 demo — container

The real collector runs in rootless Podman with Ubuntu 24.04 and ROS 2 Jazzy.
On CachyOS/Arch:

```bash
sudo pacman -Syu --needed podman
scripts/container.sh build
scripts/container.sh start
scripts/container.sh smoke
```

Install the package into the container venv:

```bash
podman exec inspectros bash -lc '/opt/venv/bin/pip install -e "/workspace[dev]"'
```

Start the six-node demo graph:

```bash
podman exec inspectros bash -lc \
  'source /opt/ros/jazzy/setup.bash; cd /workspace; scripts/demo.sh start'
```

Run the dashboard:

```bash
podman exec -it -e TERM=xterm-256color inspectros bash -lc \
  'source /opt/ros/jazzy/setup.bash; cd /workspace; /opt/venv/bin/inspectros tui'
```

Or take one snapshot:

```bash
podman exec inspectros bash -lc \
  'source /opt/ros/jazzy/setup.bash; cd /workspace; /opt/venv/bin/inspectros snapshot --compact'
```

Stop the graph when finished:

```bash
podman exec inspectros bash -lc 'cd /workspace; scripts/demo.sh stop'
```

The demo graph is `/talker`, `/listener`, `/camera`, `/image_monitor`,
`/planner`, and `/controller`, with `/chatter`, `/image`, `/cmd_vel`, and
`/joint_states`.

## Keys

| Key | Action |
| --- | --- |
| `q` | Quit |
| `f` | Cycle filter: all → local → stale |
| `s` | Cycle sort: name → metric |
| `r` | Refresh from the latest snapshot |
| `tab` | Move focus between tables, detail, and topology |
| arrows | Move the table cursor |

The topology pane hides below 100 columns so the tables stay readable.
<!--
## Architecture

```text
collector thread (rclpy + psutil + raw probes)
  graph cache ─ endpoint GIDs ─ process attribution ─ RateWindow
                               │
                               ▼
                 queue.Queue(maxsize=1), drop-oldest
                               │
                               ▼
                     Textual asyncio loop
```

- Fake and real sources implement the same `Source` protocol.
- Snapshots are frozen dataclasses; JSON serialization happens only at the
  CLI (and future web) edge.
- One collector thread, one-slot bus with drop-oldest, 1 Hz collection and
  rendering.
- Snapshot contract: [`docs/snapshot-schema.md`](docs/snapshot-schema.md).
- **Explained from first principles:** [`docs/EXPLAINED.md`](docs/EXPLAINED.md).
- Vocabulary: [`GLOSSARY.md`](GLOSSARY.md).
- Learning path: [`docs/learning/ros-notes.md`](docs/learning/ros-notes.md).
- Research notes: [`docs/research/`](docs/research/).
-->
## Commands

```text
inspectros tui      [--fake] [--refresh 1.0] [--seed 7] [--scenario demo|edge] [--topic-limit 50]
inspectros snapshot [--fake] [--compact] [--seed 7] [--scenario demo|edge] [--topic-limit 50]
inspectros doctor
```

Without `--fake`, the CLI uses the real ROS source. If `rclpy` is unavailable
it exits with a clear message rather than silently falling back.

## What the numbers mean

- **CPU %** — percent of one core, process-level; it can exceed 100.
- **RSS / threads** — process-level. When several nodes share a PID,
  `shared_process` is true and every row shows the same process numbers.
- **Topic bandwidth** — received serialized-payload bytes/sec at the probe,
  not wire bandwidth. On Jazzy it is topic-level; per-publisher attribution
  needs Kilted or newer.
- **QoS** — reliability and durability are real. On Fast DDS, history/depth
  may be `unknown`/`0`; the TUI prints `?` instead of inventing a value.
- **Node identity** — `fqn#<GUID-prefix>`. PID attribution decodes the low 16
  PID bits from the Fast DDS GUID prefix, verifies the process in `/proc`, and
  falls back to unattributed rather than guessing.

## Development

```bash
.venv/bin/pytest
.venv/bin/ruff check inspectros tests scripts
```

Container integration tests:

```bash
podman exec inspectros bash -lc \
  'source /opt/ros/jazzy/setup.bash; cd /workspace; /opt/venv/bin/pytest -m ros -q'
```

The host suite skips ROS integration tests when `rclpy` is unavailable.

## Troubleshooting

- `ros2 node list` looks empty or stale inside the container → run
  `ros2 daemon stop` and retry. The collector uses the graph API directly.
- `rclpy is not available` on the host → use `--fake`, or run inside the
  container with `/opt/ros/jazzy/setup.bash` sourced.
- Attribution shows `unattributed` → the process may be in another PID
  namespace, owned by another user, or not visible in `/proc`.
- Bandwidth shows `not measured` → the topic has no local publisher, the probe
  limit was reached, or the message exceeded the 1 MiB cap.
<!--
## Out of scope

Web/WebSocket UI, real robots, Gazebo, multi-host monitoring, services,
actions, parameters, lifecycle introspection, remote process stats, and
production packaging. See `docs/handoff-spec.md` for the cut list and the
fallbacks.
-->
