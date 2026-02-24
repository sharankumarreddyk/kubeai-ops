"""Training support for the Incident Learning System.

This module handles exporting training data for LLM fine-tuning,
data anonymization, and model version management.
"""

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

import structlog

from .models import (
    LearningConfig,
    LearningMetrics,
    ResolutionFeedback,
    TrainingExample,
)

logger = structlog.get_logger(__name__)


class IncidentStore(Protocol):
    """Protocol for incident data access."""

    async def get_resolved_incidents(
        self,
        start: datetime,
        end: datetime,
        min_quality: float = 0.0,
    ) -> list[dict[str, Any]]:
        """Get resolved incidents for training."""
        ...


class FeedbackStore(Protocol):
    """Protocol for feedback data access."""

    async def get_feedback_for_incident(
        self, incident_id: str
    ) -> list[ResolutionFeedback]:
        """Get feedback for an incident."""
        ...


class ModelStore(Protocol):
    """Protocol for model version storage."""

    async def save_model_version(
        self,
        version: "ModelVersion",
    ) -> str:
        """Save a model version record."""
        ...

    async def get_model_version(
        self,
        version_id: str,
    ) -> "ModelVersion | None":
        """Get a model version by ID."""
        ...

    async def get_active_model(self) -> "ModelVersion | None":
        """Get the currently active model version."""
        ...

    async def list_model_versions(self) -> list["ModelVersion"]:
        """List all model versions."""
        ...


class ModelVersion:
    """Represents a trained model version."""

    def __init__(
        self,
        version_id: str,
        name: str,
        base_model: str,
        dataset_version: str,
        training_examples: int,
        metrics: dict[str, float] | None = None,
        is_active: bool = False,
        created_at: datetime | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Initialize model version.

        Args:
            version_id: Unique version identifier
            name: Human-readable name
            base_model: Base model used for fine-tuning
            dataset_version: Training dataset version
            training_examples: Number of training examples
            metrics: Performance metrics
            is_active: Whether this is the active model
            created_at: Creation timestamp
            metadata: Additional metadata
        """
        self.version_id = version_id
        self.name = name
        self.base_model = base_model
        self.dataset_version = dataset_version
        self.training_examples = training_examples
        self.metrics = metrics or {}
        self.is_active = is_active
        self.created_at = created_at or datetime.now(timezone.utc)
        self.metadata = metadata or {}

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "version_id": self.version_id,
            "name": self.name,
            "base_model": self.base_model,
            "dataset_version": self.dataset_version,
            "training_examples": self.training_examples,
            "metrics": self.metrics,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat(),
            "metadata": self.metadata,
        }


class DatasetVersion:
    """Represents a training dataset version."""

    def __init__(
        self,
        version_id: str,
        name: str,
        example_count: int,
        period_start: datetime,
        period_end: datetime,
        is_anonymized: bool = True,
        quality_threshold: float = 0.7,
        file_path: str | None = None,
        checksum: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Initialize dataset version.

        Args:
            version_id: Unique version identifier
            name: Human-readable name
            example_count: Number of examples in dataset
            period_start: Start of data period
            period_end: End of data period
            is_anonymized: Whether data is anonymized
            quality_threshold: Minimum quality score used
            file_path: Path to exported file
            checksum: File checksum
            metadata: Additional metadata
        """
        self.version_id = version_id
        self.name = name
        self.example_count = example_count
        self.period_start = period_start
        self.period_end = period_end
        self.is_anonymized = is_anonymized
        self.quality_threshold = quality_threshold
        self.file_path = file_path
        self.checksum = checksum
        self.created_at = datetime.now(timezone.utc)
        self.metadata = metadata or {}

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "version_id": self.version_id,
            "name": self.name,
            "example_count": self.example_count,
            "period_start": self.period_start.isoformat(),
            "period_end": self.period_end.isoformat(),
            "is_anonymized": self.is_anonymized,
            "quality_threshold": self.quality_threshold,
            "file_path": self.file_path,
            "checksum": self.checksum,
            "created_at": self.created_at.isoformat(),
            "metadata": self.metadata,
        }


