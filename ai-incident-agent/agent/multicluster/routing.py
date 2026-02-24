"""Incident routing for multi-cluster environments.

This module provides functionality for routing incidents to the correct clusters
based on alert labels, routing rules, and cluster availability.
"""

import fnmatch
import re
from typing import Any

from .models import (
    ClusterStatus,
    RegisteredCluster,
    RoutingDecision,
    RoutingMatchCondition,
    RoutingRule,
)
from .registry import ClusterRegistry, get_registry

try:
    from ..utils.logging import get_logger
except ImportError:
    import logging
    def get_logger(name: str) -> logging.Logger:
        return logging.getLogger(name)

logger = get_logger(__name__)


class RoutingError(Exception):
    """Base exception for routing errors."""

    pass


class NoTargetClusterError(RoutingError):
    """Raised when no suitable target cluster can be found."""

    pass


class IncidentRouter:
    """Routes incidents to appropriate clusters based on rules and context.

    The router evaluates incoming alerts against a set of routing rules
    to determine which cluster(s) should handle the incident.

    Attributes:
        registry: Cluster registry for cluster information
        rules: List of routing rules in priority order
        default_cluster: Default cluster for unmatched alerts
    """

    def __init__(
        self,
        registry: ClusterRegistry | None = None,
        rules: list[RoutingRule] | None = None,
        default_cluster: str | None = None,
    ) -> None:
        """Initialize the incident router.

        Args:
            registry: Cluster registry (uses global if not provided)
            rules: Routing rules in priority order
            default_cluster: Default cluster name for unmatched alerts
        """
        self._registry = registry
        self._rules = sorted(rules or [], key=lambda r: r.priority)
        self._default_cluster = default_cluster

    @property
    def registry(self) -> ClusterRegistry:
        """Get the cluster registry."""
        if self._registry is None:
            self._registry = get_registry()
        return self._registry

    @property
    def rules(self) -> list[RoutingRule]:
        """Get routing rules."""
        return self._rules.copy()

    def add_rule(self, rule: RoutingRule) -> None:
        """Add a routing rule.

        Args:
            rule: Rule to add
        """
        self._rules.append(rule)
        self._rules.sort(key=lambda r: r.priority)

        logger.info(
            "Routing rule added",
            rule_name=rule.name,
            priority=rule.priority,
            target=rule.target,
        )

    def remove_rule(self, name: str) -> bool:
        """Remove a routing rule by name.

        Args:
            name: Rule name to remove

        Returns:
            True if rule was removed
        """
        for i, rule in enumerate(self._rules):
            if rule.name == name:
                self._rules.pop(i)
                logger.info("Routing rule removed", rule_name=name)
                return True
        return False

    def set_default_cluster(self, cluster_name: str | None) -> None:
        """Set the default cluster for unmatched alerts.

        Args:
            cluster_name: Default cluster name (None to disable)
        """
        self._default_cluster = cluster_name

    def route_incident(
        self,
        incident_id: str,
        labels: dict[str, str],
        annotations: dict[str, str] | None = None,
    ) -> RoutingDecision:
        """Route an incident to the appropriate cluster(s).

        Args:
            incident_id: Incident identifier
            labels: Alert labels for matching
            annotations: Alert annotations for additional context

        Returns:
            Routing decision with target cluster(s)

        Raises:
            NoTargetClusterError: If no suitable cluster is found
        """
        annotations = annotations or {}

        logger.debug(
            "Routing incident",
            incident_id=incident_id,
            labels=labels,
        )

        # Try to match rules in priority order
        for rule in self._rules:
            if not rule.enabled:
                continue

            if self._matches_rule(rule, labels, annotations):
                target_cluster = self._resolve_target(rule.target, rule.fallback)

                if target_cluster:
                    # Check for multi-cluster indicators
                    additional_clusters = self._detect_multi_cluster(
                        labels, annotations
                    )

                    decision = RoutingDecision(
                        incident_id=incident_id,
                        primary_cluster=target_cluster,
                        additional_clusters=additional_clusters,
                        matched_rule=rule.name,
                        is_multi_cluster=len(additional_clusters) > 0,
                        confidence=1.0,
                        reason=f"Matched rule '{rule.name}'",
                    )

                    logger.info(
                        "Incident routed by rule",
                        incident_id=incident_id,
                        rule=rule.name,
                        target=target_cluster,
                    )

                    return decision

        # No rule matched, use default cluster
        if self._default_cluster:
            target = self._resolve_target(self._default_cluster, None)
            if target:
                return RoutingDecision(
                    incident_id=incident_id,
                    primary_cluster=target,
                    confidence=0.5,
                    reason="Using default cluster (no rules matched)",
                )

        # Try to infer cluster from labels
        inferred = self._infer_cluster_from_labels(labels)
        if inferred:
            return RoutingDecision(
                incident_id=incident_id,
                primary_cluster=inferred,
                confidence=0.7,
                reason=f"Inferred from labels",
            )

        # Last resort: use any available cluster
        available = self.registry.get_available_clusters()
        if available:
            # Prefer the highest priority (lowest priority number) cluster
            available.sort(key=lambda c: c.config.priority)
            return RoutingDecision(
                incident_id=incident_id,
                primary_cluster=available[0].name,
                confidence=0.3,
                reason="Fallback to first available cluster",
            )

        raise NoTargetClusterError(
            f"No suitable cluster found for incident {incident_id}"
        )

    def _matches_rule(
        self,
        rule: RoutingRule,
        labels: dict[str, str],
        annotations: dict[str, str],
    ) -> bool:
        """Check if a rule matches the given labels.

        Args:
            rule: Rule to check
            labels: Alert labels
            annotations: Alert annotations

        Returns:
            True if rule matches
        """
        match = rule.match

        # Check namespace
        if match.namespace:
            namespace = labels.get("namespace", "")
            if not self._pattern_matches(match.namespace, namespace):
                return False

        # Check service
        if match.service:
            service = labels.get("service", labels.get("job", ""))
            if not self._pattern_matches(match.service, service):
                return False

        # Check alertname
        if match.alertname:
            alertname = labels.get("alertname", "")
            if not self._pattern_matches(match.alertname, alertname):
                return False

        # Check severity
        if match.severity:
            severity = labels.get("severity", "")
            if severity.lower() != match.severity.lower():
                return False

        # Check region
        if match.region:
            region = labels.get("region", labels.get("zone", ""))
            if not self._pattern_matches(match.region, region):
                return False

        # Check additional label matchers
        for key, pattern in match.labels.items():
            value = labels.get(key, "")
            if not self._pattern_matches(pattern, value):
                return False

        return True

    def _pattern_matches(self, pattern: str, value: str) -> bool:
        """Check if a pattern matches a value.

        Supports wildcards (*) and regex patterns (if prefixed with ~).

        Args:
            pattern: Pattern to match
            value: Value to check

        Returns:
            True if pattern matches
        """
        if not pattern:
            return True

        if pattern.startswith("~"):
            # Regex pattern
            try:
                return bool(re.match(pattern[1:], value))
            except re.error:
                return False

        # Glob-style pattern
        return fnmatch.fnmatch(value, pattern)

    def _resolve_target(
        self,
        target: str,
        fallback: str | None,
    ) -> str | None:
        """Resolve target cluster, using fallback if needed.

        Args:
            target: Primary target cluster name
            fallback: Fallback cluster name

        Returns:
            Resolved cluster name or None
        """
        cluster = self.registry.get_or_none(target)

        if cluster and cluster.is_available:
            return target

        if fallback:
            fallback_cluster = self.registry.get_or_none(fallback)
            if fallback_cluster and fallback_cluster.is_available:
                logger.warning(
                    "Using fallback cluster",
                    primary=target,
                    fallback=fallback,
                )
                return fallback

        return None

    def _detect_multi_cluster(
        self,
        labels: dict[str, str],
        annotations: dict[str, str],
    ) -> list[str]:
        """Detect if an incident spans multiple clusters.

        Args:
            labels: Alert labels
            annotations: Alert annotations

        Returns:
            List of additional affected cluster names
        """
        additional: list[str] = []

        # Check for explicit multi-cluster annotation
        affected = annotations.get("affected_clusters", "")
        if affected:
            for cluster_name in affected.split(","):
                cluster_name = cluster_name.strip()
                cluster = self.registry.get_or_none(cluster_name)
                if cluster and cluster.is_available:
                    additional.append(cluster_name)

        # Check for cascade failure indicators
        if labels.get("cascade_failure") == "true":
            # Get all clusters in the same environment
            environment = labels.get("environment", "production")
            related = self.registry.list_clusters(environment=environment)
            for cluster in related:
                if cluster.name not in additional:
                    additional.append(cluster.name)

        return additional

    def _infer_cluster_from_labels(
        self,
        labels: dict[str, str],
    ) -> str | None:
        """Attempt to infer cluster from labels.

        Args:
            labels: Alert labels

        Returns:
            Inferred cluster name or None
        """
        # Check for explicit cluster label
        cluster_name = labels.get("cluster", labels.get("kubernetes_cluster", ""))
        if cluster_name:
            cluster = self.registry.get_or_none(cluster_name)
            if cluster and cluster.is_available:
                return cluster_name

        # Try to match by region
        region = labels.get("region", labels.get("zone", ""))
        if region:
            clusters = self.registry.list_clusters(region=region)
            if clusters:
                return clusters[0].name

        # Try to match by environment
        env = labels.get("environment", labels.get("env", ""))
        if env:
            clusters = self.registry.list_clusters(environment=env)
            if clusters:
                return clusters[0].name

        return None

    def route_alerts(
        self,
        alerts: list[dict[str, Any]],
    ) -> dict[str, list[dict[str, Any]]]:
        """Route multiple alerts to their target clusters.

        Args:
            alerts: List of alerts to route

        Returns:
            Dictionary of cluster name to list of alerts
        """
        routed: dict[str, list[dict[str, Any]]] = {}

        for alert in alerts:
            labels = alert.get("labels", {})
            annotations = alert.get("annotations", {})
            fingerprint = alert.get("fingerprint", "unknown")

            try:
                decision = self.route_incident(
                    incident_id=fingerprint,
                    labels=labels,
                    annotations=annotations,
                )

                # Add to primary cluster
                if decision.primary_cluster not in routed:
                    routed[decision.primary_cluster] = []
                routed[decision.primary_cluster].append(alert)

                # Add to additional clusters for multi-cluster incidents
                for cluster_name in decision.additional_clusters:
                    if cluster_name not in routed:
                        routed[cluster_name] = []
                    routed[cluster_name].append(alert)

            except NoTargetClusterError:
                logger.warning(
                    "Could not route alert",
                    fingerprint=fingerprint,
                )

        return routed

    def get_cluster_for_namespace(
        self,
        namespace: str,
    ) -> str | None:
        """Get the target cluster for a specific namespace.

        Convenience method for namespace-based routing.

        Args:
            namespace: Kubernetes namespace

        Returns:
            Target cluster name or None
        """
        try:
            decision = self.route_incident(
                incident_id="ns-lookup",
                labels={"namespace": namespace},
            )
            return decision.primary_cluster
        except NoTargetClusterError:
            return None

    def validate_rules(self) -> list[str]:
        """Validate routing rules for issues.

        Returns:
            List of validation error messages
        """
        errors: list[str] = []

        for rule in self._rules:
            # Check target cluster exists
            if not self.registry.get_or_none(rule.target):
                errors.append(
                    f"Rule '{rule.name}': Target cluster '{rule.target}' not found"
                )

            # Check fallback cluster exists
            if rule.fallback and not self.registry.get_or_none(rule.fallback):
                errors.append(
                    f"Rule '{rule.name}': Fallback cluster '{rule.fallback}' not found"
                )

            # Check for duplicate rule names
            names = [r.name for r in self._rules]
            if names.count(rule.name) > 1:
                errors.append(f"Duplicate rule name: '{rule.name}'")

        # Check default cluster
        if self._default_cluster:
            if not self.registry.get_or_none(self._default_cluster):
                errors.append(
                    f"Default cluster '{self._default_cluster}' not found"
                )

        return errors

    def to_dict(self) -> dict[str, Any]:
        """Export router configuration as dictionary.

        Returns:
            Router configuration
        """
        return {
            "default_cluster": self._default_cluster,
            "rules": [
                {
                    "name": r.name,
                    "match": r.match.model_dump(),
                    "target": r.target,
                    "fallback": r.fallback,
                    "priority": r.priority,
                    "enabled": r.enabled,
                    "description": r.description,
                }
                for r in self._rules
            ],
        }

    @classmethod
    def from_config(
        cls,
        config: dict[str, Any],
        registry: ClusterRegistry | None = None,
    ) -> "IncidentRouter":
        """Create a router from configuration dictionary.

        Args:
            config: Configuration dictionary
            registry: Cluster registry

        Returns:
            Configured router
        """
        rules = []
        for rule_config in config.get("rules", []):
            match_config = rule_config.get("match", {})
            rules.append(RoutingRule(
                name=rule_config.get("name", f"rule-{len(rules)}"),
                match=RoutingMatchCondition(
                    namespace=match_config.get("namespace"),
                    service=match_config.get("service"),
                    alertname=match_config.get("alertname"),
                    labels=match_config.get("labels", {}),
                    severity=match_config.get("severity"),
                    region=match_config.get("region"),
                ),
                target=rule_config.get("target", ""),
                fallback=rule_config.get("fallback"),
                priority=rule_config.get("priority", 100),
                enabled=rule_config.get("enabled", True),
                description=rule_config.get("description", ""),
            ))

        return cls(
            registry=registry,
            rules=rules,
            default_cluster=config.get("default_cluster"),
        )


# Singleton instance
_router: IncidentRouter | None = None


def get_router() -> IncidentRouter:
    """Get the global incident router.

    Returns:
        The global router instance
    """
    global _router
    if _router is None:
        _router = IncidentRouter()
    return _router


def configure_router(
    rules: list[RoutingRule] | None = None,
    default_cluster: str | None = None,
) -> IncidentRouter:
    """Configure the global incident router.

    Args:
        rules: Routing rules
        default_cluster: Default cluster name

    Returns:
        Configured router
    """
    global _router
    _router = IncidentRouter(
        rules=rules,
        default_cluster=default_cluster,
    )
    return _router
