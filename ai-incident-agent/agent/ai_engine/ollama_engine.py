"""Ollama local LLM engine for AI Incident Agent.

This module provides an AI engine implementation that uses locally-hosted
Ollama models for incident analysis. It works completely offline without
requiring any external API calls.
"""

import asyncio
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

import httpx
import structlog

from .base import (
    AIEngine,
    AIEngineError,
    Analysis,
    ActionType,
    InvalidResponseError,
    RemediationSuggestion,
    RiskLevel,
)
from .prompts import (
    SYSTEM_CONTEXT,
    format_analysis_prompt,
    format_remediation_prompt,
    format_explanation_prompt,
    estimate_token_count,
)

logger = structlog.get_logger()


@dataclass
class TokenUsage:
    """Track token usage estimates for local LLM calls."""

    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    timestamp: datetime = field(default_factory=datetime.utcnow)

    def add(self, input_tokens: int, output_tokens: int) -> None:
        """Add token usage from a call."""
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens
        self.total_tokens = self.input_tokens + self.output_tokens


@dataclass
class OllamaConfig:
    """Configuration for Ollama engine.

    Attributes:
        endpoint: Ollama server URL (default: http://localhost:11434)
        model: Model to use (default: llama3.2)
        context_window: Maximum context window size
        temperature: Sampling temperature (lower = more deterministic)
        timeout: Request timeout in seconds
        keep_alive: How long to keep model loaded in memory
        num_ctx: Context size for generation
        max_retries: Maximum retry attempts for transient failures
        retry_delay: Initial delay between retries
        retry_multiplier: Exponential backoff multiplier
        auto_pull: Automatically pull model if not available
        anonymization_enabled: Whether to anonymize data before sending to LLM
    """

    endpoint: str = "http://localhost:11434"
    model: str = "llama3.2"
    context_window: int = 8192
    temperature: float = 0.1
    timeout: float = 120.0
    keep_alive: str = "5m"
    num_ctx: int = 4096
    max_retries: int = 3
    retry_delay: float = 1.0
    retry_multiplier: float = 2.0
    auto_pull: bool = True
    anonymization_enabled: bool = True


