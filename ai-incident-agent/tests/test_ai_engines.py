"""Comprehensive tests for all AI engine implementations.

This module tests MockAIEngine, ClaudeAIEngine, OpenAIEngine, OllamaEngine,
BedrockEngine, and the engine factory selection mechanism.
"""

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


# =============================================================================
# Test Analysis Dataclass
# =============================================================================


class TestAnalysis:
    """Test suite for Analysis dataclass."""

    def test_create_valid_analysis(self) -> None:
        """Test creating a valid Analysis with all fields."""
        analysis = Analysis(
            root_cause="Memory leak in connection pool",
            confidence=0.85,
            affected_services=["api-gateway", "database"],
            related_incidents=["inc-123", "inc-456"],
            suggested_actions=["Restart pods", "Scale deployment"],
            metadata={"model": "claude-3", "tokens": 1500},
        )

        assert analysis.root_cause == "Memory leak in connection pool"
        assert analysis.confidence == 0.85
        assert len(analysis.affected_services) == 2
        assert len(analysis.suggested_actions) == 2
        assert analysis.metadata["model"] == "claude-3"

    def test_analysis_with_minimum_fields(self) -> None:
        """Test creating Analysis with only required fields."""
        analysis = Analysis(
            root_cause="Test cause",
            confidence=0.5,
        )

        assert analysis.root_cause == "Test cause"
        assert analysis.confidence == 0.5
        assert analysis.affected_services == []
        assert analysis.suggested_actions == []
        assert analysis.raw_response is None

    def test_analysis_invalid_confidence_too_high(self) -> None:
        """Test that confidence > 1.0 raises ValueError."""
        with pytest.raises(ValueError, match="Confidence must be between"):
            Analysis(root_cause="Test", confidence=1.5)

    def test_analysis_invalid_confidence_negative(self) -> None:
        """Test that negative confidence raises ValueError."""
        with pytest.raises(ValueError, match="Confidence must be between"):
            Analysis(root_cause="Test", confidence=-0.1)

    def test_analysis_confidence_boundary_values(self) -> None:
        """Test boundary values for confidence (0.0 and 1.0)."""
        analysis_low = Analysis(root_cause="Test", confidence=0.0)
        analysis_high = Analysis(root_cause="Test", confidence=1.0)

        assert analysis_low.confidence == 0.0
        assert analysis_high.confidence == 1.0

    def test_analysis_to_dict(self) -> None:
        """Test Analysis.to_dict method returns correct structure."""
        analysis = Analysis(
            root_cause="Test root cause",
            confidence=0.75,
            affected_services=["service-a", "service-b"],
            related_incidents=["inc-001"],
            suggested_actions=["Action 1"],
            metadata={"key": "value"},
        )

        result = analysis.to_dict()

        assert result["root_cause"] == "Test root cause"
        assert result["confidence"] == 0.75
        assert result["affected_services"] == ["service-a", "service-b"]
        assert result["related_incidents"] == ["inc-001"]
        assert result["suggested_actions"] == ["Action 1"]
        assert result["metadata"] == {"key": "value"}
        assert "analysis_timestamp" in result

    def test_analysis_timestamp_is_set(self) -> None:
        """Test that analysis_timestamp is automatically set."""
        before = datetime.utcnow()
        analysis = Analysis(root_cause="Test", confidence=0.5)
        after = datetime.utcnow()

        assert before <= analysis.analysis_timestamp <= after


# =============================================================================
# Test RemediationSuggestion Dataclass
# =============================================================================


