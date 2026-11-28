"""Real ROS 2 collector: graph, process attribution, and bandwidth probes."""

from __future__ import annotations

import importlib
import importlib.util
import os
import socket
import threading
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import psutil

from ..bus import SnapshotBus
from ..model import (
    SCHEMA_VERSION,
    Attribution,
    Edge,
    Node,
    QoS,
    Snapshot,
    SnapshotError,
    System,
    Topic,
)
from .bandwidth import MAX_MESSAGE_BYTES, RateWindow

NODE_SAMPLE_S = 1.0
WARMUP_S = 3.0
STALE_AFTER_S = 20.0
PROBE_RECONCILE_S = 5.0
PROBE_WARMUP_S = 0.6
SYSTEM_TOPICS = {"/parameter_events", "/rosout"}
INSPECTROS_NAMESPACE = "/_inspectros"
FASTDDS_VENDOR = (0x01, 0x0F)


def rclpy_available() -> bool:
    return importlib.util.find_spec("rclpy") is not None


def decode_pid16(prefix: bytes) -> int:
    """Decode the low 16 PID bits from a Fast DDS GUID prefix."""
    return prefix[4] | (prefix[5] << 8)


def name_score(cmdline: list[str], fqn: str) -> int:
    """Score command-line evidence that a process hosts a node."""
    name = fqn.rsplit("/", 1)[-1]
    namespace = fqn.rsplit("/", 1)[0] or "/"
    text = " ".join(cmdline)
    score = 0
    if f"__node:={name}" in text:
        score += 4
    if any(Path(token).name == name for token in cmdline):
        score += 3
    if f"__ns:={namespace}" in text:
        score += 1
    return score


def _fqn(namespace: str, name: str) -> str:
    return (namespace.rstrip("/") or "") + "/" + name


def _prefix(gid: list[int] | tuple[int, ...]) -> str:
    return bytes(gid[:12]).hex()


def _short_prefix(prefix: str) -> str:
    return prefix[:16] if prefix else "0"


def _node_id(fqn: str, prefix: str) -> str:
    return f"{fqn}#{_short_prefix(prefix)}"


def _duration_s(duration: Any) -> float | None:
    nanoseconds = getattr(duration, "nanoseconds", None)
    if not nanoseconds:
        return None
    return float(nanoseconds) / 1e9


def _enum_name(value: Any) -> str:
    return getattr(value, "name", str(value)).lower()


def _qos_from_profile(profile: Any) -> QoS:
    history = {"keep_last": "keep_last", "keep_all": "keep_all"}.get(
        _enum_name(profile.history), "unknown"
    )
    reliability = {
        "reliable": "reliable",
        "best_effort": "best_effort",
    }.get(_enum_name(profile.reliability), "unknown")
    durability = {
        "volatile": "volatile",
        "transient_local": "transient_local",
    }.get(_enum_name(profile.durability), "unknown")
    liveliness = {
        "automatic": "automatic",
        "manual_by_topic": "manual_by_topic",
    }.get(_enum_name(profile.liveliness), "unknown")
    depth = (
        int(getattr(profile, "depth", 0) or 0)
        if history == "keep_last"
        else 0
    )
    return QoS(
        reliability=reliability,
        durability=durability,
        history=history,
        depth=depth,
        deadline_s=_duration_s(getattr(profile, "deadline", None)),
        lifespan_s=_duration_s(getattr(profile, "lifespan", None)),
        liveliness=liveliness,
        lease_duration_s=_duration_s(
            getattr(profile, "liveliness_lease_duration", None)
        ),
    )


def _unknown_qos() -> QoS:
    return QoS(
        reliability="unknown",
        durability="unknown",
        history="unknown",
        depth=0,
    )


def _domain() -> int | None:
    raw = os.environ.get("ROS_DOMAIN_ID")
    if raw is None:
        return 0
    try:
        return int(raw)
    except ValueError:
        return None


def _system() -> System:
    memory = psutil.virtual_memory()
    try:
        load: tuple[float, float, float] | None = tuple(os.getloadavg())  # pyright: ignore[reportAssignmentType]
    except OSError:
        load = None
    return System(
        cpu_count=os.cpu_count() or 0,
        load_avg=load,
        memory_total_bytes=int(memory.total),
        memory_used_bytes=int(memory.used),
    )


