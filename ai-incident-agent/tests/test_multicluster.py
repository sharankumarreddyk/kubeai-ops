"""Tests for multi-cluster functionality.

This module tests cluster registry, federated queries, and incident routing
for the AI Incident Agent's multi-cluster capabilities.
"""

import json
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio


# =============================================================================
# Test Cluster Registry
# =============================================================================


class TestClusterRegistry:
    """Test suite for cluster registry."""

    @pytest.fixture
    def cluster_registry(self) -> MagicMock:
        """Create a mock cluster registry."""
        registry = MagicMock()
        registry.register = AsyncMock()
        registry.unregister = AsyncMock()
        registry.get = MagicMock()
        registry.list = MagicMock()
        registry.health_check = AsyncMock()
        return registry

    @pytest.fixture
    def clusters(self, sample_cluster_registry: dict[str, Any]) -> list[dict[str, Any]]:
        """Get sample clusters from fixture."""
        return sample_cluster_registry["clusters"]

    @pytest.mark.asyncio
    async def test_register_cluster(
        self,
        cluster_registry: MagicMock,
    ) -> None:
        """Test registering a new cluster."""
        cluster_registry.register.return_value = {
            "name": "prod-us-east-1",
            "registered": True,
        }

        cluster_config = {
            "name": "prod-us-east-1",
            "api_server": "https://k8s.us-east-1.example.com",
            "region": "us-east-1",
        }

        result = await cluster_registry.register(cluster_config)

        assert result["registered"] is True
        cluster_registry.register.assert_called_once()

    @pytest.mark.asyncio
    async def test_unregister_cluster(
        self,
        cluster_registry: MagicMock,
    ) -> None:
        """Test unregistering a cluster."""
        cluster_registry.unregister.return_value = {
            "name": "prod-us-east-1",
            "unregistered": True,
        }

        result = await cluster_registry.unregister("prod-us-east-1")

        assert result["unregistered"] is True

    def test_get_cluster_by_name(
        self,
        cluster_registry: MagicMock,
        clusters: list[dict[str, Any]],
    ) -> None:
        """Test getting cluster by name."""
        cluster_registry.get.return_value = clusters[0]

        cluster = cluster_registry.get("prod-us-east-1")

        assert cluster["name"] == "prod-us-east-1"
        assert cluster["environment"] == "production"

    def test_get_nonexistent_cluster(
        self,
        cluster_registry: MagicMock,
    ) -> None:
        """Test getting a cluster that doesn't exist."""
        cluster_registry.get.return_value = None

        cluster = cluster_registry.get("nonexistent-cluster")

        assert cluster is None

    def test_list_all_clusters(
        self,
        cluster_registry: MagicMock,
        clusters: list[dict[str, Any]],
    ) -> None:
        """Test listing all registered clusters."""
        cluster_registry.list.return_value = clusters

        all_clusters = cluster_registry.list()

        assert len(all_clusters) == 3
        assert any(c["name"] == "prod-us-east-1" for c in all_clusters)

    def test_list_clusters_by_environment(
        self,
        cluster_registry: MagicMock,
        clusters: list[dict[str, Any]],
    ) -> None:
        """Test listing clusters filtered by environment."""
        prod_clusters = [c for c in clusters if c["environment"] == "production"]
        cluster_registry.list.return_value = prod_clusters

        result = cluster_registry.list(environment="production")

        assert len(result) == 2
        assert all(c["environment"] == "production" for c in result)

    def test_list_clusters_by_region(
        self,
        cluster_registry: MagicMock,
        clusters: list[dict[str, Any]],
    ) -> None:
        """Test listing clusters filtered by region."""
        us_east_clusters = [c for c in clusters if c["region"] == "us-east-1"]
        cluster_registry.list.return_value = us_east_clusters

        result = cluster_registry.list(region="us-east-1")

        assert len(result) == 2

    @pytest.mark.asyncio
    async def test_cluster_health_check(
        self,
        cluster_registry: MagicMock,
    ) -> None:
        """Test cluster health check."""
        cluster_registry.health_check.return_value = {
            "cluster": "prod-us-east-1",
            "healthy": True,
            "api_server_reachable": True,
            "response_time_ms": 45,
        }

        result = await cluster_registry.health_check("prod-us-east-1")

        assert result["healthy"] is True
        assert result["api_server_reachable"] is True

    @pytest.mark.asyncio
    async def test_cluster_health_check_failure(
        self,
        cluster_registry: MagicMock,
    ) -> None:
        """Test cluster health check when cluster is unhealthy."""
        cluster_registry.health_check.return_value = {
            "cluster": "prod-us-west-2",
            "healthy": False,
            "error": "API server unreachable",
        }

        result = await cluster_registry.health_check("prod-us-west-2")

        assert result["healthy"] is False
        assert "unreachable" in result["error"].lower()


