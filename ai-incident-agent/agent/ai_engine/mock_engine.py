"""Mock AI engine implementation for testing and development."""

import asyncio
import random
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from .base import (
    AIEngine,
    ActionType,
    Analysis,
    RemediationSuggestion,
    RiskLevel,
)


@dataclass
class MockScenario:
    """Defines a mock scenario for testing.

    Attributes:
        pattern: Regex pattern to match against incident data
        root_cause: Root cause to return for this scenario
        confidence: Confidence level for the analysis
        action_type: Suggested remediation action
        risk_level: Risk level of the remediation
        affected_services: List of affected services
        suggested_actions: List of suggested remediation steps
    """

    pattern: str
    root_cause: str
    confidence: float = 0.85
    action_type: ActionType = ActionType.RESTART
    risk_level: RiskLevel = RiskLevel.MEDIUM
    affected_services: List[str] = field(default_factory=list)
    suggested_actions: List[str] = field(default_factory=list)
    remediation_params: Dict[str, Any] = field(default_factory=dict)
    estimated_impact: str = "Minimal service disruption expected"
    rollback_plan: str = "Revert to previous configuration"


# Default scenarios for common Kubernetes issues
DEFAULT_SCENARIOS: List[MockScenario] = [
    MockScenario(
        pattern=r"OOMKilled|OutOfMemory|memory.*exceeded|MemoryPressure",
        root_cause="Memory leak detected in application. The container is consuming memory faster than expected, likely due to unbounded caching or object accumulation.",
        confidence=0.92,
        action_type=ActionType.RESOURCE_ADJUST,
        risk_level=RiskLevel.MEDIUM,
        affected_services=["affected-service"],
        suggested_actions=[
            "Increase memory limits temporarily to stabilize",
            "Review application memory usage patterns",
            "Check for memory leaks in recent code changes",
            "Consider implementing memory profiling",
        ],
        remediation_params={
            "resource_type": "memory",
            "action": "increase_limit",
            "new_limit": "2Gi",
            "previous_limit": "1Gi",
        },
        estimated_impact="Pod will restart with new memory limits. Brief service interruption expected.",
        rollback_plan="kubectl set resources deployment/<name> --limits=memory=1Gi",
    ),
    MockScenario(
        pattern=r"CrashLoopBackOff|crash.*loop|BackOff",
        root_cause="Configuration error preventing pod startup. The application is failing health checks due to missing or invalid configuration values.",
        confidence=0.88,
        action_type=ActionType.CONFIG_CHANGE,
        risk_level=RiskLevel.LOW,
        affected_services=["affected-service"],
        suggested_actions=[
            "Verify ConfigMap and Secret values",
            "Check environment variable configuration",
            "Review recent configuration changes",
            "Validate database connection strings",
        ],
        remediation_params={
            "config_type": "configmap",
            "action": "validate_and_update",
            "target": "app-config",
        },
        estimated_impact="Configuration update requires pod restart. Service will be unavailable for ~30 seconds.",
        rollback_plan="kubectl rollout undo deployment/<name>",
    ),
    MockScenario(
        pattern=r"HighLatency|latency.*high|slow.*response|response.*time|P99",
        root_cause="Database bottleneck causing high latency. Query performance degradation detected, likely due to missing indexes or increased load.",
        confidence=0.85,
        action_type=ActionType.SCALE_UP,
        risk_level=RiskLevel.LOW,
        affected_services=["affected-service", "database"],
        suggested_actions=[
            "Scale up database read replicas",
            "Review slow query logs",
            "Check database connection pool utilization",
            "Consider query optimization or caching",
        ],
        remediation_params={
            "scale_type": "horizontal",
            "target_deployment": "affected-service",
            "replicas": 5,
            "previous_replicas": 3,
        },
        estimated_impact="Additional replicas will distribute load. No service interruption expected.",
        rollback_plan="kubectl scale deployment/<name> --replicas=3",
    ),
    MockScenario(
        pattern=r"connection.*refused|connection.*error|network.*unreachable|NetworkError|ECONNREFUSED",
        root_cause="Network connectivity issues between services. Service mesh or network policy may be blocking traffic, or upstream service is unavailable.",
        confidence=0.80,
        action_type=ActionType.NETWORK_ADJUST,
        risk_level=RiskLevel.MEDIUM,
        affected_services=["affected-service", "upstream-service"],
        suggested_actions=[
            "Verify network policies allow required traffic",
            "Check service mesh configuration",
            "Validate DNS resolution",
            "Test connectivity from affected pod",
        ],
        remediation_params={
            "network_action": "update_policy",
            "target_service": "affected-service",
            "allow_ingress_from": "upstream-service",
        },
        estimated_impact="Network policy update will allow traffic immediately. No restart required.",
        rollback_plan="kubectl delete networkpolicy <policy-name>",
    ),
    MockScenario(
        pattern=r"ImagePullBackOff|ErrImagePull|image.*not.*found|registry.*error",
        root_cause="Container image pull failure. The specified image tag does not exist or registry credentials are invalid.",
        confidence=0.95,
        action_type=ActionType.ROLLBACK,
        risk_level=RiskLevel.LOW,
        affected_services=["affected-service"],
        suggested_actions=[
            "Verify image tag exists in registry",
            "Check registry credentials in image pull secrets",
            "Consider rolling back to previous known-good image",
        ],
        remediation_params={
            "rollback_to": "previous",
            "target_deployment": "affected-service",
        },
        estimated_impact="Rollback to previous version will restore service. Brief deployment period.",
        rollback_plan="kubectl rollout undo deployment/<name>",
    ),
    MockScenario(
        pattern=r"CPU.*throttl|high.*cpu|CPUThrottling|cpu.*limit|100%.*cpu",
        root_cause="CPU throttling detected. Application is hitting CPU limits, causing performance degradation and increased latency.",
        confidence=0.87,
        action_type=ActionType.RESOURCE_ADJUST,
        risk_level=RiskLevel.LOW,
        affected_services=["affected-service"],
        suggested_actions=[
            "Increase CPU limits",
            "Review application CPU usage patterns",
            "Consider horizontal scaling instead of vertical",
            "Profile application for CPU-intensive operations",
        ],
        remediation_params={
            "resource_type": "cpu",
            "action": "increase_limit",
            "new_limit": "2000m",
            "previous_limit": "1000m",
        },
        estimated_impact="Resource update will take effect on next pod restart.",
        rollback_plan="kubectl set resources deployment/<name> --limits=cpu=1000m",
    ),
    MockScenario(
        pattern=r"disk.*full|storage.*exceeded|PersistentVolume|no.*space|ENOSPC",
        root_cause="Disk space exhaustion. Persistent volume is running out of space, affecting application writes and logging.",
        confidence=0.90,
        action_type=ActionType.MANUAL_INTERVENTION,
        risk_level=RiskLevel.HIGH,
        affected_services=["affected-service"],
        suggested_actions=[
            "Expand persistent volume claim",
            "Clean up old logs and temporary files",
            "Review log rotation settings",
            "Consider archiving old data",
        ],
        remediation_params={
            "action": "manual",
            "reason": "PVC expansion requires manual approval",
        },
        estimated_impact="Volume expansion may require pod restart depending on storage class.",
        rollback_plan="N/A - requires manual intervention",
    ),
    MockScenario(
        pattern=r"5[0-9]{2}|error.*rate|http.*error|status.*code.*5",
        root_cause="Elevated error rates detected. Application is returning HTTP 5xx errors, indicating internal service failures.",
        confidence=0.75,
        action_type=ActionType.RESTART,
        risk_level=RiskLevel.MEDIUM,
        affected_services=["affected-service"],
        suggested_actions=[
            "Restart affected pods to clear transient errors",
            "Check application logs for error details",
            "Review recent deployments for breaking changes",
            "Verify downstream dependencies are healthy",
        ],
        remediation_params={
            "restart_strategy": "rolling",
            "target_deployment": "affected-service",
        },
        estimated_impact="Rolling restart will briefly reduce capacity. Some requests may fail during restart.",
        rollback_plan="kubectl rollout undo deployment/<name>",
    ),
]