class DataAnonymizer:
    """Anonymizes sensitive data in training examples.

    Removes or replaces PII, secrets, and other sensitive
    information before export.
    """

    def __init__(self) -> None:
        """Initialize anonymizer with patterns."""
        self._patterns = [
            # Email addresses
            (re.compile(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}'),
             '<EMAIL>'),
            # IP addresses
            (re.compile(r'\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b'),
             '<IP_ADDRESS>'),
            # UUIDs
            (re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}',
                       re.IGNORECASE),
             '<UUID>'),
            # Bearer tokens
            (re.compile(r'Bearer\s+[A-Za-z0-9\-_]+\.[A-Za-z0-9\-_]+\.[A-Za-z0-9\-_]+'),
             'Bearer <TOKEN>'),
            # API keys (common patterns)
            (re.compile(r'(?:api[_-]?key|apikey)["\']?\s*[:=]\s*["\']?([A-Za-z0-9\-_]{20,})',
                       re.IGNORECASE),
             'api_key=<REDACTED>'),
            # Passwords in URLs
            (re.compile(r'://[^:]+:([^@]+)@'),
             '://<USER>:<PASSWORD>@'),
            # AWS ARNs
            (re.compile(r'arn:aws:[a-z0-9\-]+:[a-z0-9\-]*:\d{12}:[a-zA-Z0-9\-_/]+'),
             'arn:aws:<SERVICE>:<REGION>:<ACCOUNT>:<RESOURCE>'),
            # Kubernetes secrets
            (re.compile(r'(?:password|secret|token|key)["\']?\s*[:=]\s*["\']?([^"\'\s]{8,})',
                       re.IGNORECASE),
             '<SECRET_REDACTED>'),
            # Credit card numbers
            (re.compile(r'\b\d{4}[\s\-]?\d{4}[\s\-]?\d{4}[\s\-]?\d{4}\b'),
             '<CREDIT_CARD>'),
            # Phone numbers
            (re.compile(r'\b\+?1?[-.\s]?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b'),
             '<PHONE>'),
        ]

        self._sensitive_fields = {
            'password', 'secret', 'token', 'api_key', 'apikey', 'auth',
            'credential', 'private_key', 'access_key', 'secret_key',
        }

    def anonymize_text(self, text: str) -> str:
        """Anonymize sensitive data in text.

        Args:
            text: Text to anonymize

        Returns:
            Anonymized text
        """
        result = text

        for pattern, replacement in self._patterns:
            result = pattern.sub(replacement, result)

        return result

    def anonymize_dict(
        self,
        data: dict[str, Any],
        preserve_structure: bool = True,
    ) -> dict[str, Any]:
        """Anonymize sensitive data in a dictionary.

        Args:
            data: Dictionary to anonymize
            preserve_structure: Keep structure but redact values

        Returns:
            Anonymized dictionary
        """
        result = {}

        for key, value in data.items():
            # Check if key suggests sensitive data
            key_lower = key.lower()
            is_sensitive = any(
                sf in key_lower for sf in self._sensitive_fields
            )

            if is_sensitive:
                if preserve_structure:
                    result[key] = '<REDACTED>'
                continue

            if isinstance(value, str):
                result[key] = self.anonymize_text(value)
            elif isinstance(value, dict):
                result[key] = self.anonymize_dict(value, preserve_structure)
            elif isinstance(value, list):
                result[key] = [
                    self.anonymize_dict(v, preserve_structure)
                    if isinstance(v, dict)
                    else self.anonymize_text(v) if isinstance(v, str)
                    else v
                    for v in value
                ]
            else:
                result[key] = value

        return result

    def anonymize_example(
        self,
        example: TrainingExample,
    ) -> TrainingExample:
        """Anonymize a training example.

        Args:
            example: Training example to anonymize

        Returns:
            Anonymized training example
        """
        return TrainingExample(
            id=example.id,
            incident_id=self._hash_id(example.incident_id),
            input_context=self.anonymize_text(example.input_context),
            alert_summary=self.anonymize_text(example.alert_summary),
            log_summary=self.anonymize_text(example.log_summary),
            metric_summary=self.anonymize_text(example.metric_summary),
            expected_root_cause=self.anonymize_text(example.expected_root_cause),
            expected_remediation=self.anonymize_text(example.expected_remediation),
            expected_runbook=example.expected_runbook,  # Runbook names are safe
            feedback_validated=example.feedback_validated,
            resolution_validated=example.resolution_validated,
            quality_score=example.quality_score,
            dataset_version=example.dataset_version,
            is_anonymized=True,
        )

    def _hash_id(self, id_value: str) -> str:
        """Hash an ID to anonymize while maintaining consistency.

        Args:
            id_value: ID to hash

        Returns:
            Hashed ID
        """
        return hashlib.sha256(id_value.encode()).hexdigest()[:16]


