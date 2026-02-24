"""Learning data models for the Incident Learning System.

This module defines the data structures used throughout the learning system
for tracking feedback, patterns, rules, suggestions, and metrics.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator


class FeedbackRating(str, Enum):
    """Rating scale for user feedback."""

    CORRECT = "correct"
    PARTIALLY_CORRECT = "partially_correct"
    INCORRECT = "incorrect"


class FeedbackType(str, Enum):
    """Types of feedback that can be collected."""

    ROOT_CAUSE_ACCURACY = "root_cause_accuracy"
    REMEDIATION_EFFECTIVENESS = "remediation_effectiveness"
    RUNBOOK_USEFULNESS = "runbook_usefulness"
    SUGGESTION_QUALITY = "suggestion_quality"
    OVERALL_SATISFACTION = "overall_satisfaction"


class PatternType(str, Enum):
    """Types of patterns that can be extracted."""

    ALERT_ROOT_CAUSE = "alert_root_cause"
    LOG_ISSUE_TYPE = "log_issue_type"
    METRIC_FAILURE_MODE = "metric_failure_mode"
    SERVICE_DEPENDENCY = "service_dependency"
    TEMPORAL_CORRELATION = "temporal_correlation"


class RuleOperator(str, Enum):
    """Operators for rule conditions."""

    EQUALS = "equals"
    NOT_EQUALS = "not_equals"
    CONTAINS = "contains"
    NOT_CONTAINS = "not_contains"
    MATCHES_REGEX = "matches_regex"
    GREATER_THAN = "greater_than"
    LESS_THAN = "less_than"
    IN_LIST = "in_list"
    NOT_IN_LIST = "not_in_list"


def generate_id() -> str:
    """Generate a unique identifier."""
    return str(uuid.uuid4())


def utc_now() -> datetime:
    """Get current UTC datetime."""
    return datetime.now(timezone.utc)


class ResolutionFeedback(BaseModel):
    """User feedback on AI-provided incident analysis and remediation.

    Tracks feedback on root cause accuracy, remediation effectiveness,
    and runbook usefulness to improve the learning system over time.
    """

    id: str = Field(default_factory=generate_id)
    incident_id: str = Field(..., description="ID of the incident this feedback relates to")

    # Feedback ratings
    root_cause_rating: FeedbackRating | None = Field(
        default=None,
        description="Rating for root cause accuracy"
    )
    remediation_rating: FeedbackRating | None = Field(
        default=None,
        description="Rating for remediation effectiveness"
    )
    runbook_rating: FeedbackRating | None = Field(
        default=None,
        description="Rating for runbook usefulness"
    )

    # Additional context
    feedback_type: FeedbackType = Field(
        default=FeedbackType.OVERALL_SATISFACTION,
        description="Type of feedback being provided"
    )
    comments: str | None = Field(
        default=None,
        description="Optional user comments or reasons"
    )
    correct_root_cause: str | None = Field(
        default=None,
        description="User-provided correct root cause if AI was wrong"
    )
    correct_remediation: str | None = Field(
        default=None,
        description="User-provided correct remediation if AI was wrong"
    )

    # Metadata
    provided_by: str = Field(
        default="anonymous",
        description="User or system that provided the feedback"
    )
    created_at: datetime = Field(default_factory=utc_now)

    # Outcome tracking
    incident_resolved: bool = Field(
        default=False,
        description="Whether the incident was actually resolved"
    )
    resolution_time_seconds: float | None = Field(
        default=None,
        description="Time to resolution in seconds"
    )
    auto_resolved: bool = Field(
        default=False,
        description="Whether the incident was auto-resolved"
    )

    # AI context at time of feedback
    ai_confidence: float | None = Field(
        default=None,
        description="AI confidence score when suggestion was made"
    )
    suggested_runbook: str | None = Field(
        default=None,
        description="Runbook that was suggested"
    )
    suggested_root_cause: str | None = Field(
        default=None,
        description="Root cause that was suggested"
    )

    class Config:
        """Pydantic model configuration."""

        json_encoders = {datetime: lambda v: v.isoformat()}

    def calculate_weight(self) -> float:
        """Calculate feedback weight based on outcome and confidence.

        Feedback is weighted higher when:
        - The incident was actually resolved (confirms effectiveness)
        - Resolution was quick (suggests correct diagnosis)
        - Feedback provider is identified (accountability)

        Returns:
            Weight multiplier for this feedback (0.5 to 2.0)
        """
        weight = 1.0

        # Increase weight if incident was resolved
        if self.incident_resolved:
            weight *= 1.5

        # Increase weight for quick resolutions
        if self.resolution_time_seconds is not None:
            if self.resolution_time_seconds < 300:  # Under 5 minutes
                weight *= 1.3
            elif self.resolution_time_seconds < 900:  # Under 15 minutes
                weight *= 1.1

        # Increase weight for identified providers
        if self.provided_by and self.provided_by != "anonymous":
            weight *= 1.2

        return min(weight, 2.0)  # Cap at 2x


class IncidentPattern(BaseModel):
    """Pattern extracted from resolved incidents.

    Represents learned associations between incident characteristics
    (alerts, logs, metrics) and their root causes or resolutions.
    """

    id: str = Field(default_factory=generate_id)
    pattern_type: PatternType = Field(
        ...,
        description="Type of pattern this represents"
    )
    name: str = Field(..., description="Human-readable pattern name")
    description: str = Field(
        default="",
        description="Detailed description of the pattern"
    )

    # Pattern definition
    alert_names: list[str] = Field(
        default_factory=list,
        description="Alert names that match this pattern"
    )
    alert_labels: dict[str, str] = Field(
        default_factory=dict,
        description="Alert labels that characterize this pattern"
    )
    log_signatures: list[str] = Field(
        default_factory=list,
        description="Log message patterns (regex) for matching"
    )
    metric_conditions: dict[str, Any] = Field(
        default_factory=dict,
        description="Metric conditions that identify this pattern"
    )
    service_patterns: list[str] = Field(
        default_factory=list,
        description="Service name patterns that apply"
    )
    namespace_patterns: list[str] = Field(
        default_factory=list,
        description="Namespace patterns that apply"
    )

    # Pattern outcomes
    root_cause: str = Field(
        default="",
        description="Common root cause for this pattern"
    )
    recommended_runbooks: list[str] = Field(
        default_factory=list,
        description="Runbooks effective for this pattern"
    )
    recommended_actions: list[str] = Field(
        default_factory=list,
        description="Remediation actions effective for this pattern"
    )

    # Statistics
    occurrence_count: int = Field(
        default=0,
        description="Number of times this pattern has been observed"
    )
    success_count: int = Field(
        default=0,
        description="Number of successful resolutions using this pattern"
    )
    confidence: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Confidence score for this pattern"
    )

    # Versioning
    version: int = Field(default=1, description="Pattern version number")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    last_matched_at: datetime | None = Field(
        default=None,
        description="Last time this pattern was matched"
    )
    expires_at: datetime | None = Field(
        default=None,
        description="When this pattern should be considered stale"
    )

    # Clustering
    cluster_id: str | None = Field(
        default=None,
        description="ID of the incident cluster this belongs to"
    )
    similar_pattern_ids: list[str] = Field(
        default_factory=list,
        description="IDs of similar patterns"
    )

    # Source tracking
    source_incident_ids: list[str] = Field(
        default_factory=list,
        description="Incident IDs that contributed to this pattern"
    )

    class Config:
        """Pydantic model configuration."""

        json_encoders = {datetime: lambda v: v.isoformat()}

    def update_statistics(
        self,
        matched: bool = True,
        successful: bool = False,
    ) -> None:
        """Update pattern statistics after a match.

        Args:
            matched: Whether the pattern was matched
            successful: Whether the resolution was successful
        """
        if matched:
            self.occurrence_count += 1
            self.last_matched_at = utc_now()

        if successful:
            self.success_count += 1

        # Recalculate confidence
        if self.occurrence_count > 0:
            base_confidence = self.success_count / self.occurrence_count
            # Apply decay based on recency (patterns decay over time)
            self.confidence = base_confidence

        self.updated_at = utc_now()

    def increment_version(self) -> None:
        """Increment the pattern version."""
        self.version += 1
        self.updated_at = utc_now()

    def is_expired(self) -> bool:
        """Check if the pattern has expired."""
        if self.expires_at is None:
            return False
        return utc_now() >= self.expires_at


class RuleCondition(BaseModel):
    """Single condition in a learned rule."""

    field: str = Field(..., description="Field to evaluate")
    operator: RuleOperator = Field(..., description="Comparison operator")
    value: Any = Field(..., description="Value to compare against")
    weight: float = Field(
        default=1.0,
        ge=0.0,
        le=1.0,
        description="Weight of this condition in rule evaluation"
    )

    def evaluate(self, context: dict[str, Any]) -> bool:
        """Evaluate this condition against a context.

        Args:
            context: Dictionary containing field values

        Returns:
            True if the condition is satisfied
        """
        field_value = context.get(self.field)
        if field_value is None:
            return False

        if self.operator == RuleOperator.EQUALS:
            return field_value == self.value
        elif self.operator == RuleOperator.NOT_EQUALS:
            return field_value != self.value
        elif self.operator == RuleOperator.CONTAINS:
            return self.value in str(field_value)
        elif self.operator == RuleOperator.NOT_CONTAINS:
            return self.value not in str(field_value)
        elif self.operator == RuleOperator.MATCHES_REGEX:
            import re
            return bool(re.search(self.value, str(field_value)))
        elif self.operator == RuleOperator.GREATER_THAN:
            return float(field_value) > float(self.value)
        elif self.operator == RuleOperator.LESS_THAN:
            return float(field_value) < float(self.value)
        elif self.operator == RuleOperator.IN_LIST:
            return field_value in self.value
        elif self.operator == RuleOperator.NOT_IN_LIST:
            return field_value not in self.value

        return False


class LearnedRule(BaseModel):
    """Rule learned from historical incident data.

    Rules encode if-then relationships discovered from patterns,
    such as "IF high memory AND Java service THEN memory leak".
    """

    id: str = Field(default_factory=generate_id)
    name: str = Field(..., description="Human-readable rule name")
    description: str = Field(
        default="",
        description="Detailed description of the rule"
    )

    # Rule definition
    conditions: list[RuleCondition] = Field(
        default_factory=list,
        description="Conditions that must be met for the rule to fire"
    )
    require_all: bool = Field(
        default=True,
        description="Whether all conditions must match (AND) or any (OR)"
    )

    # Rule actions
    inferred_root_cause: str = Field(
        default="",
        description="Root cause to infer when rule fires"
    )
    suggested_runbook: str | None = Field(
        default=None,
        description="Runbook to suggest when rule fires"
    )
    suggested_actions: list[str] = Field(
        default_factory=list,
        description="Actions to suggest when rule fires"
    )
    priority_adjustment: int = Field(
        default=0,
        description="Priority adjustment when rule fires (-2 to +2)"
    )

    # Statistics
    confidence: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Confidence score for this rule"
    )
    fire_count: int = Field(
        default=0,
        description="Number of times rule has fired"
    )
    success_count: int = Field(
        default=0,
        description="Number of successful outcomes when rule fired"
    )

    # Metadata
    enabled: bool = Field(default=True, description="Whether rule is active")
    version: int = Field(default=1, description="Rule version number")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Source tracking
    source_pattern_ids: list[str] = Field(
        default_factory=list,
        description="Pattern IDs that contributed to this rule"
    )
    source_feedback_ids: list[str] = Field(
        default_factory=list,
        description="Feedback IDs that contributed to this rule"
    )

    class Config:
        """Pydantic model configuration."""

        json_encoders = {datetime: lambda v: v.isoformat()}

    def evaluate(self, context: dict[str, Any]) -> tuple[bool, float]:
        """Evaluate the rule against a context.

        Args:
            context: Dictionary containing field values

        Returns:
            Tuple of (rule_fires, weighted_score)
        """
        if not self.enabled or not self.conditions:
            return False, 0.0

        results = []
        total_weight = 0.0

        for condition in self.conditions:
            matched = condition.evaluate(context)
            results.append((matched, condition.weight))
            total_weight += condition.weight

        if self.require_all:
            fires = all(r[0] for r in results)
        else:
            fires = any(r[0] for r in results)

        # Calculate weighted score
        if total_weight > 0:
            weighted_score = sum(
                r[1] for r in results if r[0]
            ) / total_weight
        else:
            weighted_score = 1.0 if fires else 0.0

        return fires, weighted_score * self.confidence

    def update_statistics(self, successful: bool = False) -> None:
        """Update rule statistics after firing.

        Args:
            successful: Whether the outcome was successful
        """
        self.fire_count += 1
        if successful:
            self.success_count += 1

        # Update confidence
        if self.fire_count > 0:
            self.confidence = self.success_count / self.fire_count

        self.updated_at = utc_now()


class SuggestionScore(BaseModel):
    """Confidence score and metadata for a suggestion.

    Tracks the scoring components that contributed to a suggestion
    being ranked and selected.
    """

    id: str = Field(default_factory=generate_id)
    suggestion_id: str = Field(..., description="ID of the suggestion")
    incident_id: str = Field(..., description="ID of the related incident")

    # Score components
    similarity_score: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Similarity to historical incidents"
    )
    success_rate_score: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Historical success rate"
    )
    recency_score: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="How recent the supporting data is"
    )
    service_match_score: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Service/namespace matching score"
    )
    rule_match_score: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Score from rule matching"
    )

    # Weights (configurable)
    similarity_weight: float = Field(default=0.3)
    success_rate_weight: float = Field(default=0.25)
    recency_weight: float = Field(default=0.15)
    service_match_weight: float = Field(default=0.15)
    rule_match_weight: float = Field(default=0.15)

    # Final score
    final_score: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Weighted final confidence score"
    )

    # Metadata
    created_at: datetime = Field(default_factory=utc_now)
    algorithm_version: str = Field(
        default="v1",
        description="Version of scoring algorithm used"
    )
    ab_test_group: str | None = Field(
        default=None,
        description="A/B test group if applicable"
    )

    # Contributing factors
    matched_pattern_ids: list[str] = Field(
        default_factory=list,
        description="Pattern IDs that contributed to score"
    )
    matched_rule_ids: list[str] = Field(
        default_factory=list,
        description="Rule IDs that contributed to score"
    )
    similar_incident_ids: list[str] = Field(
        default_factory=list,
        description="Similar incident IDs used in scoring"
    )

    class Config:
        """Pydantic model configuration."""

        json_encoders = {datetime: lambda v: v.isoformat()}

    def calculate_final_score(self) -> float:
        """Calculate the weighted final score.

        Returns:
            Final weighted score between 0 and 1
        """
        self.final_score = (
            self.similarity_score * self.similarity_weight +
            self.success_rate_score * self.success_rate_weight +
            self.recency_score * self.recency_weight +
            self.service_match_score * self.service_match_weight +
            self.rule_match_score * self.rule_match_weight
        )
        return self.final_score

    def to_explanation(self) -> dict[str, Any]:
        """Generate explanation of the score.

        Returns:
            Dictionary explaining score components
        """
        return {
            "final_score": round(self.final_score, 3),
            "components": {
                "similarity": {
                    "score": round(self.similarity_score, 3),
                    "weight": self.similarity_weight,
                    "contribution": round(
                        self.similarity_score * self.similarity_weight, 3
                    ),
                },
                "success_rate": {
                    "score": round(self.success_rate_score, 3),
                    "weight": self.success_rate_weight,
                    "contribution": round(
                        self.success_rate_score * self.success_rate_weight, 3
                    ),
                },
                "recency": {
                    "score": round(self.recency_score, 3),
                    "weight": self.recency_weight,
                    "contribution": round(
                        self.recency_score * self.recency_weight, 3
                    ),
                },
                "service_match": {
                    "score": round(self.service_match_score, 3),
                    "weight": self.service_match_weight,
                    "contribution": round(
                        self.service_match_score * self.service_match_weight, 3
                    ),
                },
                "rule_match": {
                    "score": round(self.rule_match_score, 3),
                    "weight": self.rule_match_weight,
                    "contribution": round(
                        self.rule_match_score * self.rule_match_weight, 3
                    ),
                },
            },
            "contributing_patterns": len(self.matched_pattern_ids),
            "contributing_rules": len(self.matched_rule_ids),
            "similar_incidents": len(self.similar_incident_ids),
        }


class LearningMetrics(BaseModel):
    """Metrics tracking learning system performance over time.

    Captures accuracy, precision, recall, and other performance
    indicators for the AI incident analysis system.
    """

    id: str = Field(default_factory=generate_id)
    period_start: datetime = Field(..., description="Start of measurement period")
    period_end: datetime = Field(..., description="End of measurement period")

    # Core accuracy metrics
    root_cause_accuracy: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Accuracy of root cause identification"
    )
    remediation_success_rate: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Success rate of suggested remediations"
    )
    suggestion_acceptance_rate: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Rate at which suggestions are accepted"
    )

    # Precision and recall
    precision: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Precision of suggestions (correct / total suggested)"
    )
    recall: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Recall of suggestions (correct / total correct possible)"
    )
    f1_score: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="F1 score (harmonic mean of precision and recall)"
    )

    # Error rates
    false_positive_rate: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Rate of false positive suggestions"
    )
    false_negative_rate: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Rate of missed correct suggestions"
    )

    # MTTR metrics
    mttr_average_seconds: float = Field(
        default=0.0,
        ge=0.0,
        description="Average mean time to resolution in seconds"
    )
    mttr_improvement_percent: float = Field(
        default=0.0,
        description="MTTR improvement compared to baseline"
    )

    # Volume metrics
    total_incidents: int = Field(
        default=0,
        ge=0,
        description="Total incidents in period"
    )
    incidents_with_suggestions: int = Field(
        default=0,
        ge=0,
        description="Incidents that received suggestions"
    )
    auto_resolved_incidents: int = Field(
        default=0,
        ge=0,
        description="Incidents auto-resolved by system"
    )
    feedback_received: int = Field(
        default=0,
        ge=0,
        description="Number of feedback entries received"
    )

    # Segmentation
    service: str | None = Field(
        default=None,
        description="Service these metrics are segmented by"
    )
    namespace: str | None = Field(
        default=None,
        description="Namespace these metrics are segmented by"
    )
    alert_type: str | None = Field(
        default=None,
        description="Alert type these metrics are segmented by"
    )

    # Metadata
    created_at: datetime = Field(default_factory=utc_now)
    model_version: str | None = Field(
        default=None,
        description="AI model version these metrics apply to"
    )

    class Config:
        """Pydantic model configuration."""

        json_encoders = {datetime: lambda v: v.isoformat()}

    def calculate_f1_score(self) -> float:
        """Calculate F1 score from precision and recall.

        Returns:
            F1 score between 0 and 1
        """
        if self.precision + self.recall == 0:
            self.f1_score = 0.0
        else:
            self.f1_score = (
                2 * self.precision * self.recall
            ) / (self.precision + self.recall)
        return self.f1_score

    def to_prometheus_format(self) -> list[dict[str, Any]]:
        """Export metrics in Prometheus-compatible format.

        Returns:
            List of metric dictionaries for Prometheus
        """
        labels = {}
        if self.service:
            labels["service"] = self.service
        if self.namespace:
            labels["namespace"] = self.namespace
        if self.alert_type:
            labels["alert_type"] = self.alert_type
        if self.model_version:
            labels["model_version"] = self.model_version

        metrics = [
            {
                "name": "ai_learning_root_cause_accuracy",
                "value": self.root_cause_accuracy,
                "labels": labels,
            },
            {
                "name": "ai_learning_remediation_success_rate",
                "value": self.remediation_success_rate,
                "labels": labels,
            },
            {
                "name": "ai_learning_suggestion_acceptance_rate",
                "value": self.suggestion_acceptance_rate,
                "labels": labels,
            },
            {
                "name": "ai_learning_precision",
                "value": self.precision,
                "labels": labels,
            },
            {
                "name": "ai_learning_recall",
                "value": self.recall,
                "labels": labels,
            },
            {
                "name": "ai_learning_f1_score",
                "value": self.f1_score,
                "labels": labels,
            },
            {
                "name": "ai_learning_false_positive_rate",
                "value": self.false_positive_rate,
                "labels": labels,
            },
            {
                "name": "ai_learning_mttr_seconds",
                "value": self.mttr_average_seconds,
                "labels": labels,
            },
            {
                "name": "ai_learning_total_incidents",
                "value": self.total_incidents,
                "labels": labels,
            },
            {
                "name": "ai_learning_auto_resolved_incidents",
                "value": self.auto_resolved_incidents,
                "labels": labels,
            },
        ]

        return metrics


class PatternMatch(BaseModel):
    """Result of matching an incident against patterns."""

    pattern_id: str = Field(..., description="ID of matched pattern")
    pattern_name: str = Field(..., description="Name of matched pattern")
    match_score: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="How well the incident matches the pattern"
    )
    matched_components: list[str] = Field(
        default_factory=list,
        description="Which components of the pattern matched"
    )
    confidence: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Overall confidence in the match"
    )


class TrainingExample(BaseModel):
    """Training example for LLM fine-tuning.

    Represents a single incident formatted for model training,
    with input context and expected output.
    """

    id: str = Field(default_factory=generate_id)
    incident_id: str = Field(..., description="Source incident ID")

    # Input data
    input_context: str = Field(
        ...,
        description="Formatted input context for the model"
    )
    alert_summary: str = Field(
        default="",
        description="Summary of alerts"
    )
    log_summary: str = Field(
        default="",
        description="Summary of relevant logs"
    )
    metric_summary: str = Field(
        default="",
        description="Summary of relevant metrics"
    )

    # Expected outputs
    expected_root_cause: str = Field(
        default="",
        description="Expected root cause identification"
    )
    expected_remediation: str = Field(
        default="",
        description="Expected remediation suggestion"
    )
    expected_runbook: str | None = Field(
        default=None,
        description="Expected runbook suggestion"
    )

    # Quality indicators
    feedback_validated: bool = Field(
        default=False,
        description="Whether outputs were validated by feedback"
    )
    resolution_validated: bool = Field(
        default=False,
        description="Whether outputs were validated by resolution"
    )
    quality_score: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Quality score for this example"
    )

    # Metadata
    created_at: datetime = Field(default_factory=utc_now)
    dataset_version: str | None = Field(
        default=None,
        description="Dataset version this example belongs to"
    )
    is_anonymized: bool = Field(
        default=False,
        description="Whether sensitive data has been anonymized"
    )

    class Config:
        """Pydantic model configuration."""

        json_encoders = {datetime: lambda v: v.isoformat()}

    def to_training_format(
        self,
        format_type: str = "chat"
    ) -> dict[str, Any]:
        """Convert to training format for LLM fine-tuning.

        Args:
            format_type: Format type ("chat", "completion", "instruction")

        Returns:
            Dictionary in the specified training format
        """
        if format_type == "chat":
            return {
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "You are an AI incident analyst. Analyze the "
                            "incident data and provide root cause analysis "
                            "and remediation suggestions."
                        ),
                    },
                    {
                        "role": "user",
                        "content": self.input_context,
                    },
                    {
                        "role": "assistant",
                        "content": (
                            f"Root Cause: {self.expected_root_cause}\n\n"
                            f"Remediation: {self.expected_remediation}"
                        ),
                    },
                ],
            }
        elif format_type == "completion":
            return {
                "prompt": self.input_context,
                "completion": (
                    f"Root Cause: {self.expected_root_cause}\n\n"
                    f"Remediation: {self.expected_remediation}"
                ),
            }
        else:  # instruction
            return {
                "instruction": (
                    "Analyze the following incident and provide root cause "
                    "analysis and remediation suggestions."
                ),
                "input": self.input_context,
                "output": (
                    f"Root Cause: {self.expected_root_cause}\n\n"
                    f"Remediation: {self.expected_remediation}"
                ),
            }


@dataclass
class LearningConfig:
    """Configuration for the learning system."""

    # Feature flags
    enabled: bool = True

    # Feedback settings
    prompt_after_resolution: bool = True
    require_feedback: bool = False
    min_confidence_for_auto_resolve: float = 0.9
    feedback_timeout_seconds: int = 86400  # 24 hours

    # Pattern settings
    min_occurrences_for_pattern: int = 3
    similarity_threshold: float = 0.8
    pattern_ttl_days: int = 90
    max_patterns_per_cluster: int = 10

    # Suggestion settings
    max_suggestions: int = 5
    min_suggestion_confidence: float = 0.6
    enable_ab_testing: bool = True
    fallback_enabled: bool = True

    # Training settings
    export_path: str = "/data/training"
    anonymize_training_data: bool = True
    min_quality_score: float = 0.7
    max_examples_per_export: int = 10000

    # Metrics settings
    metrics_retention_days: int = 365
    metrics_aggregation_interval_hours: int = 24

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "enabled": self.enabled,
            "feedback": {
                "prompt_after_resolution": self.prompt_after_resolution,
                "require_feedback": self.require_feedback,
                "min_confidence_for_auto_resolve": self.min_confidence_for_auto_resolve,
                "feedback_timeout_seconds": self.feedback_timeout_seconds,
            },
            "patterns": {
                "min_occurrences": self.min_occurrences_for_pattern,
                "similarity_threshold": self.similarity_threshold,
                "pattern_ttl_days": self.pattern_ttl_days,
                "max_patterns_per_cluster": self.max_patterns_per_cluster,
            },
            "suggestions": {
                "max_suggestions": self.max_suggestions,
                "min_confidence": self.min_suggestion_confidence,
                "enable_ab_testing": self.enable_ab_testing,
                "fallback_enabled": self.fallback_enabled,
            },
            "training": {
                "export_path": self.export_path,
                "anonymize": self.anonymize_training_data,
                "min_quality_score": self.min_quality_score,
                "max_examples_per_export": self.max_examples_per_export,
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LearningConfig":
        """Create from dictionary."""
        feedback = data.get("feedback", {})
        patterns = data.get("patterns", {})
        suggestions = data.get("suggestions", {})
        training = data.get("training", {})

        return cls(
            enabled=data.get("enabled", True),
            prompt_after_resolution=feedback.get("prompt_after_resolution", True),
            require_feedback=feedback.get("require_feedback", False),
            min_confidence_for_auto_resolve=feedback.get(
                "min_confidence_for_auto_resolve", 0.9
            ),
            feedback_timeout_seconds=feedback.get("feedback_timeout_seconds", 86400),
            min_occurrences_for_pattern=patterns.get("min_occurrences", 3),
            similarity_threshold=patterns.get("similarity_threshold", 0.8),
            pattern_ttl_days=patterns.get("pattern_ttl_days", 90),
            max_patterns_per_cluster=patterns.get("max_patterns_per_cluster", 10),
            max_suggestions=suggestions.get("max_suggestions", 5),
            min_suggestion_confidence=suggestions.get("min_confidence", 0.6),
            enable_ab_testing=suggestions.get("enable_ab_testing", True),
            fallback_enabled=suggestions.get("fallback_enabled", True),
            export_path=training.get("export_path", "/data/training"),
            anonymize_training_data=training.get("anonymize", True),
            min_quality_score=training.get("min_quality_score", 0.7),
            max_examples_per_export=training.get("max_examples_per_export", 10000),
        )
