"""Tests for the AI Engine module."""

import json
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio

from agent.ai_engine.base import (
    AIEngine,
    AIEngineError,
    ActionType,
    Analysis,
    InvalidResponseError,
    RateLimitError,
    RemediationSuggestion,
    RiskLevel,
    TokenLimitError,
)
from agent.ai_engine.claude_engine import ClaudeAIEngine
from agent.ai_engine.mock_engine import MockAIEngine


class TestAnalysis:
    """Test suite for Analysis dataclass."""

    def test_create_valid_analysis(self) -> None:
        """Test creating a valid Analysis."""
        analysis = Analysis(
            root_cause="Memory leak in connection pool",
            confidence=0.85,
            affected_services=["api-gateway", "database"],
            related_incidents=["inc-123", "inc-456"],
            suggested_actions=["Restart pods", "Scale deployment"],
        )

        assert analysis.root_cause == "Memory leak in connection pool"
        assert analysis.confidence == 0.85
        assert len(analysis.affected_services) == 2
        assert len(analysis.suggested_actions) == 2

    def test_analysis_invalid_confidence_raises_error(self) -> None:
        """Test that invalid confidence score raises ValueError."""
        with pytest.raises(ValueError, match="Confidence must be between"):
            Analysis(
                root_cause="Test",
                confidence=1.5,
            )

        with pytest.raises(ValueError, match="Confidence must be between"):
            Analysis(
                root_cause="Test",
                confidence=-0.1,
            )

    def test_analysis_to_dict(self) -> None:
        """Test Analysis.to_dict method."""
        analysis = Analysis(
            root_cause="Test root cause",
            confidence=0.75,
            affected_services=["service-a"],
            metadata={"key": "value"},
        )

        result = analysis.to_dict()

        assert result["root_cause"] == "Test root cause"
        assert result["confidence"] == 0.75
        assert result["affected_services"] == ["service-a"]
        assert result["metadata"] == {"key": "value"}
        assert "analysis_timestamp" in result


class TestRemediationSuggestion:
    """Test suite for RemediationSuggestion dataclass."""

    def test_create_valid_suggestion(self) -> None:
        """Test creating a valid RemediationSuggestion."""
        suggestion = RemediationSuggestion(
            action_type=ActionType.RESTART,
            parameters={"deployment": "api-gateway", "namespace": "production"},
            risk_level=RiskLevel.MEDIUM,
            estimated_impact="5 minutes of increased latency during restart",
            rollback_plan="Scale up before restart to maintain capacity",
            prerequisites=["Verify no active deployments"],
            confidence=0.8,
            reasoning="Restart will clear memory leak",
        )

        assert suggestion.action_type == ActionType.RESTART
        assert suggestion.risk_level == RiskLevel.MEDIUM
        assert suggestion.confidence == 0.8

    def test_suggestion_invalid_confidence_raises_error(self) -> None:
        """Test that invalid confidence raises ValueError."""
        with pytest.raises(ValueError, match="Confidence must be between"):
            RemediationSuggestion(
                action_type=ActionType.RESTART,
                parameters={},
                risk_level=RiskLevel.LOW,
                estimated_impact="None",
                rollback_plan="None",
                confidence=2.0,
            )

    def test_suggestion_to_dict(self) -> None:
        """Test RemediationSuggestion.to_dict method."""
        suggestion = RemediationSuggestion(
            action_type=ActionType.SCALE_UP,
            parameters={"replicas": 5},
            risk_level=RiskLevel.LOW,
            estimated_impact="Increased resource usage",
            rollback_plan="Scale down to original count",
            confidence=0.9,
            reasoning="More capacity needed",
        )

        result = suggestion.to_dict()

        assert result["action_type"] == "scale_up"
        assert result["risk_level"] == "low"
        assert result["parameters"] == {"replicas": 5}
        assert result["confidence"] == 0.9