class TrainingDataFormatter:
    """Formats incidents into training examples.

    Converts resolved incidents with feedback into structured
    training examples for LLM fine-tuning.
    """

    def __init__(self, config: LearningConfig) -> None:
        """Initialize formatter.

        Args:
            config: Learning system configuration
        """
        self.config = config
        self.anonymizer = DataAnonymizer()

    def format_incident(
        self,
        incident: dict[str, Any],
        feedback: list[ResolutionFeedback] | None = None,
    ) -> TrainingExample:
        """Format an incident into a training example.

        Args:
            incident: Incident data
            feedback: Optional feedback for quality scoring

        Returns:
            TrainingExample ready for export
        """
        # Build input context
        input_context = self._build_input_context(incident)

        # Build alert summary
        alert_summary = self._build_alert_summary(incident.get("alerts", []))

        # Build log summary
        log_summary = self._build_log_summary(incident.get("logs", []))

        # Build metric summary
        metric_summary = self._build_metric_summary(incident.get("metrics", {}))

        # Get expected outputs
        expected_root_cause = incident.get("root_cause", "")
        expected_remediation = incident.get("remediation_action", "")
        expected_runbook = incident.get("runbook_used")

        # Calculate quality score
        quality_score = self._calculate_quality_score(incident, feedback)

        # Determine if validated
        feedback_validated = bool(
            feedback and any(
                fb.root_cause_rating is not None for fb in feedback
            )
        )
        resolution_validated = incident.get("status") == "resolved"

        example = TrainingExample(
            incident_id=incident.get("id", "unknown"),
            input_context=input_context,
            alert_summary=alert_summary,
            log_summary=log_summary,
            metric_summary=metric_summary,
            expected_root_cause=expected_root_cause,
            expected_remediation=expected_remediation,
            expected_runbook=expected_runbook,
            feedback_validated=feedback_validated,
            resolution_validated=resolution_validated,
            quality_score=quality_score,
        )

        return example

    def _build_input_context(self, incident: dict[str, Any]) -> str:
        """Build the input context string for an incident.

        Args:
            incident: Incident data

        Returns:
            Formatted input context
        """
        parts = []

        # Title and description
        if incident.get("title"):
            parts.append(f"Incident: {incident['title']}")

        if incident.get("description"):
            parts.append(f"Description: {incident['description']}")

        # Alert information
        alerts = incident.get("alerts", [])
        if alerts:
            alert_names = list(set(
                a.get("name", "Unknown") for a in alerts
            ))
            parts.append(f"Alerts: {', '.join(alert_names)}")

        # Services and namespaces
        services = incident.get("services", [])
        if services:
            parts.append(f"Affected Services: {', '.join(services)}")

        namespaces = incident.get("namespaces", [])
        if namespaces:
            parts.append(f"Namespaces: {', '.join(namespaces)}")

        # Severity/Priority
        if incident.get("priority"):
            parts.append(f"Priority: {incident['priority']}")

        # Log findings
        log_findings = incident.get("log_findings", [])
        if log_findings:
            parts.append("Key Log Findings:")
            for finding in log_findings[:5]:
                parts.append(f"  - {finding}")

        return "\n".join(parts)

    def _build_alert_summary(self, alerts: list[dict[str, Any]]) -> str:
        """Build a summary of alerts.

        Args:
            alerts: List of alert data

        Returns:
            Alert summary string
        """
        if not alerts:
            return "No alerts"

        summaries = []
        for alert in alerts[:10]:  # Limit to 10 alerts
            name = alert.get("name", "Unknown")
            severity = alert.get("severity", "unknown")
            summary = alert.get("annotations", {}).get("summary", "")
            summaries.append(f"- {name} ({severity}): {summary[:100]}")

        return "\n".join(summaries)

    def _build_log_summary(
        self,
        logs: list[dict[str, Any] | str],
    ) -> str:
        """Build a summary of relevant logs.

        Args:
            logs: List of log entries

        Returns:
            Log summary string
        """
        if not logs:
            return "No relevant logs"

        summaries = []
        for log in logs[:20]:  # Limit to 20 log entries
            if isinstance(log, dict):
                message = log.get("message", str(log))
            else:
                message = str(log)

            # Truncate long messages
            if len(message) > 200:
                message = message[:200] + "..."

            summaries.append(f"- {message}")

        return "\n".join(summaries)

    def _build_metric_summary(self, metrics: dict[str, Any]) -> str:
        """Build a summary of relevant metrics.

        Args:
            metrics: Metric data

        Returns:
            Metric summary string
        """
        if not metrics:
            return "No metrics data"

        summaries = []
        for name, value in list(metrics.items())[:10]:
            if isinstance(value, dict):
                # Handle nested metric data
                current = value.get("current", value.get("value", "N/A"))
                threshold = value.get("threshold", "N/A")
                summaries.append(f"- {name}: {current} (threshold: {threshold})")
            else:
                summaries.append(f"- {name}: {value}")

        return "\n".join(summaries)

    def _calculate_quality_score(
        self,
        incident: dict[str, Any],
        feedback: list[ResolutionFeedback] | None,
    ) -> float:
        """Calculate quality score for a training example.

        Args:
            incident: Incident data
            feedback: Optional feedback data

        Returns:
            Quality score between 0 and 1
        """
        score = 0.0
        factors = 0

        # Has root cause
        if incident.get("root_cause"):
            score += 0.3
            factors += 1

        # Has remediation
        if incident.get("remediation_action"):
            score += 0.2
            factors += 1

        # Is resolved
        if incident.get("status") == "resolved":
            score += 0.2
            factors += 1

        # Has positive feedback
        if feedback:
            positive_feedback = sum(
                1 for fb in feedback
                if fb.root_cause_rating == "correct"
                or fb.remediation_rating == "correct"
            )
            if positive_feedback > 0:
                score += 0.3
                factors += 1

        return score if factors > 0 else 0.0