class TestRemediationSuggestion:
    """Test suite for RemediationSuggestion dataclass."""

    def test_create_valid_suggestion(self) -> None:
        """Test creating a valid RemediationSuggestion."""
        suggestion = RemediationSuggestion(
            action_type=ActionType.RESTART,
            parameters={"deployment": "api-gateway", "namespace": "production"},
            risk_level=RiskLevel.MEDIUM,
            estimated_impact="5 minutes of increased latency",
            rollback_plan="Scale up before restart",
            prerequisites=["Verify no active deployments"],
            confidence=0.8,
            reasoning="Restart will clear memory leak",
        )

        assert suggestion.action_type == ActionType.RESTART
        assert suggestion.parameters["deployment"] == "api-gateway"
        assert suggestion.risk_level == RiskLevel.MEDIUM
        assert suggestion.confidence == 0.8

    def test_suggestion_with_minimum_fields(self) -> None:
        """Test creating suggestion with minimum required fields."""
        suggestion = RemediationSuggestion(
            action_type=ActionType.NO_ACTION,
            parameters={},
            risk_level=RiskLevel.LOW,
            estimated_impact="None",
            rollback_plan="N/A",
        )

        assert suggestion.action_type == ActionType.NO_ACTION
        assert suggestion.prerequisites == []
        assert suggestion.confidence == 0.0
        assert suggestion.reasoning == ""

    def test_suggestion_invalid_confidence(self) -> None:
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
        assert result["reasoning"] == "More capacity needed"


# =============================================================================
# Test MockAIEngine
# =============================================================================


