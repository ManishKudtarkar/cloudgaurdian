"""
Dependency Graph Builder
Maintains a directed graph of service dependencies.
Used by RCA to trace failure propagation paths.
"""

from __future__ import annotations

from typing import Any


class DependencyGraphBuilder:
    """
    Builds and queries a service dependency graph.
    Graph is stored as an adjacency list: {service: [dependency1, dependency2, ...]}
    """

    def __init__(self):
        self._graph: dict[str, list[str]] = {}
        self._metadata: dict[str, dict] = {}

    def initialise_default_topology(self) -> None:
        """Seed with a realistic microservice topology."""
        topology = {
            "api-gateway": ["auth-service", "payment-service", "notification-service", "user-service"],
            "auth-service": ["postgres", "redis"],
            "payment-service": ["postgres", "redis", "auth-service", "notification-service"],
            "notification-service": ["redis", "email-gateway", "slack-gateway"],
            "user-service": ["postgres", "redis"],
            "log-analytics-service": ["kafka", "elasticsearch"],
            "anomaly-detection-service": ["kafka", "postgres"],
            "rca-service": ["postgres", "redis"],
            "remediation-service": ["kubernetes-api", "postgres"],
            "telemetry-service": ["kafka", "prometheus"],
        }
        self._graph = topology

    def update_topology(self, topology: dict[str, list[str]]) -> None:
        self._graph.update(topology)

    def get_dependencies(self, service: str) -> list[str]:
        """Return direct dependencies of a service."""
        return self._graph.get(service, [])

    def get_dependents(self, service: str) -> list[str]:
        """Return services that depend on this service (reverse edges)."""
        return [svc for svc, deps in self._graph.items() if service in deps]

    def find_failure_path(self, origin_service: str) -> list[str]:
        """
        BFS to find all services affected if origin_service fails.
        Returns the blast-radius path.
        """
        visited = set()
        queue = [origin_service]
        path = []

        while queue:
            svc = queue.pop(0)
            if svc in visited:
                continue
            visited.add(svc)
            path.append(svc)
            dependents = self.get_dependents(svc)
            queue.extend(dependents)

        return path

    def find_root_service(self, affected_service: str) -> list[str]:
        """
        Trace upstream to find services that could cause failures in affected_service.
        Returns possible root service candidates.
        """
        visited = set()
        queue = list(self.get_dependencies(affected_service))
        candidates = []

        while queue:
            svc = queue.pop(0)
            if svc in visited:
                continue
            visited.add(svc)
            deps = self.get_dependencies(svc)
            if not deps:
                candidates.append(svc)  # Leaf node = infrastructure service
            else:
                candidates.append(svc)
                queue.extend(deps)

        return candidates[:5]  # Top 5 candidates

    def get_graph_json(self) -> dict[str, Any]:
        nodes = list({svc for svc in self._graph} | {dep for deps in self._graph.values() for dep in deps})
        edges = [
            {"source": svc, "target": dep}
            for svc, deps in self._graph.items()
            for dep in deps
        ]
        return {"nodes": [{"id": n} for n in nodes], "edges": edges}

    def get_service_depth(self, service: str) -> int:
        """Compute how deep in the dependency chain a service sits."""
        if service not in self._graph:
            return 0
        visited = set()

        def _depth(svc: str) -> int:
            if svc in visited or svc not in self._graph:
                return 0
            visited.add(svc)
            return 1 + max((_depth(dep) for dep in self._graph[svc]), default=0)

        return _depth(service)
