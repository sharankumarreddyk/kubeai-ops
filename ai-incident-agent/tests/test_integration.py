"""Integration tests for the AI Incident Agent."""

import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from agent.alert_ingester import AlertIngester
from agent.ai_engine.base import Analysis, RemediationSuggestion, ActionType, RiskLevel
from agent.ai_engine.mock_engine import MockAIEngine
from agent.config import Settings
from agent.database.models import (
    ActionType as DBActionType,
    Alert,
    AlertSeverity,
    AlertStatus,
    EventType,
    Incident,
    IncidentEvent,
    IncidentPriority,
    IncidentStatus,
    RemediationAction,
    RemediationStatus,
)
from agent.database.repositories import (
    AlertRepository,
    CooldownRepository,
    IncidentRepository,
    RemediationRepository,
)
from agent.remediation.actions import (
    ActionResult,
    ActionStatus as RemediationActionStatus,
    RestartPodAction,
    ScaleDeploymentAction,
)


FIXTURES_DIR = Path(__file__).parent / "fixtures"

# Skip all database-dependent integration tests if greenlet is not available
try:
    import greenlet
    GREENLET_AVAILABLE = True
except ImportError:
    GREENLET_AVAILABLE = False

pytestmark = pytest.mark.skipif(
    not GREENLET_AVAILABLE,
    reason="greenlet library not available for async SQLAlchemy tests"
)


