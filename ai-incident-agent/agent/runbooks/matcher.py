"""Match incidents to applicable runbooks."""

import re
from typing import Any, Optional, TYPE_CHECKING

import structlog

from .models import Runbook, RunbookStatus, DetectionRule
from .storage import RunbookStorage

if TYPE_CHECKING:
    from ..models.incident import Incident
    from ..models.alert import Alert

logger = structlog.get_logger()


class MatchResult:
    """Result of matching a runbook to an incident."""

    def __init__(
        self,
        runbook: Runbook,
        score: float,
        match_details: dict[str, Any],
    ):
        """Initialize match result.

        Args:
            runbook: The matched runbook
            score: Match confidence score (0-1)
            match_details: Details of what matched
        """
        self.runbook = runbook
        self.score = score
        self.match_details = match_details

    def __repr__(self) -> str:
        return f"MatchResult(runbook={self.runbook.id}, score={self.score:.2f})"


class RunbookMatcher:
    """Matches incidents to runbooks based on detection rules.

    Uses a multi-factor scoring system to find the best matching
    runbooks for a given incident, considering alerts, metrics,
    logs, and service context.
    """

    # Weights for different matching criteria
    WEIGHTS = {
        "alert_name": 0.25,
        "alert_severity": 0.10,
        "alert_labels": 0.15,
        "service": 0.20,
        "keywords": 0.10,
        "log_patterns": 0.10,
        "metrics": 0.10,
    }

    def __init__(
        self,
        storage: RunbookStorage,
        min_score_threshold: float = 0.3,
    ):
        """Initialize the runbook matcher.

        Args:
            storage: Runbook storage backend
            min_score_threshold: Minimum score to consider a match
        """
        self.storage = storage
        self.min_score_threshold = min_score_threshold

    async def find_matching_runbooks(
        self,
        incident: "Incident",
        alerts: Optional[list["Alert"]] = None,
        logs: Optional[list[str]] = None,
        metrics: Optional[dict[str, Any]] = None,
        limit: int = 5,
    ) -> list[MatchResult]:
        """Find runbooks that match this incident, with confidence scores.

        Args:
            incident: The incident to match
            alerts: Additional alert data (uses incident.alerts if not provided)
            logs: Log entries for pattern matching
            metrics: Current metric values

        Returns:
            List of MatchResult objects sorted by score descending
        """
        alerts = alerts or incident.alerts
        logs = logs or []
        metrics = metrics or {}

        # Get all active runbooks
        all_runbooks = await self.storage.list_all(status=RunbookStatus.ACTIVE)

        # Also include high-confidence drafts
        drafts = await self.storage.list_all(status=RunbookStatus.DRAFT)
        high_confidence_drafts = [r for r in drafts if r.confidence >= 0.8]
        all_runbooks.extend(high_confidence_drafts)

        # Score each runbook
        results = []
        for runbook in all_runbooks:
            score, details = self._calculate_match_score(
                runbook, incident, alerts, logs, metrics
            )

            if score >= self.min_score_threshold:
                results.append(MatchResult(runbook, score, details))

        # Sort by score descending
        results.sort(key=lambda r: r.score, reverse=True)

        logger.info(
            "Found matching runbooks",
            incident_id=incident.id,
            matches=len(results),
            top_score=results[0].score if results else 0,
        )

        return results[:limit]

    def _calculate_match_score(
        self,
        runbook: Runbook,
        incident: "Incident",
        alerts: list["Alert"],
        logs: list[str],
        metrics: dict[str, Any],
    ) -> tuple[float, dict[str, Any]]:
        """Calculate match score for a runbook against an incident.

        Args:
            runbook: Runbook to score
            incident: Target incident
            alerts: Alert data
            logs: Log entries
            metrics: Metric values

        Returns:
            Tuple of (score, match_details)
        """
        details = {
            "alert_matches": [],
            "service_matches": [],
            "keyword_matches": [],
            "log_matches": [],
            "metric_matches": [],
        }

        score = 0.0

        # Match alerts
        alert_score = self._match_alerts(runbook, alerts, details)
        score += alert_score * (
            self.WEIGHTS["alert_name"] +
            self.WEIGHTS["alert_severity"] +
            self.WEIGHTS["alert_labels"]
        )

        # Match services
        service_score = self._match_services(runbook, incident, details)
        score += service_score * self.WEIGHTS["service"]

        # Match keywords
        keyword_score = self._match_keywords(runbook, incident, details)
        score += keyword_score * self.WEIGHTS["keywords"]

        # Match logs
        log_score = self._match_logs(runbook, logs, details)
        score += log_score * self.WEIGHTS["log_patterns"]

        # Match metrics
        metric_score = self._match_metrics(runbook, metrics, details)
        score += metric_score * self.WEIGHTS["metrics"]

        # Apply runbook confidence as a modifier
        score *= (0.5 + 0.5 * runbook.confidence)

        # Boost for proven runbooks
        if runbook.times_used >= 3 and runbook.success_rate >= 0.7:
            score *= 1.2  # 20% boost

        # Ensure score is in valid range
        score = min(score, 1.0)

        return score, details

    def _match_alerts(
        self,
        runbook: Runbook,
        alerts: list["Alert"],
        details: dict[str, Any],
    ) -> float:
        """Score how well alerts match the runbook's detection rules.

        Args:
            runbook: Runbook with detection rules
            alerts: Alerts to match
            details: Details dict to update with matches

        Returns:
            Match score (0-1)
        """
        if not alerts or not runbook.detection.alerts:
            return 0.0

        total_score = 0.0
        max_possible = len(runbook.detection.alerts)

        for rule in runbook.detection.alerts:
            rule_name = rule.get("name", "").lower()
            rule_severity = rule.get("severity", "").lower()
            rule_labels = rule.get("labels", {})

            best_match_score = 0.0
            for alert in alerts:
                alert_name = alert.name.lower()
                alert_severity = (
                    alert.severity.value.lower()
                    if hasattr(alert.severity, 'value')
                    else str(alert.severity).lower()
                )

                match_score = 0.0

                # Name match (supports partial/pattern matching)
                if rule_name:
                    if rule_name == alert_name:
                        match_score += 1.0
                    elif rule_name in alert_name or alert_name in rule_name:
                        match_score += 0.7
                    elif self._fuzzy_match(rule_name, alert_name):
                        match_score += 0.5

                # Severity match
                if rule_severity and rule_severity == alert_severity:
                    match_score += 0.3

                # Label match
                if rule_labels:
                    label_matches = sum(
                        1 for k, v in rule_labels.items()
                        if alert.labels.get(k, "").lower() == v.lower()
                    )
                    match_score += 0.3 * (label_matches / len(rule_labels))

                if match_score > best_match_score:
                    best_match_score = match_score
                    if match_score > 0:
                        details["alert_matches"].append({
                            "rule": rule_name,
                            "matched_alert": alert.name,
                            "score": match_score,
                        })

            total_score += best_match_score

        return total_score / max_possible if max_possible > 0 else 0.0

    def _match_services(
        self,
        runbook: Runbook,
        incident: "Incident",
        details: dict[str, Any],
    ) -> float:
        """Score service overlap.

        Args:
            runbook: Runbook to match
            incident: Incident with affected services
            details: Details dict to update

        Returns:
            Match score (0-1)
        """
        if not runbook.services or not incident.affected_services:
            return 0.0

        runbook_services = set(s.lower() for s in runbook.services)
        incident_services = set(s.lower() for s in incident.affected_services)

        # Check detection.services as well
        detection_services = set(
            s.lower() for s in runbook.detection.services
        )
        runbook_services.update(detection_services)

        overlap = runbook_services.intersection(incident_services)

        if overlap:
            details["service_matches"] = list(overlap)
            # Score based on overlap ratio
            return len(overlap) / len(runbook_services)

        return 0.0

    def _match_keywords(
        self,
        runbook: Runbook,
        incident: "Incident",
        details: dict[str, Any],
    ) -> float:
        """Score keyword matches in incident text.

        Args:
            runbook: Runbook with detection keywords
            incident: Incident to search
            details: Details dict to update

        Returns:
            Match score (0-1)
        """
        keywords = runbook.detection.keywords
        if not keywords:
            return 0.0

        # Combine incident text
        text = f"{incident.title} {incident.description} {' '.join(incident.log_findings)}".lower()

        matches = []
        for keyword in keywords:
            keyword_lower = keyword.lower()
            if keyword_lower in text or self._fuzzy_match(keyword_lower, text):
                matches.append(keyword)

        if matches:
            details["keyword_matches"] = matches
            return len(matches) / len(keywords)

        return 0.0

    def _match_logs(
        self,
        runbook: Runbook,
        logs: list[str],
        details: dict[str, Any],
    ) -> float:
        """Score log pattern matches.

        Args:
            runbook: Runbook with log patterns
            logs: Log entries to search
            details: Details dict to update

        Returns:
            Match score (0-1)
        """
        patterns = runbook.detection.logs
        if not patterns or not logs:
            return 0.0

        # Combine logs into one text block
        log_text = "\n".join(logs).lower()

        matches = []
        for pattern in patterns:
            try:
                # Try as regex
                if re.search(pattern, log_text, re.IGNORECASE):
                    matches.append(pattern)
            except re.error:
                # Fall back to substring match
                if pattern.lower() in log_text:
                    matches.append(pattern)

        if matches:
            details["log_matches"] = matches
            return len(matches) / len(patterns)

        return 0.0

    def _match_metrics(
        self,
        runbook: Runbook,
        metrics: dict[str, Any],
        details: dict[str, Any],
    ) -> float:
        """Score metric condition matches.

        Args:
            runbook: Runbook with metric conditions
            metrics: Current metric values
            details: Details dict to update

        Returns:
            Match score (0-1)
        """
        conditions = runbook.detection.metrics
        if not conditions or not metrics:
            return 0.0

        matches = []
        for condition in conditions:
            metric_name = condition.get("metric", condition.get("query", ""))
            threshold = condition.get("threshold")
            operator = condition.get("operator", ">")

            # Find matching metric
            for name, value in metrics.items():
                if metric_name.lower() in name.lower():
                    try:
                        value_float = float(value)
                        if threshold is not None:
                            threshold_float = float(threshold)
                            if self._evaluate_condition(value_float, operator, threshold_float):
                                matches.append({
                                    "metric": name,
                                    "value": value,
                                    "condition": f"{operator} {threshold}",
                                })
                        else:
                            # No threshold, just presence match
                            matches.append({"metric": name, "value": value})
                    except (ValueError, TypeError):
                        pass

        if matches:
            details["metric_matches"] = matches
            return len(matches) / len(conditions)

        return 0.0

    def _evaluate_condition(
        self,
        value: float,
        operator: str,
        threshold: float,
    ) -> bool:
        """Evaluate a metric condition.

        Args:
            value: Current value
            operator: Comparison operator
            threshold: Threshold value

        Returns:
            True if condition is met
        """
        operators = {
            ">": lambda v, t: v > t,
            ">=": lambda v, t: v >= t,
            "<": lambda v, t: v < t,
            "<=": lambda v, t: v <= t,
            "==": lambda v, t: abs(v - t) < 0.0001,
            "!=": lambda v, t: abs(v - t) >= 0.0001,
        }

        op_func = operators.get(operator, operators[">"])
        return op_func(value, threshold)

    def _fuzzy_match(self, pattern: str, text: str, threshold: float = 0.7) -> bool:
        """Perform fuzzy string matching.

        Args:
            pattern: Pattern to match
            text: Text to search in
            threshold: Minimum similarity threshold

        Returns:
            True if fuzzy match found
        """
        # Simple approach: check if most words in pattern appear in text
        pattern_words = set(pattern.lower().split())
        text_words = set(text.lower().split())

        if not pattern_words:
            return False

        # Check word overlap
        overlap = pattern_words.intersection(text_words)
        similarity = len(overlap) / len(pattern_words)

        return similarity >= threshold

    async def find_best_match(
        self,
        incident: "Incident",
        **kwargs,
    ) -> Optional[MatchResult]:
        """Find the single best matching runbook.

        Args:
            incident: Incident to match
            **kwargs: Additional arguments passed to find_matching_runbooks

        Returns:
            Best match or None if no matches found
        """
        matches = await self.find_matching_runbooks(incident, limit=1, **kwargs)
        return matches[0] if matches else None

    async def explain_match(
        self,
        runbook: Runbook,
        incident: "Incident",
    ) -> str:
        """Generate a human-readable explanation of why a runbook matches.

        Args:
            runbook: The matched runbook
            incident: The incident

        Returns:
            Explanation string
        """
        _, details = self._calculate_match_score(
            runbook, incident, incident.alerts, [], {}
        )

        explanation_parts = [f"Runbook '{runbook.name}' matches because:"]

        if details["alert_matches"]:
            alerts = [m["matched_alert"] for m in details["alert_matches"]]
            explanation_parts.append(f"- Alerts match: {', '.join(alerts)}")

        if details["service_matches"]:
            explanation_parts.append(f"- Services match: {', '.join(details['service_matches'])}")

        if details["keyword_matches"]:
            explanation_parts.append(f"- Keywords found: {', '.join(details['keyword_matches'])}")

        if details["log_matches"]:
            explanation_parts.append(f"- Log patterns match: {len(details['log_matches'])} patterns")

        if details["metric_matches"]:
            metrics = [m["metric"] for m in details["metric_matches"]]
            explanation_parts.append(f"- Metric conditions met: {', '.join(metrics)}")

        if runbook.times_used > 0:
            explanation_parts.append(
                f"- Historical success: {runbook.success_rate:.0%} "
                f"({runbook.times_successful}/{runbook.times_used} uses)"
            )

        return "\n".join(explanation_parts)