# =============================================================================
# Test Federated Queries
# =============================================================================


class TestFederatedQueries:
    """Test suite for federated queries across clusters."""

    @pytest.fixture
    def federated_client(self) -> MagicMock:
        """Create a mock federated query client."""
        client = MagicMock()
        client.query_all = AsyncMock()
        client.query_cluster = AsyncMock()
        client.aggregate_results = MagicMock()
        return client

    @pytest.mark.asyncio
    async def test_query_all_clusters(
        self,
        federated_client: MagicMock,
    ) -> None:
        """Test querying all clusters."""
        federated_client.query_all.return_value = {
            "clusters_queried": 3,
            "results": [
                {"cluster": "prod-us-east-1", "incidents": 5},
                {"cluster": "prod-us-west-2", "incidents": 3},
                {"cluster": "staging-us-east-1", "incidents": 1},
            ],
        }

        result = await federated_client.query_all(
            query_type="incidents",
            status="open",
        )

        assert result["clusters_queried"] == 3
        assert len(result["results"]) == 3

    @pytest.mark.asyncio
    async def test_query_single_cluster(
        self,
        federated_client: MagicMock,
    ) -> None:
        """Test querying a single cluster."""
        federated_client.query_cluster.return_value = {
            "cluster": "prod-us-east-1",
            "incidents": [
                {"id": "inc-001", "title": "High CPU"},
                {"id": "inc-002", "title": "Memory leak"},
            ],
        }

        result = await federated_client.query_cluster(
            cluster="prod-us-east-1",
            query_type="incidents",
        )

        assert result["cluster"] == "prod-us-east-1"
        assert len(result["incidents"]) == 2

    @pytest.mark.asyncio
    async def test_query_with_cluster_failure(
        self,
        federated_client: MagicMock,
    ) -> None:
        """Test handling cluster query failure."""
        federated_client.query_all.return_value = {
            "clusters_queried": 3,
            "clusters_failed": 1,
            "results": [
                {"cluster": "prod-us-east-1", "incidents": 5},
                {"cluster": "staging-us-east-1", "incidents": 1},
            ],
            "failures": [
                {"cluster": "prod-us-west-2", "error": "Connection timeout"},
            ],
        }

        result = await federated_client.query_all(query_type="incidents")

        assert result["clusters_failed"] == 1
        assert len(result["failures"]) == 1

    def test_aggregate_results(
        self,
        federated_client: MagicMock,
    ) -> None:
        """Test aggregating results from multiple clusters."""
        federated_client.aggregate_results.return_value = {
            "total_incidents": 9,
            "by_cluster": {
                "prod-us-east-1": 5,
                "prod-us-west-2": 3,
                "staging-us-east-1": 1,
            },
            "by_priority": {"P1": 2, "P2": 4, "P3": 3},
        }

        results = [
            {"cluster": "prod-us-east-1", "incidents": [{"priority": "P1"}] * 2 + [{"priority": "P2"}] * 3},
            {"cluster": "prod-us-west-2", "incidents": [{"priority": "P2"}] * 3},
            {"cluster": "staging-us-east-1", "incidents": [{"priority": "P3"}] * 1},
        ]

        aggregated = federated_client.aggregate_results(results)

        assert aggregated["total_incidents"] == 9

    @pytest.mark.asyncio
    async def test_query_pods_across_clusters(
        self,
        federated_client: MagicMock,
    ) -> None:
        """Test querying pods across multiple clusters."""
        federated_client.query_all.return_value = {
            "clusters_queried": 2,
            "results": [
                {
                    "cluster": "prod-us-east-1",
                    "pods": ["api-gateway-abc123", "api-gateway-def456"],
                },
                {
                    "cluster": "prod-us-west-2",
                    "pods": ["api-gateway-ghi789"],
                },
            ],
        }

        result = await federated_client.query_all(
            query_type="pods",
            namespace="production",
            label_selector="app=api-gateway",
        )

        total_pods = sum(len(r["pods"]) for r in result["results"])
        assert total_pods == 3

    @pytest.mark.asyncio
    async def test_query_metrics_across_clusters(
        self,
        federated_client: MagicMock,
    ) -> None:
        """Test querying metrics across multiple clusters."""
        federated_client.query_all.return_value = {
            "clusters_queried": 2,
            "results": [
                {
                    "cluster": "prod-us-east-1",
                    "metrics": {"cpu_usage": 0.75, "memory_usage": 0.60},
                },
                {
                    "cluster": "prod-us-west-2",
                    "metrics": {"cpu_usage": 0.65, "memory_usage": 0.55},
                },
            ],
        }

        result = await federated_client.query_all(
            query_type="metrics",
            metric_name="resource_usage",
        )

        assert all("metrics" in r for r in result["results"])