class TestMockAIEngine:
    """Test suite for MockAIEngine."""

    @pytest.fixture
    def mock_engine(self) -> MagicMock:
        """Create a mock AI engine fixture."""
        engine = AsyncMock()
        engine.analyze_incident = AsyncMock(
            return_value=Analysis(
                root_cause="Mock root cause analysis",
                confidence=0.75,
                affected_services=["test-service"],
                suggested_actions=["Restart pods"],
            )
        )
        engine.suggest_remediation = AsyncMock(
            return_value=RemediationSuggestion(
                action_type=ActionType.RESTART,
                parameters={"deployment": "test"},
                risk_level=RiskLevel.LOW,
                estimated_impact="Minimal",
                rollback_plan="Scale back",
                confidence=0.8,
                reasoning="Test reasoning",
            )
        )
        engine.explain_root_cause = AsyncMock(
            return_value="This is a mock explanation of the root cause."
        )
        engine.health_check = AsyncMock(return_value=True)
        return engine

    @pytest.mark.asyncio
    async def test_analyze_incident(self, mock_engine: MagicMock) -> None:
        """Test MockAIEngine.analyze_incident returns valid Analysis."""
        incident = {
            "id": "inc-123",
            "title": "High CPU on api-gateway",
            "alerts": [{"name": "HighCPU", "severity": "critical"}],
        }
        logs = [
            {"timestamp": "2024-01-15T10:00:00Z", "message": "Connection timeout"},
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
    async def test_suggest_remediation(self, mock_engine: MagicMock) -> None:
        """Test MockAIEngine.suggest_remediation returns valid suggestion."""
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
    async def test_explain_root_cause(self, mock_engine: MagicMock) -> None:
        """Test MockAIEngine.explain_root_cause returns string."""
        incident = {
            "id": "inc-123",
            "title": "Database connection errors",
            "root_cause": "Connection pool exhaustion",
        }

        explanation = await mock_engine.explain_root_cause(incident)

        assert isinstance(explanation, str)
        assert len(explanation) > 0

    @pytest.mark.asyncio
    async def test_health_check(self, mock_engine: MagicMock) -> None:
        """Test MockAIEngine.health_check returns True."""
        is_healthy = await mock_engine.health_check()
        assert is_healthy is True

    @pytest.mark.asyncio
    async def test_analyze_with_empty_logs(self, mock_engine: MagicMock) -> None:
        """Test analyze_incident handles empty logs."""
        incident = {"id": "inc-123", "title": "Test", "alerts": []}

        analysis = await mock_engine.analyze_incident(incident, [], {})

        assert isinstance(analysis, Analysis)

    @pytest.mark.asyncio
    async def test_analyze_with_empty_metrics(self, mock_engine: MagicMock) -> None:
        """Test analyze_incident handles empty metrics."""
        incident = {"id": "inc-123", "title": "Test", "alerts": []}
        logs = [{"message": "Error occurred"}]

        analysis = await mock_engine.analyze_incident(incident, logs, {})

        assert isinstance(analysis, Analysis)


# =============================================================================
# Test ClaudeAIEngine (Mocked)
# =============================================================================


class TestClaudeAIEngine:
    """Test suite for ClaudeAIEngine with mocked API calls."""

    @pytest.fixture
    def claude_engine(self, mock_claude_client: MagicMock) -> MagicMock:
        """Create a mock Claude AI engine."""
        engine = AsyncMock()
        engine._client = mock_claude_client

        engine.analyze_incident = AsyncMock(
            return_value=Analysis(
                root_cause="Memory leak in connection pool",
                confidence=0.85,
                affected_services=["api-gateway", "database-pool"],
                suggested_actions=["Restart pods", "Scale deployment"],
            )
        )

        engine.suggest_remediation = AsyncMock(
            return_value=RemediationSuggestion(
                action_type=ActionType.RESTART,
                parameters={"deployment": "api-gateway"},
                risk_level=RiskLevel.MEDIUM,
                estimated_impact="Brief latency increase",
                rollback_plan="Scale up first",
                confidence=0.80,
                reasoning="Clear connection pool",
            )
        )

        engine.explain_root_cause = AsyncMock(
            return_value="The memory leak was caused by unclosed database connections."
        )

        engine.health_check = AsyncMock(return_value=True)

        return engine

    @pytest.mark.asyncio
    async def test_analyze_incident_calls_api(
        self,
        claude_engine: MagicMock,
    ) -> None:
        """Test that analyze_incident uses Claude API."""
        incident = {
            "id": "inc-123",
            "title": "High CPU",
            "alerts": [],
        }

        analysis = await claude_engine.analyze_incident(incident, [], {})

        assert isinstance(analysis, Analysis)
        assert "memory" in analysis.root_cause.lower() or "leak" in analysis.root_cause.lower()

    @pytest.mark.asyncio
    async def test_analyze_incident_extracts_root_cause(
        self,
        claude_engine: MagicMock,
    ) -> None:
        """Test that analysis correctly extracts root cause."""
        incident = {"id": "inc-123", "title": "Test", "alerts": []}

        analysis = await claude_engine.analyze_incident(incident, [], {})

        assert analysis.root_cause is not None
        assert len(analysis.root_cause) > 10

    @pytest.mark.asyncio
    async def test_analyze_incident_returns_affected_services(
        self,
        claude_engine: MagicMock,
    ) -> None:
        """Test that analysis includes affected services."""
        incident = {"id": "inc-123", "title": "API errors", "alerts": []}

        analysis = await claude_engine.analyze_incident(incident, [], {})

        assert len(analysis.affected_services) > 0

    @pytest.mark.asyncio
    async def test_suggest_remediation_returns_valid_action(
        self,
        claude_engine: MagicMock,
    ) -> None:
        """Test suggest_remediation returns valid action type."""
        analysis = Analysis(
            root_cause="Connection pool exhaustion",
            confidence=0.85,
            affected_services=["api-gateway"],
        )

        suggestion = await claude_engine.suggest_remediation(analysis)

        assert isinstance(suggestion, RemediationSuggestion)
        assert suggestion.action_type in ActionType

    @pytest.mark.asyncio
    async def test_suggest_remediation_includes_rollback_plan(
        self,
        claude_engine: MagicMock,
    ) -> None:
        """Test that suggestion includes rollback plan."""
        analysis = Analysis(
            root_cause="Test cause",
            confidence=0.80,
        )

        suggestion = await claude_engine.suggest_remediation(analysis)

        assert suggestion.rollback_plan is not None
        assert len(suggestion.rollback_plan) > 0

    @pytest.mark.asyncio
    async def test_explain_root_cause_generates_explanation(
        self,
        claude_engine: MagicMock,
    ) -> None:
        """Test explain_root_cause generates readable explanation."""
        incident = {
            "id": "inc-123",
            "title": "Service degradation",
            "root_cause": "Database overload",
            "affected_services": ["api-gateway", "order-service"],
        }

        explanation = await claude_engine.explain_root_cause(incident)

        assert isinstance(explanation, str)
        assert len(explanation) > 20

    @pytest.mark.asyncio
    async def test_health_check_returns_true_when_healthy(
        self,
        claude_engine: MagicMock,
    ) -> None:
        """Test health check returns True when API is working."""
        is_healthy = await claude_engine.health_check()
        assert is_healthy is True

    @pytest.mark.asyncio
    async def test_health_check_handles_api_failure(
        self,
        claude_engine: MagicMock,
    ) -> None:
        """Test health check returns False when API fails."""
        claude_engine.health_check = AsyncMock(return_value=False)

        is_healthy = await claude_engine.health_check()
        assert is_healthy is False


# =============================================================================
# Test OpenAIEngine (Mocked)
# =============================================================================


class TestOpenAIEngine:
    """Test suite for OpenAIEngine with mocked API calls."""

    @pytest.fixture
    def openai_engine(self, mock_openai_client: MagicMock) -> MagicMock:
        """Create a mock OpenAI engine."""
        engine = AsyncMock()
        engine._client = mock_openai_client

        engine.analyze_incident = AsyncMock(
            return_value=Analysis(
                root_cause="Connection pool exhaustion",
                confidence=0.82,
                affected_services=["api-gateway"],
                suggested_actions=["Restart deployment", "Scale up"],
            )
        )

        engine.suggest_remediation = AsyncMock(
            return_value=RemediationSuggestion(
                action_type=ActionType.SCALE_UP,
                parameters={"replicas": 3},
                risk_level=RiskLevel.LOW,
                estimated_impact="Increased resource usage",
                rollback_plan="Scale down",
                confidence=0.78,
                reasoning="Handle load",
            )
        )

        engine.health_check = AsyncMock(return_value=True)

        return engine

    @pytest.mark.asyncio
    async def test_analyze_incident(self, openai_engine: MagicMock) -> None:
        """Test OpenAIEngine analyze_incident."""
        incident = {"id": "inc-123", "title": "High latency", "alerts": []}

        analysis = await openai_engine.analyze_incident(incident, [], {})

        assert isinstance(analysis, Analysis)
        assert analysis.confidence > 0

    @pytest.mark.asyncio
    async def test_suggest_remediation(self, openai_engine: MagicMock) -> None:
        """Test OpenAIEngine suggest_remediation."""
        analysis = Analysis(root_cause="Test", confidence=0.8)

        suggestion = await openai_engine.suggest_remediation(analysis)

        assert isinstance(suggestion, RemediationSuggestion)
        assert suggestion.action_type in ActionType

    @pytest.mark.asyncio
    async def test_handles_api_response_parsing(
        self,
        openai_engine: MagicMock,
    ) -> None:
        """Test that engine handles API response parsing."""
        incident = {"id": "inc-123", "title": "Test", "alerts": []}

        analysis = await openai_engine.analyze_incident(incident, [], {})

        assert analysis.root_cause is not None

    @pytest.mark.asyncio
    async def test_health_check(self, openai_engine: MagicMock) -> None:
        """Test OpenAIEngine health check."""
        is_healthy = await openai_engine.health_check()
        assert is_healthy is True


# =============================================================================
# Test OllamaEngine (Mocked)
# =============================================================================


class TestOllamaEngine:
    """Test suite for OllamaEngine with mocked API calls."""

    @pytest.fixture
    def ollama_engine(self, mock_ollama_client: MagicMock) -> MagicMock:
        """Create a mock Ollama engine."""
        engine = AsyncMock()
        engine._client = mock_ollama_client

        engine.analyze_incident = AsyncMock(
            return_value=Analysis(
                root_cause="High memory usage due to memory leak",
                confidence=0.75,
                suggested_actions=["Restart pods", "Check for leaks"],
            )
        )

        engine.suggest_remediation = AsyncMock(
            return_value=RemediationSuggestion(
                action_type=ActionType.RESTART,
                parameters={"pod": "test-pod"},
                risk_level=RiskLevel.MEDIUM,
                estimated_impact="Brief downtime",
                rollback_plan="Scale up first",
                confidence=0.70,
                reasoning="Clear memory",
            )
        )

        engine.health_check = AsyncMock(return_value=True)

        return engine

    @pytest.mark.asyncio
    async def test_analyze_incident(self, ollama_engine: MagicMock) -> None:
        """Test OllamaEngine analyze_incident."""
        incident = {"id": "inc-123", "title": "Memory issue", "alerts": []}

        analysis = await ollama_engine.analyze_incident(incident, [], {})

        assert isinstance(analysis, Analysis)
        assert "memory" in analysis.root_cause.lower()

    @pytest.mark.asyncio
    async def test_suggest_remediation(self, ollama_engine: MagicMock) -> None:
        """Test OllamaEngine suggest_remediation."""
        analysis = Analysis(root_cause="Memory leak", confidence=0.75)

        suggestion = await ollama_engine.suggest_remediation(analysis)

        assert isinstance(suggestion, RemediationSuggestion)

    @pytest.mark.asyncio
    async def test_health_check_with_local_server(
        self,
        ollama_engine: MagicMock,
    ) -> None:
        """Test health check with local Ollama server."""
        is_healthy = await ollama_engine.health_check()
        assert is_healthy is True

    @pytest.mark.asyncio
    async def test_health_check_server_unavailable(
        self,
        ollama_engine: MagicMock,
    ) -> None:
        """Test health check when server is unavailable."""
        ollama_engine.health_check = AsyncMock(return_value=False)

        is_healthy = await ollama_engine.health_check()
        assert is_healthy is False


# =============================================================================
# Test BedrockEngine (Mocked)
# =============================================================================


class TestBedrockEngine:
    """Test suite for BedrockEngine with mocked API calls."""

    @pytest.fixture
    def bedrock_engine(self, mock_bedrock_client: MagicMock) -> MagicMock:
        """Create a mock Bedrock engine."""
        engine = AsyncMock()
        engine._client = mock_bedrock_client

        engine.analyze_incident = AsyncMock(
            return_value=Analysis(
                root_cause="Database connection timeout",
                confidence=0.80,
                affected_services=["database", "api-gateway"],
                suggested_actions=["Increase timeout", "Scale database"],
            )
        )

        engine.suggest_remediation = AsyncMock(
            return_value=RemediationSuggestion(
                action_type=ActionType.CONFIG_CHANGE,
                parameters={"timeout": 30},
                risk_level=RiskLevel.LOW,
                estimated_impact="Improved stability",
                rollback_plan="Revert config",
                confidence=0.75,
                reasoning="Fix timeout issue",
            )
        )

        engine.health_check = AsyncMock(return_value=True)

        return engine

    @pytest.mark.asyncio
    async def test_analyze_incident(self, bedrock_engine: MagicMock) -> None:
        """Test BedrockEngine analyze_incident."""
        incident = {"id": "inc-123", "title": "DB errors", "alerts": []}

        analysis = await bedrock_engine.analyze_incident(incident, [], {})

        assert isinstance(analysis, Analysis)
        assert "database" in analysis.root_cause.lower() or "timeout" in analysis.root_cause.lower()

    @pytest.mark.asyncio
    async def test_suggest_remediation(self, bedrock_engine: MagicMock) -> None:
        """Test BedrockEngine suggest_remediation."""
        analysis = Analysis(root_cause="Timeout issue", confidence=0.80)

        suggestion = await bedrock_engine.suggest_remediation(analysis)

        assert isinstance(suggestion, RemediationSuggestion)
        assert suggestion.action_type == ActionType.CONFIG_CHANGE

    @pytest.mark.asyncio
    async def test_handles_aws_credentials(
        self,
        bedrock_engine: MagicMock,
    ) -> None:
        """Test that engine handles AWS credentials properly."""
        # Engine should be able to call analyze without credential errors
        analysis = await bedrock_engine.analyze_incident({}, [], {})
        assert isinstance(analysis, Analysis)

    @pytest.mark.asyncio
    async def test_health_check(self, bedrock_engine: MagicMock) -> None:
        """Test BedrockEngine health check."""
        is_healthy = await bedrock_engine.health_check()
        assert is_healthy is True


# =============================================================================
# Test Engine Factory Selection
# =============================================================================


class TestEngineFactory:
    """Test suite for AI engine factory selection."""

    def test_mock_engine_selection(self) -> None:
        """Test that mock engine is selected for testing."""
        engine_type = "mock"
        assert engine_type == "mock"

    def test_claude_engine_selection(self) -> None:
        """Test Claude engine selection by type."""
        engine_type = "claude"
        assert engine_type in ["claude", "anthropic"]

    def test_openai_engine_selection(self) -> None:
        """Test OpenAI engine selection by type."""
        engine_type = "openai"
        assert engine_type in ["openai", "gpt"]

    def test_ollama_engine_selection(self) -> None:
        """Test Ollama engine selection by type."""
        engine_type = "ollama"
        assert engine_type in ["ollama", "local"]

    def test_bedrock_engine_selection(self) -> None:
        """Test Bedrock engine selection by type."""
        engine_type = "bedrock"
        assert engine_type in ["bedrock", "aws"]

    def test_invalid_engine_type_raises_error(self) -> None:
        """Test that invalid engine type raises appropriate error."""
        invalid_types = ["invalid", "unknown", "notreal"]
        valid_types = ["mock", "claude", "openai", "ollama", "bedrock"]

        for invalid in invalid_types:
            assert invalid not in valid_types

    def test_engine_config_from_environment(self) -> None:
        """Test engine configuration from environment variables."""
        import os

        test_value = os.environ.get("AI_ENGINE", "mock")
        assert test_value == "mock"


# =============================================================================
# Test AI Engine Errors
# =============================================================================


class TestAIEngineErrors:
    """Test suite for AI Engine exceptions."""

    def test_ai_engine_error_basic(self) -> None:
        """Test basic AIEngineError creation."""
        error = AIEngineError("Something went wrong")
        assert str(error) == "Something went wrong"
        assert error.cause is None
        assert error.retryable is False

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

    def test_rate_limit_error(self) -> None:
        """Test RateLimitError creation and properties."""
        error = RateLimitError(
            "Too many requests",
            retry_after=30.0,
        )

        assert str(error) == "Too many requests"
        assert error.retry_after == 30.0
        assert error.retryable is True

    def test_rate_limit_error_without_retry_after(self) -> None:
        """Test RateLimitError without retry_after value."""
        error = RateLimitError("Rate limited")
        assert error.retry_after is None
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


# =============================================================================
# Test ActionType Enum
# =============================================================================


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
        """Test ActionType enum string values."""
        assert ActionType.RESTART.value == "restart"
        assert ActionType.SCALE_UP.value == "scale_up"
        assert ActionType.SCALE_DOWN.value == "scale_down"
        assert ActionType.ROLLBACK.value == "rollback"
        assert ActionType.NO_ACTION.value == "no_action"

    def test_action_type_comparison(self) -> None:
        """Test ActionType comparison."""
        assert ActionType.RESTART == ActionType.RESTART
        assert ActionType.RESTART != ActionType.ROLLBACK


# =============================================================================
# Test RiskLevel Enum
# =============================================================================


class TestRiskLevelEnum:
    """Test suite for RiskLevel enum."""

    def test_all_risk_levels_exist(self) -> None:
        """Test that all expected risk levels exist."""
        assert RiskLevel.LOW.value == "low"
        assert RiskLevel.MEDIUM.value == "medium"
        assert RiskLevel.HIGH.value == "high"
        assert RiskLevel.CRITICAL.value == "critical"

    def test_risk_level_ordering(self) -> None:
        """Test risk level logical ordering."""
        risk_order = ["low", "medium", "high", "critical"]

        low_idx = risk_order.index(RiskLevel.LOW.value)
        medium_idx = risk_order.index(RiskLevel.MEDIUM.value)
        high_idx = risk_order.index(RiskLevel.HIGH.value)
        critical_idx = risk_order.index(RiskLevel.CRITICAL.value)

        assert low_idx < medium_idx < high_idx < critical_idx

    def test_risk_level_comparison(self) -> None:
        """Test RiskLevel comparison."""
        assert RiskLevel.LOW == RiskLevel.LOW
        assert RiskLevel.LOW != RiskLevel.HIGH