@pytest.mark.skipif(not GREENLET_AVAILABLE, reason="requires greenlet")
class TestEndToEndIncidentWorkflow:
    """End-to-end tests for the complete incident workflow."""

    @pytest.mark.asyncio
    async def test_alert_to_incident_to_remediation_workflow(
        self,
        db_session: AsyncSession,
        incident_repository: IncidentRepository,
        alert_repository: AlertRepository,
        remediation_repository: RemediationRepository,
        mock_kubernetes_client: MagicMock,
    ) -> None:
        """Test complete workflow from alert to incident to remediation."""
        # Step 1: Create an incident
        incident = await incident_repository.create(
            title="High CPU Usage on api-gateway",
            description="CPU usage exceeded 90% threshold",
            priority=IncidentPriority.P2,
            status=IncidentStatus.OPEN,
            metadata={"service": "api-gateway", "namespace": "production"},
        )
        await db_session.commit()
        assert incident.id is not None

        # Step 2: Add alert to incident
        alert = await alert_repository.create(
            fingerprint="cpu-alert-e2e-001",
            name="HighCPUUsage",
            starts_at=datetime.now(timezone.utc),
            severity=AlertSeverity.CRITICAL,
            status=AlertStatus.FIRING,
            labels={"service": "api-gateway", "namespace": "production"},
            incident_id=incident.id,
        )
        await db_session.commit()
        assert alert.incident_id == incident.id

        # Step 3: Add incident event
        event = await incident_repository.add_event(
            incident_id=incident.id,
            event_type=EventType.ALERT_ADDED,
            description="Alert HighCPUUsage added to incident",
            metadata={"alert_id": alert.id},
            actor="alert-ingester",
        )
        await db_session.commit()
        assert event.id is not None

        # Step 4: Update incident status to investigating
        updated_incident = await incident_repository.update_status(
            incident_id=incident.id,
            status=IncidentStatus.INVESTIGATING,
        )
        await db_session.commit()
        assert updated_incident.status == IncidentStatus.INVESTIGATING

        # Step 5: Create remediation action
        remediation = await remediation_repository.create(
            incident_id=incident.id,
            action_type=DBActionType.RESTART_POD,
            parameters={"pod_selector": {"app": "api-gateway"}, "namespace": "production"},
        )
        await db_session.commit()
        assert remediation.status == RemediationStatus.PENDING

        # Step 6: Approve remediation
        approved = await remediation_repository.approve(
            action_id=remediation.id,
            approved_by="oncall-engineer",
        )
        await db_session.commit()
        assert approved.status == RemediationStatus.APPROVED

        # Step 7: Execute remediation (simulated)
        executed = await remediation_repository.update_status(
            action_id=remediation.id,
            status=RemediationStatus.IN_PROGRESS,
            executed_by="ai-agent",
        )
        await db_session.commit()
        assert executed.executed_at is not None

        # Step 8: Complete remediation
        completed = await remediation_repository.update_status(
            action_id=remediation.id,
            status=RemediationStatus.COMPLETED,
            result_text="Successfully restarted 3 pods",
        )
        await db_session.commit()
        assert completed.completed_at is not None

        # Step 9: Resolve alert
        resolved_alert = await alert_repository.update_status(
            alert_id=alert.id,
            status=AlertStatus.RESOLVED,
        )
        await db_session.commit()
        assert resolved_alert.status == AlertStatus.RESOLVED

        # Step 10: Resolve incident
        resolved_incident = await incident_repository.update_status(
            incident_id=incident.id,
            status=IncidentStatus.RESOLVED,
        )
        await db_session.commit()
        assert resolved_incident.status == IncidentStatus.RESOLVED
        assert resolved_incident.resolved_at is not None

        # Verify final state
        final_incident = await incident_repository.get_by_id(
            incident.id,
            include_relations=True,
        )
        assert final_incident is not None
        assert len(final_incident.alerts) == 1
        assert len(final_incident.remediation_actions) == 1

    @pytest.mark.asyncio
    async def test_multiple_alerts_single_incident(
        self,
        db_session: AsyncSession,
        incident_repository: IncidentRepository,
        alert_repository: AlertRepository,
    ) -> None:
        """Test multiple alerts being associated with a single incident."""
        # Create incident
        incident = await incident_repository.create(
            title="Service Degradation",
            description="Multiple issues detected",
            priority=IncidentPriority.P1,
        )
        await db_session.commit()

        # Create multiple alerts
        alert_types = [
            ("HighCPU", AlertSeverity.CRITICAL),
            ("HighMemory", AlertSeverity.WARNING),
            ("HighLatency", AlertSeverity.WARNING),
        ]

        for i, (name, severity) in enumerate(alert_types):
            alert = await alert_repository.create(
                fingerprint=f"multi-alert-{i}",
                name=name,
                starts_at=datetime.now(timezone.utc) + timedelta(seconds=i),
                severity=severity,
                incident_id=incident.id,
            )
            await db_session.commit()

        # Get all alerts for incident
        alerts = await alert_repository.get_alerts_for_incident(incident.id)

        assert len(alerts) == 3
        assert any(a.severity == AlertSeverity.CRITICAL for a in alerts)

    @pytest.mark.asyncio
    async def test_ai_analysis_integration(
        self,
        db_session: AsyncSession,
        incident_repository: IncidentRepository,
        sample_logs_data: dict[str, Any],
    ) -> None:
        """Test AI engine analysis integration with incident."""
        # Create incident
        incident = await incident_repository.create(
            title="Database Connection Issues",
            description="Multiple database connection timeouts",
            priority=IncidentPriority.P2,
        )
        await db_session.commit()

        # Create mock AI engine
        ai_engine = MockAIEngine()

        # Perform analysis
        incident_data = {
            "id": incident.id,
            "title": incident.title,
            "description": incident.description,
            "priority": incident.priority.value,
        }

        analysis = await ai_engine.analyze_incident(
            incident=incident_data,
            logs=sample_logs_data.get("data", {}).get("result", []),
            metrics={"cpu": [0.8, 0.85, 0.9], "memory": [0.7, 0.75, 0.78]},
        )

        assert analysis.root_cause is not None
        assert analysis.confidence > 0

        # Update incident with root cause
        updated = await incident_repository.set_root_cause(
            incident_id=incident.id,
            root_cause=analysis.root_cause,
        )
        await db_session.commit()

        assert updated.root_cause == analysis.root_cause

        # Add analysis event
        await incident_repository.add_event(
            incident_id=incident.id,
            event_type=EventType.ROOT_CAUSE_IDENTIFIED,
            description=f"AI identified root cause with {analysis.confidence:.0%} confidence",
            metadata={
                "root_cause": analysis.root_cause,
                "confidence": analysis.confidence,
                "affected_services": analysis.affected_services,
            },
            actor="ai-engine",
        )
        await db_session.commit()