def _message_class(type_name: str) -> type:
    package, kind, class_name = type_name.split("/")
    if kind != "msg":
        raise ValueError(f"unsupported interface kind: {type_name}")
    module = importlib.import_module(f"{package}.msg")
    return getattr(module, class_name)


@dataclass
class _Probe:
    subscription: Any
    window: RateWindow
    type_name: str


class RosSource:
    """Collects the local ROS 2 graph, process stats, and topic bandwidth."""

    name = "ros"

    def __init__(self, *, topic_limit: int = 50, warmup_s: float = 2.0) -> None:
        self.topic_limit = max(1, topic_limit)
        self.warmup_s = max(0.0, warmup_s)
        self._stop_event: threading.Event | None = None
        self._rclpy: Any = None
        self._context: Any = None
        self._node: Any = None
        self._executor: Any = None
        self._probe_qos: Any = None
        self._self_fqn = ""
        self._seq = 0
        self._warming_until = 0.0
        self._node_cache: dict[str, Node] = {}
        self._topic_cache: dict[str, Topic] = {}
        self._node_last_seen: dict[str, float] = {}
        self._topic_last_seen: dict[str, float] = {}
        self._endpoint_node_ids: dict[tuple[str, str], str] = {}
        self._last_snapshot: Snapshot | None = None
        self._probes: dict[str, _Probe] = {}
        self._oversized: dict[str, tuple[str, int]] = {}
        self._probe_errors: dict[str, str] = {}
        self._last_probe_reconcile = 0.0
        self._gid_decoding: bool | None = None
        self._local_host_prefix: bytes | None = None
        self._proc_cpu: dict[int, tuple[float, float]] = {}
        self._collection_process_cache: dict[int, dict[str, Any] | None] = {}
        self._collection_ros_processes: (
            list[tuple[int, list[str], dict[str, str]]] | None
        ) = None

    # -- lifecycle ---------------------------------------------------------

    def _ensure_runtime(self) -> None:
        if not rclpy_available():
            raise RuntimeError(
                "rclpy is not available. Use --fake or run inside the ROS "
                "container."
            )

        import rclpy  # pyright: ignore[reportMissingImports]
        from rclpy.context import Context  # pyright: ignore[reportMissingImports]
        from rclpy.executors import SingleThreadedExecutor  # pyright: ignore[reportMissingImports]
        from rclpy.qos import (  # pyright: ignore[reportMissingImports]
            DurabilityPolicy,
            HistoryPolicy,
            QoSProfile,
            ReliabilityPolicy,
        )

        os.environ.setdefault("ROS_AUTOMATIC_DISCOVERY_RANGE", "LOCALHOST")

        self._rclpy = rclpy
        self._context = Context()
        rclpy.init(args=None, context=self._context)
        self._node = rclpy.create_node(
            f"_inspectros_{os.getpid()}",
            namespace=INSPECTROS_NAMESPACE,
            context=self._context,
            use_global_arguments=False,
            enable_rosout=False,
            start_parameter_services=False,
        )
        self._executor = SingleThreadedExecutor(context=self._context)
        self._executor.add_node(self._node)
        self._probe_qos = QoSProfile(
            reliability=ReliabilityPolicy.BEST_EFFORT,
            durability=DurabilityPolicy.VOLATILE,
            history=HistoryPolicy.KEEP_LAST,
            depth=5,
        )
        self._self_fqn = self._node.get_fully_qualified_name()
        self._warming_until = time.monotonic() + WARMUP_S
        self._seq = 0
        self._node_cache.clear()
        self._topic_cache.clear()
        self._node_last_seen.clear()
        self._topic_last_seen.clear()
        self._endpoint_node_ids.clear()
        self._last_snapshot = None
        self._probes.clear()
        self._oversized.clear()
        self._probe_errors.clear()
        self._last_probe_reconcile = 0.0
        self._gid_decoding = None
        self._local_host_prefix = None
        self._proc_cpu.clear()

    def _shutdown_runtime(self) -> None:
        for topic in list(self._probes):
            self._destroy_probe(topic)
        if self._executor is not None:
            try:
                self._executor.shutdown()
            except Exception:
                pass
            self._executor = None
        if self._node is not None:
            try:
                self._node.destroy_node()
            except Exception:
                pass
            self._node = None
        if self._context is not None and self._rclpy is not None:
            try:
                if self._rclpy.ok(context=self._context):
                    self._rclpy.shutdown(context=self._context)
            except Exception:
                pass
            self._context = None
        self._rclpy = None
        self._probe_qos = None

    def snapshot(self) -> Snapshot:
        """Initialize, warm up discovery/probes, collect one snapshot, stop."""
        self._ensure_runtime()
        try:
            deadline = time.monotonic() + self.warmup_s
            while time.monotonic() < deadline:
                self._executor.spin_once(timeout_sec=0.05)
            self._warming_until = 0.0
            self._collect()
            probe_deadline = time.monotonic() + PROBE_WARMUP_S
            while time.monotonic() < probe_deadline:
                self._executor.spin_once(timeout_sec=0.05)
            snapshot = self._collect()
            self._last_snapshot = snapshot
            return snapshot
        finally:
            self._shutdown_runtime()

    def start(self, bus: SnapshotBus, stop_event: threading.Event) -> None:
        self._stop_event = stop_event
        try:
            self._ensure_runtime()
        except Exception as exc:
            bus.publish(self._fatal(None, exc))
            return

        next_sample = time.monotonic()
        try:
            while not stop_event.is_set():
                self._executor.spin_once(timeout_sec=0.05)
                now = time.monotonic()
                if now < next_sample:
                    continue
                try:
                    snapshot = self._collect()
                except Exception as exc:
                    bus.publish(self._fatal(self._last_snapshot, exc))
                    break
                self._last_snapshot = snapshot
                bus.publish(snapshot)
                next_sample += NODE_SAMPLE_S
                if next_sample < now:
                    next_sample = now + NODE_SAMPLE_S
        finally:
            self._shutdown_runtime()

    def stop(self) -> None:
        if self._stop_event is not None:
            self._stop_event.set()

    # -- errors ------------------------------------------------------------

    def _rmw(self) -> str:
        if self._rclpy is not None:
            try:
                return self._rclpy.get_rmw_implementation_identifier()
            except Exception:
                pass
        return os.environ.get("RMW_IMPLEMENTATION", "unknown")

    def _fatal(self, last: Snapshot | None, exc: Exception) -> Snapshot:
        error = SnapshotError("fatal", f"{type(exc).__name__}: {exc}")
        now = time.time()
        if last is not None:
            return replace(
                last,
                seq=last.seq + 1,
                ts=now,
                partial=True,
                errors=last.errors + (error,),
            )
        return Snapshot(
            v=SCHEMA_VERSION,
            seq=1,
            ts=now,
            source="ros",
            host=socket.gethostname(),
            domain=_domain(),
            rmw=self._rmw(),
            partial=True,
            errors=(error,),
            nodes=(),
            topics=(),
            edges=(),
            system=_system(),
        )

    # -- process attribution ----------------------------------------------

    def _pid_index(self) -> dict[int, list[int]]:
        index: dict[int, list[int]] = {}
        try:
            for entry in os.scandir("/proc"):
                if not entry.name.isdigit():
                    continue
                pid = int(entry.name)
                index.setdefault(pid & 0xFFFF, []).append(pid)
        except OSError:
            pass
        return index

    def _process_info(self, pid: int, now_mono: float) -> dict[str, Any] | None:
        if pid in self._collection_process_cache:
            return self._collection_process_cache[pid]
        info: dict[str, Any] | None = None
        try:
            process = psutil.Process(pid)
            if process.status() == psutil.STATUS_ZOMBIE:
                self._collection_process_cache[pid] = None
                return None
            cpu_times = process.cpu_times()
            cpu_seconds = cpu_times.user + cpu_times.system
            previous = self._proc_cpu.get(pid)
            if previous is None:
                cpu_pct = 0.0
            else:
                previous_seconds, previous_mono = previous
                elapsed = max(now_mono - previous_mono, 1e-6)
                cpu_pct = max(
                    0.0,
                    (cpu_seconds - previous_seconds) / elapsed * 100.0,
                )
            self._proc_cpu[pid] = (cpu_seconds, now_mono)
            memory = process.memory_info()
            try:
                environ = process.environ()
            except (psutil.AccessDenied, psutil.ZombieProcess):
                environ = {}
            try:
                cmdline = process.cmdline()
            except (psutil.AccessDenied, psutil.ZombieProcess):
                cmdline = []
            info = {
                "cpu_pct": round(
                    min(cpu_pct, 100.0 * (os.cpu_count() or 1)), 1
                ),
                "rss_bytes": int(memory.rss),
                "thread_count": int(process.num_threads()),
                "cmdline": cmdline,
                "environ": environ,
                "create_time": process.create_time(),
            }
        except (
            psutil.NoSuchProcess,
            psutil.AccessDenied,
            psutil.ZombieProcess,
        ):
            self._proc_cpu.pop(pid, None)
            info = None
        self._collection_process_cache[pid] = info
        return info

    def _ros_processes(self) -> list[tuple[int, list[str], dict[str, str]]]:
        if self._collection_ros_processes is not None:
            return self._collection_ros_processes

        result: list[tuple[int, list[str], dict[str, str]]] = []
        for process in psutil.process_iter(["pid", "cmdline"]):
            try:
                cmdline = process.info["cmdline"] or []
                text = " ".join(cmdline)
                if "--ros-args" not in text and "/opt/ros/" not in text:
                    continue
                try:
                    environ = process.environ()
                except (psutil.AccessDenied, psutil.ZombieProcess):
                    environ = {}
                result.append((process.pid, cmdline, environ))
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        self._collection_ros_processes = result
        return result

    def _self_test(self, gid: list[int] | tuple[int, ...]) -> None:
        if self._gid_decoding is not None:
            return
        values = list(gid)
        if (
            len(values) >= 6
            and values[0] == FASTDDS_VENDOR[0]
            and values[1] == FASTDDS_VENDOR[1]
            and decode_pid16(bytes(values)) == (os.getpid() & 0xFFFF)
        ):
            self._gid_decoding = True
            self._local_host_prefix = bytes(values[:4])
        else:
            self._gid_decoding = False

    def _attribute_node(
        self,
        fqn: str,
        prefix: str,
        pid_index: dict[int, list[int]],
        now_mono: float,
    ) -> dict[str, Any]:
        collector_domain = os.environ.get("ROS_DOMAIN_ID", "0")
        none_result = {
            "pid": None,
            "pid_source": None,
            "is_local": True,
            "confidence": "none",
            "reason": "no_endpoint",
            "info": None,
        }
        if not prefix:
            return none_result

        prefix_bytes = bytes.fromhex(prefix)
        if self._gid_decoding is True:
            if (
                self._local_host_prefix is not None
                and prefix_bytes[:4] != self._local_host_prefix
            ):
                return {
                    "pid": None,
                    "pid_source": None,
                    "is_local": False,
                    "confidence": "none",
                    "reason": "remote_host",
                    "info": None,
                }

            pid16 = decode_pid16(prefix_bytes)
            scored: list[tuple[int, int, dict[str, Any]]] = []
            domain_mismatch = False
            for pid in pid_index.get(pid16, []):
                info = self._process_info(pid, now_mono)
                if info is None:
                    continue
                if info["environ"].get("ROS_DOMAIN_ID", "0") != collector_domain:
                    domain_mismatch = True
                    continue
                scored.append((name_score(info["cmdline"], fqn), pid, info))

            if not scored:
                return {
                    "pid": None,
                    "pid_source": None,
                    "is_local": True,
                    "confidence": "none",
                    "reason": "domain_mismatch" if domain_mismatch else "pid_gone",
                    "info": None,
                }

            scored.sort(key=lambda item: item[0], reverse=True)
            top_score, top_pid, top_info = scored[0]
            if len(scored) > 1 and scored[1][0] == top_score:
                return {
                    "pid": None,
                    "pid_source": None,
                    "is_local": True,
                    "confidence": "low",
                    "reason": "ambiguous",
                    "info": None,
                }

            if top_score >= 3:
                confidence = "high"
                reason = None
            else:
                confidence = "medium"
                reason = "pid_unverified"
            return {
                "pid": top_pid,
                "pid_source": "dds_guid",
                "is_local": True,
                "confidence": confidence,
                "reason": reason,
                "info": top_info,
            }

        # GUID decoding unavailable: conservative name matching only.
        matches: list[tuple[int, dict[str, Any]]] = []
        for pid, cmdline, environ in self._ros_processes():
            if environ.get("ROS_DOMAIN_ID", "0") != collector_domain:
                continue
            if name_score(cmdline, fqn) >= 3:
                info = self._process_info(pid, now_mono)
                if info is not None:
                    matches.append((pid, info))
        if len(matches) == 1:
            pid, info = matches[0]
            return {
                "pid": pid,
                "pid_source": "proc_match",
                "is_local": True,
                "confidence": "medium",
                "reason": "proc_name",
                "info": info,
            }
        return {
            "pid": None,
            "pid_source": None,
            "is_local": True,
            "confidence": "none",
            "reason": "ambiguous" if matches else "no_match",
            "info": None,
        }

    # -- bandwidth probes --------------------------------------------------

    def _destroy_probe(self, topic: str) -> None:
        probe = self._probes.pop(topic, None)
        if probe is None:
            return
        try:
            self._node.destroy_subscription(probe.subscription)
        except Exception:
            pass

    def _create_probe(self, topic: str, type_name: str) -> None:
        try:
            message_class = _message_class(type_name)
        except Exception as exc:
            self._probe_errors[topic] = f"type unavailable: {exc}"
            return

        window = RateWindow()

        def on_raw(data: Any) -> None:
            window.add(time.monotonic_ns(), len(data))

        try:
            subscription = self._node.create_subscription(
                message_class,
                topic,
                on_raw,
                self._probe_qos,
                raw=True,
            )
        except Exception as exc:
            self._probe_errors[topic] = f"probe failed: {exc}"
            return

        self._probes[topic] = _Probe(subscription, window, type_name)
        self._probe_errors.pop(topic, None)

    def _reconcile_probes(
        self,
        topic_types: dict[str, str],
        local_publishers: set[str],
        now_mono: float,
    ) -> None:
        if now_mono - self._last_probe_reconcile < PROBE_RECONCILE_S:
            return
        self._last_probe_reconcile = now_mono

        desired = sorted(local_publishers)[: self.topic_limit]
        desired_set = set(desired)

        for topic in list(self._probes):
            if topic not in desired_set:
                self._destroy_probe(topic)

        for topic in desired:
            if topic in self._oversized:
                continue
            type_name = topic_types.get(topic)
            if not type_name:
                continue
            existing = self._probes.get(topic)
            if existing is not None and existing.type_name != type_name:
                self._destroy_probe(topic)
                existing = None
            if existing is None:
                self._create_probe(topic, type_name)

        for topic, (type_name, _size) in list(self._oversized.items()):
            if topic_types.get(topic) != type_name:
                del self._oversized[topic]
        for topic in list(self._probe_errors):
            if topic not in desired_set:
                del self._probe_errors[topic]

    def _check_oversized(self) -> None:
        for topic, probe in list(self._probes.items()):
            if probe.window.max_size > MAX_MESSAGE_BYTES:
                self._oversized[topic] = (probe.type_name, probe.window.max_size)
                self._destroy_probe(topic)

    def _bandwidth_for(
        self,
        topic: str,
        topic_types: dict[str, str],
        now_ns: int,
    ) -> tuple[str, float | None, float | None, int | None, float | None]:
        oversized = self._oversized.get(topic)
        if oversized is not None and topic_types.get(topic) == oversized[0]:
            return "oversized", None, None, oversized[1], None

        probe = self._probes.get(topic)
        if probe is None:
            return "not_measured", None, None, None, None

        rates = probe.window.rates(now_ns)
        age = probe.window.last_message_age_s(now_ns)
        if rates is None:
            return "no_data", None, None, None, age
        bytes_per_sec, messages_per_sec = rates
        return (
            "measured",
            round(messages_per_sec, 1),
            round(bytes_per_sec, 1),
            probe.window.last_size,
            age,
        )

    # -- collection --------------------------------------------------------

    def _collect(self) -> Snapshot:
        node = self._node
        now_mono = time.monotonic()
        now_ns = time.monotonic_ns()
        now_wall = time.time()
        errors: list[SnapshotError] = []
        self._collection_process_cache = {}
        self._collection_ros_processes = None

        if now_mono < self._warming_until:
            errors.append(
                SnapshotError(
                    "discovery_warming_up",
                    "graph discovery is still settling",
                )
            )

        visible_fqns: set[str] = set()
        try:
            for name, namespace in node.get_node_names_and_namespaces():
                if name.startswith("_"):
                    continue
                fqn = _fqn(namespace, name)
                if fqn == self._self_fqn:
                    continue
                visible_fqns.add(fqn)
        except Exception as exc:
            errors.append(
                SnapshotError("graph_error", f"node discovery failed: {exc}")
            )

        topic_entries: list[
            tuple[str, str, tuple[Any, ...], tuple[Any, ...]]
        ] = []
        node_prefixes: dict[str, set[str]] = {}

        try:
            for topic_name, types in node.get_topic_names_and_types():
                if topic_name in SYSTEM_TOPICS or topic_name.startswith(
                    INSPECTROS_NAMESPACE
                ):
                    continue
                if not types:
                    errors.append(
                        SnapshotError(
                            "mixed_topic_types",
                            f"{topic_name}: no type reported",
                        )
                    )
                    continue
                sorted_types = sorted(types)
                type_name = sorted_types[0]
                if not type_name:
                    errors.append(
                        SnapshotError(
                            "mixed_topic_types",
                            f"{topic_name}: empty type reported",
                        )
                    )
                    continue
                if len(sorted_types) > 1:
                    errors.append(
                        SnapshotError(
                            "mixed_topic_types",
                            f"{topic_name}: {', '.join(sorted_types)}",
                        )
                    )
                try:
                    publishers = tuple(
                        node.get_publishers_info_by_topic(topic_name)
                    )
                    subscribers = tuple(
                        node.get_subscriptions_info_by_topic(topic_name)
                    )
                except Exception as exc:
                    errors.append(
                        SnapshotError(
                            "graph_error",
                            f"{topic_name}: endpoint query failed: {exc}",
                        )
                    )
                    publishers, subscribers = (), ()

                topic_entries.append(
                    (topic_name, type_name, publishers, subscribers)
                )
                for endpoint in (*publishers, *subscribers):
                    if endpoint.node_name.startswith("_"):
                        continue
                    fqn = _fqn(
                        endpoint.node_namespace, endpoint.node_name
                    )
                    if fqn == self._self_fqn:
                        continue
                    prefix = _prefix(endpoint.endpoint_gid)
                    if prefix:
                        node_prefixes.setdefault(fqn, set()).add(prefix)
        except Exception as exc:
            errors.append(
                SnapshotError("graph_error", f"topic discovery failed: {exc}")
            )

        # /parameter_events covers node prefixes and the collector self-test.
        try:
            for endpoint in node.get_publishers_info_by_topic(
                "/parameter_events"
            ):
                fqn = _fqn(endpoint.node_namespace, endpoint.node_name)
                if fqn == self._self_fqn:
                    self._self_test(endpoint.endpoint_gid)
                    continue
                if endpoint.node_name.startswith("_"):
                    continue
                prefix = _prefix(endpoint.endpoint_gid)
                if prefix:
                    node_prefixes.setdefault(fqn, set()).add(prefix)
        except Exception:
            pass

        pid_index = self._pid_index()
        current_nodes: dict[str, Node] = {}
        self._endpoint_node_ids = {}
        attributions: dict[tuple[str, str], dict[str, Any]] = {}

        for fqn in sorted(visible_fqns):
            prefixes = sorted(node_prefixes.get(fqn, set())) or [""]
            for prefix in prefixes:
                node_id = _node_id(fqn, prefix)
                self._endpoint_node_ids[(fqn, prefix)] = node_id
                attribution = self._attribute_node(
                    fqn, prefix, pid_index, now_mono
                )
                attributions[(fqn, prefix)] = attribution

        pid_counts: dict[int, int] = {}
        for attribution in attributions.values():
            pid = attribution["pid"]
            if pid is not None:
                pid_counts[pid] = pid_counts.get(pid, 0) + 1

        for fqn in sorted(visible_fqns):
            prefixes = sorted(node_prefixes.get(fqn, set())) or [""]
            for prefix in prefixes:
                node_id = _node_id(fqn, prefix)
                attribution = attributions[(fqn, prefix)]
                info = attribution["info"]
                pid = attribution["pid"]
                last_seen = self._node_last_seen.get(node_id, now_mono)
                age = max(0.0, now_mono - last_seen)
                node_object = Node(
                    id=node_id,
                    fqn=fqn,
                    name=fqn.rsplit("/", 1)[-1],
                    namespace=fqn.rsplit("/", 1)[0] or "/",
                    pid=pid,
                    pid_source=attribution["pid_source"],
                    is_local=attribution["is_local"],
                    attribution=Attribution(
                        attribution["confidence"],
                        pid is not None
                        and pid_counts.get(pid, 0) > 1,
                        attribution["reason"],
                    ),
                    cpu_pct=info["cpu_pct"] if info else None,
                    rss_bytes=info["rss_bytes"] if info else None,
                    thread_count=info["thread_count"] if info else None,
                    last_seen_age_s=age,
                    stale=False,
                )
                current_nodes[node_id] = node_object
                self._node_last_seen[node_id] = now_mono
                self._node_cache[node_id] = node_object

        current_topics: dict[str, Topic] = {}
        edge_keys: set[tuple[str, str, str]] = set()
        local_ids = {
            node_id
            for node_id, node_object in current_nodes.items()
            if node_object.is_local and not node_object.stale
        }
        local_publishers: set[str] = set()

        for topic_name, type_name, publishers, subscribers in topic_entries:
            for role, endpoints in (
                ("publisher", publishers),
                ("subscriber", subscribers),
            ):
                for endpoint in endpoints:
                    fqn = _fqn(endpoint.node_namespace, endpoint.node_name)
                    prefix = _prefix(endpoint.endpoint_gid)
                    node_id = self._endpoint_node_ids.get((fqn, prefix))
                    if node_id is not None:
                        edge_keys.add((node_id, topic_name, role))
                        if (
                            role == "publisher"
                            and node_id in local_ids
                        ):
                            local_publishers.add(topic_name)

        topic_types = {
            topic_name: type_name
            for topic_name, type_name, _publishers, _subscribers in topic_entries
        }
        self._reconcile_probes(topic_types, local_publishers, now_mono)
        self._check_oversized()

        if len(local_publishers) > self.topic_limit:
            errors.append(
                SnapshotError(
                    "probe_limit",
                    f"{len(local_publishers)} topics; probing first "
                    f"{self.topic_limit}",
                )
            )
        for topic, message in sorted(self._probe_errors.items()):
            errors.append(
                SnapshotError("probe_error", f"{topic}: {message}")
            )

        for topic_name, type_name, publishers, subscribers in topic_entries:
            profile = (
                publishers[0].qos_profile
                if publishers
                else (
                    subscribers[0].qos_profile if subscribers else None
                )
            )
            qos = _qos_from_profile(profile) if profile else _unknown_qos()
            (
                measurement,
                rate_hz,
                received_bps,
                message_bytes,
                last_message_age_s,
            ) = self._bandwidth_for(topic_name, topic_types, now_ns)
            last_seen = self._topic_last_seen.get(topic_name, now_mono)
            age = max(0.0, now_mono - last_seen)
            data_stale = (
                last_message_age_s is not None
                and last_message_age_s > 5.0
            )
            topic_object = Topic(
                name=topic_name,
                type=type_name,
                qos=qos,
                rate_hz=rate_hz,
                received_bps=received_bps,
                message_bytes=message_bytes,
                measurement=measurement,
                last_message_age_s=last_message_age_s,
                last_seen_age_s=age,
                stale=data_stale,
            )
            current_topics[topic_name] = topic_object
            self._topic_last_seen[topic_name] = now_mono
            self._topic_cache[topic_name] = topic_object

        for node_id, node_object in list(self._node_cache.items()):
            if node_id in current_nodes:
                continue
            age = max(
                0.0, now_mono - self._node_last_seen.get(node_id, now_mono)
            )
            if age <= STALE_AFTER_S:
                stale = replace(
                    node_object, last_seen_age_s=age, stale=True
                )
                current_nodes[node_id] = stale
                self._node_cache[node_id] = stale
            else:
                del self._node_cache[node_id]
                self._node_last_seen.pop(node_id, None)

        for topic_name, topic_object in list(self._topic_cache.items()):
            if topic_name in current_topics:
                continue
            age = max(
                0.0,
                now_mono - self._topic_last_seen.get(topic_name, now_mono),
            )
            if age <= STALE_AFTER_S:
                stale = replace(
                    topic_object, last_seen_age_s=age, stale=True
                )
                current_topics[topic_name] = stale
                self._topic_cache[topic_name] = stale
            else:
                del self._topic_cache[topic_name]
                self._topic_last_seen.pop(topic_name, None)

        self._seq += 1
        return Snapshot(
            v=SCHEMA_VERSION,
            seq=self._seq,
            ts=now_wall,
            source="ros",
            host=socket.gethostname(),
            domain=_domain(),
            rmw=self._rmw(),
            partial=bool(errors),
            errors=tuple(errors),
            nodes=tuple(
                sorted(current_nodes.values(), key=lambda item: item.fqn)
            ),
            topics=tuple(
                sorted(current_topics.values(), key=lambda item: item.name)
            ),
            edges=tuple(
                Edge(node_id, topic, role)
                for node_id, topic, role in sorted(edge_keys)
            ),
            system=_system(),
        )