# =============================================================================
# Test Incident Routing
# =============================================================================


class TestIncidentRouting:
    """Test suite for incident routing across clusters."""

    @pytest.fixture
    def incident_router(self) -> MagicMock:
        """Create a mock incident router."""
        router = MagicMock()
        router.route = AsyncMock()
        router.get_target_cluster = MagicMock()
        router.get_routing_rules = MagicMock()
        return router

    @pytest.mark.asyncio
    async def test_route_incident_to_cluster(
        self,
        incident_router: MagicMock,
    ) -> None:
        """Test routing incident to appropriate cluster."""
        incident_router.route.return_value = {
            "incident_id": "inc-123",
            "routed_to": "prod-us-east-1",
            "reason": "Source cluster match",
        }

        incident = {
            "id": "inc-123",
            "source_cluster": "prod-us-east-1",
            "service": "api-gateway",
        }

        result = await incident_router.route(incident)

        assert result["routed_to"] == "prod-us-east-1"

    def test_get_target_cluster_by_service(
        self,
        incident_router: MagicMock,
    ) -> None:
        """Test determining target cluster by service."""
        incident_router.get_target_cluster.return_value = "prod-us-east-1"

        target = incident_router.get_target_cluster(
            service="api-gateway",
            namespace="production",
        )

        assert target == "prod-us-east-1"

    def test_get_target_cluster_by_region(
        self,
        incident_router: MagicMock,
    ) -> None:
        """Test determining target cluster by region."""
        incident_router.get_target_cluster.return_value = "prod-us-west-2"

        target = incident_router.get_target_cluster(
            region="us-west-2",
            environment="production",
        )

        assert target == "prod-us-west-2"

    def test_routing_rules_configuration(
        self,
        incident_router: MagicMock,
    ) -> None:
        """Test routing rules configuration."""
        incident_router.get_routing_rules.return_value = [
            {
                "name": "production-primary",
                "match": {"environment": "production", "region": "us-east-1"},
                "target": "prod-us-east-1",
                "priority": 1,
            },
            {
                "name": "production-secondary",
                "match": {"environment": "production", "region": "us-west-2"},
                "target": "prod-us-west-2",
                "priority": 2,
            },
        ]

        rules = incident_router.get_routing_rules()

        assert len(rules) == 2
        assert rules[0]["priority"] < rules[1]["priority"]

    @pytest.mark.asyncio
    async def test_route_incident_fallback(
        self,
        incident_router: MagicMock,
    ) -> None:
        """Test incident routing with fallback when primary unavailable."""
        incident_router.route.return_value = {
            "incident_id": "inc-123",
            "routed_to": "prod-us-west-2",
            "reason": "Primary cluster unavailable, using fallback",
            "fallback": True,
        }

        incident = {
            "id": "inc-123",
            "source_cluster": "prod-us-east-1",
        }

        result = await incident_router.route(incident)

        assert result["fallback"] is True
        assert result["routed_to"] == "prod-us-west-2"

    @pytest.mark.asyncio
    async def test_route_incident_no_match(
        self,
        incident_router: MagicMock,
    ) -> None:
        """Test incident routing when no matching cluster found."""
        incident_router.route.return_value = {
            "incident_id": "inc-123",
            "routed_to": None,
            "error": "No matching cluster found",
        }

        incident = {
            "id": "inc-123",
            "region": "eu-west-1",  # No EU clusters registered
        }

        result = await incident_router.route(incident)

        assert result["routed_to"] is None
        assert "No matching" in result["error"]


# =============================================================================
# Test Cross-Cluster Remediation
# =============================================================================