class OllamaEngine(AIEngine):
    """AI Engine using local Ollama instance.

    This engine connects to a locally running Ollama server to perform
    incident analysis using open-source LLMs. It supports:
    - Automatic model pulling if not available
    - Retry logic with exponential backoff
    - Token usage estimation
    - Model health checking
    - Data anonymization before sending to LLM

    Example:
        >>> config = OllamaConfig(model="llama3.2", endpoint="http://localhost:11434")
        >>> engine = OllamaEngine(config)
        >>> await engine.initialize()
        >>> analysis = await engine.analyze_incident(incident, logs, metrics)
    """

    def __init__(self, config: Optional[OllamaConfig] = None) -> None:
        """Initialize the Ollama engine.

        Args:
            config: Configuration for the engine. Uses defaults if not provided.
        """
        self.config = config or OllamaConfig()
        self.client = httpx.AsyncClient(timeout=self.config.timeout)
        self._available_models: List[str] = []
        self._token_usage = TokenUsage()
        self._logger = self._get_logger()
        self._model_loaded = False
        self._anonymizer = self._get_anonymizer() if self.config.anonymization_enabled else None

    def _get_logger(self) -> Any:
        """Get a logger instance."""
        try:
            from ..utils.logging import get_logger
            return get_logger(__name__)
        except ImportError:
            return structlog.get_logger(__name__)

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
    def token_usage(self) -> TokenUsage:
        """Get current token usage statistics."""
        return self._token_usage

    async def initialize(self) -> None:
        """Initialize and verify Ollama connection.

        Checks that Ollama is running, lists available models, and
        optionally pulls the configured model if not available.

        Raises:
            AIEngineError: If Ollama is not reachable or model cannot be loaded
        """
        self._logger.info(
            "Initializing Ollama engine",
            endpoint=self.config.endpoint,
            model=self.config.model,
        )

        # Check if Ollama is running
        try:
            response = await self.client.get(f"{self.config.endpoint}/api/version")
            response.raise_for_status()
            version_info = response.json()
            self._logger.info(
                "Connected to Ollama",
                version=version_info.get("version", "unknown"),
            )
        except httpx.ConnectError as e:
            raise AIEngineError(
                f"Cannot connect to Ollama at {self.config.endpoint}. "
                "Ensure Ollama is running with: ollama serve",
                cause=e,
                retryable=True,
            )
        except Exception as e:
            raise AIEngineError(
                f"Failed to connect to Ollama: {e}",
                cause=e,
                retryable=True,
            )

        # List available models
        self._available_models = await self.list_models()
        self._logger.info(
            "Available Ollama models",
            models=self._available_models,
        )

        # Check if configured model is available
        model_available = any(
            self.config.model in m or m.startswith(self.config.model.split(":")[0])
            for m in self._available_models
        )

        if not model_available:
            if self.config.auto_pull:
                self._logger.info(
                    "Model not found, pulling from registry",
                    model=self.config.model,
                )
                await self.pull_model(self.config.model)
            else:
                raise AIEngineError(
                    f"Model '{self.config.model}' not available. "
                    f"Available models: {self._available_models}. "
                    "Pull with: ollama pull " + self.config.model
                )

        # Warm up the model by loading it
        self._logger.info("Loading model into memory", model=self.config.model)
        try:
            await self._generate("Hello", system="Reply briefly.")
            self._model_loaded = True
            self._logger.info("Model loaded successfully", model=self.config.model)
        except Exception as e:
            self._logger.warning(
                "Failed to preload model, will load on first use",
                error=str(e),
            )

    async def analyze_incident(
        self,
        incident: Dict[str, Any],
        logs: List[Dict[str, Any]],
        metrics: Dict[str, Any],
    ) -> Analysis:
        """Analyze incident using local LLM.

        Args:
            incident: Incident data including alert information
            logs: List of log entries related to the incident
            metrics: Metric data around the incident time window

        Returns:
            Analysis object containing root cause and recommendations

        Raises:
            AIEngineError: If analysis fails
        """
        # Anonymize data before sending to LLM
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
                    "Anonymized incident data before local LLM analysis",
                    incident_id=incident.get("id"),
                    anonymizations=report.total_anonymizations,
                    types_anonymized=list(report.anonymizations_by_type.keys()),
                )

        prompt = format_analysis_prompt(anonymized_incident, anonymized_logs, anonymized_metrics)

        self._logger.info(
            "Analyzing incident with Ollama",
            incident_id=incident.get("id"),
            log_count=len(logs),
            model=self.config.model,
        )

        # Estimate input tokens
        input_tokens = estimate_token_count(SYSTEM_CONTEXT + prompt)
        self._logger.debug(
            "Estimated input tokens",
            tokens=input_tokens,
            context_limit=self.config.num_ctx,
        )

        response_text = await self._call_with_retry(prompt, system=SYSTEM_CONTEXT)
        response_data = self._parse_json_response(response_text)

        # Estimate output tokens
        output_tokens = estimate_token_count(response_text)
        self._token_usage.add(input_tokens, output_tokens)

        self._logger.info(
            "Incident analysis complete",
            incident_id=incident.get("id"),
            estimated_tokens=input_tokens + output_tokens,
        )

        return Analysis(
            root_cause=response_data.get("root_cause", "Unknown"),
            confidence=float(response_data.get("confidence", 0.5)),
            affected_services=response_data.get("affected_services", []),
            related_incidents=response_data.get("related_incidents", []),
            suggested_actions=response_data.get("suggested_actions", []),
            raw_response=response_text,
            metadata={
                "model": self.config.model,
                "reasoning": response_data.get("analysis_reasoning"),
                "additional_context": response_data.get("additional_context"),
                "estimated_token_usage": {
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                },
                "engine": "ollama",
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

        Raises:
            AIEngineError: If suggestion generation fails
        """
        prompt = format_remediation_prompt(analysis)

        self._logger.info(
            "Generating remediation suggestion with Ollama",
            root_cause=analysis.root_cause[:50] if analysis.root_cause else "Unknown",
            model=self.config.model,
        )

        input_tokens = estimate_token_count(SYSTEM_CONTEXT + prompt)
        response_text = await self._call_with_retry(prompt, system=SYSTEM_CONTEXT)
        response_data = self._parse_json_response(response_text)

        output_tokens = estimate_token_count(response_text)
        self._token_usage.add(input_tokens, output_tokens)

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
        """Generate human-readable explanation of the root cause.

        Args:
            incident: Incident data to explain

        Returns:
            Human-readable explanation string

        Raises:
            AIEngineError: If explanation generation fails
        """
        # Anonymize incident data before sending to LLM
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
            "Generating root cause explanation with Ollama",
            incident_id=incident.get("id"),
            model=self.config.model,
        )

        input_tokens = estimate_token_count(SYSTEM_CONTEXT + prompt)
        response_text = await self._call_with_retry(prompt, system=SYSTEM_CONTEXT)
        output_tokens = estimate_token_count(response_text)
        self._token_usage.add(input_tokens, output_tokens)

        return response_text.strip()

    async def health_check(self) -> bool:
        """Check if Ollama is running and model is available.

        Returns:
            True if healthy, False otherwise
        """
        try:
            # Check Ollama server
            response = await self.client.get(
                f"{self.config.endpoint}/api/tags",
                timeout=10.0,
            )
            response.raise_for_status()

            # Check if our model is available
            models = response.json().get("models", [])
            model_names = [m.get("name", "") for m in models]

            model_available = any(
                self.config.model in m or m.startswith(self.config.model.split(":")[0])
                for m in model_names
            )

            if not model_available:
                self._logger.warning(
                    "Model not available for health check",
                    model=self.config.model,
                    available=model_names,
                )
                return False

            return True

        except Exception as e:
            self._logger.error(
                "Ollama health check failed",
                error=str(e),
            )
            return False

    async def _call_with_retry(
        self,
        prompt: str,
        system: Optional[str] = None,
    ) -> str:
        """Call Ollama with retry logic for transient failures.

        Args:
            prompt: The user prompt
            system: Optional system prompt

        Returns:
            Response text from the model

        Raises:
            AIEngineError: If all retries fail
        """
        last_error: Optional[Exception] = None
        retry_delay = self.config.retry_delay

        for attempt in range(self.config.max_retries):
            try:
                return await self._generate(prompt, system=system)

            except httpx.ConnectError as e:
                last_error = e
                self._logger.warning(
                    "Connection error to Ollama, retrying",
                    attempt=attempt + 1,
                    max_retries=self.config.max_retries,
                    retry_delay=retry_delay,
                )

                if attempt < self.config.max_retries - 1:
                    await asyncio.sleep(retry_delay)
                    retry_delay *= self.config.retry_multiplier

            except httpx.TimeoutException as e:
                last_error = e
                self._logger.warning(
                    "Timeout from Ollama (model may be loading), retrying",
                    attempt=attempt + 1,
                    max_retries=self.config.max_retries,
                    retry_delay=retry_delay,
                )

                if attempt < self.config.max_retries - 1:
                    await asyncio.sleep(retry_delay)
                    retry_delay *= self.config.retry_multiplier

            except httpx.HTTPStatusError as e:
                last_error = e
                if e.response.status_code >= 500:
                    self._logger.warning(
                        "Ollama server error, retrying",
                        status_code=e.response.status_code,
                        attempt=attempt + 1,
                    )
                    if attempt < self.config.max_retries - 1:
                        await asyncio.sleep(retry_delay)
                        retry_delay *= self.config.retry_multiplier
                else:
                    raise AIEngineError(
                        f"Ollama API error: {e.response.status_code}",
                        cause=e,
                        retryable=False,
                    )

            except Exception as e:
                self._logger.error(
                    "Unexpected error calling Ollama",
                    error=str(e),
                    error_type=type(e).__name__,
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

    async def _generate(self, prompt: str, system: Optional[str] = None) -> str:
        """Call Ollama generate API.

        Args:
            prompt: The prompt to send
            system: Optional system prompt

        Returns:
            Response text from the model

        Raises:
            httpx exceptions on failure
        """
        payload: Dict[str, Any] = {
            "model": self.config.model,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": self.config.temperature,
                "num_ctx": self.config.num_ctx,
            },
            "keep_alive": self.config.keep_alive,
        }
        if system:
            payload["system"] = system

        self._logger.debug(
            "Calling Ollama generate API",
            model=self.config.model,
            prompt_length=len(prompt),
        )

        response = await self.client.post(
            f"{self.config.endpoint}/api/generate",
            json=payload,
        )
        response.raise_for_status()

        result = response.json()
        response_text = result.get("response", "")

        # Log timing info if available
        if "total_duration" in result:
            duration_ms = result["total_duration"] / 1_000_000  # Convert ns to ms
            self._logger.debug(
                "Ollama generation complete",
                duration_ms=duration_ms,
                eval_count=result.get("eval_count", 0),
            )

        return response_text

    async def _chat(self, messages: List[Dict[str, str]]) -> str:
        """Call Ollama chat API.

        Args:
            messages: List of message dicts with 'role' and 'content'

        Returns:
            Response text from the model

        Raises:
            httpx exceptions on failure
        """
        payload: Dict[str, Any] = {
            "model": self.config.model,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": self.config.temperature,
                "num_ctx": self.config.num_ctx,
            },
            "keep_alive": self.config.keep_alive,
        }

        self._logger.debug(
            "Calling Ollama chat API",
            model=self.config.model,
            message_count=len(messages),
        )

        response = await self.client.post(
            f"{self.config.endpoint}/api/chat",
            json=payload,
        )
        response.raise_for_status()

        result = response.json()
        return result.get("message", {}).get("content", "")

    async def list_models(self) -> List[str]:
        """List available models in Ollama.

        Returns:
            List of model names

        Raises:
            httpx exceptions on failure
        """
        response = await self.client.get(f"{self.config.endpoint}/api/tags")
        response.raise_for_status()
        models = response.json().get("models", [])
        return [m.get("name", "") for m in models]

    async def pull_model(self, model: str) -> None:
        """Pull a model from Ollama registry.

        This operation may take a long time depending on model size.

        Args:
            model: Model name to pull (e.g., "llama3.2", "mistral")

        Raises:
            AIEngineError: If pull fails
        """
        self._logger.info("Pulling Ollama model", model=model)

        try:
            # Use a longer timeout for model pulls
            async with httpx.AsyncClient(timeout=600.0) as client:
                response = await client.post(
                    f"{self.config.endpoint}/api/pull",
                    json={"name": model, "stream": False},
                )
                response.raise_for_status()

            self._logger.info("Model pulled successfully", model=model)
            # Refresh available models list
            self._available_models = await self.list_models()

        except Exception as e:
            raise AIEngineError(
                f"Failed to pull model '{model}': {e}",
                cause=e,
                retryable=True,
            )

    def _parse_json_response(self, text: str) -> Dict[str, Any]:
        """Parse JSON from response text.

        Handles cases where JSON is embedded in markdown code blocks
        or has extra text around it.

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
                    json_str = match.strip()
                    if not json_str.startswith("{"):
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

    async def close(self) -> None:
        """Close HTTP client and cleanup resources."""
        await self.client.aclose()
        self._logger.info("Ollama engine closed")
