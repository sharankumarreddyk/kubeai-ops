"""Pattern recognition and extraction for the Incident Learning System.

This module handles extracting patterns from resolved incidents,
clustering similar incidents, and matching new incidents against
known patterns.
"""

import hashlib
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol

import structlog

from .models import (
    IncidentPattern,
    LearningConfig,
    PatternMatch,
    PatternType,
)

logger = structlog.get_logger(__name__)


class PatternStore(Protocol):
    """Protocol for pattern storage backends."""

    async def save_pattern(self, pattern: IncidentPattern) -> str:
        """Save pattern and return ID."""
        ...

    async def get_pattern(self, pattern_id: str) -> IncidentPattern | None:
        """Get pattern by ID."""
        ...

    async def get_patterns_by_type(
        self, pattern_type: PatternType
    ) -> list[IncidentPattern]:
        """Get patterns by type."""
        ...

    async def get_active_patterns(self) -> list[IncidentPattern]:
        """Get all non-expired patterns."""
        ...

    async def update_pattern(
        self, pattern_id: str, updates: dict[str, Any]
    ) -> bool:
        """Update existing pattern."""
        ...

    async def delete_pattern(self, pattern_id: str) -> bool:
        """Delete a pattern."""
        ...

    async def search_patterns(
        self,
        alert_names: list[str] | None = None,
        services: list[str] | None = None,
        namespaces: list[str] | None = None,
    ) -> list[IncidentPattern]:
        """Search for matching patterns."""
        ...