@pytest.mark.skipif(not GREENLET_AVAILABLE, reason="requires greenlet")
class TestCooldownIntegration:
    """Integration tests for cooldown functionality."""

    @pytest.mark.asyncio
    async def test_cooldown_prevents_duplicate_remediation(
        self,
        db_session: AsyncSession,
        cooldown_repository: CooldownRepository,
        remediation_repository: RemediationRepository,
        incident_repository: IncidentRepository,
    ) -> None:
        """Test that cooldown prevents duplicate remediation actions."""
        # Create incident
        incident = await incident_repository.create(
            title="Test Incident",
            priority=IncidentPriority.P3,
        )
        await db_session.commit()

        # Set cooldown for the resource
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=15)
        await cooldown_repository.create(
            resource_type="deployment",
            resource_name="api-gateway",
            action_type=DBActionType.RESTART_POD,
            expires_at=expires_at,
        )
        await db_session.commit()

        # Check cooldown before creating remediation
        is_cooling = await cooldown_repository.is_in_cooldown(
            resource_type="deployment",
            resource_name="api-gateway",
            action_type=DBActionType.RESTART_POD,
        )

        assert is_cooling is True

        # In a real scenario, we would skip creating the remediation
        # Here we just verify the cooldown check works

    @pytest.mark.asyncio
    async def test_cooldown_allows_after_expiry(
        self,
        db_session: AsyncSession,
        cooldown_repository: CooldownRepository,
    ) -> None:
        """Test that actions are allowed after cooldown expires."""
        # Create expired cooldown
        expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        await cooldown_repository.create(
            resource_type="deployment",
            resource_name="expired-service",
            action_type=DBActionType.RESTART_POD,
            expires_at=expires_at,
        )
        await db_session.commit()

        # Check cooldown
        is_cooling = await cooldown_repository.is_in_cooldown(
            resource_type="deployment",
            resource_name="expired-service",
            action_type=DBActionType.RESTART_POD,
        )

        assert is_cooling is False


@pytest.mark.skipif(not GREENLET_AVAILABLE, reason="requires greenlet")
class TestSearchAndQuery:
    """Integration tests for search and query functionality."""

    @pytest.mark.asyncio
    async def test_search_incidents_by_status(
        self,
        db_session: AsyncSession,
        incident_repository: IncidentRepository,
    ) -> None:
        """Test searching incidents by status."""
        # Create incidents with different statuses
        await incident_repository.create(
            title="Open Incident",
            status=IncidentStatus.OPEN,
        )
        await incident_repository.create(
            title="Investigating Incident",
            status=IncidentStatus.INVESTIGATING,
        )
        await incident_repository.create(
            title="Resolved Incident",
            status=IncidentStatus.RESOLVED,
        )
        await db_session.commit()

        # Search for open incidents
        open_incidents = await incident_repository.search(
            status=[IncidentStatus.OPEN, IncidentStatus.INVESTIGATING],
        )

        assert len(open_incidents) >= 2

    @pytest.mark.asyncio
    async def test_search_incidents_by_time_range(
        self,
        db_session: AsyncSession,
        incident_repository: IncidentRepository,
    ) -> None:
        """Test searching incidents by time range."""
        now = datetime.now(timezone.utc)

        # Create incidents
        await incident_repository.create(
            title="Recent Incident",
            status=IncidentStatus.OPEN,
        )
        await db_session.commit()

        # Search with time range
        results = await incident_repository.search(
            start_time=now - timedelta(hours=1),
            end_time=now + timedelta(hours=1),
        )

        assert len(results) >= 1

    @pytest.mark.asyncio
    async def test_search_incidents_by_priority(
        self,
        db_session: AsyncSession,
        incident_repository: IncidentRepository,
    ) -> None:
        """Test searching incidents by priority."""
        # Create incidents with different priorities
        await incident_repository.create(
            title="P1 Incident",
            priority=IncidentPriority.P1,
        )
        await incident_repository.create(
            title="P3 Incident",
            priority=IncidentPriority.P3,
        )
        await db_session.commit()

        # Search for critical incidents
        critical = await incident_repository.search(
            priority=[IncidentPriority.P1, IncidentPriority.P2],
        )

        assert all(
            i.priority in [IncidentPriority.P1, IncidentPriority.P2]
            for i in critical
        )

    @pytest.mark.asyncio
    async def test_search_incidents_by_text(
        self,
        db_session: AsyncSession,
        incident_repository: IncidentRepository,
    ) -> None:
        """Test searching incidents by text."""
        await incident_repository.create(
            title="Database connection timeout",
            description="PostgreSQL connection pool exhausted",
        )
        await incident_repository.create(
            title="High memory usage",
            description="Memory leak detected in cache service",
        )
        await db_session.commit()

        # Search for database-related incidents
        results = await incident_repository.search(search_text="database")

        assert len(results) >= 1
        assert any("database" in i.title.lower() for i in results)


