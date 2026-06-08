"""
Unit tests for LogParser
"""

import pytest
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../services/log-analytics-service"))

from parsers.log_parser import LogParser


@pytest.fixture
def parser():
    return LogParser()


class TestLogParser:
    def test_parse_json_log(self, parser):
        raw = '{"level":"ERROR","message":"Database timeout","service":"payment-service","timestamp":"2026-06-08T12:00:00Z"}'
        result = parser.parse(raw)
        assert result["level"] == "ERROR"
        assert result["message"] == "Database timeout"
        assert result["service"] == "payment-service"
        assert result["format"] == "json"

    def test_parse_plain_log(self, parser):
        raw = "2026-06-08T12:00:00Z ERROR auth-service Connection refused"
        result = parser.parse(raw)
        assert result["level"] == "ERROR"
        assert "Connection refused" in result["message"]

    def test_parse_kv_log(self, parser):
        raw = 'level=ERROR service=api-gateway message="Connection pool exhausted" ts=2026-06-08T12:00:00Z'
        result = parser.parse(raw)
        assert result["level"] == "ERROR"
        assert result["service"] == "api-gateway"

    def test_extract_level_defaults_to_info(self, parser):
        assert parser.extract_level("") == "INFO"
        assert parser.extract_level("some random text") == "INFO"

    def test_extract_level_case_insensitive(self, parser):
        assert parser.extract_level("error occurred") == "ERROR"
        assert parser.extract_level("WARNING: disk space low") == "WARN"
        assert parser.extract_level("CRITICAL failure") == "CRITICAL"

    def test_extract_timestamp_iso(self, parser):
        ts = parser.extract_timestamp("2026-06-08T12:00:00Z")
        assert "2026-06-08" in ts

    def test_extract_timestamp_epoch(self, parser):
        ts = parser.extract_timestamp("1749380000")
        assert "2025" in ts or "2026" in ts  # epoch range check

    def test_extract_service_from_key(self, parser):
        svc = parser.extract_service("service=payment-api connected")
        assert svc == "payment-api"

    def test_parse_empty_log(self, parser):
        result = parser.parse("")
        assert result["format"] == "empty"
        assert result["level"] == "INFO"

    def test_parse_json_array(self, parser):
        raw = '[{"message":"test","level":"DEBUG","service":"svc"}]'
        result = parser.parse(raw)
        assert result["level"] == "DEBUG"
        assert result["service"] == "svc"