class SimilarityCalculator:
    """Calculates similarity between incidents and patterns.

    Uses multiple similarity measures to determine how closely
    a new incident matches existing patterns.
    """

    def __init__(self, config: LearningConfig) -> None:
        """Initialize similarity calculator.

        Args:
            config: Learning system configuration
        """
        self.config = config
        self._feature_weights = {
            "alert_name": 0.3,
            "alert_labels": 0.2,
            "service": 0.15,
            "namespace": 0.1,
            "log_signature": 0.15,
            "metric_pattern": 0.1,
        }

    def calculate_incident_similarity(
        self,
        incident1: dict[str, Any],
        incident2: dict[str, Any],
    ) -> float:
        """Calculate similarity between two incidents.

        Args:
            incident1: First incident data
            incident2: Second incident data

        Returns:
            Similarity score between 0 and 1
        """
        scores = []

        # Alert name similarity
        alerts1 = set(incident1.get("alert_names", []))
        alerts2 = set(incident2.get("alert_names", []))
        if alerts1 or alerts2:
            alert_sim = self._jaccard_similarity(alerts1, alerts2)
            scores.append(("alert_name", alert_sim))

        # Alert label similarity
        labels1 = incident1.get("alert_labels", {})
        labels2 = incident2.get("alert_labels", {})
        if labels1 or labels2:
            label_sim = self._dict_similarity(labels1, labels2)
            scores.append(("alert_labels", label_sim))

        # Service similarity
        services1 = set(incident1.get("services", []))
        services2 = set(incident2.get("services", []))
        if services1 or services2:
            service_sim = self._jaccard_similarity(services1, services2)
            scores.append(("service", service_sim))

        # Namespace similarity
        namespaces1 = set(incident1.get("namespaces", []))
        namespaces2 = set(incident2.get("namespaces", []))
        if namespaces1 or namespaces2:
            ns_sim = self._jaccard_similarity(namespaces1, namespaces2)
            scores.append(("namespace", ns_sim))

        # Log signature similarity (using fuzzy matching)
        logs1 = incident1.get("log_signatures", [])
        logs2 = incident2.get("log_signatures", [])
        if logs1 and logs2:
            log_sim = self._log_similarity(logs1, logs2)
            scores.append(("log_signature", log_sim))

        if not scores:
            return 0.0

        # Calculate weighted average
        total_weight = sum(self._feature_weights.get(f, 0.1) for f, _ in scores)
        weighted_sum = sum(
            score * self._feature_weights.get(feature, 0.1)
            for feature, score in scores
        )

        return weighted_sum / total_weight if total_weight > 0 else 0.0

    def calculate_pattern_match_score(
        self,
        incident: dict[str, Any],
        pattern: IncidentPattern,
    ) -> PatternMatch:
        """Calculate how well an incident matches a pattern.

        Args:
            incident: Incident data
            pattern: Pattern to match against

        Returns:
            PatternMatch with score and matched components
        """
        matched_components = []
        component_scores = []

        # Check alert name matches
        incident_alerts = set(incident.get("alert_names", []))
        pattern_alerts = set(pattern.alert_names)
        if pattern_alerts:
            alert_overlap = incident_alerts & pattern_alerts
            if alert_overlap:
                score = len(alert_overlap) / len(pattern_alerts)
                matched_components.append(f"alerts:{','.join(alert_overlap)}")
                component_scores.append(("alert_name", score))

        # Check alert label matches
        incident_labels = incident.get("alert_labels", {})
        if pattern.alert_labels:
            label_matches = sum(
                1 for k, v in pattern.alert_labels.items()
                if incident_labels.get(k) == v
            )
            if label_matches > 0:
                score = label_matches / len(pattern.alert_labels)
                matched_components.append(f"labels:{label_matches}")
                component_scores.append(("alert_labels", score))

        # Check service pattern matches
        incident_services = set(incident.get("services", []))
        if pattern.service_patterns:
            service_matches = self._match_patterns(
                list(incident_services),
                pattern.service_patterns,
            )
            if service_matches:
                score = len(service_matches) / len(pattern.service_patterns)
                matched_components.append(f"services:{','.join(service_matches)}")
                component_scores.append(("service", score))

        # Check namespace pattern matches
        incident_namespaces = set(incident.get("namespaces", []))
        if pattern.namespace_patterns:
            ns_matches = self._match_patterns(
                list(incident_namespaces),
                pattern.namespace_patterns,
            )
            if ns_matches:
                score = len(ns_matches) / len(pattern.namespace_patterns)
                matched_components.append(f"namespaces:{','.join(ns_matches)}")
                component_scores.append(("namespace", score))

        # Check log signature matches
        incident_logs = incident.get("log_messages", [])
        if pattern.log_signatures and incident_logs:
            log_matches = self._match_log_signatures(
                incident_logs,
                pattern.log_signatures,
            )
            if log_matches:
                score = log_matches / len(pattern.log_signatures)
                matched_components.append(f"logs:{log_matches}")
                component_scores.append(("log_signature", score))

        # Calculate overall match score
        if not component_scores:
            return PatternMatch(
                pattern_id=pattern.id,
                pattern_name=pattern.name,
                match_score=0.0,
                matched_components=[],
                confidence=0.0,
            )

        total_weight = sum(
            self._feature_weights.get(f, 0.1) for f, _ in component_scores
        )
        weighted_sum = sum(
            score * self._feature_weights.get(feature, 0.1)
            for feature, score in component_scores
        )
        match_score = weighted_sum / total_weight if total_weight > 0 else 0.0

        # Confidence combines match score with pattern's historical confidence
        confidence = (match_score * 0.6) + (pattern.confidence * 0.4)

        return PatternMatch(
            pattern_id=pattern.id,
            pattern_name=pattern.name,
            match_score=match_score,
            matched_components=matched_components,
            confidence=confidence,
        )

    def _jaccard_similarity(self, set1: set, set2: set) -> float:
        """Calculate Jaccard similarity between two sets."""
        if not set1 and not set2:
            return 0.0
        intersection = len(set1 & set2)
        union = len(set1 | set2)
        return intersection / union if union > 0 else 0.0

    def _dict_similarity(
        self,
        dict1: dict[str, str],
        dict2: dict[str, str],
    ) -> float:
        """Calculate similarity between two dictionaries."""
        if not dict1 and not dict2:
            return 0.0

        all_keys = set(dict1.keys()) | set(dict2.keys())
        if not all_keys:
            return 0.0

        matches = sum(
            1 for k in all_keys
            if dict1.get(k) == dict2.get(k) and k in dict1 and k in dict2
        )
        return matches / len(all_keys)

    def _log_similarity(
        self,
        logs1: list[str],
        logs2: list[str],
    ) -> float:
        """Calculate similarity between log signature lists."""
        if not logs1 or not logs2:
            return 0.0

        # Simple approach: check if any log patterns match
        matches = 0
        for log1 in logs1:
            for log2 in logs2:
                if self._fuzzy_log_match(log1, log2):
                    matches += 1
                    break

        return matches / max(len(logs1), len(logs2))

    def _fuzzy_log_match(self, log1: str, log2: str) -> bool:
        """Check if two log messages are similar."""
        # Normalize logs by removing numbers and timestamps
        normalized1 = re.sub(r'\d+', 'N', log1.lower())
        normalized2 = re.sub(r'\d+', 'N', log2.lower())

        # Simple substring matching
        if normalized1 in normalized2 or normalized2 in normalized1:
            return True

        # Check word overlap
        words1 = set(normalized1.split())
        words2 = set(normalized2.split())
        overlap = len(words1 & words2) / max(len(words1), len(words2), 1)

        return overlap > 0.7

    def _match_patterns(
        self,
        values: list[str],
        patterns: list[str],
    ) -> list[str]:
        """Match values against regex patterns."""
        matches = []
        for pattern in patterns:
            try:
                compiled = re.compile(pattern, re.IGNORECASE)
                for value in values:
                    if compiled.search(value):
                        matches.append(value)
                        break
            except re.error:
                # Treat as literal match if not valid regex
                for value in values:
                    if pattern.lower() in value.lower():
                        matches.append(value)
                        break
        return matches

    def _match_log_signatures(
        self,
        logs: list[str],
        signatures: list[str],
    ) -> int:
        """Count how many log signatures match."""
        matches = 0
        for signature in signatures:
            try:
                compiled = re.compile(signature, re.IGNORECASE)
                for log in logs:
                    if compiled.search(log):
                        matches += 1
                        break
            except re.error:
                for log in logs:
                    if signature.lower() in log.lower():
                        matches += 1
                        break
        return matches