@dataclass
class MockEngineConfig:
    """Configuration for the mock AI engine.

    Attributes:
        response_delay_min: Minimum delay in seconds for simulated API calls
        response_delay_max: Maximum delay in seconds for simulated API calls
        confidence_min: Minimum confidence value for random variation
        confidence_max: Maximum confidence value for random variation
        deterministic: If True, disable random variations for testing
        scenarios: Custom scenarios to use (defaults to DEFAULT_SCENARIOS)
        default_root_cause: Default root cause when no scenario matches
        fail_rate: Probability of simulating a failure (0.0 to 1.0)
    """

    response_delay_min: float = 0.1
    response_delay_max: float = 0.5
    confidence_min: float = 0.7
    confidence_max: float = 0.95
    deterministic: bool = False
    scenarios: List[MockScenario] = field(default_factory=lambda: DEFAULT_SCENARIOS.copy())
    default_root_cause: str = "Unable to determine root cause with high confidence. Manual investigation recommended."
    fail_rate: float = 0.0


class MockAIEngine(AIEngine):
    """Mock AI engine for testing without API calls.

    This engine provides deterministic or configurable responses
    based on scenario patterns, useful for:
    - Unit testing
    - Integration testing without API costs
    - Local development
    - Demo environments
    """

    def __init__(
        self,
        config: Optional[MockEngineConfig] = None,
    ) -> None:
        """Initialize the mock AI engine.

        Args:
            config: Configuration for the mock engine
        """
        self.config = config or MockEngineConfig()
        self._call_count = 0
        self._last_analysis: Optional[Analysis] = None
        self._custom_response_handler: Optional[Callable] = None

    def set_response_handler(
        self,
        handler: Callable[[Dict[str, Any]], Analysis],
    ) -> None:
        """Set a custom response handler for testing.

        Args:
            handler: Function that takes incident data and returns Analysis
        """
        self._custom_response_handler = handler

    def add_scenario(self, scenario: MockScenario) -> None:
        """Add a custom scenario to the engine.

        Args:
            scenario: The scenario to add
        """
        # Insert at the beginning to prioritize custom scenarios
        self.config.scenarios.insert(0, scenario)

    def clear_scenarios(self) -> None:
        """Clear all scenarios (including defaults)."""
        self.config.scenarios = []

    def reset_to_defaults(self) -> None:
        """Reset scenarios to defaults."""
        self.config.scenarios = DEFAULT_SCENARIOS.copy()

    async def _simulate_delay(self) -> None:
        """Simulate API response delay."""
        if self.config.deterministic:
            delay = self.config.response_delay_min
        else:
            delay = random.uniform(
                self.config.response_delay_min,
                self.config.response_delay_max,
            )
        await asyncio.sleep(delay)

    def _get_confidence(self, base_confidence: float) -> float:
        """Get confidence with optional random variation.

        Args:
            base_confidence: Base confidence from scenario

        Returns:
            Confidence value, possibly with random variation
        """
        if self.config.deterministic:
            return base_confidence

        # Add slight random variation
        variation = random.uniform(-0.05, 0.05)
        confidence = base_confidence + variation
        return max(
            self.config.confidence_min,
            min(self.config.confidence_max, confidence),
        )

    def _find_matching_scenario(
        self,
        incident: Dict[str, Any],
        logs: List[Dict[str, Any]],
    ) -> Optional[MockScenario]:
        """Find a scenario matching the incident data.

        Args:
            incident: Incident data
            logs: Log entries

        Returns:
            Matching scenario or None
        """
        # Build searchable text from incident and logs
        search_text_parts = [
            str(getattr(incident, "title", "")),
            str(getattr(incident, "description", "")),
            str(getattr(incident, "status", "")),
        ]

        # Include alert information
        for alert in getattr(incident, "alerts", []):
            search_text_parts.append(str(getattr(alert, "name", "")))
            search_text_parts.append(str(alert.annotations.get("summary", "") if hasattr(alert, "annotations") else ""))
            search_text_parts.append(str(alert.annotations.get("description", "") if hasattr(alert, "annotations") else ""))

        # Include pod information
        pod_info = getattr(incident, "pod_info", {}) or {}
        if pod_info:
            search_text_parts.append(str(pod_info.get("termination_reason", "") if isinstance(pod_info, dict) else ""))
            search_text_parts.append(str(pod_info.get("phase", "") if isinstance(pod_info, dict) else ""))

        # Include log messages
        for log in logs[:50]:  # Check first 50 logs
            search_text_parts.append(str(log.get("message", "")))
            search_text_parts.append(str(log.get("level", "")))

        search_text = " ".join(search_text_parts)

        # Find matching scenario
        for scenario in self.config.scenarios:
            if re.search(scenario.pattern, search_text, re.IGNORECASE):
                return scenario

        return None

    def _extract_service_name(self, incident: Dict[str, Any]) -> str:
        """Extract service name from incident data.

        Args:
            incident: Incident data

        Returns:
            Service name or default
        """
        service = getattr(incident, "service", None)
        if service:
            return service
        pod_info = getattr(incident, "pod_info", {}) or {}
        if isinstance(pod_info, dict) and pod_info.get("name"):
            return pod_info.get("name", "").split("-")[0]
        namespace = getattr(incident, "namespace", None)
        return namespace or "unknown-service"

    async def analyze_incident(
        self,
        incident: Dict[str, Any],
        logs: List[Dict[str, Any]],
        metrics: Dict[str, Any],
    ) -> Analysis:
        """Analyze an incident using mock scenarios.

        Args:
            incident: Incident data
            logs: List of log entries
            metrics: Metric data

        Returns:
            Analysis object based on matching scenario
        """
        self._call_count += 1
        await self._simulate_delay()

        # Check for simulated failures
        if not self.config.deterministic and random.random() < self.config.fail_rate:
            from .base import AIEngineError
            raise AIEngineError("Simulated mock engine failure")

        # Use custom handler if set
        if self._custom_response_handler:
            return self._custom_response_handler(incident)

        # Find matching scenario
        scenario = self._find_matching_scenario(incident, logs)
        service_name = self._extract_service_name(incident)

        if scenario:
            # Replace placeholder in affected services
            affected_services = [
                s.replace("affected-service", service_name)
                for s in scenario.affected_services
            ] if scenario.affected_services else [service_name]

            analysis = Analysis(
                root_cause=scenario.root_cause,
                confidence=self._get_confidence(scenario.confidence),
                affected_services=affected_services,
                related_incidents=[],
                suggested_actions=scenario.suggested_actions,
                metadata={
                    "scenario": scenario.pattern,
                    "mock_engine": True,
                },
            )
        else:
            # No matching scenario, return default
            analysis = Analysis(
                root_cause=self.config.default_root_cause,
                confidence=self._get_confidence(0.5),
                affected_services=[service_name],
                related_incidents=[],
                suggested_actions=[
                    "Review application logs for error patterns",
                    "Check recent deployment changes",
                    "Monitor resource utilization",
                    "Consider escalating to on-call engineer",
                ],
                metadata={
                    "scenario": "default",
                    "mock_engine": True,
                },
            )

        self._last_analysis = analysis
        return analysis

    async def suggest_remediation(
        self,
        analysis: Analysis,
    ) -> RemediationSuggestion:
        """Suggest remediation based on analysis.

        Args:
            analysis: Previous analysis

        Returns:
            RemediationSuggestion based on matching scenario
        """
        await self._simulate_delay()

        # Find scenario based on root cause pattern
        scenario = None
        for s in self.config.scenarios:
            if re.search(s.pattern, analysis.root_cause, re.IGNORECASE):
                scenario = s
                break

        if scenario:
            # Replace placeholders in parameters
            params = scenario.remediation_params.copy()
            if analysis.affected_services:
                service = analysis.affected_services[0]
                for key, value in params.items():
                    if isinstance(value, str):
                        params[key] = value.replace("affected-service", service)

            return RemediationSuggestion(
                action_type=scenario.action_type,
                parameters=params,
                risk_level=scenario.risk_level,
                estimated_impact=scenario.estimated_impact,
                rollback_plan=scenario.rollback_plan,
                prerequisites=[
                    "Verify no other deployments in progress",
                    "Ensure monitoring dashboards are accessible",
                ],
                confidence=self._get_confidence(scenario.confidence * 0.9),
                reasoning=f"Based on identified root cause: {analysis.root_cause[:100]}",
            )
        else:
            # Default remediation
            return RemediationSuggestion(
                action_type=ActionType.MANUAL_INTERVENTION,
                parameters={"reason": "No automated remediation available"},
                risk_level=RiskLevel.HIGH,
                estimated_impact="Requires manual investigation and remediation",
                rollback_plan="N/A - manual intervention required",
                prerequisites=["Review analysis with on-call engineer"],
                confidence=0.5,
                reasoning="Unable to determine appropriate automated action",
            )

    async def explain_root_cause(
        self,
        incident: Dict[str, Any],
    ) -> str:
        """Generate a human-readable explanation.

        Args:
            incident: Incident data

        Returns:
            Human-readable explanation
        """
        await self._simulate_delay()

        service = self._extract_service_name(incident)
        title = incident.get("title", "Unknown incident")
        severity = incident.get("severity", "unknown")
        started_at = incident.get("started_at", "unknown time")

        # Use last analysis if available
        if self._last_analysis:
            root_cause = self._last_analysis.root_cause
            confidence = self._last_analysis.confidence
            affected = ", ".join(self._last_analysis.affected_services) or service
        else:
            root_cause = "Root cause analysis pending"
            confidence = 0.0
            affected = service

        explanation = f"""## Incident Summary

**Incident:** {title}
**Severity:** {severity}
**Started:** {started_at}
**Affected Services:** {affected}

## What Happened

{root_cause}

## Impact

Users may have experienced degraded performance or errors when accessing {service}.
Our monitoring systems detected the issue and automatically began investigation.

## Current Status

Our team is actively working on resolving this incident.
Analysis confidence: {confidence:.0%}

## Next Steps

1. Continue monitoring service health
2. Implement recommended remediation actions
3. Review changes to prevent recurrence

---
*This explanation was generated by AI analysis (Mock Engine - Development Mode)*
"""
        return explanation

    async def health_check(self) -> bool:
        """Check mock engine health (always returns True).

        Returns:
            Always True for mock engine
        """
        return True

    @property
    def call_count(self) -> int:
        """Get the number of API calls made."""
        return self._call_count

    def reset_call_count(self) -> None:
        """Reset the call counter."""
        self._call_count = 0
