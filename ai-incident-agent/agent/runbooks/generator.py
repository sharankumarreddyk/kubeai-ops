"""AI-powered runbook generation from resolved incidents."""

import json
import re
import uuid
from pathlib import Path
from typing import Any, Optional, TYPE_CHECKING

import structlog

from .models import (
    Runbook,
    RunbookStatus,
    DetectionRule,
    DiagnosisStep,
    RemediationAction,
    Prevention,
    StepType,
)

if TYPE_CHECKING:
    from ..ai_engine.base import AIEngine
    from ..models.incident import Incident
    from .storage import RunbookStorage

logger = structlog.get_logger()


class RunbookGenerator:
    """Generates runbooks from resolved incidents using AI.

    This class analyzes resolved incidents along with their logs, metrics,
    and resolution steps to create reusable runbooks that can be applied
    to similar future incidents.
    """

    def __init__(
        self,
        ai_engine: "AIEngine",
        storage: "RunbookStorage",
        prompt_template_path: Optional[Path] = None,
    ):
        """Initialize the runbook generator.

        Args:
            ai_engine: AI engine for generating runbook content
            storage: Storage backend for runbooks
            prompt_template_path: Path to custom prompt template
        """
        self.ai_engine = ai_engine
        self.storage = storage
        self.prompt_template_path = prompt_template_path or (
            Path(__file__).parent / "templates" / "runbook_prompt.txt"
        )
        self._prompt_template: Optional[str] = None

    def _load_prompt_template(self) -> str:
        """Load the prompt template from file.

        Returns:
            Prompt template string
        """
        if self._prompt_template is None:
            if self.prompt_template_path.exists():
                self._prompt_template = self.prompt_template_path.read_text()
            else:
                # Fallback to default template
                self._prompt_template = self._get_default_prompt_template()
        return self._prompt_template

    def _get_default_prompt_template(self) -> str:
        """Get the default prompt template.

        Returns:
            Default prompt template string
        """
        return """You are an expert SRE analyzing a resolved incident to create a reusable runbook.

INCIDENT CONTEXT:
{context}

{similar_examples}

Your task is to generate a comprehensive runbook in JSON format that can be used to handle similar incidents in the future.

The runbook should include:

1. **detection** - Patterns to identify this type of incident:
   - alerts: List of alert patterns (name, severity, label patterns)
   - metrics: Metric conditions that indicate this issue
   - logs: Log patterns to watch for
   - services: Services this affects
   - keywords: Key terms in descriptions

2. **diagnosis** - Step-by-step investigation:
   - Each step should have: id, name, step_type, description
   - step_type can be: check, command, query, wait, notify, manual, decision
   - Include commands/queries where applicable
   - Define on_success and on_failure for branching

3. **remediation_automatic** - Safe automatic actions:
   - Each action needs: name, action_type, parameters, condition, cooldown_minutes, max_attempts
   - action_type examples: restart_pod, scale_deployment, rollback, clear_cache
   - Only include actions that are safe to automate
   - Set requires_approval=true for risky actions

4. **remediation_manual** - Steps requiring human intervention:
   - Each step should have: title, description, expected_outcome
   - Include when automatic remediation is not possible

5. **prevention** - How to prevent recurrence:
   - recommendations: Preventive measures
   - monitoring: Additional monitoring to add
   - alerts_to_add: New alert definitions
   - config_changes: Configuration improvements

IMPORTANT:
- Make detection patterns specific enough to avoid false positives
- Include real, executable commands and queries
- Add safety conditions for automatic remediation
- Include rollback procedures
- Consider edge cases and failure modes

Return ONLY valid JSON matching this schema:
{{
    "name": "string",
    "description": "string",
    "tags": ["string"],
    "services": ["string"],
    "confidence": 0.0-1.0,
    "detection": {{...}},
    "diagnosis": [{{...}}],
    "remediation_automatic": [{{...}}],
    "remediation_manual": [{{...}}],
    "prevention": {{...}}
}}"""

    async def generate_from_incident(
        self,
        incident: "Incident",
        resolution: dict[str, Any],
        logs: list[str],
        metrics: dict[str, Any],
    ) -> Runbook:
        """Generate a runbook from a resolved incident.

        Args:
            incident: The resolved incident
            resolution: Resolution details (steps taken, time to resolve, etc.)
            logs: Relevant log entries
            metrics: Relevant metrics data

        Returns:
            Generated Runbook instance
        """
        # Build context for AI
        context = self._build_context(incident, resolution, logs, metrics)

        # Find similar existing runbooks for reference
        similar = await self.storage.find_similar(incident)

        # Generate with AI
        prompt = self._build_prompt(context, similar)
        runbook_json = await self._generate_with_ai(prompt)

        # Parse and validate
        runbook = self._parse_runbook(runbook_json, incident)

        # Store
        await self.storage.save(runbook)

        logger.info(
            "Generated runbook from incident",
            incident_id=incident.id,
            runbook_id=runbook.id,
            runbook_name=runbook.name,
            confidence=runbook.confidence,
        )

        return runbook

    def _build_context(
        self,
        incident: "Incident",
        resolution: dict[str, Any],
        logs: list[str],
        metrics: dict[str, Any],
    ) -> dict[str, Any]:
        """Build context dictionary for AI.

        Args:
            incident: The resolved incident
            resolution: Resolution details
            logs: Relevant log entries
            metrics: Relevant metrics data

        Returns:
            Context dictionary
        """
        return {
            "incident": {
                "id": incident.id,
                "title": incident.title,
                "description": incident.description,
                "services": list(incident.affected_services),
                "namespaces": list(incident.affected_namespaces),
                "alerts": [
                    {
                        "name": a.name,
                        "severity": a.severity.value if hasattr(a.severity, 'value') else str(a.severity),
                        "labels": a.labels,
                        "annotations": getattr(a, 'annotations', {}),
                    }
                    for a in incident.alerts
                ],
                "priority": incident.priority.value if hasattr(incident.priority, 'value') else str(incident.priority),
                "root_cause": incident.root_cause,
                "remediation_action": incident.remediation_action,
                "log_findings": incident.log_findings,
                "duration_seconds": incident.get_duration_seconds() if hasattr(incident, 'get_duration_seconds') else 0,
            },
            "resolution": resolution,
            "logs_sample": logs[:50],  # Limit logs to avoid token limits
            "metrics_sample": {k: v for k, v in list(metrics.items())[:20]},
        }

    def _build_prompt(
        self,
        context: dict[str, Any],
        similar: list[Runbook],
    ) -> str:
        """Build the prompt for AI generation.

        Args:
            context: Incident context
            similar: Similar existing runbooks

        Returns:
            Complete prompt string
        """
        template = self._load_prompt_template()

        # Build similar examples section
        similar_examples = ""
        if similar:
            similar_examples = "\nSIMILAR EXISTING RUNBOOKS FOR REFERENCE:\n"
            for rb in similar[:3]:
                similar_examples += f"- {rb.name} (confidence: {rb.confidence:.2f}, success rate: {rb.success_rate:.2%})\n"
                similar_examples += f"  Description: {rb.description[:150]}...\n"
                similar_examples += f"  Tags: {', '.join(rb.tags)}\n\n"

        return template.format(
            context=json.dumps(context, indent=2, default=str),
            similar_examples=similar_examples,
        )

    async def _generate_with_ai(self, prompt: str) -> str:
        """Generate runbook JSON using AI.

        Args:
            prompt: The generation prompt

        Returns:
            Generated JSON string
        """
        # Use the AI engine's analyze_incident method with a custom prompt
        # We need to create a pseudo-incident dict for the interface
        pseudo_incident = {
            "id": "runbook-generation",
            "title": "Runbook Generation Request",
            "description": prompt,
        }

        try:
            analysis = await self.ai_engine.analyze_incident(
                incident=pseudo_incident,
                logs=[],
                metrics={},
            )

            # The raw_response should contain our JSON
            if analysis.raw_response:
                return analysis.raw_response

            # Fallback: construct JSON from analysis
            return json.dumps({
                "name": "Auto-generated Runbook",
                "description": analysis.root_cause,
                "tags": [],
                "services": analysis.affected_services,
                "confidence": analysis.confidence,
                "detection": {},
                "diagnosis": [],
                "remediation_automatic": [],
                "remediation_manual": [{"title": action, "description": action, "expected_outcome": "Issue resolved"} for action in analysis.suggested_actions],
                "prevention": {"recommendations": analysis.suggested_actions},
            })

        except Exception as e:
            logger.error("AI generation failed", error=str(e))
            raise

    def _parse_runbook(
        self,
        ai_response: str,
        incident: "Incident",
    ) -> Runbook:
        """Parse AI response into a Runbook.

        Args:
            ai_response: JSON string from AI
            incident: Source incident

        Returns:
            Validated Runbook instance
        """
        # Extract JSON from response (handle markdown code blocks)
        json_str = ai_response
        if "```json" in ai_response:
            match = re.search(r"```json\s*(.*?)\s*```", ai_response, re.DOTALL)
            if match:
                json_str = match.group(1)
        elif "```" in ai_response:
            match = re.search(r"```\s*(.*?)\s*```", ai_response, re.DOTALL)
            if match:
                json_str = match.group(1)

        try:
            data = json.loads(json_str)
        except json.JSONDecodeError as e:
            logger.error("Failed to parse AI response as JSON", error=str(e))
            # Create a minimal runbook
            data = {
                "name": f"Runbook for {incident.title}",
                "description": f"Auto-generated runbook from incident {incident.id}",
                "tags": [],
                "services": list(incident.affected_services),
                "confidence": 0.5,
            }

        # Generate unique ID
        runbook_id = f"rb-{uuid.uuid4().hex[:8]}"

        # Parse detection rules
        detection_data = data.get("detection", {})
        detection = DetectionRule(
            alerts=detection_data.get("alerts", []),
            metrics=detection_data.get("metrics", []),
            logs=detection_data.get("logs", []),
            services=detection_data.get("services", data.get("services", [])),
            keywords=detection_data.get("keywords", []),
        )

        # Parse diagnosis steps
        diagnosis = []
        for step_data in data.get("diagnosis", []):
            try:
                step_type = StepType(step_data.get("step_type", "check"))
            except ValueError:
                step_type = StepType.CHECK

            step = DiagnosisStep(
                id=step_data.get("id", f"step-{len(diagnosis)+1}"),
                name=step_data.get("name", f"Step {len(diagnosis)+1}"),
                step_type=step_type,
                description=step_data.get("description", ""),
                command=step_data.get("command"),
                query=step_data.get("query"),
                expected_result=step_data.get("expected_result"),
                on_success=step_data.get("on_success"),
                on_failure=step_data.get("on_failure"),
                timeout_seconds=step_data.get("timeout_seconds", 60),
            )
            diagnosis.append(step)

        # Parse automatic remediation actions
        remediation_automatic = []
        for action_data in data.get("remediation_automatic", []):
            action = RemediationAction(
                name=action_data.get("name", "Unknown Action"),
                action_type=action_data.get("action_type", "manual"),
                parameters=action_data.get("parameters", {}),
                condition=action_data.get("condition"),
                cooldown_minutes=action_data.get("cooldown_minutes", 5),
                max_attempts=action_data.get("max_attempts", 3),
                requires_approval=action_data.get("requires_approval", False),
            )
            remediation_automatic.append(action)

        # Parse prevention
        prevention_data = data.get("prevention", {})
        prevention = Prevention(
            recommendations=prevention_data.get("recommendations", []),
            monitoring=prevention_data.get("monitoring", []),
            alerts_to_add=prevention_data.get("alerts_to_add", []),
            config_changes=prevention_data.get("config_changes", []),
        )

        # Create the runbook
        runbook = Runbook(
            id=runbook_id,
            name=data.get("name", f"Runbook for {incident.title}"),
            description=data.get("description", ""),
            version="1.0.0",
            status=RunbookStatus.DRAFT,
            generated_from_incident=incident.id,
            created_by="ai-generator",
            tags=data.get("tags", []),
            services=data.get("services", list(incident.affected_services)),
            confidence=float(data.get("confidence", 0.7)),
            detection=detection,
            diagnosis=diagnosis,
            remediation_automatic=remediation_automatic,
            remediation_manual=data.get("remediation_manual", []),
            prevention=prevention,
        )

        return runbook

    async def improve_runbook(
        self,
        runbook: Runbook,
        feedback: dict[str, Any],
    ) -> Runbook:
        """Improve a runbook based on feedback.

        Args:
            runbook: The runbook to improve
            feedback: Feedback from usage (what worked, what didn't)

        Returns:
            Improved runbook
        """
        prompt = f"""Improve this existing runbook based on the provided feedback.

CURRENT RUNBOOK:
{runbook.to_yaml()}

FEEDBACK:
{json.dumps(feedback, indent=2)}

Generate an improved version that addresses the feedback while maintaining the overall structure.
Return ONLY valid JSON with the same schema as the original."""

        improved_json = await self._generate_with_ai(prompt)

        try:
            data = json.loads(improved_json)
        except json.JSONDecodeError:
            logger.warning("Failed to parse improved runbook, returning original")
            return runbook

        # Update runbook fields
        runbook.name = data.get("name", runbook.name)
        runbook.description = data.get("description", runbook.description)
        runbook.tags = data.get("tags", runbook.tags)
        runbook.confidence = min(runbook.confidence + 0.05, 1.0)  # Slight confidence boost

        # Increment version
        parts = runbook.version.split(".")
        parts[-1] = str(int(parts[-1]) + 1)
        runbook.version = ".".join(parts)

        # Save updated runbook
        await self.storage.save(runbook)

        logger.info(
            "Improved runbook",
            runbook_id=runbook.id,
            new_version=runbook.version,
        )

        return runbook

    async def generate_from_template(
        self,
        template_type: str,
        service: str,
        parameters: dict[str, Any],
    ) -> Runbook:
        """Generate a runbook from a predefined template.

        Args:
            template_type: Type of template (high_cpu, memory_leak, connection_timeout, etc.)
            service: Target service name
            parameters: Template-specific parameters

        Returns:
            Generated runbook
        """
        templates = {
            "high_cpu": self._high_cpu_template,
            "memory_leak": self._memory_leak_template,
            "connection_timeout": self._connection_timeout_template,
            "pod_crash_loop": self._pod_crash_loop_template,
            "disk_full": self._disk_full_template,
        }

        template_func = templates.get(template_type)
        if not template_func:
            raise ValueError(f"Unknown template type: {template_type}")

        runbook = template_func(service, parameters)
        await self.storage.save(runbook)

        return runbook

    def _high_cpu_template(self, service: str, params: dict) -> Runbook:
        """Generate a high CPU runbook template."""
        return Runbook(
            id=f"rb-{uuid.uuid4().hex[:8]}",
            name=f"High CPU Usage - {service}",
            description=f"Runbook for handling high CPU usage in {service}",
            tags=["cpu", "performance", "auto-generated"],
            services=[service],
            confidence=0.8,
            detection=DetectionRule(
                alerts=[{"name": "HighCPUUsage", "severity": "warning"}],
                metrics=[{"query": f"container_cpu_usage_seconds_total{{service=\"{service}\"}} > 0.8"}],
                keywords=["cpu", "high", "usage", "throttling"],
            ),
            diagnosis=[
                DiagnosisStep(
                    id="check-cpu",
                    name="Check current CPU usage",
                    step_type=StepType.QUERY,
                    description="Query current CPU metrics",
                    query=f"sum(rate(container_cpu_usage_seconds_total{{service=\"{service}\"}}[5m])) by (pod)",
                ),
                DiagnosisStep(
                    id="check-requests",
                    name="Check request rate",
                    step_type=StepType.QUERY,
                    description="Check if high traffic is causing CPU spike",
                    query=f"sum(rate(http_requests_total{{service=\"{service}\"}}[5m]))",
                ),
            ],
            remediation_automatic=[
                RemediationAction(
                    name="Scale up deployment",
                    action_type="scale_deployment",
                    parameters={"replicas_delta": 2},
                    condition="cpu_usage > 0.9",
                    cooldown_minutes=10,
                ),
            ],
            remediation_manual=[
                {"title": "Profile application", "description": "Run CPU profiler to identify hot paths", "expected_outcome": "Identify optimization opportunities"},
            ],
            prevention=Prevention(
                recommendations=["Implement CPU limits", "Add horizontal pod autoscaler"],
                monitoring=[f"Alert when {service} CPU > 70% for 5 minutes"],
            ),
        )

    def _memory_leak_template(self, service: str, params: dict) -> Runbook:
        """Generate a memory leak runbook template."""
        return Runbook(
            id=f"rb-{uuid.uuid4().hex[:8]}",
            name=f"Memory Leak - {service}",
            description=f"Runbook for handling memory leaks in {service}",
            tags=["memory", "leak", "performance", "auto-generated"],
            services=[service],
            confidence=0.75,
            detection=DetectionRule(
                alerts=[{"name": "HighMemoryUsage", "severity": "warning"}],
                metrics=[{"query": f"container_memory_working_set_bytes{{service=\"{service}\"}} > 1e9"}],
                keywords=["memory", "leak", "oom", "killed"],
            ),
            diagnosis=[
                DiagnosisStep(
                    id="check-memory-trend",
                    name="Check memory growth trend",
                    step_type=StepType.QUERY,
                    description="Check if memory is consistently growing",
                    query=f"rate(container_memory_working_set_bytes{{service=\"{service}\"}}[1h])",
                ),
            ],
            remediation_automatic=[
                RemediationAction(
                    name="Restart pod",
                    action_type="restart_pod",
                    parameters={},
                    condition="memory_usage > 0.95",
                    cooldown_minutes=30,
                    requires_approval=True,
                ),
            ],
            remediation_manual=[
                {"title": "Analyze heap dump", "description": "Generate and analyze heap dump", "expected_outcome": "Identify memory leak source"},
            ],
            prevention=Prevention(
                recommendations=["Set memory limits", "Implement graceful degradation"],
            ),
        )

    def _connection_timeout_template(self, service: str, params: dict) -> Runbook:
        """Generate a connection timeout runbook template."""
        return Runbook(
            id=f"rb-{uuid.uuid4().hex[:8]}",
            name=f"Connection Timeout - {service}",
            description=f"Runbook for handling connection timeouts in {service}",
            tags=["network", "timeout", "connectivity", "auto-generated"],
            services=[service],
            confidence=0.7,
            detection=DetectionRule(
                alerts=[{"name": "ServiceUnavailable", "severity": "critical"}],
                logs=["connection timeout", "connection refused", "no route to host"],
                keywords=["timeout", "connection", "network", "unreachable"],
            ),
            diagnosis=[
                DiagnosisStep(
                    id="check-pods",
                    name="Check pod status",
                    step_type=StepType.COMMAND,
                    description="Verify pods are running",
                    command=f"kubectl get pods -l app={service}",
                ),
                DiagnosisStep(
                    id="check-endpoints",
                    name="Check service endpoints",
                    step_type=StepType.COMMAND,
                    description="Verify endpoints are registered",
                    command=f"kubectl get endpoints {service}",
                ),
            ],
            remediation_automatic=[],
            remediation_manual=[
                {"title": "Check network policies", "description": "Verify network policies allow traffic", "expected_outcome": "Traffic allowed"},
            ],
            prevention=Prevention(
                recommendations=["Implement retry logic", "Add circuit breaker"],
            ),
        )

    def _pod_crash_loop_template(self, service: str, params: dict) -> Runbook:
        """Generate a pod crash loop runbook template."""
        return Runbook(
            id=f"rb-{uuid.uuid4().hex[:8]}",
            name=f"Pod CrashLoopBackOff - {service}",
            description=f"Runbook for handling pod crash loops in {service}",
            tags=["kubernetes", "crash", "pod", "auto-generated"],
            services=[service],
            confidence=0.85,
            detection=DetectionRule(
                alerts=[{"name": "PodCrashLoopBackOff", "severity": "critical"}],
                logs=["CrashLoopBackOff", "Error", "panic"],
                keywords=["crash", "loop", "backoff", "restart"],
            ),
            diagnosis=[
                DiagnosisStep(
                    id="check-logs",
                    name="Check pod logs",
                    step_type=StepType.COMMAND,
                    description="Get logs from crashing pod",
                    command=f"kubectl logs -l app={service} --previous --tail=100",
                ),
                DiagnosisStep(
                    id="describe-pod",
                    name="Describe pod",
                    step_type=StepType.COMMAND,
                    description="Get detailed pod status",
                    command=f"kubectl describe pods -l app={service}",
                ),
            ],
            remediation_automatic=[
                RemediationAction(
                    name="Rollback deployment",
                    action_type="rollback",
                    parameters={"revision": -1},
                    condition="restart_count > 5",
                    cooldown_minutes=15,
                    requires_approval=True,
                ),
            ],
            remediation_manual=[
                {"title": "Check recent changes", "description": "Review recent deployments and config changes", "expected_outcome": "Identify breaking change"},
            ],
            prevention=Prevention(
                recommendations=["Add readiness probes", "Implement canary deployments"],
            ),
        )

    def _disk_full_template(self, service: str, params: dict) -> Runbook:
        """Generate a disk full runbook template."""
        return Runbook(
            id=f"rb-{uuid.uuid4().hex[:8]}",
            name=f"Disk Full - {service}",
            description=f"Runbook for handling disk space issues in {service}",
            tags=["disk", "storage", "capacity", "auto-generated"],
            services=[service],
            confidence=0.9,
            detection=DetectionRule(
                alerts=[{"name": "DiskSpaceLow", "severity": "warning"}],
                metrics=[{"query": "node_filesystem_avail_bytes / node_filesystem_size_bytes < 0.1"}],
                keywords=["disk", "full", "space", "storage"],
            ),
            diagnosis=[
                DiagnosisStep(
                    id="check-disk-usage",
                    name="Check disk usage",
                    step_type=StepType.COMMAND,
                    description="Get disk usage details",
                    command="df -h",
                ),
                DiagnosisStep(
                    id="find-large-files",
                    name="Find large files",
                    step_type=StepType.COMMAND,
                    description="Identify large files consuming space",
                    command="du -sh /* 2>/dev/null | sort -rh | head -20",
                ),
            ],
            remediation_automatic=[
                RemediationAction(
                    name="Clean old logs",
                    action_type="cleanup",
                    parameters={"path": "/var/log", "older_than_days": 7},
                    condition="disk_usage > 0.9",
                    cooldown_minutes=60,
                ),
            ],
            remediation_manual=[
                {"title": "Expand storage", "description": "Increase disk size or add new volume", "expected_outcome": "More available space"},
            ],
            prevention=Prevention(
                recommendations=["Implement log rotation", "Set up disk usage alerts at 70%"],
            ),
        )
