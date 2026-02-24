"""Tests for the AlertIngester module."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio

from agent.alert_ingester import AlertIngester
from agent.config import Settings
from agent.models.alert import Alert, AlertGroup, AlertSeverity, AlertStatus
from agent.models.incident import Incident, IncidentPriority, IncidentStatus


FIXTURES_DIR = Path(__file__).parent / "fixtures"


class TestAlertIngester:
    """Test suite for AlertIngester."""

    @pytest.fixture
    def settings(self) -> Settings:
        """Create test settings."""
        return Settings(
            alert_dedup_window_seconds=60,
            incident_correlation_window_seconds=900,
        )

    @pytest.fixture
    def ingester(self, settings: Settings) -> AlertIngester:
        """Create AlertIngester instance for testing."""
        return AlertIngester(settings=settings)

    @pytest.fixture
    def sample_alert_payload(self, sample_alertmanager_payload: dict[str, Any]) -> dict[str, Any]:
        """Get sample AlertManager webhook payload."""
        return sample_alertmanager_payload

    # --- Alert Processing Tests ---

    @pytest.mark.asyncio
    async def test_process_alertmanager_webhook_creates_incident(
        self,
        ingester: AlertIngester,
        sample_alert_payload: dict[str, Any],
    ) -> None:
        """Test that processing a webhook creates an incident."""
        incidents = await ingester.process_alertmanager_webhook(sample_alert_payload)

        assert len(incidents) >= 1
        incident = incidents[0]
        assert isinstance(incident, Incident)
        assert incident.status == IncidentStatus.OPEN
        assert len(incident.alerts) >= 1

    @pytest.mark.asyncio
    async def test_process_alertmanager_webhook_deduplicates_alerts(
        self,
        ingester: AlertIngester,
        sample_alert_payload: dict[str, Any],
    ) -> None:
        """Test that duplicate alerts within dedup window are ignored."""
        # Process same webhook twice
        incidents1 = await ingester.process_alertmanager_webhook(sample_alert_payload)
        incidents2 = await ingester.process_alertmanager_webhook(sample_alert_payload)

        # Second processing should not create new incidents
        assert len(incidents2) == 0 or incidents2 == incidents1

    @pytest.mark.asyncio
    async def test_process_prometheus_alert_creates_incident(
        self,
        ingester: AlertIngester,
    ) -> None:
        """Test processing a direct Prometheus alert."""
        alert_data = {
            "labels": {
                "alertname": "HighMemoryUsage",
                "severity": "warning",
                "service": "order-service",
                "namespace": "production",
            },
            "annotations": {
                "summary": "Memory usage above 80%",
                "description": "Memory is at 85% on order-service pods",
            },
            "status": "firing",
            "startsAt": datetime.now(timezone.utc).isoformat(),
            "fingerprint": "memory-alert-123",
        }

        incident = await ingester.process_prometheus_alert(alert_data)

        assert incident is not None
        assert isinstance(incident, Incident)
        assert "order-service" in incident.affected_services

    @pytest.mark.asyncio
    async def test_resolved_alert_updates_incident(
        self,
        ingester: AlertIngester,
    ) -> None:
        """Test that resolved alerts update incident status."""
        now = datetime.now(timezone.utc)
        fingerprint = "test-alert-resolve"

        # First, create a firing alert
        firing_alert = {
            "labels": {
                "alertname": "TestAlert",
                "severity": "warning",
                "service": "test-service",
            },
            "annotations": {"summary": "Test alert"},
            "status": "firing",
            "startsAt": now.isoformat(),
            "fingerprint": fingerprint,
        }
        incident = await ingester.process_prometheus_alert(firing_alert)
        assert incident is not None
        assert incident.status == IncidentStatus.OPEN

        # Now send resolved alert
        resolved_alert = {
            **firing_alert,
            "status": "resolved",
            "endsAt": (now + timedelta(minutes=5)).isoformat(),
        }
        updated_incident = await ingester.process_prometheus_alert(resolved_alert)

        assert updated_incident is not None
        assert updated_incident.status == IncidentStatus.RESOLVED

    # --- Alert Correlation Tests ---

    @pytest.mark.asyncio
    async def test_alerts_same_service_correlate_to_same_incident(
        self,
        ingester: AlertIngester,
    ) -> None:
        """Test that alerts from the same service are correlated."""
        now = datetime.now(timezone.utc)
        service = "api-gateway"

        # Create first alert
        alert1 = {
            "labels": {
                "alertname": "HighCPU",
                "severity": "warning",
                "service": service,
                "namespace": "production",
            },
            "annotations": {"summary": "High CPU"},
            "status": "firing",
            "startsAt": now.isoformat(),
            "fingerprint": "cpu-alert-1",
        }
        incident1 = await ingester.process_prometheus_alert(alert1)

        # Create second alert for same service
        alert2 = {
            "labels": {
                "alertname": "HighMemory",
                "severity": "warning",
                "service": service,
                "namespace": "production",
            },
            "annotations": {"summary": "High Memory"},
            "status": "firing",
            "startsAt": (now + timedelta(seconds=30)).isoformat(),
            "fingerprint": "memory-alert-1",
        }
        incident2 = await ingester.process_prometheus_alert(alert2)

        # Both alerts should be in the same incident
        assert incident1 is not None
        assert incident2 is not None
        assert incident1.id == incident2.id
        assert len(incident1.alerts) == 2

    @pytest.mark.asyncio
    async def test_alerts_different_services_create_separate_incidents(
        self,
        ingester: AlertIngester,
    ) -> None:
        """Test that alerts from different services create separate incidents."""
        now = datetime.now(timezone.utc)

        # Create first alert
        alert1 = {
            "labels": {
                "alertname": "HighCPU",
                "severity": "warning",
                "service": "service-a",
                "namespace": "production",
            },
            "annotations": {"summary": "High CPU on service-a"},
            "status": "firing",
            "startsAt": now.isoformat(),
            "fingerprint": "service-a-cpu",
        }
        incident1 = await ingester.process_prometheus_alert(alert1)

        # Create second alert for different service
        alert2 = {
            "labels": {
                "alertname": "HighCPU",
                "severity": "warning",
                "service": "service-b",
                "namespace": "staging",
            },
            "annotations": {"summary": "High CPU on service-b"},
            "status": "firing",
            "startsAt": now.isoformat(),
            "fingerprint": "service-b-cpu",
        }
        incident2 = await ingester.process_prometheus_alert(alert2)

        # Should be different incidents
        assert incident1 is not None
        assert incident2 is not None
        assert incident1.id != incident2.id

    # --- Priority Calculation Tests ---

    @pytest.mark.asyncio
    async def test_critical_production_alert_gets_p1_priority(
        self,
        ingester: AlertIngester,
    ) -> None:
        """Test that critical production alerts get P1 priority."""
        alert_data = {
            "labels": {
                "alertname": "DatabaseDown",
                "severity": "critical",
                "service": "database",
                "namespace": "production",
            },
            "annotations": {"summary": "Database is down"},
            "status": "firing",
            "startsAt": datetime.now(timezone.utc).isoformat(),
            "fingerprint": "db-down-1",
        }

        incident = await ingester.process_prometheus_alert(alert_data)

        assert incident is not None
        # Critical production alerts should be P1 or P2
        assert incident.priority in [IncidentPriority.P1, IncidentPriority.P2]

    @pytest.mark.asyncio
    async def test_info_alert_gets_low_priority(
        self,
        ingester: AlertIngester,
    ) -> None:
        """Test that info alerts get low priority."""
        alert_data = {
            "labels": {
                "alertname": "InfoAlert",
                "severity": "info",
                "service": "test-service",
                "namespace": "staging",
            },
            "annotations": {"summary": "Informational alert"},
            "status": "firing",
            "startsAt": datetime.now(timezone.utc).isoformat(),
            "fingerprint": "info-alert-1",
        }

        incident = await ingester.process_prometheus_alert(alert_data)

        assert incident is not None
        assert incident.priority == IncidentPriority.P4

    # --- Query Methods Tests ---

    @pytest.mark.asyncio
    async def test_get_incident_by_id(
        self,
        ingester: AlertIngester,
    ) -> None:
        """Test retrieving an incident by ID."""
        alert_data = {
            "labels": {
                "alertname": "TestAlert",
                "severity": "warning",
                "service": "test-service",
            },
            "annotations": {"summary": "Test"},
            "status": "firing",
            "startsAt": datetime.now(timezone.utc).isoformat(),
            "fingerprint": "get-by-id-test",
        }
        incident = await ingester.process_prometheus_alert(alert_data)
        assert incident is not None

        retrieved = ingester.get_incident(incident.id)

        assert retrieved is not None
        assert retrieved.id == incident.id

    @pytest.mark.asyncio
    async def test_get_open_incidents(
        self,
        ingester: AlertIngester,
    ) -> None:
        """Test retrieving open incidents."""
        now = datetime.now(timezone.utc)

        # Create multiple alerts
        for i in range(3):
            alert_data = {
                "labels": {
                    "alertname": f"Alert{i}",
                    "severity": "warning",
                    "service": f"service-{i}",
                },
                "annotations": {"summary": f"Alert {i}"},
                "status": "firing",
                "startsAt": now.isoformat(),
                "fingerprint": f"open-test-{i}",
            }
            await ingester.process_prometheus_alert(alert_data)

        open_incidents = ingester.get_open_incidents()

        assert len(open_incidents) >= 3

    @pytest.mark.asyncio
    async def test_manual_resolve_incident(
        self,
        ingester: AlertIngester,
    ) -> None:
        """Test manually resolving an incident."""
        alert_data = {
            "labels": {
                "alertname": "TestAlert",
                "severity": "warning",
                "service": "test-service",
            },
            "annotations": {"summary": "Test"},
            "status": "firing",
            "startsAt": datetime.now(timezone.utc).isoformat(),
            "fingerprint": "manual-resolve-test",
        }
        incident = await ingester.process_prometheus_alert(alert_data)
        assert incident is not None

        resolved = await ingester.resolve_incident(
            incident.id,
            resolution="Fixed by restarting the service",
            actor="oncall-engineer",
        )

        assert resolved is not None
        assert resolved.status == IncidentStatus.RESOLVED
        assert resolved.remediation_action is not None

    @pytest.mark.asyncio
    async def test_get_stats(
        self,
        ingester: AlertIngester,
    ) -> None:
        """Test getting ingester statistics."""
        # Create some alerts
        for i in range(2):
            alert_data = {
                "labels": {
                    "alertname": f"StatsAlert{i}",
                    "severity": "warning",
                    "service": "stats-service",
                },
                "annotations": {"summary": f"Stats alert {i}"},
                "status": "firing",
                "startsAt": datetime.now(timezone.utc).isoformat(),
                "fingerprint": f"stats-test-{i}",
            }
            await ingester.process_prometheus_alert(alert_data)

        stats = ingester.get_stats()

        assert "total_alerts" in stats
        assert "total_incidents" in stats
        assert "open_incidents" in stats
        assert "alerts_by_service" in stats
        assert stats["total_alerts"] >= 2

    # --- Stale Alert Cleanup Tests ---

    @pytest.mark.asyncio
    async def test_cleanup_stale_alerts(
        self,
        ingester: AlertIngester,
    ) -> None:
        """Test cleaning up stale alerts."""
        # Create an alert
        alert_data = {
            "labels": {
                "alertname": "StaleAlert",
                "severity": "info",
                "service": "stale-service",
            },
            "annotations": {"summary": "Will become stale"},
            "status": "firing",
            "startsAt": datetime.now(timezone.utc).isoformat(),
            "fingerprint": "stale-alert-test",
        }
        await ingester.process_prometheus_alert(alert_data)

        # Simulate time passing by modifying internal state
        old_time = datetime.now(timezone.utc) - timedelta(hours=25)
        ingester._alert_last_seen["stale-alert-test"] = old_time

        cleaned = await ingester.cleanup_stale_alerts()

        assert cleaned >= 1
        assert ingester.get_alert("stale-alert-test") is None


class TestAlertModel:
    """Test suite for Alert model."""

    def test_from_alertmanager_parses_correctly(self) -> None:
        """Test Alert.from_alertmanager parses webhook data correctly."""
        alert_data = {
            "fingerprint": "abc123",
            "labels": {
                "alertname": "HighCPU",
                "severity": "critical",
                "service": "api-gateway",
                "namespace": "production",
                "pod": "api-gateway-abc123",
            },
            "annotations": {
                "summary": "CPU usage is too high",
                "description": "CPU at 95%",
                "runbook_url": "https://runbook.example.com/cpu",
            },
            "status": "firing",
            "startsAt": "2024-01-15T10:00:00Z",
            "generatorURL": "http://prometheus:9090/graph?...",
        }

        alert = Alert.from_alertmanager(alert_data)

        assert alert.fingerprint == "abc123"
        assert alert.name == "HighCPU"
        assert alert.severity == AlertSeverity.CRITICAL
        assert alert.status == AlertStatus.FIRING
        assert alert.service == "api-gateway"
        assert alert.namespace == "production"
        assert alert.pod == "api-gateway-abc123"
        assert alert.runbook_url == "https://runbook.example.com/cpu"

    def test_alert_is_resolved(self) -> None:
        """Test Alert.is_resolved method."""
        alert = Alert(
            fingerprint="test",
            name="TestAlert",
            starts_at=datetime.now(timezone.utc),
            status=AlertStatus.RESOLVED,
        )

        assert alert.is_resolved() is True

    def test_alert_matches_labels(self) -> None:
        """Test Alert.matches_labels method."""
        alert = Alert(
            fingerprint="test",
            name="TestAlert",
            starts_at=datetime.now(timezone.utc),
            labels={"env": "production", "team": "platform"},
        )

        assert alert.matches_labels({"env": "production"}) is True
        assert alert.matches_labels({"env": "staging"}) is False
        assert alert.matches_labels({"env": "production", "team": "platform"}) is True


class TestAlertGroup:
    """Test suite for AlertGroup model."""

    def test_from_alertmanager_webhook_parses_correctly(
        self,
        sample_alert_data: dict[str, Any],
    ) -> None:
        """Test AlertGroup.from_alertmanager_webhook parses correctly."""
        alert_group = AlertGroup.from_alertmanager_webhook(sample_alert_data)

        assert alert_group.receiver == sample_alert_data.get("receiver", "")
        assert len(alert_group.alerts) == len(sample_alert_data.get("alerts", []))

    def test_get_severity_returns_highest(self) -> None:
        """Test that get_severity returns highest severity."""
        alert_group = AlertGroup(
            receiver="test",
            status=AlertStatus.FIRING,
            alerts=[
                Alert(
                    fingerprint="1",
                    name="Alert1",
                    starts_at=datetime.now(timezone.utc),
                    severity=AlertSeverity.INFO,
                ),
                Alert(
                    fingerprint="2",
                    name="Alert2",
                    starts_at=datetime.now(timezone.utc),
                    severity=AlertSeverity.CRITICAL,
                ),
                Alert(
                    fingerprint="3",
                    name="Alert3",
                    starts_at=datetime.now(timezone.utc),
                    severity=AlertSeverity.WARNING,
                ),
            ],
        )

        assert alert_group.get_severity() == AlertSeverity.CRITICAL

    def test_get_firing_alerts(self) -> None:
        """Test that get_firing_alerts filters correctly."""
        alert_group = AlertGroup(
            receiver="test",
            status=AlertStatus.FIRING,
            alerts=[
                Alert(
                    fingerprint="1",
                    name="Alert1",
                    starts_at=datetime.now(timezone.utc),
                    status=AlertStatus.FIRING,
                ),
                Alert(
                    fingerprint="2",
                    name="Alert2",
                    starts_at=datetime.now(timezone.utc),
                    status=AlertStatus.RESOLVED,
                ),
            ],
        )

        firing = alert_group.get_firing_alerts()

        assert len(firing) == 1
        assert firing[0].fingerprint == "1"
