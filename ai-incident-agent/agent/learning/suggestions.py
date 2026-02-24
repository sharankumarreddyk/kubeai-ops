"""Suggestion engine for the Incident Learning System.

This module generates runbook and action suggestions based on
pattern matching, historical success rates, and learned rules.
"""

import hashlib
import random
from datetime import datetime, timezone
from typing import Any, Protocol

import structlog

from .models import (
    IncidentPattern,
    LearnedRule,
    LearningConfig,
    PatternMatch,
    SuggestionScore,
)
from .patterns import PatternMatcher, PatternStore, SimilarityCalculator

logger = structlog.get_logger(__name__)


class RuleStore(Protocol):
    """Protocol for rule storage backends."""

    async def get_active_rules(self) -> list[LearnedRule]:
        """Get all active rules."""
        ...

    async def get_rule(self, rule_id: str) -> LearnedRule | None:
        """Get rule by ID."""
        ...

    async def update_rule(self, rule_id: str, updates: dict[str, Any]) -> bool:
        """Update a rule."""
        ...


class SuggestionStore(Protocol):
    """Protocol for suggestion storage backends."""

    async def save_suggestion(self, suggestion: "RunbookSuggestion") -> str:
        """Save suggestion and return ID."""
        ...

    async def get_suggestion(self, suggestion_id: str) -> "RunbookSuggestion | None":
        """Get suggestion by ID."""
        ...

    async def record_suggestion_outcome(
        self,
        suggestion_id: str,
        accepted: bool,
        successful: bool | None = None,
    ) -> bool:
        """Record the outcome of a suggestion."""
        ...