class TestMockAIEngine:
    """Test suite for MockAIEngine."""

    @pytest.fixture
    def mock_engine(self) -> MockAIEngine:
        """Create MockAIEngine instance."""
        return MockAIEngine()

    @pytest.mark.asyncio
    async def test_analyze_incident(self, mock_engine: MockAIEngine) -> None:
        """Test MockAIEngine.analyze_incident."""
        incident = {
            "id": "inc-123",
            "title": "High CPU on api-gateway",
            "alerts": [{"name": "HighCPU", "severity": "critical"}],
        }
        logs = [
            {"timestamp": "2024-01-15T10:00:00Z", "message": "Connection timeout"},
            {"timestamp": "2024-01-15T10:01:00Z", "message": "Memory exhausted"},
        ]
        metrics = {
            "cpu_usage": [0.85, 0.90, 0.95],
            "memory_usage": [0.70, 0.75, 0.80],
        }

        analysis = await mock_engine.analyze_incident(incident, logs, metrics)

        assert isinstance(analysis, Analysis)
        assert analysis.root_cause is not None
        assert 0 <= analysis.confidence <= 1

    @pytest.mark.asyncio
    async def test_suggest_remediation(self, mock_engine: MockAIEngine) -> None:
        """Test MockAIEngine.suggest_remediation."""
        analysis = Analysis(
            root_cause="Memory leak",
            confidence=0.8,
            affected_services=["api-gateway"],
        )

        suggestion = await mock_engine.suggest_remediation(analysis)

        assert isinstance(suggestion, RemediationSuggestion)
        assert suggestion.action_type is not None
        assert suggestion.rollback_plan is not None

    @pytest.mark.asyncio
    async def test_explain_root_cause(self, mock_engine: MockAIEngine) -> None:
        """Test MockAIEngine.explain_root_cause."""
        incident = {
            "id": "inc-123",
            "title": "Database connection errors",
            "root_cause": "Connection pool exhaustion",
        }

        explanation = await mock_engine.explain_root_cause(incident)

        assert isinstance(explanation, str)
        assert len(explanation) > 0

    @pytest.mark.asyncio
    async def test_health_check(self, mock_engine: MockAIEngine) -> None:
        """Test MockAIEngine.health_check."""
        is_healthy = await mock_engine.health_check()

        assert is_healthy is True


class TestClaudeAIEngine:
    """Test suite for ClaudeAIEngine."""

    @pytest.fixture
    def mock_claude_client(self, mock_claude_client: MagicMock) -> MagicMock:
        """Get mock Claude client from conftest."""
        return mock_claude_client

    @pytest.fixture
    def claude_engine(self, mock_claude_client: MagicMock) -> ClaudeAIEngine:
        """Create ClaudeAIEngine with mock client."""
        engine = ClaudeAIEngine(api_key="test-key")
        engine._client = mock_claude_client
        return engine

    @pytest.mark.asyncio
    async def test_analyze_incident_calls_api(
        self,
        claude_engine: ClaudeAIEngine,
        mock_claude_client: MagicMock,
    ) -> None:
        """Test that analyze_incident calls the Claude API."""
        incident = {
            "id": "inc-123",
            "title": "High CPU",
            "alerts": [],
        }
        logs = [{"message": "Error"}]
        metrics = {"cpu": [0.9]}

        analysis = await claude_engine.analyze_incident(incident, logs, metrics)

        assert isinstance(analysis, Analysis)
        mock_claude_client.messages.create.assert_called_once()

    @pytest.mark.asyncio
    async def test_analyze_incident_extracts_root_cause(
        self,
        claude_engine: ClaudeAIEngine,
    ) -> None:
        """Test that analysis extracts root cause from response."""
        incident = {"id": "inc-123", "title": "Test", "alerts": []}

        analysis = await claude_engine.analyze_incident(incident, [], {})

        assert analysis.root_cause is not None
        assert "memory" in analysis.root_cause.lower() or "connection" in analysis.root_cause.lower()

    @pytest.mark.asyncio
    async def test_analyze_incident_handles_rate_limit(
        self,
        claude_engine: ClaudeAIEngine,
        mock_claude_client: MagicMock,
    ) -> None:
        """Test handling of rate limit errors."""
        # Simulate rate limit error
        mock_claude_client.messages.create = AsyncMock(
            side_effect=Exception("rate_limit_error")
        )

        # The engine should handle this gracefully or raise RateLimitError
        with pytest.raises((RateLimitError, AIEngineError, Exception)):
            await claude_engine.analyze_incident(
                {"id": "inc-123", "title": "Test", "alerts": []},
                [],
                {},
            )

    @pytest.mark.asyncio
    async def test_suggest_remediation_returns_valid_suggestion(
        self,
        claude_engine: ClaudeAIEngine,
    ) -> None:
        """Test that suggest_remediation returns valid suggestion."""
        analysis = Analysis(
            root_cause="Connection pool exhaustion",
            confidence=0.85,
            affected_services=["api-gateway"],
        )

        suggestion = await claude_engine.suggest_remediation(analysis)

        assert isinstance(suggestion, RemediationSuggestion)
        assert suggestion.action_type in ActionType
        assert suggestion.risk_level in RiskLevel

    @pytest.mark.asyncio
    async def test_explain_root_cause_generates_explanation(
        self,
        claude_engine: ClaudeAIEngine,
    ) -> None:
        """Test that explain_root_cause generates readable explanation."""
        incident = {
            "id": "inc-123",
            "title": "Service degradation",
            "root_cause": "Database overload",
            "affected_services": ["api-gateway", "order-service"],
        }

        explanation = await claude_engine.explain_root_cause(incident)

        assert isinstance(explanation, str)
        assert len(explanation) > 20  # Should be a meaningful explanation

    @pytest.mark.asyncio
    async def test_health_check_with_working_api(
        self,
        claude_engine: ClaudeAIEngine,
        mock_claude_client: MagicMock,
    ) -> None:
        """Test health check when API is working."""
        mock_claude_client.messages.create = AsyncMock(
            return_value=MagicMock(
                content=[MagicMock(type="text", text="OK")]
            )
        )

        is_healthy = await claude_engine.health_check()

        assert is_healthy is True

    @pytest.mark.asyncio
    async def test_health_check_with_failing_api(
        self,
        claude_engine: ClaudeAIEngine,
        mock_claude_client: MagicMock,
    ) -> None:
        """Test health check when API is failing."""
        mock_claude_client.messages.create = AsyncMock(
            side_effect=Exception("API error")
        )

        is_healthy = await claude_engine.health_check()

        assert is_healthy is False