@pytest.mark.skipif(not GREENLET_AVAILABLE, reason="requires greenlet")
class TestAlertIngesterIntegration:
    """Integration tests for AlertIngester with database."""

    @pytest.fixture
    def settings(self) -> Settings:
        """Create test settings."""
        return Settings(
            alert_dedup_window_seconds=60,
            incident_correlation_window_seconds=900,
        )

    @pytest.mark.asyncio
    async def test_ingester_with_fixtures(
        self,
        settings: Settings,
        sample_alert_data: dict[str, Any],
    ) -> None:
        """Test AlertIngester with fixture data."""
        ingester = AlertIngester(settings=settings)

        # Process alert
        incidents = await ingester.process_alertmanager_webhook(sample_alert_data)

        assert len(incidents) >= 1

        # Verify incident properties
        incident = incidents[0]
        assert incident.status == IncidentStatus.OPEN
        assert len(incident.alerts) >= 1
        assert len(incident.timeline) >= 1  # Should have CREATED event


@pytest.mark.skipif(not GREENLET_AVAILABLE, reason="requires greenlet")
class TestRemediationExecution:
    """Integration tests for remediation execution."""

    @pytest.mark.asyncio
    async def test_restart_pod_action_integration(
        self,
        mock_kubernetes_client: MagicMock,
    ) -> None:
        """Test RestartPodAction with mocked K8s client."""
        # Setup mock pod
        mock_pod = MagicMock()
        mock_pod.metadata.owner_references = [
            MagicMock(kind="ReplicaSet", name="api-gateway-rs")
        ]

        core_api = mock_kubernetes_client.CoreV1Api()
        core_api.read_namespaced_pod = AsyncMock(return_value=mock_pod)
        core_api.delete_namespaced_pod = AsyncMock()

        # Execute action
        action = RestartPodAction(
            k8s_client=mock_kubernetes_client,
            namespace="production",
        )

        # Validate first
        is_valid, _ = await action.validate(pod_name="api-gateway-abc123")
        assert is_valid is True

        # Execute
        result = await action.execute(
            pod_name="api-gateway-abc123",
            wait_for_ready=False,
        )

        assert result.status == RemediationActionStatus.SUCCESS
        assert result.details["deleted_pod"] == "api-gateway-abc123"

    @pytest.mark.asyncio
    async def test_scale_deployment_action_integration(
        self,
        mock_kubernetes_client: MagicMock,
    ) -> None:
        """Test ScaleDeploymentAction with mocked K8s client."""
        # Setup mock deployment
        mock_deployment = MagicMock()
        mock_deployment.spec.replicas = 2

        apps_api = mock_kubernetes_client.AppsV1Api()
        apps_api.read_namespaced_deployment = AsyncMock(return_value=mock_deployment)
        apps_api.patch_namespaced_deployment = AsyncMock()

        # Execute action
        action = ScaleDeploymentAction(
            k8s_client=mock_kubernetes_client,
            namespace="production",
        )

        result = await action.execute(
            deployment_name="api-gateway",
            replicas=5,
            wait_for_scale=False,
        )

        assert result.status == RemediationActionStatus.SUCCESS
        assert result.details["original_replicas"] == 2
        assert result.details["target_replicas"] == 5


