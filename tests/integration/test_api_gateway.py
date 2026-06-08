"""
Integration tests for API Gateway
Runs against a live docker-compose environment.
"""

import os
import pytest
import httpx

BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000")
API_URL = f"{BASE_URL}/api/v1"


@pytest.fixture(scope="session")
def auth_token():
    """Obtain a JWT token for test requests."""
    response = httpx.post(f"{API_URL}/auth/login", json={
        "email": "admin@cloudguardian.ai",
        "password": "SecurePassword123"
    })
    if response.status_code == 200:
        return response.json()["access_token"]
    return "test-token"  # fallback for environments without seeded DB


@pytest.fixture
def client(auth_token):
    return httpx.Client(
        base_url=BASE_URL,
        headers={"Authorization": f"Bearer {auth_token}"},
        timeout=30.0,
    )


class TestHealthEndpoints:
    def test_health(self):
        resp = httpx.get(f"{BASE_URL}/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "healthy"

    def test_db_health(self):
        resp = httpx.get(f"{BASE_URL}/db-health")
        assert resp.status_code == 200

    def test_kafka_health(self):
        resp = httpx.get(f"{BASE_URL}/kafka-health")
        assert resp.status_code == 200


class TestDashboard:
    def test_overview(self, client):
        resp = client.get(f"{API_URL}/dashboard/overview")
        assert resp.status_code == 200
        data = resp.json()
        assert "active_incidents" in data
        assert "healthy_services" in data


class TestIncidents:
    def test_list_incidents(self, client):
        resp = client.get(f"{API_URL}/incidents")
        assert resp.status_code == 200

    def test_create_incident(self, client):
        resp = client.post(f"{API_URL}/incidents", json={
            "title": "Test Incident",
            "severity": "medium",
        })
        assert resp.status_code in (200, 201)
        data = resp.json()
        assert "incident_id" in data or "id" in data

    def test_list_incidents_filtered(self, client):
        resp = client.get(f"{API_URL}/incidents", params={"status": "open", "severity": "high"})
        assert resp.status_code == 200


class TestTelemetry:
    def test_submit_metric(self, client):
        resp = client.post(f"{API_URL}/telemetry/metrics", json={
            "service": "test-service",
            "cpu_usage": 45.2,
            "memory_usage": 61.8,
            "timestamp": "2026-06-08T12:00:00Z",
        })
        assert resp.status_code == 200

    def test_submit_log(self, client):
        resp = client.post(f"{API_URL}/telemetry/logs", json={
            "service": "test-service",
            "level": "ERROR",
            "message": "Database connection failed",
            "timestamp": "2026-06-08T12:00:00Z",
        })
        assert resp.status_code == 200


class TestMonitoring:
    def test_services_health(self, client):
        resp = client.get(f"{API_URL}/monitoring/services")
        assert resp.status_code == 200