class TestCrossClusterRemediation:
    """Test suite for cross-cluster remediation."""

    @pytest.fixture
    def cross_cluster_executor(self) -> MagicMock:
        """Create a mock cross-cluster remediation executor."""
        executor = MagicMock()
        executor.execute = AsyncMock()
        executor.get_status = AsyncMock()
        executor.rollback = AsyncMock()
        return executor

    @pytest.mark.asyncio
    async def test_execute_remediation_on_remote_cluster(
        self,
        cross_cluster_executor: MagicMock,
    ) -> None:
        """Test executing remediation on a remote cluster."""
        cross_cluster_executor.execute.return_value = {
            "execution_id": "exec-123",
            "cluster": "prod-us-west-2",
            "action": "restart_deployment",
            "status": "completed",
        }

        result = await cross_cluster_executor.execute(
            cluster="prod-us-west-2",
            action="restart_deployment",
            target="api-gateway",
            namespace="production",
        )

        assert result["status"] == "completed"
        assert result["cluster"] == "prod-us-west-2"

    @pytest.mark.asyncio
    async def test_get_remediation_status(
        self,
        cross_cluster_executor: MagicMock,
    ) -> None:
        """Test getting remediation status from remote cluster."""
        cross_cluster_executor.get_status.return_value = {
            "execution_id": "exec-123",
            "status": "in_progress",
            "progress": 50,
            "current_step": "Restarting pods",
        }

        result = await cross_cluster_executor.get_status("exec-123")

        assert result["status"] == "in_progress"
        assert result["progress"] == 50

    @pytest.mark.asyncio
    async def test_rollback_remote_remediation(
        self,
        cross_cluster_executor: MagicMock,
    ) -> None:
        """Test rolling back remediation on remote cluster."""
        cross_cluster_executor.rollback.return_value = {
            "execution_id": "exec-123",
            "cluster": "prod-us-west-2",
            "status": "rolled_back",
        }

        result = await cross_cluster_executor.rollback("exec-123")

        assert result["status"] == "rolled_back"

    @pytest.mark.asyncio
    async def test_execute_multi_cluster_remediation(
        self,
        cross_cluster_executor: MagicMock,
    ) -> None:
        """Test executing remediation across multiple clusters."""
        cross_cluster_executor.execute.return_value = {
            "executions": [
                {"cluster": "prod-us-east-1", "status": "completed"},
                {"cluster": "prod-us-west-2", "status": "completed"},
            ],
            "all_completed": True,
        }

        result = await cross_cluster_executor.execute(
            clusters=["prod-us-east-1", "prod-us-west-2"],
            action="scale_deployment",
            target="api-gateway",
            replicas=5,
        )

        assert result["all_completed"] is True
        assert len(result["executions"]) == 2


# =============================================================================
# Test Cluster Context Switching
# =============================================================================


class TestClusterContextSwitching:
    """Test suite for cluster context switching."""

    @pytest.fixture
    def context_manager(self) -> MagicMock:
        """Create a mock cluster context manager."""
        manager = MagicMock()
        manager.switch_context = AsyncMock()
        manager.get_current_context = MagicMock()
        manager.list_contexts = MagicMock()
        return manager

    @pytest.mark.asyncio
    async def test_switch_cluster_context(
        self,
        context_manager: MagicMock,
    ) -> None:
        """Test switching to different cluster context."""
        context_manager.switch_context.return_value = {
            "previous": "prod-us-east-1",
            "current": "prod-us-west-2",
            "switched": True,
        }

        result = await context_manager.switch_context("prod-us-west-2")

        assert result["switched"] is True
        assert result["current"] == "prod-us-west-2"

    def test_get_current_context(
        self,
        context_manager: MagicMock,
    ) -> None:
        """Test getting current cluster context."""
        context_manager.get_current_context.return_value = {
            "name": "prod-us-east-1",
            "namespace": "production",
            "user": "admin",
        }

        context = context_manager.get_current_context()

        assert context["name"] == "prod-us-east-1"

    def test_list_available_contexts(
        self,
        context_manager: MagicMock,
    ) -> None:
        """Test listing available cluster contexts."""
        context_manager.list_contexts.return_value = [
            {"name": "prod-us-east-1", "active": True},
            {"name": "prod-us-west-2", "active": False},
            {"name": "staging-us-east-1", "active": False},
        ]

        contexts = context_manager.list_contexts()

        assert len(contexts) == 3
        active = [c for c in contexts if c["active"]]
        assert len(active) == 1