@pytest.mark.skipif(not GREENLET_AVAILABLE, reason="requires greenlet")
class TestIncidentLifecycle:
    """Tests for the complete incident lifecycle."""

    @pytest.mark.asyncio
    async def test_incident_timeline_ordering(
        self,
        db_session: AsyncSession,
        incident_repository: IncidentRepository,
    ) -> None:
        """Test that incident events are ordered by timestamp."""
        incident = await incident_repository.create(
            title="Timeline Test",
            priority=IncidentPriority.P3,
        )
        await db_session.commit()

        # Add events with small delays
        events_to_add = [
            (EventType.CREATED, "Incident created"),
            (EventType.ALERT_ADDED, "Alert added"),
            (EventType.STATUS_CHANGED, "Status changed"),
            (EventType.ROOT_CAUSE_IDENTIFIED, "Root cause found"),
        ]

        for event_type, description in events_to_add:
            await incident_repository.add_event(
                incident_id=incident.id,
                event_type=event_type,
                description=description,
            )
            await asyncio.sleep(0.01)  # Small delay to ensure ordering

        await db_session.commit()

        # Fetch incident with events
        loaded = await incident_repository.get_by_id(
            incident.id,
            include_relations=True,
        )

        assert loaded is not None
        assert len(loaded.events) == len(events_to_add)

        # Verify chronological order
        for i in range(1, len(loaded.events)):
            assert loaded.events[i].timestamp >= loaded.events[i - 1].timestamp

    @pytest.mark.asyncio
    async def test_incident_with_multiple_remediations(
        self,
        db_session: AsyncSession,
        incident_repository: IncidentRepository,
        remediation_repository: RemediationRepository,
    ) -> None:
        """Test incident with multiple remediation attempts."""
        incident = await incident_repository.create(
            title="Multiple Remediation Test",
            priority=IncidentPriority.P2,
        )
        await db_session.commit()

        # First remediation fails
        first_action = await remediation_repository.create(
            incident_id=incident.id,
            action_type=DBActionType.RESTART_POD,
            parameters={"pod": "api-gateway-1"},
        )
        await remediation_repository.update_status(
            action_id=first_action.id,
            status=RemediationStatus.FAILED,
            error_message="Pod not found",
        )
        await db_session.commit()

        # Second remediation succeeds
        second_action = await remediation_repository.create(
            incident_id=incident.id,
            action_type=DBActionType.SCALE_DEPLOYMENT,
            parameters={"replicas": 5},
        )
        await remediation_repository.update_status(
            action_id=second_action.id,
            status=RemediationStatus.COMPLETED,
            result_text="Scaled to 5 replicas",
        )
        await db_session.commit()

        # Verify both actions exist
        actions = await remediation_repository.get_by_incident(incident.id)

        assert len(actions) == 2
        assert any(a.status == RemediationStatus.FAILED for a in actions)
        assert any(a.status == RemediationStatus.COMPLETED for a in actions)


@pytest.mark.skipif(not GREENLET_AVAILABLE, reason="requires greenlet")
class TestDataIntegrity:
    """Tests for data integrity and constraints."""

    @pytest.mark.asyncio
    async def test_cascade_delete_incident(
        self,
        db_session: AsyncSession,
        incident_repository: IncidentRepository,
        alert_repository: AlertRepository,
        remediation_repository: RemediationRepository,
    ) -> None:
        """Test that deleting incident cascades to related entities."""
        # Create incident with related data
        incident = await incident_repository.create(
            title="Cascade Test",
            priority=IncidentPriority.P3,
        )
        await db_session.commit()

        alert = await alert_repository.create(
            fingerprint="cascade-test-alert",
            name="TestAlert",
            starts_at=datetime.now(timezone.utc),
            incident_id=incident.id,
        )

        remediation = await remediation_repository.create(
            incident_id=incident.id,
            action_type=DBActionType.RESTART_POD,
        )

        event = await incident_repository.add_event(
            incident_id=incident.id,
            event_type=EventType.CREATED,
            description="Test event",
        )

        await db_session.commit()

        # Note: Full cascade delete test would require implementing delete
        # For now, verify relationships exist
        loaded = await incident_repository.get_by_id(
            incident.id,
            include_relations=True,
        )

        assert loaded is not None
        assert len(loaded.alerts) >= 1
        assert len(loaded.remediation_actions) >= 1
        assert len(loaded.events) >= 1
