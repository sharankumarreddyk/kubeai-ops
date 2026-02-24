"""Runbook data models for the auto-generated runbook system."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional
from pydantic import BaseModel, Field
import yaml


class RunbookStatus(str, Enum):
    """Status of a runbook in its lifecycle."""
    DRAFT = "draft"
    ACTIVE = "active"
    DEPRECATED = "deprecated"


class StepType(str, Enum):
    """Type of step in a runbook."""
    CHECK = "check"           # Verify condition
    COMMAND = "command"       # Execute command
    QUERY = "query"           # Run Prometheus/Loki query
    WAIT = "wait"             # Wait for condition
    NOTIFY = "notify"         # Send notification
    MANUAL = "manual"         # Requires human action
    DECISION = "decision"     # Branch based on condition


class RemediationAction(BaseModel):
    """A remediation action that can be executed.

    Attributes:
        name: Human-readable name for the action
        action_type: Type of action (restart_pod, scale_deployment, rollback, etc.)
        parameters: Action-specific parameters
        condition: Optional condition that must be met to execute
        cooldown_minutes: Minimum time between executions
        max_attempts: Maximum number of retry attempts
        requires_approval: Whether human approval is required
    """
    name: str
    action_type: str  # restart_pod, scale_deployment, rollback, etc.
    parameters: dict[str, Any] = Field(default_factory=dict)
    condition: Optional[str] = None  # When to execute
    cooldown_minutes: int = 5
    max_attempts: int = 3
    requires_approval: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return self.model_dump()


class DiagnosisStep(BaseModel):
    """A step in the diagnosis process.

    Attributes:
        id: Unique identifier for this step
        name: Human-readable step name
        step_type: Type of step (check, command, query, etc.)
        description: Detailed description of what this step does
        command: Shell command to execute (for command type)
        query: Prometheus/Loki query (for query type)
        expected_result: What result indicates success
        on_success: Next step ID on success
        on_failure: Next step ID on failure
        timeout_seconds: Maximum execution time
    """
    id: str
    name: str
    step_type: StepType
    description: str
    command: Optional[str] = None
    query: Optional[str] = None
    expected_result: Optional[str] = None
    on_success: Optional[str] = None  # Next step ID
    on_failure: Optional[str] = None  # Next step ID
    timeout_seconds: int = 60

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return self.model_dump()


class DetectionRule(BaseModel):
    """Rules for detecting when this runbook applies.

    Attributes:
        alerts: List of alert patterns to match (name, labels, severity)
        metrics: List of metric conditions
        logs: List of log patterns to match
        services: List of service names this applies to
        keywords: Keywords to match in alert/incident descriptions
    """
    alerts: list[dict[str, str]] = Field(default_factory=list)  # Alert patterns
    metrics: list[dict[str, str]] = Field(default_factory=list)  # Metric conditions
    logs: list[str] = Field(default_factory=list)  # Log patterns
    services: list[str] = Field(default_factory=list)  # Service names
    keywords: list[str] = Field(default_factory=list)  # Keywords

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return self.model_dump()


class Prevention(BaseModel):
    """Prevention recommendations to avoid this incident type.

    Attributes:
        recommendations: List of preventive actions
        monitoring: Additional monitoring to add
        alerts_to_add: New alerts that could catch this earlier
        config_changes: Configuration changes to prevent recurrence
    """
    recommendations: list[str] = Field(default_factory=list)
    monitoring: list[str] = Field(default_factory=list)
    alerts_to_add: list[dict[str, Any]] = Field(default_factory=list)
    config_changes: list[str] = Field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return self.model_dump()


class ExecutionResult(BaseModel):
    """Result of executing a runbook or step.

    Attributes:
        success: Whether execution was successful
        step_id: ID of the step that was executed
        output: Output from the step
        error: Error message if failed
        duration_seconds: Time taken to execute
        next_step: Suggested next step
    """
    success: bool
    step_id: Optional[str] = None
    output: Optional[str] = None
    error: Optional[str] = None
    duration_seconds: float = 0.0
    next_step: Optional[str] = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class Runbook(BaseModel):
    """A runbook for handling a specific type of incident.

    Runbooks are generated from resolved incidents and capture the knowledge
    of how to diagnose and remediate specific types of issues.

    Attributes:
        id: Unique identifier
        name: Human-readable name
        description: Detailed description
        version: Semantic version
        status: Current status (draft, active, deprecated)
        generated_from_incident: ID of incident that generated this runbook
        created_at: Creation timestamp
        updated_at: Last update timestamp
        created_by: Creator (ai-generator or username)
        tags: Tags for categorization
        services: Services this runbook applies to
        confidence: Confidence score (0-1)
        detection: Detection rules
        diagnosis: List of diagnosis steps
        remediation_automatic: Automatic remediation actions
        remediation_manual: Manual remediation steps
        prevention: Prevention recommendations
        times_used: Number of times used
        times_successful: Number of successful uses
        avg_resolution_time_seconds: Average resolution time
    """

    # Metadata
    id: str
    name: str
    description: str
    version: str = "1.0.0"
    status: RunbookStatus = RunbookStatus.DRAFT

    # Source
    generated_from_incident: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    created_by: str = "ai-generator"

    # Matching
    tags: list[str] = Field(default_factory=list)
    services: list[str] = Field(default_factory=list)  # Applicable services
    confidence: float = 0.0  # How confident we are this runbook works

    # Content
    detection: DetectionRule = Field(default_factory=DetectionRule)
    diagnosis: list[DiagnosisStep] = Field(default_factory=list)
    remediation_automatic: list[RemediationAction] = Field(default_factory=list)
    remediation_manual: list[dict[str, str]] = Field(default_factory=list)
    prevention: Prevention = Field(default_factory=Prevention)

    # Stats
    times_used: int = 0
    times_successful: int = 0
    avg_resolution_time_seconds: float = 0.0

    class Config:
        """Pydantic model configuration."""
        json_encoders = {
            datetime: lambda v: v.isoformat(),
        }

    def to_yaml(self) -> str:
        """Export as YAML for version control.

        Returns:
            YAML string representation
        """
        data = self.model_dump(mode="json")
        return yaml.dump(data, default_flow_style=False, sort_keys=False, allow_unicode=True)

    @classmethod
    def from_yaml(cls, yaml_str: str) -> "Runbook":
        """Parse from YAML.

        Args:
            yaml_str: YAML string to parse

        Returns:
            Runbook instance
        """
        data = yaml.safe_load(yaml_str)
        return cls(**data)

    @property
    def success_rate(self) -> float:
        """Calculate success rate of this runbook.

        Returns:
            Success rate as a float between 0 and 1
        """
        if self.times_used == 0:
            return 0.0
        return self.times_successful / self.times_used

    @property
    def is_effective(self) -> bool:
        """Check if runbook meets effectiveness threshold.

        Returns:
            True if runbook has been used at least 3 times with >70% success
        """
        return self.times_used >= 3 and self.success_rate >= 0.7

    def update_stats(self, success: bool, resolution_time: float) -> None:
        """Update runbook statistics after use.

        Args:
            success: Whether the runbook successfully resolved the incident
            resolution_time: Time taken to resolve in seconds
        """
        self.times_used += 1
        if success:
            self.times_successful += 1

        # Update rolling average resolution time
        if self.avg_resolution_time_seconds == 0:
            self.avg_resolution_time_seconds = resolution_time
        else:
            # Weighted average favoring recent executions
            self.avg_resolution_time_seconds = (
                0.7 * self.avg_resolution_time_seconds + 0.3 * resolution_time
            )

        self.updated_at = datetime.now(timezone.utc)

    def activate(self) -> None:
        """Activate the runbook for production use."""
        self.status = RunbookStatus.ACTIVE
        self.updated_at = datetime.now(timezone.utc)

    def deprecate(self) -> None:
        """Mark the runbook as deprecated."""
        self.status = RunbookStatus.DEPRECATED
        self.updated_at = datetime.now(timezone.utc)

    def to_summary(self) -> dict[str, Any]:
        """Get a summary for API responses.

        Returns:
            Dictionary with summary fields
        """
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description[:200] if len(self.description) > 200 else self.description,
            "version": self.version,
            "status": self.status.value,
            "services": self.services,
            "tags": self.tags,
            "confidence": self.confidence,
            "success_rate": self.success_rate,
            "times_used": self.times_used,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }
