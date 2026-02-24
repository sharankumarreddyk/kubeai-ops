"""Claude AI engine implementation using Anthropic API."""

import asyncio
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

from .base import (
    AIEngine,
    AIEngineError,
    Analysis,
    ActionType,
    InvalidResponseError,
    RateLimitError,
    RemediationSuggestion,
    RiskLevel,
    TokenLimitError,
)
from .prompts import (
    SYSTEM_CONTEXT,
    format_analysis_prompt,
    format_remediation_prompt,
    format_explanation_prompt,
    estimate_token_count,
)

try:
    import anthropic
    from anthropic import AsyncAnthropic, APIError, RateLimitError as AnthropicRateLimitError
    ANTHROPIC_AVAILABLE = True
except ImportError:
    ANTHROPIC_AVAILABLE = False
    anthropic = None
    AsyncAnthropic = None


@dataclass
class TokenUsage:
    """Track token usage for API calls."""

    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    timestamp: datetime = field(default_factory=datetime.utcnow)

    def add(self, input_tokens: int, output_tokens: int) -> None:
        """Add token usage from an API call."""
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens
        self.total_tokens = self.input_tokens + self.output_tokens


@dataclass
class ClaudeConfig:
    """Configuration for Claude AI engine."""

    api_key: Optional[str] = None
    model: str = "claude-sonnet-4-20250514"
    max_tokens: int = 4096
    temperature: float = 0.3
    max_retries: int = 3
    retry_delay: float = 1.0
    retry_multiplier: float = 2.0
    timeout: float = 60.0
    anonymization_enabled: bool = True

    # Token limits for different models
    MODEL_TOKEN_LIMITS: Dict[str, int] = field(default_factory=lambda: {
        "claude-sonnet-4-20250514": 200000,
        "claude-3-haiku-20240307": 200000,
        "claude-3-opus-20240229": 200000,
    })

    def get_token_limit(self) -> int:
        """Get the token limit for the configured model."""
        return self.MODEL_TOKEN_LIMITS.get(self.model, 100000)


