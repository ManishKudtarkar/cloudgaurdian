"""
LinuxCollector — collects system-level metrics using psutil.

Designed to run on any Linux (or compatible) host.
All public methods return a dict ready for MetricProcessor.
"""

import logging
import os
import socket
from datetime import datetime, timezone
from typing import Any

import psutil

logger = logging.getLogger("telemetry-service.linux_collector")

_HOSTNAME = os.getenv("HOSTNAME", socket.gethostname())
_DISK_IGNORE_FS = {"tmpfs", "devtmpfs", "squashfs", "overlay", "proc", "sysfs",
                   "devpts", "cgroup", "cgroup2", "debugfs", "securityfs",
                   "pstore", "efivarfs", "bpf", "mqueue", "hugetlbfs"}


class LinuxCollector:
    """
    Collects CPU, memory, disk, and network metrics from the local host.

    Parameters
    ----------
    hostname : str
        Override host identifier.  Defaults to ``HOSTNAME`` env var or
        ``socket.gethostname()``.
    cpu_interval : float
        Seconds to block for a non-blocking CPU percent reading (0 = cached).
    """

    def __init__(
        self,
        hostname: str = _HOSTNAME,
        cpu_interval: float = 0.1,
    ) -> None:
        self._hostname = hostname
        self._cpu_interval = cpu_interval

    # ------------------------------------------------------------------
    # Public: CPU
    # ------------------------------------------------------------------

    def collect_cpu(self) -> dict[str, Any]:
        """
        Collect per-core and aggregate CPU utilisation.

        Returns
        -------
        dict
            Keys: ``cpu_percent``, ``cpu_count_logical``, ``cpu_count_physical``,
            ``per_core_percent``, ``load_avg_1m``, ``load_avg_5m``,
            ``load_avg_15m``, ``ctx_switches``, ``interrupts``,
            ``soft_interrupts``.
        """
        try:
            cpu_pct = psutil.cpu_percent(interval=self._cpu_interval)
            per_core = psutil.cpu_percent(interval=None, percpu=True)
            load_avg = psutil.getloadavg() if hasattr(psutil, "getloadavg") else (0, 0, 0)
            cpu_times_pct = psutil.cpu_times_percent(interval=None)
            cpu_stats = psutil.cpu_stats()
            cpu_freq = psutil.cpu_freq()

            return {
                "source": "linux",
                "resource_type": "cpu",
                "hostname": self._hostname,
                "data": {
                    "cpu_percent": cpu_pct,
                    "cpu_count_logical": psutil.cpu_count(logical=True),
                    "cpu_count_physical": psutil.cpu_count(logical=False),
                    "per_core_percent": per_core,
                    "load_avg_1m": load_avg[0],
                    "load_avg_5m": load_avg[1],
                    "load_avg_15m": load_avg[2],
                    "user_percent": getattr(cpu_times_pct, "user", 0),
                    "system_percent": getattr(cpu_times_pct, "system", 0),
                    "idle_percent": getattr(cpu_times_pct, "idle", 0),
                    "iowait_percent": getattr(cpu_times_pct, "iowait", 0),
                    "ctx_switches": cpu_stats.ctx_switches,
                    "interrupts": cpu_stats.interrupts,
                    "soft_interrupts": cpu_stats.soft_interrupts,
                    "freq_current_mhz": cpu_freq.current if cpu_freq else None,
                    "freq_max_mhz": cpu_freq.max if cpu_freq else None,
                },
                "collection_timestamp": datetime.now(timezone.utc).isoformat(),
            }
        except Exception as exc:
            logger.exception("Error collecting CPU metrics: %s", exc)
            return self._error_payload("cpu", str(exc))

    # ------------------------------------------------------------------
    # Public: Memory
    # ------------------------------------------------------------------

    def collect_memory(self) -> dict[str, Any]:
        """
        Collect virtual and swap memory metrics.

        Returns
        -------
        dict
            Keys: ``total_bytes``, ``available_bytes``, ``used_bytes``,
            ``free_bytes``, ``percent``, ``swap_total_bytes``,
            ``swap_used_bytes``, ``swap_free_bytes``, ``swap_percent``.
        """
        try:
            vm = psutil.virtual_memory()
            sw = psutil.swap_memory()

            return {
                "source": "linux",
                "resource_type": "memory",
                "hostname": self._hostname,
                "data": {
                    "total_bytes": vm.total,
                    "available_bytes": vm.available,
                    "used_bytes": vm.used,
                    "free_bytes": vm.free,
                    "percent": vm.percent,
                    "cached_bytes": getattr(vm, "cached", 0),
                    "buffers_bytes": getattr(vm, "buffers", 0),
                    "shared_bytes": getattr(vm, "shared", 0),
                    "swap_total_bytes": sw.total,
                    "swap_used_bytes": sw.used,
                    "swap_free_bytes": sw.free,
                    "swap_percent": sw.percent,
                    "swap_sin_bytes": sw.sin,
                    "swap_sout_bytes": sw.sout,
                },
                "collection_timestamp": datetime.now(timezone.utc).isoformat(),
            }
        except Exception as exc:
            logger.exception("Error collecting memory metrics: %s", exc)
            return self._error_payload("memory", str(exc))

    # ------------------------------------------------------------------
    # Public: Disk
    # ------------------------------------------------------------------

    def collect_disk(self) -> dict[str, Any]:
        """
        Collect disk partition usage and I/O counters.

        Returns
        -------
        dict
            ``partitions``: list of per-partition usage dicts.
            ``io_counters``: aggregate I/O stats.
        """
        try:
            partitions = []
            for part in psutil.disk_partitions(all=False):
                if part.fstype in _DISK_IGNORE_FS:
                    continue
                try:
                    usage = psutil.disk_usage(part.mountpoint)
                    partitions.append({
                        "device": part.device,
                        "mountpoint": part.mountpoint,
                        "fstype": part.fstype,
                        "total_bytes": usage.total,
                        "used_bytes": usage.used,
                        "free_bytes": usage.free,
                        "percent": usage.percent,
                    })
                except PermissionError:
                    logger.debug("Permission denied reading %s", part.mountpoint)

            # Aggregate I/O counters
            io_raw = psutil.disk_io_counters(perdisk=False)
            io_data: dict[str, Any] = {}
            if io_raw:
                io_data = {
                    "read_count": io_raw.read_count,
                    "write_count": io_raw.write_count,
                    "read_bytes": io_raw.read_bytes,
                    "write_bytes": io_raw.write_bytes,
                    "read_time_ms": io_raw.read_time,
                    "write_time_ms": io_raw.write_time,
                }

            return {
                "source": "linux",
                "resource_type": "disk",
                "hostname": self._hostname,
                "data": {
                    "partitions": partitions,
                    "io_counters": io_data,
                    "partition_count": len(partitions),
                    "total_used_bytes": sum(p["used_bytes"] for p in partitions),
                    "total_free_bytes": sum(p["free_bytes"] for p in partitions),
                },
                "collection_timestamp": datetime.now(timezone.utc).isoformat(),
            }
        except Exception as exc:
            logger.exception("Error collecting disk metrics: %s", exc)
            return self._error_payload("disk", str(exc))

    # ------------------------------------------------------------------
    # Public: Network
    # ------------------------------------------------------------------

    def collect_network(self) -> dict[str, Any]:
        """
        Collect network I/O counters and connection stats.

        Returns
        -------
        dict
            ``interfaces``: per-NIC byte/packet counters.
            ``connections``: count by status.
        """
        try:
            net_io = psutil.net_io_counters(pernic=True)
            interfaces = []
            for nic, counters in net_io.items():
                # Skip loopback unless it is the only interface
                if nic == "lo" and len(net_io) > 1:
                    continue
                interfaces.append({
                    "interface": nic,
                    "bytes_sent": counters.bytes_sent,
                    "bytes_recv": counters.bytes_recv,
                    "packets_sent": counters.packets_sent,
                    "packets_recv": counters.packets_recv,
                    "errin": counters.errin,
                    "errout": counters.errout,
                    "dropin": counters.dropin,
                    "dropout": counters.dropout,
                })

            # Connection count by status
            conn_status_counts: dict[str, int] = {}
            try:
                for conn in psutil.net_connections(kind="inet"):
                    status = conn.status or "NONE"
                    conn_status_counts[status] = conn_status_counts.get(status, 0) + 1
            except (psutil.AccessDenied, PermissionError):
                logger.debug("Insufficient permissions to list network connections")

            # Aggregate totals
            total_bytes_sent = sum(i["bytes_sent"] for i in interfaces)
            total_bytes_recv = sum(i["bytes_recv"] for i in interfaces)

            return {
                "source": "linux",
                "resource_type": "network",
                "hostname": self._hostname,
                "data": {
                    "interfaces": interfaces,
                    "total_bytes_sent": total_bytes_sent,
                    "total_bytes_recv": total_bytes_recv,
                    "connection_counts": conn_status_counts,
                    "total_connections": sum(conn_status_counts.values()),
                },
                "collection_timestamp": datetime.now(timezone.utc).isoformat(),
            }
        except Exception as exc:
            logger.exception("Error collecting network metrics: %s", exc)
            return self._error_payload("network", str(exc))

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _error_payload(self, resource_type: str, error: str) -> dict[str, Any]:
        return {
            "source": "linux",
            "resource_type": resource_type,
            "hostname": self._hostname,
            "data": {"error": error},
            "collection_timestamp": datetime.now(timezone.utc).isoformat(),
        }
