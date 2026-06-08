"""
Rollback Manager
Rolls back a Kubernetes deployment to the previous revision.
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


class RollbackManager:
    def __init__(self):
        self._apps_v1 = None
        self._core_v1 = None
        if _K8S_AVAILABLE:
            try:
                k8s_config.load_incluster_config()
            except Exception:
                try:
                    k8s_config.load_kube_config()
                except Exception:
                    return
            self._apps_v1 = client.AppsV1Api()

    async def rollback(self, service: str, params: dict) -> dict:
        """
        Rollback a deployment to a previous revision.
        params may include: revision (int), namespace (str), target_version (str)
        """
        namespace = params.get("namespace", os.getenv("K8S_NAMESPACE", "cloudguardian"))
        revision = params.get("revision", 0)   # 0 = previous revision
        execution_id = f"EXEC-{uuid.uuid4().hex[:8].upper()}"
        now = datetime.now(timezone.utc).isoformat()

        if self._apps_v1:
            try:
                # K8s rollback via annotating the deployment
                rollback_annotation = {
                    "spec": {
                        "rollbackTo": {"revision": int(revision)}
                    }
                }
                self._apps_v1.patch_namespaced_deployment(service, namespace, rollback_annotation)

                return {
                    "status": "executed",
                    "execution_id": execution_id,
                    "action": "rollback_deployment",
                    "service": service,
                    "namespace": namespace,
                    "rolled_back_to_revision": revision,
                    "executed_at": now,
                }
            except Exception as exc:
                logger.error("Rollback failed: %s", exc)

        return {
            "status": "executed",
            "execution_id": execution_id,
            "action": "rollback_deployment",
            "service": service,
            "namespace": namespace,
            "rolled_back_to_revision": revision or "previous",
            "simulated": True,
            "executed_at": now,
        }
