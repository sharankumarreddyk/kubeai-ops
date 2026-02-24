"""Abstract base class and data models for AI engines."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional


class RiskLevel(str, Enum):
    """Risk levels for remediation actions."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ActionType(str, Enum):
    """Types of remediation actions."""

    SCALE_UP = "scale_up"
    SCALE_DOWN = "scale_down"
    RESTART = "restart"
    ROLLBACK = "rollback"
    CONFIG_CHANGE = "config_change"
    NETWORK_ADJUST = "network_adjust"
    RESOURCE_ADJUST = "resource_adjust"
    MANUAL_INTERVENTION = "manual_intervention"
    ALERT_ESCALATION = "alert_escalation"
    NO_ACTION = "no_action"


@dataclass
class Analysis:
    """Result of incident analysis by the AI engine.

    Attributes:
        root_cause: Identified root cause of the incident
        confidence: Confidence score (0.0 to 1.0) in the analysis
        affected_services: List of services affected by the incident
        related_incidents: List of potentially related incident IDs
        suggested_actions: List of suggested remediation action descriptions
        analysis_timestamp: When the analysis was performed
        raw_response: Raw response from the AI engine (for debugging)
        metadata: Additional metadata from the analysis
    """

    root_cause: str
    confidence: float
    affected_services: List[str] = field(default_factory=list)
    related_incidents: List[str] = field(default_factory=list)
    suggested_actions: List[str] = field(default_factory=list)
    analysis_timestamp: datetime = field(default_factory=datetime.utcnow)
    raw_response: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Validate confidence score."""
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError(f"Confidence must be between 0.0 and 1.0, got {self.confidence}")

    def to_dict(self) -> Dict[str, Any]:
        """Convert analysis to dictionary."""
        return {
            "root_cause": self.root_cause,
            "confidence": self.confidence,
            "affected_services": self.affected_services,
            "related_incidents": self.related_incidents,
            "suggested_actions": self.suggested_actions,
            "analysis_timestamp": self.analysis_timestamp.isoformat(),
            "metadata": self.metadata,
        }


@dataclass
class RemediationSuggestion:
    """Suggested remediation action for an incident.

    Attributes:
        action_type: Type of remediation action
        parameters: Parameters for the action (e.g., scale count, config values)
        risk_level: Risk level of performing this action
        estimated_impact: Expected impact of the action
        rollback_plan: Steps to rollback if the action fails
        prerequisites: Prerequisites before executing the action
        confidence: Confidence in the suggestion (0.0 to 1.0)
        reasoning: Explanation for why this action is suggested
    """

    action_type: ActionType
    parameters: Dict[str, Any]
    risk_level: RiskLevel
    estimated_impact: str
    rollback_plan: str
    prerequisites: List[str] = field(default_factory=list)
    confidence: float = 0.0
    reasoning: str = ""

    def __post_init__(self) -> None:
        """Validate confidence score."""
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError(f"Confidence must be between 0.0 and 1.0, got {self.confidence}")

    def to_dict(self) -> Dict[str, Any]:
        """Convert suggestion to dictionary."""
        return {
            "action_type": self.action_type.value,
            "parameters": self.parameters,
            "risk_level": self.risk_level.value,
            "estimated_impact": self.estimated_impact,
            "rollback_plan": self.rollback_plan,
            "prerequisites": self.prerequisites,
            "confidence": self.confidence,
            "reasoning": self.reasoning,
        }


class AIEngine(ABC):
    """Abstract base class for AI engines used in incident analysis.

    This interface defines the contract for AI engines that analyze
    incidents, suggest remediations, and explain root causes.
    """

    @abstractmethod
    async def analyze_incident(
        self,
        incident: Dict[str, Any],
        logs: List[Dict[str, Any]],
        metrics: Dict[str, Any],
    ) -> Analysis:
        """Analyze an incident using logs and metrics context.

        Args:
            incident: Incident data including alert information, status, etc.
            logs: List of log entries related to the incident
            metrics: Metric data around the incident time window

        Returns:
            Analysis object containing root cause and recommendations

        Raises:
            AIEngineError: If analysis fails
        """
        pass

    @abstractmethod
    async def suggest_remediation(
        self,
        analysis: Analysis,
    ) -> RemediationSuggestion:
        """Suggest remediation actions based on incident analysis.

        Args:
            analysis: Previous analysis of the incident

        Returns:
            RemediationSuggestion with actionable steps

        Raises:
            AIEngineError: If suggestion generation fails
        """
        pass

    @abstractmethod
    async def explain_root_cause(
        self,
        incident: Dict[str, Any],
    ) -> str:
        """Generate a human-readable explanation of the root cause.

        Args:
            incident: Incident data to explain

        Returns:
            Human-readable explanation string

        Raises:
            AIEngineError: If explanation generation fails
        """
        pass

    @abstractmethod
    async def health_check(self) -> bool:
        """Check if the AI engine is healthy and operational.

        Returns:
            True if healthy, False otherwise
        """
        pass


class AIEngineError(Exception):
    """Base exception for AI engine errors."""

    def __init__(
        self,
        message: str,
        cause: Optional[Exception] = None,
        retryable: bool = False,
    ) -> None:
        """Initialize the error.

        Args:
            message: Error message
            cause: Original exception that caused this error
            retryable: Whether the operation can be retried
        """
        super().__init__(message)
        self.cause = cause
        self.retryable = retryable


class RateLimitError(AIEngineError):
    """Raised when API rate limits are exceeded."""

    def __init__(
        self,
        message: str,
        retry_after: Optional[float] = None,
    ) -> None:
        """Initialize rate limit error.

        Args:
            message: Error message
            retry_after: Seconds to wait before retrying
        """
        super().__init__(message, retryable=True)
        self.retry_after = retry_after


class TokenLimitError(AIEngineError):
    """Raised when token limits are exceeded."""

    pass


class InvalidResponseError(AIEngineError):
    """Raised when AI response cannot be parsed."""

    pass