class ClaudeAIEngine(AIEngine):
    """AI engine implementation using Anthropic's Claude API.

    This engine uses the Claude API to analyze incidents, suggest
    remediations, and explain root causes.
    """

    def __init__(
        self,
        config: Optional[ClaudeConfig] = None,
        api_key: Optional[str] = None,
    ) -> None:
        """Initialize the Claude AI engine.

        Args:
            config: Configuration for the engine
            api_key: Anthropic API key (overrides config if provided)

        Raises:
            AIEngineError: If anthropic library is not installed
        """
        if not ANTHROPIC_AVAILABLE:
            raise AIEngineError(
                "anthropic library is not installed. "
                "Install it with: pip install anthropic"
            )

        self.config = config or ClaudeConfig()
        if api_key:
            self.config.api_key = api_key

        if not self.config.api_key:
            import os
            self.config.api_key = os.environ.get("ANTHROPIC_API_KEY")

        if not self.config.api_key:
            raise AIEngineError(
                "Anthropic API key is required. "
                "Set ANTHROPIC_API_KEY environment variable or pass api_key parameter."
            )

        self._client: Optional[AsyncAnthropic] = None
        self._token_usage = TokenUsage()
        self._logger = self._get_logger()
        self._anonymizer = self._get_anonymizer() if self.config.anonymization_enabled else None

    def _get_logger(self) -> Any:
        """Get a logger instance."""
        try:
            from ..utils.logging import get_logger
            return get_logger(__name__)
        except ImportError:
            import logging
            return logging.getLogger(__name__)

    def _get_anonymizer(self) -> Any:
        """Get an anonymizer instance for data privacy."""
        try:
            from ..privacy import Anonymizer, get_default_privacy_config
            return Anonymizer(config=get_default_privacy_config(), logger=self._logger)
        except ImportError:
            self._logger.warning(
                "Privacy module not available, anonymization disabled"
            )
            return None

    @property
    def client(self) -> AsyncAnthropic:
        """Get or create the Anthropic client."""
        if self._client is None:
            self._client = AsyncAnthropic(
                api_key=self.config.api_key,
                timeout=self.config.timeout,
            )
        return self._client

    @property
    def token_usage(self) -> TokenUsage:
        """Get current token usage statistics."""
        return self._token_usage

    async def _call_api(
        self,
        prompt: str,
        system: str = SYSTEM_CONTEXT,
    ) -> Dict[str, Any]:
        """Make an API call to Claude with retry logic.

        Args:
            prompt: The user prompt
            system: The system prompt

        Returns:
            Dictionary with response text and usage information

        Raises:
            AIEngineError: If all retries fail
            RateLimitError: If rate limited and retries exhausted
            TokenLimitError: If prompt exceeds token limits
        """
        # Check token limits
        estimated_tokens = estimate_token_count(system + prompt)
        if estimated_tokens > self.config.get_token_limit() * 0.8:
            raise TokenLimitError(
                f"Estimated prompt tokens ({estimated_tokens}) exceeds safe limit. "
                "Consider reducing log or metric context."
            )

        last_error: Optional[Exception] = None
        retry_delay = self.config.retry_delay

        for attempt in range(self.config.max_retries):
            try:
                self._logger.debug(
                    "Calling Claude API",
                    model=self.config.model,
                    attempt=attempt + 1,
                    estimated_tokens=estimated_tokens,
                )

                response = await self.client.messages.create(
                    model=self.config.model,
                    max_tokens=self.config.max_tokens,
                    temperature=self.config.temperature,
                    system=system,
                    messages=[
                        {"role": "user", "content": prompt}
                    ],
                )

                # Track token usage
                if hasattr(response, "usage"):
                    self._token_usage.add(
                        response.usage.input_tokens,
                        response.usage.output_tokens,
                    )

                # Extract response text
                response_text = ""
                for block in response.content:
                    if hasattr(block, "text"):
                        response_text += block.text

                return {
                    "text": response_text,
                    "model": response.model,
                    "stop_reason": response.stop_reason,
                    "usage": {
                        "input_tokens": response.usage.input_tokens,
                        "output_tokens": response.usage.output_tokens,
                    } if hasattr(response, "usage") else None,
                }

            except AnthropicRateLimitError as e:
                last_error = e
                self._logger.warning(
                    "Rate limited by Claude API",
                    attempt=attempt + 1,
                    retry_delay=retry_delay,
                )

                if attempt < self.config.max_retries - 1:
                    await asyncio.sleep(retry_delay)
                    retry_delay *= self.config.retry_multiplier
                else:
                    raise RateLimitError(
                        f"Rate limited after {self.config.max_retries} attempts",
                        retry_after=retry_delay,
                    )

            except APIError as e:
                last_error = e
                self._logger.error(
                    "Claude API error",
                    error=str(e),
                    attempt=attempt + 1,
                )

                if attempt < self.config.max_retries - 1:
                    await asyncio.sleep(retry_delay)
                    retry_delay *= self.config.retry_multiplier
                else:
                    raise AIEngineError(
                        f"Claude API error after {self.config.max_retries} attempts: {e}",
                        cause=e,
                        retryable=True,
                    )

            except Exception as e:
                last_error = e
                self._logger.error(
                    "Unexpected error calling Claude API",
                    error=str(e),
                    attempt=attempt + 1,
                )
                raise AIEngineError(
                    f"Unexpected error: {e}",
                    cause=e,
                    retryable=False,
                )

        raise AIEngineError(
            f"Failed after {self.config.max_retries} attempts",
            cause=last_error,
            retryable=True,
        )

    def _parse_json_response(self, text: str) -> Dict[str, Any]:
        """Parse JSON from response text.

        Handles cases where JSON is embedded in markdown code blocks.

        Args:
            text: Response text potentially containing JSON

        Returns:
            Parsed JSON dictionary

        Raises:
            InvalidResponseError: If JSON cannot be parsed
        """
        # Try to find JSON in code blocks first
        json_patterns = [
            r"```json\s*([\s\S]*?)\s*```",
            r"```\s*([\s\S]*?)\s*```",
            r"\{[\s\S]*\}",
        ]

        for pattern in json_patterns:
            matches = re.findall(pattern, text)
            for match in matches:
                try:
                    # Clean up the match
                    json_str = match.strip()
                    if not json_str.startswith("{"):
                        # Find the first { and last }
                        start = json_str.find("{")
                        end = json_str.rfind("}") + 1
                        if start != -1 and end > start:
                            json_str = json_str[start:end]
                    return json.loads(json_str)
                except json.JSONDecodeError:
                    continue

        raise InvalidResponseError(
            f"Could not parse JSON from response: {text[:500]}..."
        )

    async def analyze_incident(
        self,
        incident: Dict[str, Any],
        logs: List[Dict[str, Any]],
        metrics: Dict[str, Any],
    ) -> Analysis:
        """Analyze an incident using Claude.

        Args:
            incident: Incident data including alert information
            logs: List of log entries related to the incident
            metrics: Metric data around the incident time window

        Returns:
            Analysis object containing root cause and recommendations
        """
        # Anonymize data before sending to AI
        anonymized_incident = incident
        anonymized_logs = logs
        anonymized_metrics = metrics

        if self._anonymizer is not None:
            anonymized_incident, anonymized_logs, anonymized_metrics, report = (
                self._anonymizer.anonymize_for_ai(
                    incident=incident,
                    logs=logs,
                    metrics=metrics,
                )
            )
            if report.total_anonymizations > 0:
                self._logger.info(
                    "Anonymized incident data before AI analysis",
                    incident_id=incident.get("id"),
                    anonymizations=report.total_anonymizations,
                    types_anonymized=list(report.anonymizations_by_type.keys()),
                )

        prompt = format_analysis_prompt(anonymized_incident, anonymized_logs, anonymized_metrics)

        self._logger.info(
            "Analyzing incident with Claude",
            incident_id=incident.get("id"),
            log_count=len(logs),
        )

        response = await self._call_api(prompt)
        response_data = self._parse_json_response(response["text"])

        # Map response to Analysis object
        return Analysis(
            root_cause=response_data.get("root_cause", "Unknown"),
            confidence=float(response_data.get("confidence", 0.5)),
            affected_services=response_data.get("affected_services", []),
            related_incidents=response_data.get("related_incidents", []),
            suggested_actions=response_data.get("suggested_actions", []),
            raw_response=response["text"],
            metadata={
                "model": response.get("model"),
                "reasoning": response_data.get("analysis_reasoning"),
                "additional_context": response_data.get("additional_context"),
                "token_usage": response.get("usage"),
            },
        )

    async def suggest_remediation(
        self,
        analysis: Analysis,
    ) -> RemediationSuggestion:
        """Suggest remediation actions based on analysis.

        Args:
            analysis: Previous analysis of the incident

        Returns:
            RemediationSuggestion with actionable steps
        """
        prompt = format_remediation_prompt(analysis)

        self._logger.info(
            "Generating remediation suggestion",
            root_cause=analysis.root_cause[:50],
        )

        response = await self._call_api(prompt)
        response_data = self._parse_json_response(response["text"])

        # Parse action type
        action_type_str = response_data.get("action_type", "MANUAL_INTERVENTION").upper()
        try:
            action_type = ActionType(action_type_str.lower())
        except ValueError:
            action_type = ActionType.MANUAL_INTERVENTION

        # Parse risk level
        risk_level_str = response_data.get("risk_level", "medium").lower()
        try:
            risk_level = RiskLevel(risk_level_str)
        except ValueError:
            risk_level = RiskLevel.MEDIUM

        return RemediationSuggestion(
            action_type=action_type,
            parameters=response_data.get("parameters", {}),
            risk_level=risk_level,
            estimated_impact=response_data.get("estimated_impact", "Unknown impact"),
            rollback_plan=response_data.get("rollback_plan", "No rollback plan provided"),
            prerequisites=response_data.get("prerequisites", []),
            confidence=float(response_data.get("confidence", 0.5)),
            reasoning=response_data.get("reasoning", ""),
        )

    async def explain_root_cause(
        self,
        incident: Dict[str, Any],
    ) -> str:
        """Generate a human-readable explanation of the root cause.

        Args:
            incident: Incident data to explain

        Returns:
            Human-readable explanation string
        """
        # Anonymize incident data before sending to AI
        anonymized_incident = incident
        if self._anonymizer is not None:
            anonymized_incident, report = self._anonymizer.anonymize(incident)
            if report.total_anonymizations > 0:
                self._logger.info(
                    "Anonymized incident data for explanation",
                    incident_id=incident.get("id"),
                    anonymizations=report.total_anonymizations,
                )

        # Check if we have analysis results in the incident
        analysis = None
        if "analysis" in anonymized_incident:
            analysis_data = anonymized_incident["analysis"]
            if isinstance(analysis_data, Analysis):
                analysis = analysis_data
            elif isinstance(analysis_data, dict):
                analysis = Analysis(
                    root_cause=analysis_data.get("root_cause", "Unknown"),
                    confidence=analysis_data.get("confidence", 0.5),
                    affected_services=analysis_data.get("affected_services", []),
                )

        prompt = format_explanation_prompt(anonymized_incident, analysis)

        self._logger.info(
            "Generating root cause explanation",
            incident_id=incident.get("id"),
        )

        response = await self._call_api(prompt)
        return response["text"].strip()

    async def health_check(self) -> bool:
        """Check if the Claude API is accessible.

        Returns:
            True if healthy, False otherwise
        """
        try:
            # Make a minimal API call to check connectivity
            response = await self.client.messages.create(
                model=self.config.model,
                max_tokens=10,
                messages=[
                    {"role": "user", "content": "Reply with 'ok'"}
                ],
            )
            return True
        except Exception as e:
            self._logger.error("Health check failed", error=str(e))
            return False

    async def close(self) -> None:
        """Close the client connection."""
        if self._client is not None:
            await self._client.close()
            self._client = None
