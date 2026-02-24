"""Tests for the Remediation module."""

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from agent.database.models import (
    ActionType,
    CooldownEntry,
    Incident,
    IncidentPriority,
    IncidentStatus,
    RemediationAction,
    RemediationStatus,
)
from agent.database.repositories import (
    CooldownRepository,
    IncidentRepository,
    RemediationRepository,
)
from agent.remediation.actions import (
    ACTION_REGISTRY,
    ActionResult,
    ActionStatus,
    ApplyResourceLimitsAction,
    BaseAction,
    CordonNodeAction,
    DrainNodeAction,
    RestartDeploymentAction,
    RestartPodAction,
    RollbackDeploymentAction,
    ScaleDeploymentAction,
    get_action_class,
)
from agent.remediation.cooldown import CooldownManager
from agent.remediation.validators import ValidationChain, ValidateResourceExists

# Skip database-dependent tests if greenlet is not available
try:
    import greenlet
    GREENLET_AVAILABLE = True
except ImportError:
    GREENLET_AVAILABLE = False


@pytest.mark.skipif(not GREENLET_AVAILABLE, reason="requires greenlet")
class TestRemediationRepository:
    """Test suite for RemediationRepository."""

    @pytest.mark.asyncio
    async def test_create_remediation_action(
        self,
        remediation_repository: RemediationRepository,
        sample_incident: Incident,
        db_session: AsyncSession,
    ) -> None:
        """Test creating a remediation action."""
        action = await remediation_repository.create(
            incident_id=sample_incident.id,
            action_type=ActionType.RESTART_POD,
            parameters={"pod_name": "api-gateway-abc123", "namespace": "production"},
        )
        await db_session.commit()

        assert action is not None
        assert action.id is not None
        assert action.incident_id == sample_incident.id
        assert action.action_type == ActionType.RESTART_POD
        assert action.status == RemediationStatus.PENDING

    @pytest.mark.asyncio
    async def test_get_by_id(
        self,
        remediation_repository: RemediationRepository,
        sample_remediation: RemediationAction,
    ) -> None:
        """Test getting remediation action by ID."""
        retrieved = await remediation_repository.get_by_id(sample_remediation.id)

        assert retrieved is not None
        assert retrieved.id == sample_remediation.id

    @pytest.mark.asyncio
    async def test_get_by_incident(
        self,
        remediation_repository: RemediationRepository,
        sample_incident: Incident,
        db_session: AsyncSession,
    ) -> None:
        """Test getting remediation actions by incident."""
        # Create multiple actions
        await remediation_repository.create(
            incident_id=sample_incident.id,
            action_type=ActionType.RESTART_POD,
            parameters={"pod": "pod1"},
        )
        await remediation_repository.create(
            incident_id=sample_incident.id,
            action_type=ActionType.SCALE_DEPLOYMENT,
            parameters={"replicas": 5},
        )
        await db_session.commit()

        actions = await remediation_repository.get_by_incident(sample_incident.id)

        assert len(actions) >= 2

    @pytest.mark.asyncio
    async def test_update_status(
        self,
        remediation_repository: RemediationRepository,
        sample_remediation: RemediationAction,
        db_session: AsyncSession,
    ) -> None:
        """Test updating remediation action status."""
        updated = await remediation_repository.update_status(
            action_id=sample_remediation.id,
            status=RemediationStatus.IN_PROGRESS,
        )
        await db_session.commit()

        assert updated is not None
        assert updated.status == RemediationStatus.IN_PROGRESS
        assert updated.executed_at is not None

    @pytest.mark.asyncio
    async def test_update_status_with_result(
        self,
        remediation_repository: RemediationRepository,
        sample_remediation: RemediationAction,
        db_session: AsyncSession,
    ) -> None:
        """Test updating status with result text."""
        updated = await remediation_repository.update_status(
            action_id=sample_remediation.id,
            status=RemediationStatus.COMPLETED,
            result_text="Successfully restarted 3 pods",
            executed_by="ai-agent",
        )
        await db_session.commit()

        assert updated is not None
        assert updated.status == RemediationStatus.COMPLETED
        assert updated.result == "Successfully restarted 3 pods"
        assert updated.executed_by == "ai-agent"
        assert updated.completed_at is not None

    @pytest.mark.asyncio
    async def test_update_status_failed_with_error(
        self,
        remediation_repository: RemediationRepository,
        sample_remediation: RemediationAction,
        db_session: AsyncSession,
    ) -> None:
        """Test updating status to failed with error message."""
        updated = await remediation_repository.update_status(
            action_id=sample_remediation.id,
            status=RemediationStatus.FAILED,
            error_message="Kubernetes API error: 503 Service Unavailable",
        )
        await db_session.commit()

        assert updated is not None
        assert updated.status == RemediationStatus.FAILED
        assert "503" in updated.error_message

    @pytest.mark.asyncio
    async def test_approve_action(
        self,
        remediation_repository: RemediationRepository,
        sample_remediation: RemediationAction,
        db_session: AsyncSession,
    ) -> None:
        """Test approving a remediation action."""
        approved = await remediation_repository.approve(
            action_id=sample_remediation.id,
            approved_by="oncall-engineer@example.com",
        )
        await db_session.commit()

        assert approved is not None
        assert approved.status == RemediationStatus.APPROVED
        assert approved.approved_by == "oncall-engineer@example.com"

    @pytest.mark.asyncio
    async def test_get_pending_actions(
        self,
        remediation_repository: RemediationRepository,
        sample_incident: Incident,
        db_session: AsyncSession,
    ) -> None:
        """Test getting pending remediation actions."""
        # Create pending actions
        await remediation_repository.create(
            incident_id=sample_incident.id,
            action_type=ActionType.RESTART_POD,
            status=RemediationStatus.PENDING,
        )
        await remediation_repository.create(
            incident_id=sample_incident.id,
            action_type=ActionType.SCALE_DEPLOYMENT,
            status=RemediationStatus.APPROVED,
        )
        await db_session.commit()

        pending = await remediation_repository.get_pending_actions()

        assert len(pending) >= 2
        for action in pending:
            assert action.status in [RemediationStatus.PENDING, RemediationStatus.APPROVED]


