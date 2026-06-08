"""
KubernetesCollector — collects pod, node, and deployment metrics using the
official kubernetes Python client.

Supports both in-cluster (ServiceAccount) and out-of-cluster (kubeconfig) auth.
All public methods return list[dict] ready for MetricProcessor.
"""

import logging
import os
from datetime import datetime, timezone
from typing import Any

from kubernetes import client, config
from kubernetes.client.rest import ApiException

logger = logging.getLogger("telemetry-service.k8s_collector")

_IN_CLUSTER = os.getenv("K8S_IN_CLUSTER", "false").lower() == "true"
_KUBECONFIG = os.getenv("KUBECONFIG", None)
_DEFAULT_NAMESPACE = os.getenv("K8S_NAMESPACE", "default")
_ALL_NAMESPACES = os.getenv("K8S_ALL_NAMESPACES", "true").lower() == "true"


class KubernetesCollector:
    """
    Collects infrastructure metrics from a Kubernetes cluster.

    Parameters
    ----------
    in_cluster : bool
        True when running inside a Kubernetes pod (uses ServiceAccount token).
    kubeconfig_path : str | None
        Path to a kubeconfig file.  Defaults to ``~/.kube/config`` if not set.
    namespace : str
        Default namespace to query (used when all_namespaces=False).
    all_namespaces : bool
        When True, collect metrics across all namespaces.
    """

    def __init__(
        self,
        in_cluster: bool = _IN_CLUSTER,
        kubeconfig_path: str | None = _KUBECONFIG,
        namespace: str = _DEFAULT_NAMESPACE,
        all_namespaces: bool = _ALL_NAMESPACES,
    ) -> None:
        self._namespace = namespace
        self._all_namespaces = all_namespaces
        self._connected = False

        try:
            if in_cluster:
                config.load_incluster_config()
                logger.info("Kubernetes: loaded in-cluster config")
            else:
                config.load_kube_config(config_file=kubeconfig_path)
                logger.info("Kubernetes: loaded kubeconfig from %s",
                            kubeconfig_path or "~/.kube/config")
            self._connected = True
        except Exception as exc:
            logger.warning("Kubernetes config load failed — metrics unavailable: %s", exc)

        self._core_v1 = client.CoreV1Api()
        self._apps_v1 = client.AppsV1Api()

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _ns_arg(self) -> dict[str, Any]:
        """Return namespace kwargs for API calls."""
        if self._all_namespaces:
            return {}
        return {"namespace": self._namespace}

    @staticmethod
    def _parse_cpu(cpu_str: str | None) -> float:
        """Convert Kubernetes CPU string to millicores (float)."""
        if not cpu_str:
            return 0.0
        if cpu_str.endswith("m"):
            return float(cpu_str[:-1])
        try:
            return float(cpu_str) * 1000
        except (ValueError, TypeError):
            return 0.0

    @staticmethod
    def _parse_memory(mem_str: str | None) -> float:
        """Convert Kubernetes memory string to MiB (float)."""
        if not mem_str:
            return 0.0
        units = {"Ki": 1 / 1024, "Mi": 1.0, "Gi": 1024.0, "Ti": 1024.0 * 1024}
        for suffix, factor in units.items():
            if mem_str.endswith(suffix):
                try:
                    return float(mem_str[: -len(suffix)]) * factor
                except (ValueError, TypeError):
                    return 0.0
        try:
            return float(mem_str) / (1024 * 1024)  # raw bytes → MiB
        except (ValueError, TypeError):
            return 0.0

    @staticmethod
    def _container_status_summary(statuses: list[Any]) -> dict[str, int]:
        running = restarted = ready = 0
        for s in statuses or []:
            state = s.state
            if state and state.running:
                running += 1
            if s.ready:
                ready += 1
            restarted += s.restart_count or 0
        return {"running": running, "ready": ready, "total_restarts": restarted}

    # ------------------------------------------------------------------
    # Public: Pods
    # ------------------------------------------------------------------

    def collect_pod_metrics(
        self, namespace: str | None = None
    ) -> list[dict[str, Any]]:
        """
        Collect status, resource requests/limits, and restart counts for pods.

        Returns
        -------
        list[dict]
            One entry per pod.
        """
        if not self._connected:
            logger.warning("Kubernetes not connected — skipping pod metrics")
            return []

        results: list[dict[str, Any]] = []
        ns = namespace or (None if self._all_namespaces else self._namespace)

        try:
            if ns:
                pod_list = self._core_v1.list_namespaced_pod(namespace=ns)
            else:
                pod_list = self._core_v1.list_pod_for_all_namespaces()

            for pod in pod_list.items:
                meta = pod.metadata
                spec = pod.spec
                status = pod.status

                # Aggregate resource requests/limits across all containers
                total_cpu_req = total_cpu_lim = 0.0
                total_mem_req = total_mem_lim = 0.0
                for container in spec.containers or []:
                    req = (container.resources.requests or {}) if container.resources else {}
                    lim = (container.resources.limits or {}) if container.resources else {}
                    total_cpu_req += self._parse_cpu(req.get("cpu"))
                    total_cpu_lim += self._parse_cpu(lim.get("cpu"))
                    total_mem_req += self._parse_memory(req.get("memory"))
                    total_mem_lim += self._parse_memory(lim.get("memory"))

                container_summary = self._container_status_summary(
                    status.container_statuses if status else []
                )

                results.append({
                    "source": "kubernetes",
                    "resource_type": "pod",
                    "namespace": meta.namespace,
                    "name": meta.name,
                    "node_name": spec.node_name,
                    "phase": status.phase if status else "Unknown",
                    "labels": dict(meta.labels or {}),
                    "creation_timestamp": meta.creation_timestamp.isoformat()
                    if meta.creation_timestamp
                    else None,
                    "data": {
                        "cpu_request_millicores": total_cpu_req,
                        "cpu_limit_millicores": total_cpu_lim,
                        "memory_request_mib": total_mem_req,
                        "memory_limit_mib": total_mem_lim,
                        "container_count": len(spec.containers or []),
                        **container_summary,
                    },
                    "collection_timestamp": datetime.now(timezone.utc).isoformat(),
                })

        except ApiException as exc:
            logger.error("K8s API error collecting pod metrics: %s", exc)
        except Exception as exc:
            logger.exception("Unexpected error collecting pod metrics: %s", exc)

        return results

    # ------------------------------------------------------------------
    # Public: Nodes
    # ------------------------------------------------------------------

    def collect_node_metrics(self) -> list[dict[str, Any]]:
        """
        Collect capacity, allocatable resources, and conditions for cluster nodes.

        Returns
        -------
        list[dict]
            One entry per node.
        """
        if not self._connected:
            logger.warning("Kubernetes not connected — skipping node metrics")
            return []

        results: list[dict[str, Any]] = []

        try:
            node_list = self._core_v1.list_node()

            for node in node_list.items:
                meta = node.metadata
                status = node.status

                capacity = status.capacity or {}
                allocatable = status.allocatable or {}

                # Parse conditions into a flat dict
                conditions: dict[str, str] = {}
                ready_status = "Unknown"
                for cond in status.conditions or []:
                    conditions[cond.type] = cond.status
                    if cond.type == "Ready":
                        ready_status = cond.status

                # Node roles from labels
                roles = [
                    key.split("/")[-1]
                    for key in (meta.labels or {})
                    if key.startswith("node-role.kubernetes.io/")
                ]

                results.append({
                    "source": "kubernetes",
                    "resource_type": "node",
                    "name": meta.name,
                    "roles": roles,
                    "labels": dict(meta.labels or {}),
                    "creation_timestamp": meta.creation_timestamp.isoformat()
                    if meta.creation_timestamp
                    else None,
                    "data": {
                        "cpu_capacity_millicores": self._parse_cpu(capacity.get("cpu")),
                        "cpu_allocatable_millicores": self._parse_cpu(
                            allocatable.get("cpu")
                        ),
                        "memory_capacity_mib": self._parse_memory(
                            capacity.get("memory")
                        ),
                        "memory_allocatable_mib": self._parse_memory(
                            allocatable.get("memory")
                        ),
                        "max_pods": int(capacity.get("pods", 0)),
                        "ready_status": ready_status,
                        "conditions": conditions,
                    },
                    "collection_timestamp": datetime.now(timezone.utc).isoformat(),
                })

        except ApiException as exc:
            logger.error("K8s API error collecting node metrics: %s", exc)
        except Exception as exc:
            logger.exception("Unexpected error collecting node metrics: %s", exc)

        return results

    # ------------------------------------------------------------------
    # Public: Deployment health
    # ------------------------------------------------------------------

    def collect_deployment_health(
        self, namespace: str | None = None
    ) -> list[dict[str, Any]]:
        """
        Collect replica counts and health indicators for Deployments.

        Returns
        -------
        list[dict]
            One entry per deployment.
        """
        if not self._connected:
            logger.warning("Kubernetes not connected — skipping deployment health")
            return []

        results: list[dict[str, Any]] = []
        ns = namespace or (None if self._all_namespaces else self._namespace)

        try:
            if ns:
                dep_list = self._apps_v1.list_namespaced_deployment(namespace=ns)
            else:
                dep_list = self._apps_v1.list_deployment_for_all_namespaces()

            for dep in dep_list.items:
                meta = dep.metadata
                spec = dep.spec
                status = dep.status

                desired = spec.replicas or 0
                ready = status.ready_replicas or 0
                available = status.available_replicas or 0
                updated = status.updated_replicas or 0
                unavailable = status.unavailable_replicas or 0

                health_status = (
                    "healthy"
                    if ready == desired and desired > 0
                    else "degraded"
                    if ready > 0
                    else "unhealthy"
                )

                # Extract conditions
                conditions = {
                    cond.type: cond.status
                    for cond in (status.conditions or [])
                }

                results.append({
                    "source": "kubernetes",
                    "resource_type": "deployment",
                    "namespace": meta.namespace,
                    "name": meta.name,
                    "labels": dict(meta.labels or {}),
                    "creation_timestamp": meta.creation_timestamp.isoformat()
                    if meta.creation_timestamp
                    else None,
                    "data": {
                        "desired_replicas": desired,
                        "ready_replicas": ready,
                        "available_replicas": available,
                        "updated_replicas": updated,
                        "unavailable_replicas": unavailable,
                        "health_status": health_status,
                        "health_score": round(ready / desired, 4) if desired > 0 else 0.0,
                        "conditions": conditions,
                    },
                    "collection_timestamp": datetime.now(timezone.utc).isoformat(),
                })

        except ApiException as exc:
            logger.error("K8s API error collecting deployment health: %s", exc)
        except Exception as exc:
            logger.exception("Unexpected error collecting deployment health: %s", exc)

        return results
