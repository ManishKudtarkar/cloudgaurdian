"""
Kubernetes Scaler
Scales Kubernetes deployments up or down to handle load changes.
"""

from __future__ import annotations

import logging
import os
import uuid
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

try:
    from kubernetes import client, config as k8s_config
    _K8S_AVAILABLE = True
except ImportError:
    _K8S_AVAILABLE = False
    logger.warning("kubernetes package not installed; KubernetesScaler will simulate actions")


class KubernetesScaler:
    def __init__(self):
        self._apps_v1 = None
        if _K8S_AVAILABLE:
            try:
                k8s_config.load_incluster_config()
            except Exception:
                try:
                    k8s_config.load_kube_config()
                except Exception:
                    logger.warning("No Kubernetes config found; scaler will simulate")
                    return
            self._apps_v1 = client.AppsV1Api()

    async def scale(self, service: str, params: dict) -> dict:
        """
        Scale a deployment. params may include:
          - replicas: target replica count
          - namespace: kubernetes namespace (default: cloudguardian)
          - scale_by: delta to add/subtract from current replicas
        """
        namespace = params.get("namespace", os.getenv("K8S_NAMESPACE", "cloudguardian"))
        target_replicas = int(params.get("replicas", 3))
        scale_by = params.get("scale_by")

        execution_id = f"EXEC-{uuid.uuid4().hex[:8].upper()}"

        if self._apps_v1:
            try:
                # Get current replica count
                deployment = self._apps_v1.read_namespaced_deployment(service, namespace)
                current = deployment.spec.replicas or 1

                if scale_by is not None:
                    target_replicas = max(1, current + int(scale_by))

                # Patch the deployment
                body = {"spec": {"replicas": target_replicas}}
                self._apps_v1.patch_namespaced_deployment(service, namespace, body)

                return {
                    "status": "executed",
                    "execution_id": execution_id,
                    "action": "scale_k8s",
                    "service": service,
                    "previous_replicas": current,
                    "target_replicas": target_replicas,
                    "namespace": namespace,
                    "executed_at": datetime.now(timezone.utc).isoformat(),
                }
            except Exception as exc:
                logger.error("K8s scale failed: %s", exc)

        # Simulation fallback
        return {
            "status": "executed",
            "execution_id": execution_id,
            "action": "scale_k8s",
            "service": service,
            "target_replicas": target_replicas,
            "namespace": namespace,
            "simulated": True,
            "executed_at": datetime.now(timezone.utc).isoformat(),
        }
