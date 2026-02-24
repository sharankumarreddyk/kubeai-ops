"""Learning metrics and analytics for the Incident Learning System.

This module tracks and exports metrics about the learning system's
performance, including accuracy, success rates, and MTTR improvements.
"""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol

import structlog

from .models import (
    FeedbackRating,
    LearningConfig,
    LearningMetrics,
    ResolutionFeedback,
)

logger = structlog.get_logger(__name__)


class MetricsStore(Protocol):
    """Protocol for metrics storage backends."""

    async def save_metrics(self, metrics: LearningMetrics) -> str:
        """Save metrics and return ID."""
        ...

    async def get_metrics(self, metrics_id: str) -> LearningMetrics | None:
        """Get metrics by ID."""
        ...

    async def get_metrics_in_range(
        self,
        start: datetime,
        end: datetime,
        service: str | None = None,
        namespace: str | None = None,
    ) -> list[LearningMetrics]:
        """Get metrics in a time range."""
        ...

    async def get_latest_metrics(
        self,
        service: str | None = None,
        namespace: str | None = None,
    ) -> LearningMetrics | None:
        """Get the most recent metrics."""
        ...


class IncidentStore(Protocol):
    """Protocol for incident data access."""

    async def get_incidents_in_range(
        self,
        start: datetime,
        end: datetime,
        service: str | None = None,
        namespace: str | None = None,
    ) -> list[dict[str, Any]]:
        """Get incidents in a time range."""
        ...

    async def get_resolved_incidents(
        self,
        start: datetime,
        end: datetime,
    ) -> list[dict[str, Any]]:
        """Get resolved incidents in a time range."""
        ...


class FeedbackStore(Protocol):
    """Protocol for feedback data access."""

    async def get_feedback_in_range(
        self,
        start: datetime,
        end: datetime,
        feedback_type: Any = None,
    ) -> list[ResolutionFeedback]:
        """Get feedback in a time range."""
        ...


