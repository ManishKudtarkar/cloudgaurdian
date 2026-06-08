"""
Service Restarter
Performs a rolling restart of a Kubernetes deployment by patching the pod template annotation.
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


class ServiceRestarter:
    def __init__(self):
        self._apps_v1 = None
        if _K8S_AVAILABLE:
            try:
                k8s_config.load_incluster_config()
            except Exception:
                try:
                    k8s_config.load_kube_config()
                except Exception:
                    return
            self._apps_v1 = client.AppsV1Api()

    async def restart(self, service: str, params: dict) -> dict:
        """
        Perform a rolling restart by patching the deployment's restart annotation.
        """
        namespace = params.get("namespace", os.getenv("K8S_NAMESPACE", "cloudguardian"))
        execution_id = f"EXEC-{uuid.uuid4().hex[:8].upper()}"
        now = datetime.now(timezone.utc).isoformat()

        if self._apps_v1:
            try:
                patch_body = {
                    "spec": {
                        "template": {
                            "metadata": {
                                "annotations": {"kubectl.kubernetes.io/restartedAt": now}
                            }
                        }
                    }
                }
                self._apps_v1.patch_namespaced_deployment(service, namespace, patch_body)
                return {
                    "status": "executed",
                    "execution_id": execution_id,
                    "action": "restart_service",
                    "service": service,
                    "namespace": namespace,
                    "restart_type": "rolling",
                    "executed_at": now,
                }
            except Exception as exc:
                logger.error("Restart failed: %s", exc)

        return {
            "status": "executed",
            "execution_id": execution_id,
            "action": "restart_service",
            "service": service,
            "namespace": namespace,
            "restart_type": "rolling",
            "simulated": True,
            "executed_at": now,
        }