class PatternExtractor:
    """Extracts patterns from resolved incidents.

    Analyzes incidents to identify recurring patterns in alerts,
    logs, and metrics that lead to specific root causes.
    """

    def __init__(
        self,
        config: LearningConfig,
        store: PatternStore | None = None,
    ) -> None:
        """Initialize pattern extractor.

        Args:
            config: Learning system configuration
            store: Optional pattern storage backend
        """
        self.config = config
        self.store = store
        self.similarity_calculator = SimilarityCalculator(config)

    async def extract_pattern(
        self,
        incident: dict[str, Any],
        root_cause: str,
        runbook: str | None = None,
        successful: bool = True,
    ) -> IncidentPattern | None:
        """Extract a pattern from a resolved incident.

        Args:
            incident: Incident data including alerts, logs, metrics
            root_cause: Identified root cause
            runbook: Runbook that was used (if any)
            successful: Whether the resolution was successful

        Returns:
            Extracted pattern or None if extraction failed
        """
        # Extract pattern components
        alert_names = list(set(incident.get("alert_names", [])))
        alert_labels = self._extract_common_labels(incident.get("alerts", []))
        services = list(set(incident.get("services", [])))
        namespaces = list(set(incident.get("namespaces", [])))
        log_signatures = self._extract_log_signatures(incident.get("logs", []))

        # Determine pattern type
        pattern_type = self._determine_pattern_type(incident)

        # Generate pattern name
        name = self._generate_pattern_name(
            alert_names=alert_names,
            services=services,
            root_cause=root_cause,
        )

        # Create pattern
        pattern = IncidentPattern(
            pattern_type=pattern_type,
            name=name,
            description=f"Pattern extracted from incident {incident.get('id', 'unknown')}",
            alert_names=alert_names,
            alert_labels=alert_labels,
            log_signatures=log_signatures,
            service_patterns=services,
            namespace_patterns=namespaces,
            root_cause=root_cause,
            recommended_runbooks=[runbook] if runbook else [],
            occurrence_count=1,
            success_count=1 if successful else 0,
            confidence=1.0 if successful else 0.5,
            source_incident_ids=[incident.get("id", "")],
            expires_at=datetime.now(timezone.utc) + timedelta(
                days=self.config.pattern_ttl_days
            ),
        )

        # Check for similar existing patterns
        if self.store:
            existing = await self._find_similar_pattern(pattern)
            if existing:
                # Merge with existing pattern
                merged = await self._merge_patterns(existing, pattern)
                if merged:
                    return merged
            else:
                # Save new pattern
                await self.store.save_pattern(pattern)

        logger.info(
            "Pattern extracted",
            pattern_id=pattern.id,
            pattern_name=pattern.name,
            pattern_type=pattern_type.value,
        )

        return pattern

    async def extract_patterns_batch(
        self,
        incidents: list[dict[str, Any]],
    ) -> list[IncidentPattern]:
        """Extract patterns from multiple incidents.

        Args:
            incidents: List of incident data

        Returns:
            List of extracted patterns
        """
        patterns = []

        for incident in incidents:
            root_cause = incident.get("root_cause")
            if not root_cause:
                continue

            pattern = await self.extract_pattern(
                incident=incident,
                root_cause=root_cause,
                runbook=incident.get("runbook"),
                successful=incident.get("resolved", False),
            )

            if pattern:
                patterns.append(pattern)

        # Cluster and deduplicate patterns
        clustered = await self._cluster_patterns(patterns)

        logger.info(
            "Batch pattern extraction complete",
            input_incidents=len(incidents),
            output_patterns=len(clustered),
        )

        return clustered

    def _extract_common_labels(
        self,
        alerts: list[dict[str, Any]],
    ) -> dict[str, str]:
        """Extract labels that are common across all alerts."""
        if not alerts:
            return {}

        # Get all labels from first alert
        common_labels = dict(alerts[0].get("labels", {}))

        # Filter to only labels present in all alerts
        for alert in alerts[1:]:
            alert_labels = alert.get("labels", {})
            common_labels = {
                k: v for k, v in common_labels.items()
                if alert_labels.get(k) == v
            }

        # Remove overly specific labels
        exclude_keys = {"instance", "pod", "job", "endpoint"}
        return {
            k: v for k, v in common_labels.items()
            if k not in exclude_keys
        }

    def _extract_log_signatures(
        self,
        logs: list[dict[str, Any] | str],
    ) -> list[str]:
        """Extract generalizable log signatures."""
        signatures = []
        seen_patterns = set()

        for log in logs[:100]:  # Limit processing
            if isinstance(log, dict):
                message = log.get("message", "")
            else:
                message = str(log)

            # Generalize the log message
            signature = self._generalize_log_message(message)

            # Deduplicate
            sig_hash = hashlib.md5(signature.encode()).hexdigest()[:8]
            if sig_hash not in seen_patterns:
                seen_patterns.add(sig_hash)
                signatures.append(signature)

        return signatures[:20]  # Limit number of signatures

    def _generalize_log_message(self, message: str) -> str:
        """Convert a log message to a generalizable pattern."""
        # Replace common variable patterns
        pattern = message

        # Replace timestamps
        pattern = re.sub(
            r'\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}[.\d]*Z?',
            '<TIMESTAMP>',
            pattern,
        )

        # Replace UUIDs
        pattern = re.sub(
            r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}',
            '<UUID>',
            pattern,
            flags=re.IGNORECASE,
        )

        # Replace IP addresses
        pattern = re.sub(
            r'\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}',
            '<IP>',
            pattern,
        )

        # Replace numbers
        pattern = re.sub(r'\b\d+\b', '<NUM>', pattern)

        # Replace quoted strings
        pattern = re.sub(r'"[^"]*"', '"<STRING>"', pattern)
        pattern = re.sub(r"'[^']*'", "'<STRING>'", pattern)

        return pattern.strip()

    def _determine_pattern_type(
        self,
        incident: dict[str, Any],
    ) -> PatternType:
        """Determine the most appropriate pattern type."""
        # Check what data is available
        has_alerts = bool(incident.get("alert_names"))
        has_logs = bool(incident.get("logs"))
        has_metrics = bool(incident.get("metrics"))

        if has_alerts and has_logs:
            return PatternType.ALERT_ROOT_CAUSE
        elif has_logs and not has_alerts:
            return PatternType.LOG_ISSUE_TYPE
        elif has_metrics:
            return PatternType.METRIC_FAILURE_MODE
        else:
            return PatternType.ALERT_ROOT_CAUSE

    def _generate_pattern_name(
        self,
        alert_names: list[str],
        services: list[str],
        root_cause: str,
    ) -> str:
        """Generate a descriptive pattern name."""
        parts = []

        if services:
            parts.append(services[0])

        if alert_names:
            parts.append(alert_names[0])

        # Extract key words from root cause
        root_cause_words = root_cause.lower().split()[:3]
        parts.extend(root_cause_words)

        return "_".join(parts)[:100]

    async def _find_similar_pattern(
        self,
        pattern: IncidentPattern,
    ) -> IncidentPattern | None:
        """Find an existing pattern similar to this one."""
        if not self.store:
            return None

        # Search for patterns with similar characteristics
        candidates = await self.store.search_patterns(
            alert_names=pattern.alert_names,
            services=pattern.service_patterns,
            namespaces=pattern.namespace_patterns,
        )

        best_match = None
        best_score = 0.0

        for candidate in candidates:
            score = self._pattern_similarity(pattern, candidate)
            if score > self.config.similarity_threshold and score > best_score:
                best_match = candidate
                best_score = score

        return best_match

    def _pattern_similarity(
        self,
        pattern1: IncidentPattern,
        pattern2: IncidentPattern,
    ) -> float:
        """Calculate similarity between two patterns."""
        scores = []

        # Alert name similarity
        if pattern1.alert_names or pattern2.alert_names:
            alert_sim = self.similarity_calculator._jaccard_similarity(
                set(pattern1.alert_names),
                set(pattern2.alert_names),
            )
            scores.append(alert_sim * 0.4)

        # Label similarity
        if pattern1.alert_labels or pattern2.alert_labels:
            label_sim = self.similarity_calculator._dict_similarity(
                pattern1.alert_labels,
                pattern2.alert_labels,
            )
            scores.append(label_sim * 0.2)

        # Service similarity
        if pattern1.service_patterns or pattern2.service_patterns:
            service_sim = self.similarity_calculator._jaccard_similarity(
                set(pattern1.service_patterns),
                set(pattern2.service_patterns),
            )
            scores.append(service_sim * 0.2)

        # Root cause similarity (simple word overlap)
        if pattern1.root_cause and pattern2.root_cause:
            words1 = set(pattern1.root_cause.lower().split())
            words2 = set(pattern2.root_cause.lower().split())
            root_sim = self.similarity_calculator._jaccard_similarity(words1, words2)
            scores.append(root_sim * 0.2)

        return sum(scores) if scores else 0.0

    async def _merge_patterns(
        self,
        existing: IncidentPattern,
        new: IncidentPattern,
    ) -> IncidentPattern:
        """Merge a new pattern into an existing one."""
        # Update statistics
        existing.occurrence_count += new.occurrence_count
        existing.success_count += new.success_count

        # Merge alert names
        existing.alert_names = list(
            set(existing.alert_names) | set(new.alert_names)
        )

        # Merge labels (keep common ones)
        if new.alert_labels:
            for key, value in new.alert_labels.items():
                if existing.alert_labels.get(key) == value:
                    continue
                elif key not in existing.alert_labels:
                    existing.alert_labels[key] = value

        # Merge log signatures
        existing.log_signatures = list(
            set(existing.log_signatures) | set(new.log_signatures)
        )[:20]

        # Merge service patterns
        existing.service_patterns = list(
            set(existing.service_patterns) | set(new.service_patterns)
        )

        # Merge namespace patterns
        existing.namespace_patterns = list(
            set(existing.namespace_patterns) | set(new.namespace_patterns)
        )

        # Merge runbooks
        existing.recommended_runbooks = list(
            set(existing.recommended_runbooks) | set(new.recommended_runbooks)
        )

        # Add source incident
        existing.source_incident_ids.extend(new.source_incident_ids)
        existing.source_incident_ids = existing.source_incident_ids[-100:]  # Keep last 100

        # Update confidence
        if existing.occurrence_count > 0:
            existing.confidence = existing.success_count / existing.occurrence_count

        # Increment version
        existing.increment_version()

        # Persist
        if self.store:
            await self.store.update_pattern(
                existing.id,
                existing.model_dump(),
            )

        logger.info(
            "Pattern merged",
            pattern_id=existing.id,
            occurrence_count=existing.occurrence_count,
            confidence=existing.confidence,
        )

        return existing

    async def _cluster_patterns(
        self,
        patterns: list[IncidentPattern],
    ) -> list[IncidentPattern]:
        """Cluster similar patterns together."""
        if not patterns:
            return []

        clusters: list[list[IncidentPattern]] = []
        assigned = set()

        for i, pattern in enumerate(patterns):
            if i in assigned:
                continue

            cluster = [pattern]
            assigned.add(i)

            for j, other in enumerate(patterns[i + 1:], start=i + 1):
                if j in assigned:
                    continue

                similarity = self._pattern_similarity(pattern, other)
                if similarity > self.config.similarity_threshold:
                    cluster.append(other)
                    assigned.add(j)

            clusters.append(cluster)

        # Merge each cluster into a single pattern
        merged_patterns = []
        for cluster in clusters:
            if len(cluster) == 1:
                merged_patterns.append(cluster[0])
            else:
                # Merge all patterns in cluster
                base = cluster[0]
                for pattern in cluster[1:]:
                    base = await self._merge_patterns(base, pattern)
                merged_patterns.append(base)

        return merged_patterns