class TrainingDataExporter:
    """Exports training data for LLM fine-tuning.

    Manages the export process including data collection,
    formatting, anonymization, and file generation.
    """

    def __init__(
        self,
        config: LearningConfig,
        incident_store: IncidentStore | None = None,
        feedback_store: FeedbackStore | None = None,
    ) -> None:
        """Initialize exporter.

        Args:
            config: Learning system configuration
            incident_store: Incident data access
            feedback_store: Feedback data access
        """
        self.config = config
        self.incident_store = incident_store
        self.feedback_store = feedback_store
        self.formatter = TrainingDataFormatter(config)
        self.anonymizer = DataAnonymizer()

    async def export_training_data(
        self,
        start: datetime,
        end: datetime,
        output_format: str = "jsonl",
        min_quality: float | None = None,
        max_examples: int | None = None,
    ) -> DatasetVersion:
        """Export training data for a time period.

        Args:
            start: Start of the period
            end: End of the period
            output_format: Output format ("jsonl", "json", "chat")
            min_quality: Minimum quality score threshold
            max_examples: Maximum number of examples

        Returns:
            DatasetVersion describing the export
        """
        min_quality = min_quality or self.config.min_quality_score
        max_examples = max_examples or self.config.max_examples_per_export

        # Collect incidents
        if not self.incident_store:
            raise ValueError("No incident store configured")

        incidents = await self.incident_store.get_resolved_incidents(
            start=start,
            end=end,
            min_quality=min_quality,
        )

        # Format into training examples
        examples: list[TrainingExample] = []

        for incident in incidents:
            # Get feedback for the incident
            feedback = None
            if self.feedback_store:
                feedback = await self.feedback_store.get_feedback_for_incident(
                    incident.get("id", "")
                )

            example = self.formatter.format_incident(incident, feedback)

            # Filter by quality
            if example.quality_score >= min_quality:
                # Anonymize if configured
                if self.config.anonymize_training_data:
                    example = self.anonymizer.anonymize_example(example)

                examples.append(example)

            if len(examples) >= max_examples:
                break

        # Generate version ID
        version_id = self._generate_version_id(start, end, len(examples))

        # Export to file
        export_path = Path(self.config.export_path)
        export_path.mkdir(parents=True, exist_ok=True)

        filename = f"training_data_{version_id}.{output_format}"
        filepath = export_path / filename

        # Write data
        checksum = await self._write_export_file(
            examples=examples,
            filepath=filepath,
            output_format=output_format,
        )

        # Create dataset version
        dataset = DatasetVersion(
            version_id=version_id,
            name=f"Training Dataset {start.date()} to {end.date()}",
            example_count=len(examples),
            period_start=start,
            period_end=end,
            is_anonymized=self.config.anonymize_training_data,
            quality_threshold=min_quality,
            file_path=str(filepath),
            checksum=checksum,
            metadata={
                "format": output_format,
                "incidents_processed": len(incidents),
            },
        )

        logger.info(
            "Training data exported",
            version_id=version_id,
            example_count=len(examples),
            file_path=str(filepath),
        )

        return dataset

    async def _write_export_file(
        self,
        examples: list[TrainingExample],
        filepath: Path,
        output_format: str,
    ) -> str:
        """Write examples to a file.

        Args:
            examples: Training examples to write
            filepath: Output file path
            output_format: Format to write

        Returns:
            File checksum
        """
        content_hash = hashlib.sha256()

        if output_format == "jsonl":
            with open(filepath, "w") as f:
                for example in examples:
                    line = json.dumps(example.to_training_format("completion"))
                    f.write(line + "\n")
                    content_hash.update(line.encode())

        elif output_format == "json":
            data = [example.to_training_format("completion") for example in examples]
            content = json.dumps(data, indent=2)
            with open(filepath, "w") as f:
                f.write(content)
            content_hash.update(content.encode())

        elif output_format == "chat":
            with open(filepath, "w") as f:
                for example in examples:
                    line = json.dumps(example.to_training_format("chat"))
                    f.write(line + "\n")
                    content_hash.update(line.encode())

        else:
            raise ValueError(f"Unsupported format: {output_format}")

        return content_hash.hexdigest()

    def _generate_version_id(
        self,
        start: datetime,
        end: datetime,
        count: int,
    ) -> str:
        """Generate a unique version ID.

        Args:
            start: Period start
            end: Period end
            count: Number of examples

        Returns:
            Version ID string
        """
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        content = f"{start.isoformat()}_{end.isoformat()}_{count}"
        hash_suffix = hashlib.md5(content.encode()).hexdigest()[:8]
        return f"v{timestamp}_{hash_suffix}"


