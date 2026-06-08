"""
Unit tests for IsolationForestDetector
"""

import pytest
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../services/anomaly-detection-service"))

from models.isolation_forest.detector import IsolationForestDetector


@pytest.fixture
def detector():
    return IsolationForestDetector()


@pytest.fixture
def normal_metrics():
    return {"cpu_usage": 45.0, "memory_usage": 50.0, "latency_ms": 120.0, "error_rate": 0.01}


@pytest.fixture
def anomalous_metrics():
    return {"cpu_usage": 98.0, "memory_usage": 95.0, "latency_ms": 5000.0, "error_rate": 0.45}


class TestIsolationForestDetector:
    def test_predict_returns_dict(self, detector, normal_metrics):
        result = detector.predict(normal_metrics)
        assert isinstance(result, dict)
        assert "anomaly" in result
        assert "score" in result
        assert "model_used" in result

    def test_normal_metrics_not_anomalous(self, detector, normal_metrics):
        result = detector.predict(normal_metrics)
        assert result["anomaly"] is False
        assert result["score"] < 0.7

    def test_extreme_metrics_flagged(self, detector, anomalous_metrics):
        result = detector.predict(anomalous_metrics)
        assert result["anomaly"] is True
        assert result["score"] > 0.5

    def test_score_in_range(self, detector, normal_metrics):
        result = detector.predict(normal_metrics)
        assert 0.0 <= result["score"] <= 1.0

    def test_fit_with_empty_data_no_crash(self, detector):
        detector.fit([])  # Should not raise

    def test_fit_with_training_data(self, detector):
        data = [
            {"cpu_usage": 45.0, "memory_usage": 50.0, "latency_ms": 100.0, "error_rate": 0.01}
            for _ in range(50)
        ]
        detector.fit(data)
        assert detector._fitted is True

    def test_model_used_field(self, detector, normal_metrics):
        result = detector.predict(normal_metrics)
        assert result["model_used"] == "isolation_forest"