class RunbookSuggestion:
    """A suggested runbook with explanation and scoring."""

    def __init__(
        self,
        runbook_name: str,
        score: SuggestionScore,
        explanation: str,
        actions: list[str] | None = None,
        prerequisites: list[str] | None = None,
        estimated_time_minutes: int | None = None,
        risk_level: str = "medium",
    ) -> None:
        """Initialize runbook suggestion.

        Args:
            runbook_name: Name of the suggested runbook
            score: Scoring details
            explanation: Why this runbook was suggested
            actions: List of actions in the runbook
            prerequisites: Prerequisites before running
            estimated_time_minutes: Estimated time to complete
            risk_level: Risk level of the runbook
        """
        self.id = f"sug-{hashlib.md5(f'{runbook_name}{datetime.now().timestamp()}'.encode()).hexdigest()[:8]}"
        self.runbook_name = runbook_name
        self.score = score
        self.explanation = explanation
        self.actions = actions or []
        self.prerequisites = prerequisites or []
        self.estimated_time_minutes = estimated_time_minutes
        self.risk_level = risk_level
        self.created_at = datetime.now(timezone.utc)
        self.accepted: bool | None = None
        self.successful: bool | None = None

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary representation."""
        return {
            "id": self.id,
            "runbook_name": self.runbook_name,
            "confidence": self.score.final_score,
            "explanation": self.explanation,
            "actions": self.actions,
            "prerequisites": self.prerequisites,
            "estimated_time_minutes": self.estimated_time_minutes,
            "risk_level": self.risk_level,
            "score_details": self.score.to_explanation(),
            "created_at": self.created_at.isoformat(),
        }


class SuggestionExplainer:
    """Generates human-readable explanations for suggestions.

    Creates clear explanations of why a particular suggestion
    was made, including contributing factors.
    """

    def explain_suggestion(
        self,
        score: SuggestionScore,
        pattern: IncidentPattern | None = None,
        rules: list[LearnedRule] | None = None,
        similar_incidents: list[dict[str, Any]] | None = None,
    ) -> str:
        """Generate an explanation for a suggestion.

        Args:
            score: The suggestion score
            pattern: Matched pattern (if any)
            rules: Matched rules (if any)
            similar_incidents: Similar historical incidents

        Returns:
            Human-readable explanation string
        """
        parts = []

        # Overall confidence
        confidence_pct = int(score.final_score * 100)
        parts.append(f"Confidence: {confidence_pct}%")

        # Pattern-based explanation
        if pattern and score.similarity_score > 0.5:
            parts.append(
                f"This incident matches the pattern '{pattern.name}' "
                f"which has been seen {pattern.occurrence_count} times "
                f"with a {int(pattern.confidence * 100)}% success rate."
            )

        # Rule-based explanation
        if rules and score.rule_match_score > 0.5:
            rule_names = [r.name for r in rules[:3]]
            parts.append(
                f"Learned rules that apply: {', '.join(rule_names)}"
            )

        # Historical success
        if score.success_rate_score > 0.7:
            parts.append(
                f"This runbook has a high historical success rate "
                f"({int(score.success_rate_score * 100)}%) for similar issues."
            )

        # Service/namespace match
        if score.service_match_score > 0.8:
            parts.append(
                "The affected services match previous incidents "
                "where this runbook was effective."
            )

        # Similar incidents
        if similar_incidents:
            parts.append(
                f"Based on {len(similar_incidents)} similar past incidents."
            )

        # Recency
        if score.recency_score > 0.8:
            parts.append(
                "Recent similar incidents were resolved using this approach."
            )

        return " ".join(parts) if parts else "Suggested based on general pattern matching."

    def explain_no_suggestions(
        self,
        incident: dict[str, Any],
        reason: str = "no_match",
    ) -> str:
        """Generate an explanation when no suggestions are available.

        Args:
            incident: The incident data
            reason: Reason for no suggestions

        Returns:
            Explanation string
        """
        if reason == "no_match":
            return (
                "No matching patterns found for this incident. "
                "This may be a new type of issue that hasn't been seen before. "
                "Consider documenting the resolution for future learning."
            )
        elif reason == "low_confidence":
            return (
                "Some patterns matched but with low confidence. "
                "Manual investigation is recommended for this incident."
            )
        elif reason == "no_patterns":
            return (
                "The learning system has not yet accumulated enough "
                "historical data to make suggestions. "
                "Feedback on resolutions will improve future suggestions."
            )
        else:
            return "Unable to generate suggestions for this incident."


class SuggestionRanker:
    """Ranks suggestions based on multiple criteria.

    Combines pattern matching, historical success, recency,
    and other factors to rank suggestions.
    """

    def __init__(self, config: LearningConfig) -> None:
        """Initialize suggestion ranker.

        Args:
            config: Learning system configuration
        """
        self.config = config
        self.similarity_calculator = SimilarityCalculator(config)

    def calculate_score(
        self,
        incident: dict[str, Any],
        runbook_name: str,
        pattern_matches: list[PatternMatch],
        rule_matches: list[tuple[LearnedRule, float]],
        historical_data: dict[str, Any] | None = None,
    ) -> SuggestionScore:
        """Calculate a comprehensive score for a suggestion.

        Args:
            incident: Current incident data
            runbook_name: Name of the suggested runbook
            pattern_matches: List of matching patterns
            rule_matches: List of (rule, score) tuples
            historical_data: Historical performance data

        Returns:
            SuggestionScore with all components
        """
        score = SuggestionScore(
            suggestion_id=f"sug-{hashlib.md5(runbook_name.encode()).hexdigest()[:8]}",
            incident_id=incident.get("id", "unknown"),
        )

        # Calculate similarity score from pattern matches
        if pattern_matches:
            # Use best pattern match
            best_match = max(pattern_matches, key=lambda m: m.match_score)
            score.similarity_score = best_match.match_score
            score.matched_pattern_ids = [m.pattern_id for m in pattern_matches]

        # Calculate rule match score
        if rule_matches:
            weighted_rule_score = sum(
                r.confidence * s for r, s in rule_matches
            ) / len(rule_matches)
            score.rule_match_score = min(weighted_rule_score, 1.0)
            score.matched_rule_ids = [r.id for r, _ in rule_matches]

        # Calculate success rate score from historical data
        if historical_data:
            total_uses = historical_data.get("total_uses", 0)
            successful_uses = historical_data.get("successful_uses", 0)
            if total_uses > 0:
                score.success_rate_score = successful_uses / total_uses

            # Calculate recency score
            last_used = historical_data.get("last_used")
            if last_used:
                days_ago = (datetime.now(timezone.utc) - last_used).days
                score.recency_score = max(0, 1 - (days_ago / 90))  # Decay over 90 days

            # Similar incidents
            score.similar_incident_ids = historical_data.get(
                "similar_incident_ids", []
            )[:10]

        # Calculate service match score
        incident_services = set(incident.get("services", []))
        incident_namespaces = set(incident.get("namespaces", []))

        if historical_data:
            historical_services = set(
                historical_data.get("services_used", [])
            )
            historical_namespaces = set(
                historical_data.get("namespaces_used", [])
            )

            if incident_services or historical_services:
                service_overlap = len(
                    incident_services & historical_services
                ) / max(
                    len(incident_services | historical_services), 1
                )
                score.service_match_score = service_overlap

        # Calculate final weighted score
        score.calculate_final_score()

        return score

    def rank_suggestions(
        self,
        suggestions: list[tuple[str, SuggestionScore]],
    ) -> list[tuple[str, SuggestionScore]]:
        """Rank suggestions by their scores.

        Args:
            suggestions: List of (runbook_name, score) tuples

        Returns:
            Sorted list with highest scores first
        """
        return sorted(
            suggestions,
            key=lambda x: x[1].final_score,
            reverse=True,
        )


class ABTestManager:
    """Manages A/B testing for suggestion algorithms.

    Allows testing different suggestion strategies to
    determine which performs better.
    """

    def __init__(self, config: LearningConfig) -> None:
        """Initialize A/B test manager.

        Args:
            config: Learning system configuration
        """
        self.config = config
        self._active_tests: dict[str, dict[str, Any]] = {}
        self._results: dict[str, dict[str, list[bool]]] = {}

    def create_test(
        self,
        test_id: str,
        variants: list[str],
        traffic_split: dict[str, float] | None = None,
    ) -> None:
        """Create a new A/B test.

        Args:
            test_id: Unique identifier for the test
            variants: List of variant names (e.g., ["control", "treatment"])
            traffic_split: Optional traffic split (default: equal)
        """
        if traffic_split is None:
            traffic_split = {v: 1.0 / len(variants) for v in variants}

        self._active_tests[test_id] = {
            "variants": variants,
            "traffic_split": traffic_split,
            "created_at": datetime.now(timezone.utc),
        }
        self._results[test_id] = {v: [] for v in variants}

        logger.info(
            "A/B test created",
            test_id=test_id,
            variants=variants,
        )

    def get_variant(
        self,
        test_id: str,
        user_id: str | None = None,
    ) -> str | None:
        """Get the variant for a user/request.

        Args:
            test_id: Test identifier
            user_id: Optional user ID for consistent assignment

        Returns:
            Variant name or None if test doesn't exist
        """
        test = self._active_tests.get(test_id)
        if not test:
            return None

        # Use user_id for consistent assignment if provided
        if user_id:
            hash_val = int(hashlib.md5(
                f"{test_id}:{user_id}".encode()
            ).hexdigest(), 16)
            rand_val = (hash_val % 1000) / 1000
        else:
            rand_val = random.random()

        # Assign variant based on traffic split
        cumulative = 0.0
        for variant, split in test["traffic_split"].items():
            cumulative += split
            if rand_val < cumulative:
                return variant

        return test["variants"][-1]

    def record_outcome(
        self,
        test_id: str,
        variant: str,
        success: bool,
    ) -> None:
        """Record the outcome for a variant.

        Args:
            test_id: Test identifier
            variant: Variant name
            success: Whether the outcome was successful
        """
        if test_id not in self._results:
            return

        if variant not in self._results[test_id]:
            return

        self._results[test_id][variant].append(success)

    def get_test_results(self, test_id: str) -> dict[str, Any] | None:
        """Get results for a test.

        Args:
            test_id: Test identifier

        Returns:
            Results dictionary or None
        """
        if test_id not in self._results:
            return None

        results = {}
        for variant, outcomes in self._results[test_id].items():
            if outcomes:
                success_rate = sum(outcomes) / len(outcomes)
                results[variant] = {
                    "sample_size": len(outcomes),
                    "success_rate": success_rate,
                    "successes": sum(outcomes),
                    "failures": len(outcomes) - sum(outcomes),
                }
            else:
                results[variant] = {
                    "sample_size": 0,
                    "success_rate": 0.0,
                    "successes": 0,
                    "failures": 0,
                }

        return results

    def get_winning_variant(self, test_id: str) -> str | None:
        """Get the winning variant for a test.

        Args:
            test_id: Test identifier

        Returns:
            Winning variant name or None
        """
        results = self.get_test_results(test_id)
        if not results:
            return None

        # Simple winner: highest success rate with minimum sample size
        min_samples = 30
        candidates = [
            (variant, data)
            for variant, data in results.items()
            if data["sample_size"] >= min_samples
        ]

        if not candidates:
            return None

        return max(candidates, key=lambda x: x[1]["success_rate"])[0]

    def end_test(self, test_id: str) -> dict[str, Any] | None:
        """End a test and return final results.

        Args:
            test_id: Test identifier

        Returns:
            Final results or None
        """
        results = self.get_test_results(test_id)

        if test_id in self._active_tests:
            del self._active_tests[test_id]

        if test_id in self._results:
            del self._results[test_id]

        logger.info(
            "A/B test ended",
            test_id=test_id,
            results=results,
        )

        return results


class SuggestionEngine:
    """Main engine for generating suggestions.

    Coordinates pattern matching, rule evaluation, and ranking
    to generate actionable suggestions for incidents.
    """

    def __init__(
        self,
        config: LearningConfig,
        pattern_store: PatternStore | None = None,
        rule_store: RuleStore | None = None,
        suggestion_store: SuggestionStore | None = None,
    ) -> None:
        """Initialize suggestion engine.

        Args:
            config: Learning system configuration
            pattern_store: Pattern storage backend
            rule_store: Rule storage backend
            suggestion_store: Suggestion storage backend
        """
        self.config = config
        self.pattern_store = pattern_store
        self.rule_store = rule_store
        self.suggestion_store = suggestion_store

        self.pattern_matcher = PatternMatcher(config, pattern_store)
        self.ranker = SuggestionRanker(config)
        self.explainer = SuggestionExplainer()
        self.ab_manager = ABTestManager(config)

        # Fallback suggestions for when no patterns match
        self._fallback_runbooks: dict[str, list[str]] = {
            "high_cpu": ["cpu-throttling-runbook", "scale-up-runbook"],
            "high_memory": ["memory-leak-restart", "memory-limit-increase"],
            "pod_crash": ["pod-restart-runbook", "check-logs-runbook"],
            "network_error": ["network-diagnostics", "dns-troubleshooting"],
            "disk_full": ["disk-cleanup-runbook", "storage-expansion"],
            "default": ["general-troubleshooting", "escalation-runbook"],
        }

    async def get_suggestions(
        self,
        incident: dict[str, Any],
        max_suggestions: int | None = None,
    ) -> list[RunbookSuggestion]:
        """Get runbook suggestions for an incident.

        Args:
            incident: Incident data
            max_suggestions: Maximum number of suggestions

        Returns:
            List of RunbookSuggestion objects
        """
        max_suggestions = max_suggestions or self.config.max_suggestions

        # Get pattern matches
        pattern_matches = await self.pattern_matcher.find_matching_patterns(
            incident=incident,
            min_confidence=self.config.min_suggestion_confidence,
        )

        # Get rule matches
        rule_matches = await self._evaluate_rules(incident)

        # Collect candidate runbooks with their sources
        candidates: dict[str, dict[str, Any]] = {}

        # Add runbooks from pattern matches
        if self.pattern_store:
            for match in pattern_matches:
                pattern = await self.pattern_store.get_pattern(match.pattern_id)
                if pattern:
                    for runbook in pattern.recommended_runbooks:
                        if runbook not in candidates:
                            candidates[runbook] = {
                                "pattern_matches": [],
                                "rule_matches": [],
                                "pattern": pattern,
                            }
                        candidates[runbook]["pattern_matches"].append(match)

        # Add runbooks from rule matches
        for rule, score in rule_matches:
            if rule.suggested_runbook:
                runbook = rule.suggested_runbook
                if runbook not in candidates:
                    candidates[runbook] = {
                        "pattern_matches": [],
                        "rule_matches": [],
                        "pattern": None,
                    }
                candidates[runbook]["rule_matches"].append((rule, score))

        # Score and rank candidates
        scored_suggestions: list[tuple[str, SuggestionScore]] = []

        for runbook, data in candidates.items():
            # Get historical data for this runbook
            historical = await self._get_runbook_history(runbook, incident)

            score = self.ranker.calculate_score(
                incident=incident,
                runbook_name=runbook,
                pattern_matches=data["pattern_matches"],
                rule_matches=data["rule_matches"],
                historical_data=historical,
            )

            # Apply A/B test variant if active
            if self.config.enable_ab_testing:
                variant = self.ab_manager.get_variant(
                    "suggestion_algorithm",
                    incident.get("id"),
                )
                if variant:
                    score.ab_test_group = variant

            scored_suggestions.append((runbook, score))

        # Rank suggestions
        ranked = self.ranker.rank_suggestions(scored_suggestions)

        # Filter by minimum confidence
        ranked = [
            (runbook, score) for runbook, score in ranked
            if score.final_score >= self.config.min_suggestion_confidence
        ]

        # Create RunbookSuggestion objects
        suggestions = []
        for runbook, score in ranked[:max_suggestions]:
            # Get pattern for explanation
            pattern = None
            for match in pattern_matches:
                if self.pattern_store:
                    p = await self.pattern_store.get_pattern(match.pattern_id)
                    if p and runbook in p.recommended_runbooks:
                        pattern = p
                        break

            # Get matched rules
            matched_rules = [
                rule for rule, _ in rule_matches
                if rule.suggested_runbook == runbook
            ]

            explanation = self.explainer.explain_suggestion(
                score=score,
                pattern=pattern,
                rules=matched_rules,
            )

            suggestion = RunbookSuggestion(
                runbook_name=runbook,
                score=score,
                explanation=explanation,
                actions=pattern.recommended_actions if pattern else [],
            )

            suggestions.append(suggestion)

            # Store suggestion
            if self.suggestion_store:
                await self.suggestion_store.save_suggestion(suggestion)

        # Add fallback suggestions if needed
        if (
            len(suggestions) < max_suggestions
            and self.config.fallback_enabled
        ):
            fallbacks = await self._get_fallback_suggestions(
                incident=incident,
                exclude=[s.runbook_name for s in suggestions],
                max_count=max_suggestions - len(suggestions),
            )
            suggestions.extend(fallbacks)

        logger.info(
            "Suggestions generated",
            incident_id=incident.get("id"),
            suggestion_count=len(suggestions),
            pattern_matches=len(pattern_matches),
            rule_matches=len(rule_matches),
        )

        return suggestions

    async def get_root_cause_suggestion(
        self,
        incident: dict[str, Any],
    ) -> tuple[str | None, float, str]:
        """Get a root cause suggestion for an incident.

        Args:
            incident: Incident data

        Returns:
            Tuple of (root_cause, confidence, explanation)
        """
        # Get from pattern matcher
        root_cause, confidence = await self.pattern_matcher.get_root_cause_suggestion(
            incident
        )

        if root_cause and confidence >= self.config.min_suggestion_confidence:
            explanation = (
                f"This root cause was identified based on pattern matching "
                f"with {int(confidence * 100)}% confidence."
            )
            return root_cause, confidence, explanation

        # Try rule-based inference
        rule_matches = await self._evaluate_rules(incident)
        if rule_matches:
            best_rule, best_score = max(rule_matches, key=lambda x: x[1])
            if (
                best_rule.inferred_root_cause
                and best_score >= self.config.min_suggestion_confidence
            ):
                explanation = (
                    f"Root cause inferred by rule '{best_rule.name}' "
                    f"with {int(best_score * 100)}% confidence."
                )
                return best_rule.inferred_root_cause, best_score, explanation

        return None, 0.0, self.explainer.explain_no_suggestions(incident)

    async def record_suggestion_outcome(
        self,
        suggestion_id: str,
        accepted: bool,
        successful: bool | None = None,
    ) -> None:
        """Record the outcome of a suggestion.

        Args:
            suggestion_id: ID of the suggestion
            accepted: Whether the suggestion was accepted
            successful: Whether it was successful (if known)
        """
        if self.suggestion_store:
            await self.suggestion_store.record_suggestion_outcome(
                suggestion_id=suggestion_id,
                accepted=accepted,
                successful=successful,
            )

        # Update pattern statistics
        # This would need the suggestion to know which patterns contributed

        logger.info(
            "Suggestion outcome recorded",
            suggestion_id=suggestion_id,
            accepted=accepted,
            successful=successful,
        )

    async def _evaluate_rules(
        self,
        incident: dict[str, Any],
    ) -> list[tuple[LearnedRule, float]]:
        """Evaluate all rules against an incident.

        Args:
            incident: Incident data

        Returns:
            List of (rule, score) tuples for matching rules
        """
        if not self.rule_store:
            return []

        rules = await self.rule_store.get_active_rules()
        matches = []

        # Build context for rule evaluation
        context = self._build_rule_context(incident)

        for rule in rules:
            fires, score = rule.evaluate(context)
            if fires and score >= self.config.min_suggestion_confidence:
                matches.append((rule, score))

        return matches

    def _build_rule_context(self, incident: dict[str, Any]) -> dict[str, Any]:
        """Build a context dictionary for rule evaluation.

        Args:
            incident: Incident data

        Returns:
            Context dictionary
        """
        context = {}

        # Flatten incident data into context
        context["alert_name"] = incident.get("alert_names", [""])[0]
        context["alert_names"] = incident.get("alert_names", [])
        context["service"] = incident.get("services", [""])[0]
        context["services"] = incident.get("services", [])
        context["namespace"] = incident.get("namespaces", [""])[0]
        context["namespaces"] = incident.get("namespaces", [])

        # Add alert labels
        labels = incident.get("alert_labels", {})
        for key, value in labels.items():
            context[f"label_{key}"] = value

        # Add metrics if available
        metrics = incident.get("metrics", {})
        for key, value in metrics.items():
            context[f"metric_{key}"] = value

        return context

    async def _get_runbook_history(
        self,
        runbook_name: str,
        incident: dict[str, Any],
    ) -> dict[str, Any]:
        """Get historical data for a runbook.

        Args:
            runbook_name: Name of the runbook
            incident: Current incident for context

        Returns:
            Historical data dictionary
        """
        # This would query a database for historical runbook usage
        # For now, return a placeholder
        return {
            "total_uses": 0,
            "successful_uses": 0,
            "last_used": None,
            "services_used": [],
            "namespaces_used": [],
            "similar_incident_ids": [],
        }

    async def _get_fallback_suggestions(
        self,
        incident: dict[str, Any],
        exclude: list[str],
        max_count: int,
    ) -> list[RunbookSuggestion]:
        """Get fallback suggestions when patterns don't match.

        Args:
            incident: Incident data
            exclude: Runbooks to exclude
            max_count: Maximum number of suggestions

        Returns:
            List of fallback suggestions
        """
        suggestions = []

        # Determine fallback category based on incident
        category = self._determine_fallback_category(incident)
        fallback_runbooks = self._fallback_runbooks.get(
            category,
            self._fallback_runbooks["default"],
        )

        for runbook in fallback_runbooks:
            if runbook in exclude:
                continue

            score = SuggestionScore(
                suggestion_id=f"fallback-{runbook}",
                incident_id=incident.get("id", "unknown"),
                similarity_score=0.3,
                success_rate_score=0.5,
                final_score=0.4,  # Lower confidence for fallbacks
            )
            score.calculate_final_score()

            suggestion = RunbookSuggestion(
                runbook_name=runbook,
                score=score,
                explanation=(
                    "This is a general runbook suggested because no "
                    "specific patterns matched. It may help with initial "
                    "investigation."
                ),
            )

            suggestions.append(suggestion)

            if len(suggestions) >= max_count:
                break

        return suggestions

    def _determine_fallback_category(
        self,
        incident: dict[str, Any],
    ) -> str:
        """Determine fallback category based on incident data.

        Args:
            incident: Incident data

        Returns:
            Category string for fallback lookup
        """
        alert_names = " ".join(incident.get("alert_names", [])).lower()
        labels = str(incident.get("alert_labels", {})).lower()

        if "cpu" in alert_names or "cpu" in labels:
            return "high_cpu"
        elif "memory" in alert_names or "mem" in labels:
            return "high_memory"
        elif "crash" in alert_names or "restart" in alert_names:
            return "pod_crash"
        elif "network" in alert_names or "connection" in alert_names:
            return "network_error"
        elif "disk" in alert_names or "storage" in alert_names:
            return "disk_full"

        return "default"