class ModelVersionManager:
    """Manages model versions and rollbacks.

    Tracks trained model versions, their performance, and
    supports rolling back to previous versions.
    """

    def __init__(
        self,
        config: LearningConfig,
        model_store: ModelStore | None = None,
    ) -> None:
        """Initialize model version manager.

        Args:
            config: Learning system configuration
            model_store: Model version storage
        """
        self.config = config
        self.model_store = model_store
        self._active_model: ModelVersion | None = None

    async def register_model(
        self,
        name: str,
        base_model: str,
        dataset_version: str,
        training_examples: int,
        metrics: dict[str, float] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ModelVersion:
        """Register a new trained model version.

        Args:
            name: Human-readable name
            base_model: Base model used for fine-tuning
            dataset_version: Training dataset version
            training_examples: Number of training examples
            metrics: Performance metrics
            metadata: Additional metadata

        Returns:
            Registered ModelVersion
        """
        version_id = self._generate_model_version_id(name, dataset_version)

        model = ModelVersion(
            version_id=version_id,
            name=name,
            base_model=base_model,
            dataset_version=dataset_version,
            training_examples=training_examples,
            metrics=metrics,
            is_active=False,
            metadata=metadata,
        )

        if self.model_store:
            await self.model_store.save_model_version(model)

        logger.info(
            "Model version registered",
            version_id=version_id,
            name=name,
            training_examples=training_examples,
        )

        return model

    async def activate_model(
        self,
        version_id: str,
    ) -> ModelVersion | None:
        """Activate a model version.

        Args:
            version_id: Version to activate

        Returns:
            Activated model or None if not found
        """
        if not self.model_store:
            return None

        model = await self.model_store.get_model_version(version_id)
        if not model:
            logger.error("Model version not found", version_id=version_id)
            return None

        # Deactivate current model
        current = await self.model_store.get_active_model()
        if current:
            current.is_active = False
            await self.model_store.save_model_version(current)

        # Activate new model
        model.is_active = True
        await self.model_store.save_model_version(model)
        self._active_model = model

        logger.info(
            "Model activated",
            version_id=version_id,
            previous_version=current.version_id if current else None,
        )

        return model

    async def rollback_model(
        self,
        to_version_id: str | None = None,
    ) -> ModelVersion | None:
        """Rollback to a previous model version.

        Args:
            to_version_id: Specific version to rollback to, or None for previous

        Returns:
            Activated model or None if rollback failed
        """
        if not self.model_store:
            return None

        if to_version_id:
            return await self.activate_model(to_version_id)

        # Find previous version
        versions = await self.model_store.list_model_versions()
        if len(versions) < 2:
            logger.error("No previous version to rollback to")
            return None

        # Sort by creation time
        sorted_versions = sorted(
            versions,
            key=lambda v: v.created_at,
            reverse=True,
        )

        # Find currently active version index
        active_idx = next(
            (i for i, v in enumerate(sorted_versions) if v.is_active),
            -1,
        )

        if active_idx < 0 or active_idx >= len(sorted_versions) - 1:
            logger.error("Cannot determine previous version")
            return None

        previous = sorted_versions[active_idx + 1]

        logger.info(
            "Rolling back model",
            from_version=sorted_versions[active_idx].version_id,
            to_version=previous.version_id,
        )

        return await self.activate_model(previous.version_id)

    async def get_active_model(self) -> ModelVersion | None:
        """Get the currently active model.

        Returns:
            Active model version or None
        """
        if self._active_model:
            return self._active_model

        if self.model_store:
            self._active_model = await self.model_store.get_active_model()

        return self._active_model

    async def compare_models(
        self,
        version_id_a: str,
        version_id_b: str,
    ) -> dict[str, Any]:
        """Compare two model versions.

        Args:
            version_id_a: First version ID
            version_id_b: Second version ID

        Returns:
            Comparison results
        """
        if not self.model_store:
            return {"error": "No model store configured"}

        model_a = await self.model_store.get_model_version(version_id_a)
        model_b = await self.model_store.get_model_version(version_id_b)

        if not model_a or not model_b:
            return {"error": "One or both models not found"}

        comparison = {
            "version_a": model_a.to_dict(),
            "version_b": model_b.to_dict(),
            "metric_differences": {},
        }

        # Compare metrics
        all_metrics = set(model_a.metrics.keys()) | set(model_b.metrics.keys())
        for metric in all_metrics:
            val_a = model_a.metrics.get(metric, 0.0)
            val_b = model_b.metrics.get(metric, 0.0)
            diff = val_b - val_a
            diff_pct = (diff / val_a * 100) if val_a != 0 else 0.0

            comparison["metric_differences"][metric] = {
                "version_a": val_a,
                "version_b": val_b,
                "difference": diff,
                "difference_percent": round(diff_pct, 2),
            }

        return comparison

    async def list_versions(self) -> list[dict[str, Any]]:
        """List all model versions.

        Returns:
            List of model version summaries
        """
        if not self.model_store:
            return []

        versions = await self.model_store.list_model_versions()

        return [
            {
                "version_id": v.version_id,
                "name": v.name,
                "is_active": v.is_active,
                "created_at": v.created_at.isoformat(),
                "training_examples": v.training_examples,
                "metrics": v.metrics,
            }
            for v in sorted(versions, key=lambda x: x.created_at, reverse=True)
        ]

    def _generate_model_version_id(
        self,
        name: str,
        dataset_version: str,
    ) -> str:
        """Generate a unique model version ID.

        Args:
            name: Model name
            dataset_version: Dataset version

        Returns:
            Version ID string
        """
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        content = f"{name}_{dataset_version}_{timestamp}"
        hash_suffix = hashlib.md5(content.encode()).hexdigest()[:8]
        return f"model_{timestamp}_{hash_suffix}"