class PatternMatcher:
    """Matches incidents against known patterns.

    Provides pattern-based suggestions for new incidents based
    on historical patterns.
    """

    def __init__(
        self,
        config: LearningConfig,
        store: PatternStore | None = None,
    ) -> None:
        """Initialize pattern matcher.

        Args:
            config: Learning system configuration
            store: Optional pattern storage backend
        """
        self.config = config
        self.store = store
        self.similarity_calculator = SimilarityCalculator(config)

    async def find_matching_patterns(
        self,
        incident: dict[str, Any],
        max_results: int | None = None,
        min_confidence: float | None = None,
    ) -> list[PatternMatch]:
        """Find patterns that match an incident.

        Args:
            incident: Incident data to match
            max_results: Maximum number of results
            min_confidence: Minimum confidence threshold

        Returns:
            List of PatternMatch results sorted by confidence
        """
        max_results = max_results or self.config.max_suggestions
        min_confidence = min_confidence or self.config.min_suggestion_confidence

        if not self.store:
            return []

        # Get active patterns
        patterns = await self.store.get_active_patterns()

        # Calculate match scores
        matches = []
        for pattern in patterns:
            match = self.similarity_calculator.calculate_pattern_match_score(
                incident=incident,
                pattern=pattern,
            )

            if match.confidence >= min_confidence:
                matches.append(match)

        # Sort by confidence
        matches.sort(key=lambda m: m.confidence, reverse=True)

        # Limit results
        return matches[:max_results]

    async def get_root_cause_suggestion(
        self,
        incident: dict[str, Any],
    ) -> tuple[str | None, float]:
        """Get a root cause suggestion based on pattern matching.

        Args:
            incident: Incident data

        Returns:
            Tuple of (suggested_root_cause, confidence) or (None, 0)
        """
        matches = await self.find_matching_patterns(incident, max_results=1)

        if not matches:
            return None, 0.0

        best_match = matches[0]

        if not self.store:
            return None, 0.0

        pattern = await self.store.get_pattern(best_match.pattern_id)
        if not pattern:
            return None, 0.0

        return pattern.root_cause, best_match.confidence

    async def get_runbook_suggestions(
        self,
        incident: dict[str, Any],
        max_results: int = 3,
    ) -> list[tuple[str, float]]:
        """Get runbook suggestions based on pattern matching.

        Args:
            incident: Incident data
            max_results: Maximum number of suggestions

        Returns:
            List of (runbook_name, confidence) tuples
        """
        matches = await self.find_matching_patterns(incident)

        if not self.store:
            return []

        suggestions: list[tuple[str, float]] = []
        seen_runbooks = set()

        for match in matches:
            pattern = await self.store.get_pattern(match.pattern_id)
            if not pattern:
                continue

            for runbook in pattern.recommended_runbooks:
                if runbook not in seen_runbooks:
                    seen_runbooks.add(runbook)
                    suggestions.append((runbook, match.confidence))

                    if len(suggestions) >= max_results:
                        return suggestions

        return suggestions

    async def update_pattern_statistics(
        self,
        pattern_id: str,
        matched: bool = True,
        successful: bool = False,
    ) -> None:
        """Update pattern statistics after use.

        Args:
            pattern_id: ID of the pattern
            matched: Whether the pattern was matched
            successful: Whether the resolution was successful
        """
        if not self.store:
            return

        pattern = await self.store.get_pattern(pattern_id)
        if not pattern:
            return

        pattern.update_statistics(matched=matched, successful=successful)

        await self.store.update_pattern(pattern_id, pattern.model_dump())

        logger.debug(
            "Pattern statistics updated",
            pattern_id=pattern_id,
            occurrence_count=pattern.occurrence_count,
            success_count=pattern.success_count,
            confidence=pattern.confidence,
        )

    async def cleanup_expired_patterns(self) -> int:
        """Remove expired patterns from the store.

        Returns:
            Number of patterns removed
        """
        if not self.store:
            return 0

        patterns = await self.store.get_active_patterns()
        removed = 0

        for pattern in patterns:
            if pattern.is_expired():
                await self.store.delete_pattern(pattern.id)
                removed += 1
                logger.info(
                    "Expired pattern removed",
                    pattern_id=pattern.id,
                    pattern_name=pattern.name,
                )

        return removed