class MetricsAggregator:
    """Aggregates raw data into learning metrics.

    Processes incidents, feedback, and suggestions to calculate
    performance metrics over time.
    """

    def __init__(self, config: LearningConfig) -> None:
        """Initialize metrics aggregator.

        Args:
            config: Learning system configuration
        """
        self.config = config

    def calculate_root_cause_accuracy(
        self,
        feedback_list: list[ResolutionFeedback],
    ) -> float:
        """Calculate root cause accuracy from feedback.

        Args:
            feedback_list: List of feedback entries

        Returns:
            Accuracy score between 0 and 1
        """
        ratings = [
            fb.root_cause_rating for fb in feedback_list
            if fb.root_cause_rating is not None
        ]

        if not ratings:
            return 0.0

        # Weight: correct=1.0, partially_correct=0.5, incorrect=0.0
        weighted_sum = sum(
            1.0 if r == FeedbackRating.CORRECT else
            0.5 if r == FeedbackRating.PARTIALLY_CORRECT else
            0.0
            for r in ratings
        )

        return weighted_sum / len(ratings)

    def calculate_remediation_success_rate(
        self,
        feedback_list: list[ResolutionFeedback],
    ) -> float:
        """Calculate remediation success rate from feedback.

        Args:
            feedback_list: List of feedback entries

        Returns:
            Success rate between 0 and 1
        """
        ratings = [
            fb.remediation_rating for fb in feedback_list
            if fb.remediation_rating is not None
        ]

        if not ratings:
            return 0.0

        # Weight: correct=1.0, partially_correct=0.5, incorrect=0.0
        weighted_sum = sum(
            1.0 if r == FeedbackRating.CORRECT else
            0.5 if r == FeedbackRating.PARTIALLY_CORRECT else
            0.0
            for r in ratings
        )

        return weighted_sum / len(ratings)

    def calculate_suggestion_acceptance_rate(
        self,
        suggestions_made: int,
        suggestions_accepted: int,
    ) -> float:
        """Calculate suggestion acceptance rate.

        Args:
            suggestions_made: Total suggestions made
            suggestions_accepted: Suggestions that were accepted

        Returns:
            Acceptance rate between 0 and 1
        """
        if suggestions_made == 0:
            return 0.0

        return suggestions_accepted / suggestions_made

    def calculate_precision_recall(
        self,
        true_positives: int,
        false_positives: int,
        false_negatives: int,
    ) -> tuple[float, float, float]:
        """Calculate precision, recall, and F1 score.

        Args:
            true_positives: Correct positive predictions
            false_positives: Incorrect positive predictions
            false_negatives: Missed positive predictions

        Returns:
            Tuple of (precision, recall, f1_score)
        """
        # Precision = TP / (TP + FP)
        if true_positives + false_positives > 0:
            precision = true_positives / (true_positives + false_positives)
        else:
            precision = 0.0

        # Recall = TP / (TP + FN)
        if true_positives + false_negatives > 0:
            recall = true_positives / (true_positives + false_negatives)
        else:
            recall = 0.0

        # F1 = 2 * (precision * recall) / (precision + recall)
        if precision + recall > 0:
            f1_score = 2 * (precision * recall) / (precision + recall)
        else:
            f1_score = 0.0

        return precision, recall, f1_score

    def calculate_mttr(
        self,
        incidents: list[dict[str, Any]],
    ) -> tuple[float, float]:
        """Calculate Mean Time To Resolution.

        Args:
            incidents: List of resolved incidents with timing data

        Returns:
            Tuple of (average_mttr_seconds, median_mttr_seconds)
        """
        resolution_times = []

        for incident in incidents:
            created_at = incident.get("created_at")
            resolved_at = incident.get("resolved_at")

            if not created_at or not resolved_at:
                continue

            if isinstance(created_at, str):
                created_at = datetime.fromisoformat(created_at)
            if isinstance(resolved_at, str):
                resolved_at = datetime.fromisoformat(resolved_at)

            duration = (resolved_at - created_at).total_seconds()
            if duration > 0:
                resolution_times.append(duration)

        if not resolution_times:
            return 0.0, 0.0

        average = sum(resolution_times) / len(resolution_times)

        # Calculate median
        sorted_times = sorted(resolution_times)
        n = len(sorted_times)
        if n % 2 == 0:
            median = (sorted_times[n // 2 - 1] + sorted_times[n // 2]) / 2
        else:
            median = sorted_times[n // 2]

        return average, median

    def calculate_mttr_improvement(
        self,
        current_mttr: float,
        baseline_mttr: float,
    ) -> float:
        """Calculate MTTR improvement percentage.

        Args:
            current_mttr: Current MTTR in seconds
            baseline_mttr: Baseline MTTR in seconds

        Returns:
            Improvement percentage (positive = improvement)
        """
        if baseline_mttr == 0:
            return 0.0

        # Improvement is reduction in MTTR
        improvement = ((baseline_mttr - current_mttr) / baseline_mttr) * 100
        return improvement

    def aggregate_by_segment(
        self,
        data: list[dict[str, Any]],
        segment_key: str,
    ) -> dict[str, list[dict[str, Any]]]:
        """Aggregate data by a segment key.

        Args:
            data: List of data entries
            segment_key: Key to segment by (e.g., "service", "namespace")

        Returns:
            Dictionary mapping segment values to data lists
        """
        segments: dict[str, list[dict[str, Any]]] = defaultdict(list)

        for entry in data:
            segment_value = entry.get(segment_key, "unknown")
            if isinstance(segment_value, list):
                for val in segment_value:
                    segments[val].append(entry)
            else:
                segments[segment_value].append(entry)

        return dict(segments)


class LearningMetricsCollector:
    """Collects and calculates learning metrics.

    Gathers data from incidents, feedback, and suggestions
    to compute comprehensive performance metrics.
    """

    def __init__(
        self,
        config: LearningConfig,
        metrics_store: MetricsStore | None = None,
        incident_store: IncidentStore | None = None,
        feedback_store: FeedbackStore | None = None,
    ) -> None:
        """Initialize metrics collector.

        Args:
            config: Learning system configuration
            metrics_store: Metrics storage backend
            incident_store: Incident data access
            feedback_store: Feedback data access
        """
        self.config = config
        self.metrics_store = metrics_store
        self.incident_store = incident_store
        self.feedback_store = feedback_store
        self.aggregator = MetricsAggregator(config)

        # In-memory counters for real-time tracking
        self._suggestion_counts: dict[str, dict[str, int]] = defaultdict(
            lambda: {"made": 0, "accepted": 0, "successful": 0}
        )
        self._classification_counts: dict[str, dict[str, int]] = defaultdict(
            lambda: {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
        )

    async def collect_metrics(
        self,
        period_start: datetime,
        period_end: datetime,
        service: str | None = None,
        namespace: str | None = None,
        alert_type: str | None = None,
    ) -> LearningMetrics:
        """Collect metrics for a time period.

        Args:
            period_start: Start of the period
            period_end: End of the period
            service: Optional service filter
            namespace: Optional namespace filter
            alert_type: Optional alert type filter

        Returns:
            LearningMetrics for the period
        """
        metrics = LearningMetrics(
            period_start=period_start,
            period_end=period_end,
            service=service,
            namespace=namespace,
            alert_type=alert_type,
        )

        # Get feedback data
        feedback_list: list[ResolutionFeedback] = []
        if self.feedback_store:
            feedback_list = await self.feedback_store.get_feedback_in_range(
                start=period_start,
                end=period_end,
            )

        # Get incident data
        incidents: list[dict[str, Any]] = []
        if self.incident_store:
            incidents = await self.incident_store.get_incidents_in_range(
                start=period_start,
                end=period_end,
                service=service,
                namespace=namespace,
            )

        # Calculate core accuracy metrics
        metrics.root_cause_accuracy = self.aggregator.calculate_root_cause_accuracy(
            feedback_list
        )
        metrics.remediation_success_rate = self.aggregator.calculate_remediation_success_rate(
            feedback_list
        )

        # Get suggestion counts for the period
        period_key = f"{period_start.date()}_{period_end.date()}"
        suggestion_data = self._suggestion_counts.get(period_key, {})
        metrics.suggestion_acceptance_rate = self.aggregator.calculate_suggestion_acceptance_rate(
            suggestions_made=suggestion_data.get("made", 0),
            suggestions_accepted=suggestion_data.get("accepted", 0),
        )

        # Calculate precision and recall
        classification_data = self._classification_counts.get(period_key, {})
        precision, recall, f1 = self.aggregator.calculate_precision_recall(
            true_positives=classification_data.get("tp", 0),
            false_positives=classification_data.get("fp", 0),
            false_negatives=classification_data.get("fn", 0),
        )
        metrics.precision = precision
        metrics.recall = recall
        metrics.f1_score = f1

        # Calculate false positive rate
        fp = classification_data.get("fp", 0)
        tn = classification_data.get("tn", 0)
        if fp + tn > 0:
            metrics.false_positive_rate = fp / (fp + tn)

        # Calculate MTTR
        resolved_incidents = [
            inc for inc in incidents if inc.get("resolved_at")
        ]
        avg_mttr, _ = self.aggregator.calculate_mttr(resolved_incidents)
        metrics.mttr_average_seconds = avg_mttr

        # Volume metrics
        metrics.total_incidents = len(incidents)
        metrics.incidents_with_suggestions = sum(
            1 for inc in incidents if inc.get("has_suggestions")
        )
        metrics.auto_resolved_incidents = sum(
            1 for inc in incidents if inc.get("auto_resolved")
        )
        metrics.feedback_received = len(feedback_list)

        # Save metrics
        if self.metrics_store:
            await self.metrics_store.save_metrics(metrics)

        logger.info(
            "Metrics collected",
            period_start=period_start.isoformat(),
            period_end=period_end.isoformat(),
            total_incidents=metrics.total_incidents,
            root_cause_accuracy=metrics.root_cause_accuracy,
        )

        return metrics

    def record_suggestion_made(
        self,
        period_key: str | None = None,
    ) -> None:
        """Record that a suggestion was made.

        Args:
            period_key: Optional period key for aggregation
        """
        key = period_key or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        self._suggestion_counts[key]["made"] += 1

    def record_suggestion_accepted(
        self,
        period_key: str | None = None,
    ) -> None:
        """Record that a suggestion was accepted.

        Args:
            period_key: Optional period key for aggregation
        """
        key = period_key or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        self._suggestion_counts[key]["accepted"] += 1

    def record_suggestion_successful(
        self,
        period_key: str | None = None,
    ) -> None:
        """Record that a suggestion was successful.

        Args:
            period_key: Optional period key for aggregation
        """
        key = period_key or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        self._suggestion_counts[key]["successful"] += 1

    def record_classification(
        self,
        true_positive: bool = False,
        false_positive: bool = False,
        false_negative: bool = False,
        true_negative: bool = False,
        period_key: str | None = None,
    ) -> None:
        """Record a classification outcome.

        Args:
            true_positive: Correct positive classification
            false_positive: Incorrect positive classification
            false_negative: Missed positive classification
            true_negative: Correct negative classification
            period_key: Optional period key for aggregation
        """
        key = period_key or datetime.now(timezone.utc).strftime("%Y-%m-%d")

        if true_positive:
            self._classification_counts[key]["tp"] += 1
        if false_positive:
            self._classification_counts[key]["fp"] += 1
        if false_negative:
            self._classification_counts[key]["fn"] += 1
        if true_negative:
            self._classification_counts[key]["tn"] += 1

    async def get_metrics_summary(
        self,
        days: int = 30,
        service: str | None = None,
        namespace: str | None = None,
    ) -> dict[str, Any]:
        """Get a summary of metrics over a period.

        Args:
            days: Number of days to summarize
            service: Optional service filter
            namespace: Optional namespace filter

        Returns:
            Summary dictionary
        """
        end = datetime.now(timezone.utc)
        start = end - timedelta(days=days)

        metrics = await self.collect_metrics(
            period_start=start,
            period_end=end,
            service=service,
            namespace=namespace,
        )

        return {
            "period": {
                "start": start.isoformat(),
                "end": end.isoformat(),
                "days": days,
            },
            "accuracy": {
                "root_cause": round(metrics.root_cause_accuracy * 100, 1),
                "remediation": round(metrics.remediation_success_rate * 100, 1),
            },
            "suggestions": {
                "acceptance_rate": round(metrics.suggestion_acceptance_rate * 100, 1),
            },
            "quality": {
                "precision": round(metrics.precision * 100, 1),
                "recall": round(metrics.recall * 100, 1),
                "f1_score": round(metrics.f1_score * 100, 1),
                "false_positive_rate": round(metrics.false_positive_rate * 100, 1),
            },
            "mttr": {
                "average_seconds": round(metrics.mttr_average_seconds, 0),
                "average_minutes": round(metrics.mttr_average_seconds / 60, 1),
                "improvement_percent": round(metrics.mttr_improvement_percent, 1),
            },
            "volume": {
                "total_incidents": metrics.total_incidents,
                "with_suggestions": metrics.incidents_with_suggestions,
                "auto_resolved": metrics.auto_resolved_incidents,
                "feedback_received": metrics.feedback_received,
            },
            "filters": {
                "service": service,
                "namespace": namespace,
            },
        }


class LearningMetricsExporter:
    """Exports learning metrics for dashboards and monitoring.

    Formats metrics for various output formats including
    Prometheus, JSON, and custom dashboard formats.
    """

    def __init__(
        self,
        config: LearningConfig,
        metrics_store: MetricsStore | None = None,
    ) -> None:
        """Initialize metrics exporter.

        Args:
            config: Learning system configuration
            metrics_store: Metrics storage backend
        """
        self.config = config
        self.metrics_store = metrics_store

    def to_prometheus_format(
        self,
        metrics: LearningMetrics,
    ) -> str:
        """Export metrics in Prometheus text format.

        Args:
            metrics: Learning metrics to export

        Returns:
            Prometheus text format string
        """
        lines = []
        prom_metrics = metrics.to_prometheus_format()

        for metric in prom_metrics:
            name = metric["name"]
            value = metric["value"]
            labels = metric.get("labels", {})

            # Format labels
            if labels:
                label_str = ",".join(
                    f'{k}="{v}"' for k, v in labels.items()
                )
                lines.append(f"{name}{{{label_str}}} {value}")
            else:
                lines.append(f"{name} {value}")

        return "\n".join(lines)

    def to_json_format(
        self,
        metrics: LearningMetrics,
    ) -> dict[str, Any]:
        """Export metrics in JSON format.

        Args:
            metrics: Learning metrics to export

        Returns:
            JSON-serializable dictionary
        """
        return {
            "id": metrics.id,
            "period": {
                "start": metrics.period_start.isoformat(),
                "end": metrics.period_end.isoformat(),
            },
            "accuracy": {
                "root_cause_accuracy": metrics.root_cause_accuracy,
                "remediation_success_rate": metrics.remediation_success_rate,
                "suggestion_acceptance_rate": metrics.suggestion_acceptance_rate,
            },
            "quality": {
                "precision": metrics.precision,
                "recall": metrics.recall,
                "f1_score": metrics.f1_score,
                "false_positive_rate": metrics.false_positive_rate,
                "false_negative_rate": metrics.false_negative_rate,
            },
            "mttr": {
                "average_seconds": metrics.mttr_average_seconds,
                "improvement_percent": metrics.mttr_improvement_percent,
            },
            "volume": {
                "total_incidents": metrics.total_incidents,
                "incidents_with_suggestions": metrics.incidents_with_suggestions,
                "auto_resolved_incidents": metrics.auto_resolved_incidents,
                "feedback_received": metrics.feedback_received,
            },
            "segmentation": {
                "service": metrics.service,
                "namespace": metrics.namespace,
                "alert_type": metrics.alert_type,
            },
            "metadata": {
                "created_at": metrics.created_at.isoformat(),
                "model_version": metrics.model_version,
            },
        }

    def to_grafana_format(
        self,
        metrics_list: list[LearningMetrics],
    ) -> list[dict[str, Any]]:
        """Export metrics in Grafana time series format.

        Args:
            metrics_list: List of metrics over time

        Returns:
            List of time series data points
        """
        # Organize by metric name
        series: dict[str, list[dict[str, Any]]] = defaultdict(list)

        for metrics in metrics_list:
            timestamp = int(metrics.period_end.timestamp() * 1000)

            series["root_cause_accuracy"].append({
                "timestamp": timestamp,
                "value": metrics.root_cause_accuracy,
            })
            series["remediation_success_rate"].append({
                "timestamp": timestamp,
                "value": metrics.remediation_success_rate,
            })
            series["suggestion_acceptance_rate"].append({
                "timestamp": timestamp,
                "value": metrics.suggestion_acceptance_rate,
            })
            series["precision"].append({
                "timestamp": timestamp,
                "value": metrics.precision,
            })
            series["recall"].append({
                "timestamp": timestamp,
                "value": metrics.recall,
            })
            series["f1_score"].append({
                "timestamp": timestamp,
                "value": metrics.f1_score,
            })
            series["mttr_seconds"].append({
                "timestamp": timestamp,
                "value": metrics.mttr_average_seconds,
            })
            series["total_incidents"].append({
                "timestamp": timestamp,
                "value": metrics.total_incidents,
            })

        # Format for Grafana
        return [
            {
                "target": name,
                "datapoints": [
                    [point["value"], point["timestamp"]]
                    for point in sorted(points, key=lambda p: p["timestamp"])
                ],
            }
            for name, points in series.items()
        ]

    async def export_metrics_report(
        self,
        start: datetime,
        end: datetime,
        format: str = "json",
        include_trends: bool = True,
    ) -> dict[str, Any] | str:
        """Export a comprehensive metrics report.

        Args:
            start: Report start date
            end: Report end date
            format: Output format ("json", "prometheus")
            include_trends: Whether to include trend analysis

        Returns:
            Formatted report
        """
        if not self.metrics_store:
            return {"error": "No metrics store configured"}

        # Get metrics for the period
        metrics_list = await self.metrics_store.get_metrics_in_range(
            start=start,
            end=end,
        )

        if not metrics_list:
            return {"error": "No metrics found for the specified period"}

        if format == "prometheus":
            # Return latest metrics in Prometheus format
            return self.to_prometheus_format(metrics_list[-1])

        # JSON format with optional trends
        report = {
            "period": {
                "start": start.isoformat(),
                "end": end.isoformat(),
            },
            "metrics": [
                self.to_json_format(m) for m in metrics_list
            ],
        }

        if include_trends and len(metrics_list) >= 2:
            report["trends"] = self._calculate_trends(metrics_list)

        return report

    def _calculate_trends(
        self,
        metrics_list: list[LearningMetrics],
    ) -> dict[str, Any]:
        """Calculate trends from a list of metrics.

        Args:
            metrics_list: List of metrics over time

        Returns:
            Trends dictionary
        """
        if len(metrics_list) < 2:
            return {}

        # Sort by period end
        sorted_metrics = sorted(
            metrics_list,
            key=lambda m: m.period_end,
        )

        first = sorted_metrics[0]
        last = sorted_metrics[-1]

        def trend_change(start_val: float, end_val: float) -> dict[str, Any]:
            if start_val == 0:
                change_pct = 100.0 if end_val > 0 else 0.0
            else:
                change_pct = ((end_val - start_val) / start_val) * 100

            return {
                "start_value": start_val,
                "end_value": end_val,
                "change_percent": round(change_pct, 2),
                "direction": "up" if change_pct > 0 else "down" if change_pct < 0 else "flat",
            }

        return {
            "root_cause_accuracy": trend_change(
                first.root_cause_accuracy,
                last.root_cause_accuracy,
            ),
            "remediation_success_rate": trend_change(
                first.remediation_success_rate,
                last.remediation_success_rate,
            ),
            "suggestion_acceptance_rate": trend_change(
                first.suggestion_acceptance_rate,
                last.suggestion_acceptance_rate,
            ),
            "precision": trend_change(first.precision, last.precision),
            "recall": trend_change(first.recall, last.recall),
            "f1_score": trend_change(first.f1_score, last.f1_score),
            "mttr": trend_change(
                first.mttr_average_seconds,
                last.mttr_average_seconds,
            ),
            "total_incidents": trend_change(
                float(first.total_incidents),
                float(last.total_incidents),
            ),
        }