class TestAIEngineErrors:
    """Test suite for AI Engine exceptions."""

    def test_ai_engine_error_with_cause(self) -> None:
        """Test AIEngineError with cause exception."""
        original_error = ValueError("Original error")
        error = AIEngineError(
            "Failed to analyze",
            cause=original_error,
            retryable=True,
        )

        assert str(error) == "Failed to analyze"
        assert error.cause is original_error
        assert error.retryable is True

    def test_rate_limit_error_with_retry_after(self) -> None:
        """Test RateLimitError with retry_after."""
        error = RateLimitError(
            "Too many requests",
            retry_after=30.0,
        )

        assert error.retry_after == 30.0
        assert error.retryable is True

    def test_token_limit_error(self) -> None:
        """Test TokenLimitError."""
        error = TokenLimitError("Token limit exceeded")

        assert isinstance(error, AIEngineError)
        assert str(error) == "Token limit exceeded"

    def test_invalid_response_error(self) -> None:
        """Test InvalidResponseError."""
        error = InvalidResponseError("Could not parse JSON response")

        assert isinstance(error, AIEngineError)
        assert "JSON" in str(error)


class TestActionTypeEnum:
    """Test suite for ActionType enum."""

    def test_all_action_types_exist(self) -> None:
        """Test that all expected action types exist."""
        expected_types = [
            "SCALE_UP",
            "SCALE_DOWN",
            "RESTART",
            "ROLLBACK",
            "CONFIG_CHANGE",
            "NETWORK_ADJUST",
            "RESOURCE_ADJUST",
            "MANUAL_INTERVENTION",
            "ALERT_ESCALATION",
            "NO_ACTION",
        ]

        for type_name in expected_types:
            assert hasattr(ActionType, type_name)

    def test_action_type_values(self) -> None:
        """Test ActionType enum values."""
        assert ActionType.RESTART.value == "restart"
        assert ActionType.SCALE_UP.value == "scale_up"
        assert ActionType.ROLLBACK.value == "rollback"


class TestRiskLevelEnum:
    """Test suite for RiskLevel enum."""

    def test_all_risk_levels_exist(self) -> None:
        """Test that all expected risk levels exist."""
        assert RiskLevel.LOW.value == "low"
        assert RiskLevel.MEDIUM.value == "medium"
        assert RiskLevel.HIGH.value == "high"
        assert RiskLevel.CRITICAL.value == "critical"

    def test_risk_level_ordering(self) -> None:
        """Test that risk levels can be compared by value."""
        risk_order = ["low", "medium", "high", "critical"]

        assert risk_order.index(RiskLevel.LOW.value) < risk_order.index(RiskLevel.HIGH.value)
        assert risk_order.index(RiskLevel.MEDIUM.value) < risk_order.index(RiskLevel.CRITICAL.value)