@pytest.mark.skipif(not GREENLET_AVAILABLE, reason="requires greenlet")
class TestCooldownRepository:
    """Test suite for CooldownRepository."""

    @pytest.mark.asyncio
    async def test_create_cooldown_entry(
        self,
        cooldown_repository: CooldownRepository,
        db_session: AsyncSession,
    ) -> None:
        """Test creating a cooldown entry."""
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=15)

        entry = await cooldown_repository.create(
            resource_type="deployment",
            resource_name="api-gateway",
            action_type=ActionType.RESTART_POD,
            expires_at=expires_at,
            metadata={"triggered_by": "high-cpu-alert"},
        )
        await db_session.commit()

        assert entry is not None
        assert entry.resource_type == "deployment"
        assert entry.resource_name == "api-gateway"
        assert entry.expires_at == expires_at

    @pytest.mark.asyncio
    async def test_is_in_cooldown_true(
        self,
        cooldown_repository: CooldownRepository,
        db_session: AsyncSession,
    ) -> None:
        """Test is_in_cooldown returns True for active cooldown."""
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=15)

        await cooldown_repository.create(
            resource_type="pod",
            resource_name="test-pod",
            action_type=ActionType.RESTART_POD,
            expires_at=expires_at,
        )
        await db_session.commit()

        is_cooling = await cooldown_repository.is_in_cooldown(
            resource_type="pod",
            resource_name="test-pod",
            action_type=ActionType.RESTART_POD,
        )

        assert is_cooling is True

    @pytest.mark.asyncio
    async def test_is_in_cooldown_false_when_expired(
        self,
        cooldown_repository: CooldownRepository,
        db_session: AsyncSession,
    ) -> None:
        """Test is_in_cooldown returns False for expired cooldown."""
        expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)

        await cooldown_repository.create(
            resource_type="pod",
            resource_name="expired-pod",
            action_type=ActionType.RESTART_POD,
            expires_at=expires_at,
        )
        await db_session.commit()

        is_cooling = await cooldown_repository.is_in_cooldown(
            resource_type="pod",
            resource_name="expired-pod",
            action_type=ActionType.RESTART_POD,
        )

        assert is_cooling is False

    @pytest.mark.asyncio
    async def test_get_cooldown(
        self,
        cooldown_repository: CooldownRepository,
        db_session: AsyncSession,
    ) -> None:
        """Test getting active cooldown entry."""
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=10)

        created = await cooldown_repository.create(
            resource_type="deployment",
            resource_name="order-service",
            action_type=ActionType.SCALE_DEPLOYMENT,
            expires_at=expires_at,
        )
        await db_session.commit()

        retrieved = await cooldown_repository.get_cooldown(
            resource_type="deployment",
            resource_name="order-service",
            action_type=ActionType.SCALE_DEPLOYMENT,
        )

        assert retrieved is not None
        assert retrieved.id == created.id

    @pytest.mark.asyncio
    async def test_cleanup_expired(
        self,
        cooldown_repository: CooldownRepository,
        db_session: AsyncSession,
    ) -> None:
        """Test cleaning up expired cooldown entries."""
        # Create expired entry
        await cooldown_repository.create(
            resource_type="pod",
            resource_name="cleanup-test",
            action_type=ActionType.RESTART_POD,
            expires_at=datetime.now(timezone.utc) - timedelta(hours=1),
        )
        # Create active entry
        await cooldown_repository.create(
            resource_type="pod",
            resource_name="active-test",
            action_type=ActionType.RESTART_POD,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        await db_session.commit()

        cleaned = await cooldown_repository.cleanup_expired()
        await db_session.commit()

        assert cleaned >= 1

        # Active entry should still exist
        active = await cooldown_repository.get_cooldown(
            resource_type="pod",
            resource_name="active-test",
            action_type=ActionType.RESTART_POD,
        )
        assert active is not None

    @pytest.mark.asyncio
    async def test_remove_cooldown(
        self,
        cooldown_repository: CooldownRepository,
        db_session: AsyncSession,
    ) -> None:
        """Test removing a specific cooldown entry."""
        await cooldown_repository.create(
            resource_type="node",
            resource_name="worker-1",
            action_type=ActionType.CORDON_NODE,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        await db_session.commit()

        removed = await cooldown_repository.remove(
            resource_type="node",
            resource_name="worker-1",
            action_type=ActionType.CORDON_NODE,
        )
        await db_session.commit()

        assert removed is True

        # Verify it's gone
        entry = await cooldown_repository.get_cooldown(
            resource_type="node",
            resource_name="worker-1",
            action_type=ActionType.CORDON_NODE,
        )
        assert entry is None


class TestActionRegistry:
    """Test suite for action registry."""

    def test_get_action_class_restart_pod(self) -> None:
        """Test getting RestartPodAction class."""
        action_class = get_action_class("restart_pod")

        assert action_class is RestartPodAction

    def test_get_action_class_scale_deployment(self) -> None:
        """Test getting ScaleDeploymentAction class."""
        action_class = get_action_class("scale_deployment")

        assert action_class is ScaleDeploymentAction

    def test_get_action_class_invalid(self) -> None:
        """Test getting None for invalid action type."""
        action_class = get_action_class("invalid_action")

        assert action_class is None

    def test_all_action_types_registered(self) -> None:
        """Test that all expected action types are registered."""
        expected_types = [
            "restart_pod",
            "restart_deployment",
            "scale_deployment",
            "rollback_deployment",
            "cordon_node",
            "drain_node",
            "apply_resource_limits",
        ]

        for action_type in expected_types:
            assert action_type in ACTION_REGISTRY


class TestRestartPodAction:
    """Test suite for RestartPodAction."""

    @pytest.fixture
    def restart_action(self, mock_kubernetes_client: MagicMock) -> RestartPodAction:
        """Create RestartPodAction instance."""
        return RestartPodAction(
            k8s_client=mock_kubernetes_client,
            namespace="production",
        )

    @pytest.mark.asyncio
    async def test_validate_pod_exists(
        self,
        restart_action: RestartPodAction,
    ) -> None:
        """Test validate returns True when pod exists."""
        is_valid, message = await restart_action.validate(pod_name="api-gateway-abc123")

        assert is_valid is True
        assert "exists" in message

    @pytest.mark.asyncio
    async def test_validate_pod_not_found(
        self,
        restart_action: RestartPodAction,
        mock_kubernetes_client: MagicMock,
    ) -> None:
        """Test validate returns False when pod not found."""
        core_api = mock_kubernetes_client.CoreV1Api()
        core_api.read_namespaced_pod = MagicMock(side_effect=Exception("Not found"))

        is_valid, message = await restart_action.validate(pod_name="nonexistent-pod")

        assert is_valid is False
        assert "not found" in message.lower()

    @pytest.mark.asyncio
    async def test_execute_success(
        self,
        restart_action: RestartPodAction,
        mock_kubernetes_client: MagicMock,
    ) -> None:
        """Test successful pod restart."""
        # Mock pod with owner reference
        mock_pod = MagicMock()
        mock_pod.metadata.owner_references = [
            MagicMock(kind="ReplicaSet", name="api-gateway-xyz")
        ]

        core_api = mock_kubernetes_client.CoreV1Api()
        core_api.read_namespaced_pod = AsyncMock(return_value=mock_pod)
        core_api.delete_namespaced_pod = AsyncMock()

        result = await restart_action.execute(
            pod_name="api-gateway-abc123",
            wait_for_ready=False,
        )

        assert result.status == ActionStatus.SUCCESS
        assert "api-gateway-abc123" in result.message

    @pytest.mark.asyncio
    async def test_execute_timeout(
        self,
        restart_action: RestartPodAction,
        mock_kubernetes_client: MagicMock,
    ) -> None:
        """Test pod restart timeout."""
        core_api = mock_kubernetes_client.CoreV1Api()
        core_api.read_namespaced_pod = AsyncMock(return_value=MagicMock())
        core_api.delete_namespaced_pod = AsyncMock(
            side_effect=asyncio.TimeoutError()
        )

        result = await restart_action.execute(pod_name="slow-pod")

        assert result.status == ActionStatus.TIMEOUT

    @pytest.mark.asyncio
    async def test_rollback_not_applicable(
        self,
        restart_action: RestartPodAction,
    ) -> None:
        """Test rollback returns success (not applicable for restart)."""
        result = await restart_action.rollback()

        assert result.status == ActionStatus.SUCCESS
        assert "not applicable" in result.message.lower()


class TestScaleDeploymentAction:
    """Test suite for ScaleDeploymentAction."""

    @pytest.fixture
    def scale_action(self, mock_kubernetes_client: MagicMock) -> ScaleDeploymentAction:
        """Create ScaleDeploymentAction instance."""
        return ScaleDeploymentAction(
            k8s_client=mock_kubernetes_client,
            namespace="production",
        )

    @pytest.mark.asyncio
    async def test_execute_scale_up(
        self,
        scale_action: ScaleDeploymentAction,
        mock_kubernetes_client: MagicMock,
    ) -> None:
        """Test scaling up a deployment."""
        apps_api = mock_kubernetes_client.AppsV1Api()
        # Create deployment mock without using 'spec' as MagicMock parameter
        deployment_mock = MagicMock(spec=None)
        deployment_spec_mock = MagicMock(spec=None)
        deployment_spec_mock.replicas = 3
        deployment_mock.spec = deployment_spec_mock
        apps_api.read_namespaced_deployment = AsyncMock(return_value=deployment_mock)
        apps_api.patch_namespaced_deployment = AsyncMock()

        result = await scale_action.execute(
            deployment_name="api-gateway",
            replicas=5,
            wait_for_scale=False,
        )

        assert result.status == ActionStatus.SUCCESS
        assert result.details["original_replicas"] == 3
        assert result.details["target_replicas"] == 5

    @pytest.mark.asyncio
    async def test_validate_negative_replicas(
        self,
        scale_action: ScaleDeploymentAction,
    ) -> None:
        """Test validate rejects negative replica count."""
        is_valid, message = await scale_action.validate(
            deployment_name="test",
            replicas=-1,
        )

        assert is_valid is False
        assert "negative" in message.lower()

    @pytest.mark.asyncio
    async def test_rollback_restores_replicas(
        self,
        scale_action: ScaleDeploymentAction,
        mock_kubernetes_client: MagicMock,
    ) -> None:
        """Test rollback restores original replica count."""
        # Execute scale first
        apps_api = mock_kubernetes_client.AppsV1Api()
        # Create deployment mock without using 'spec' as MagicMock parameter
        deployment_mock = MagicMock(spec=None)
        deployment_spec_mock = MagicMock(spec=None)
        deployment_spec_mock.replicas = 3
        deployment_mock.spec = deployment_spec_mock
        apps_api.read_namespaced_deployment = AsyncMock(return_value=deployment_mock)
        apps_api.patch_namespaced_deployment = AsyncMock()

        await scale_action.execute(
            deployment_name="api-gateway",
            replicas=5,
            wait_for_scale=False,
        )

        # Now rollback
        result = await scale_action.rollback(deployment_name="api-gateway")

        assert result.status == ActionStatus.SUCCESS
        assert result.details.get("restored_replicas") == 3


class TestCordonNodeAction:
    """Test suite for CordonNodeAction."""

    @pytest.fixture
    def cordon_action(self, mock_kubernetes_client: MagicMock) -> CordonNodeAction:
        """Create CordonNodeAction instance."""
        return CordonNodeAction(
            k8s_client=mock_kubernetes_client,
            namespace="default",
        )

    @pytest.mark.asyncio
    async def test_execute_cordon(
        self,
        cordon_action: CordonNodeAction,
        mock_kubernetes_client: MagicMock,
    ) -> None:
        """Test cordoning a node."""
        core_api = mock_kubernetes_client.CoreV1Api()
        # Create node mock without using 'spec' as MagicMock parameter
        node_mock = MagicMock(spec=None)
        node_spec_mock = MagicMock(spec=None)
        node_spec_mock.unschedulable = False
        node_mock.spec = node_spec_mock
        core_api.read_node = AsyncMock(return_value=node_mock)
        core_api.patch_node = AsyncMock()

        result = await cordon_action.execute(node_name="worker-1")

        assert result.status == ActionStatus.SUCCESS
        assert result.details["was_schedulable"] is True

    @pytest.mark.asyncio
    async def test_execute_already_cordoned(
        self,
        cordon_action: CordonNodeAction,
        mock_kubernetes_client: MagicMock,
    ) -> None:
        """Test cordoning an already cordoned node."""
        core_api = mock_kubernetes_client.CoreV1Api()
        # Create node mock without using 'spec' as MagicMock parameter
        node_mock = MagicMock(spec=None)
        node_spec_mock = MagicMock(spec=None)
        node_spec_mock.unschedulable = True
        node_mock.spec = node_spec_mock
        core_api.read_node = AsyncMock(return_value=node_mock)

        result = await cordon_action.execute(node_name="worker-1")

        assert result.status == ActionStatus.SUCCESS
        assert result.details.get("already_cordoned") is True

    @pytest.mark.asyncio
    async def test_rollback_uncordons(
        self,
        cordon_action: CordonNodeAction,
        mock_kubernetes_client: MagicMock,
    ) -> None:
        """Test rollback uncordons the node."""
        core_api = mock_kubernetes_client.CoreV1Api()
        core_api.patch_node = AsyncMock()

        result = await cordon_action.rollback(node_name="worker-1")

        assert result.status == ActionStatus.SUCCESS
        assert result.rollback_performed is True


class TestActionResult:
    """Test suite for ActionResult dataclass."""

    def test_success_property(self) -> None:
        """Test ActionResult.success property."""
        success_result = ActionResult(
            action_type="restart_pod",
            status=ActionStatus.SUCCESS,
            message="Success",
            started_at=datetime.now(timezone.utc),
        )
        failed_result = ActionResult(
            action_type="restart_pod",
            status=ActionStatus.FAILED,
            message="Failed",
            started_at=datetime.now(timezone.utc),
        )

        assert success_result.success is True
        assert failed_result.success is False

    def test_result_with_error(self) -> None:
        """Test ActionResult with error details."""
        result = ActionResult(
            action_type="scale_deployment",
            status=ActionStatus.FAILED,
            message="Failed to scale",
            started_at=datetime.now(timezone.utc),
            error="Deployment not found",
        )

        assert result.error == "Deployment not found"
        assert result.success is False

    def test_result_duration(self) -> None:
        """Test ActionResult duration calculation."""
        started = datetime.now(timezone.utc)
        completed = started + timedelta(seconds=5)

        result = ActionResult(
            action_type="restart_pod",
            status=ActionStatus.SUCCESS,
            message="Success",
            started_at=started,
            completed_at=completed,
            duration_seconds=5.0,
        )

        assert result.duration_seconds == 5.0
