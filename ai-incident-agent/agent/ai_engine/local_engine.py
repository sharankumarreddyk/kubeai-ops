"""Generic local LLM engine supporting multiple backends.

This module provides a unified interface for working with various local
LLM inference backends including Ollama, llama.cpp server, vLLM,
Text Generation Inference (TGI), and LocalAI.
"""

import asyncio
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional, Protocol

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


class LocalLLMBackend(str, Enum):
    """Supported local LLM backends."""

    OLLAMA = "ollama"
    LLAMACPP = "llamacpp"
    VLLM = "vllm"
    TGI = "tgi"
    LOCALAI = "localai"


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
class LocalLLMConfig:
    """Configuration for local LLM engine.

    Attributes:
        backend: Backend type (ollama, llamacpp, vllm, tgi, localai)
        endpoint: Server URL
        model: Model name or path
        temperature: Sampling temperature
        max_tokens: Maximum tokens for response
        timeout: Request timeout in seconds
        max_retries: Maximum retry attempts
        retry_delay: Initial delay between retries
        retry_multiplier: Exponential backoff multiplier
        context_size: Context window size for generation
        stop_sequences: Stop sequences for generation
        anonymization_enabled: Whether to anonymize data
    """

    backend: LocalLLMBackend = LocalLLMBackend.OLLAMA
    endpoint: str = "http://localhost:11434"
    model: str = "llama3.2"
    temperature: float = 0.1
    max_tokens: int = 4096
    timeout: float = 120.0
    max_retries: int = 3
    retry_delay: float = 1.0
    retry_multiplier: float = 2.0
    context_size: int = 4096
    stop_sequences: List[str] = field(default_factory=list)
    anonymization_enabled: bool = True

    # Backend-specific defaults
    BACKEND_DEFAULTS: Dict[str, Dict[str, Any]] = field(default_factory=lambda: {
        "ollama": {
            "endpoint": "http://localhost:11434",
            "api_generate": "/api/generate",
            "api_chat": "/api/chat",
            "api_models": "/api/tags",
        },
        "llamacpp": {
            "endpoint": "http://localhost:8080",
            "api_generate": "/completion",
            "api_chat": "/v1/chat/completions",
            "api_models": "/v1/models",
        },
        "vllm": {
            "endpoint": "http://localhost:8000",
            "api_generate": "/generate",
            "api_chat": "/v1/chat/completions",
            "api_models": "/v1/models",
        },
        "tgi": {
            "endpoint": "http://localhost:8080",
            "api_generate": "/generate",
            "api_chat": "/v1/chat/completions",
            "api_models": "/v1/models",
        },
        "localai": {
            "endpoint": "http://localhost:8080",
            "api_generate": "/v1/completions",
            "api_chat": "/v1/chat/completions",
            "api_models": "/v1/models",
        },
    })


class BackendClient(Protocol):
    """Protocol for backend-specific client implementations."""

    async def generate(
        self,
        prompt: str,
        system: Optional[str] = None,
        **kwargs: Any,
    ) -> str:
        """Generate completion from prompt."""
        ...

    async def chat(
        self,
        messages: List[Dict[str, str]],
        **kwargs: Any,
    ) -> str:
        """Generate chat completion."""
        ...

    async def list_models(self) -> List[str]:
        """List available models."""
        ...

    async def health_check(self) -> bool:
        """Check backend health."""
        ...


class OllamaBackendClient:
    """Client for Ollama backend."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        endpoint: str,
        model: str,
        config: LocalLLMConfig,
        logger: Any,
    ) -> None:
        self.client = client
        self.endpoint = endpoint
        self.model = model
        self.config = config
        self._logger = logger

    async def generate(
        self,
        prompt: str,
        system: Optional[str] = None,
        **kwargs: Any,
    ) -> str:
        payload: Dict[str, Any] = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": self.config.temperature,
                "num_ctx": self.config.context_size,
            },
        }
        if system:
            payload["system"] = system
        if self.config.stop_sequences:
            payload["options"]["stop"] = self.config.stop_sequences

        response = await self.client.post(
            f"{self.endpoint}/api/generate",
            json=payload,
        )
        response.raise_for_status()
        return response.json().get("response", "")

    async def chat(
        self,
        messages: List[Dict[str, str]],
        **kwargs: Any,
    ) -> str:
        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": self.config.temperature,
                "num_ctx": self.config.context_size,
            },
        }

        response = await self.client.post(
            f"{self.endpoint}/api/chat",
            json=payload,
        )
        response.raise_for_status()
        return response.json().get("message", {}).get("content", "")

    async def list_models(self) -> List[str]:
        response = await self.client.get(f"{self.endpoint}/api/tags")
        response.raise_for_status()
        models = response.json().get("models", [])
        return [m.get("name", "") for m in models]

    async def health_check(self) -> bool:
        try:
            response = await self.client.get(
                f"{self.endpoint}/api/tags",
                timeout=10.0,
            )
            response.raise_for_status()
            return True
        except Exception:
            return False


class LlamaCppBackendClient:
    """Client for llama.cpp server backend."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        endpoint: str,
        model: str,
        config: LocalLLMConfig,
        logger: Any,
    ) -> None:
        self.client = client
        self.endpoint = endpoint
        self.model = model
        self.config = config
        self._logger = logger

    async def generate(
        self,
        prompt: str,
        system: Optional[str] = None,
        **kwargs: Any,
    ) -> str:
        full_prompt = prompt
        if system:
            full_prompt = f"{system}\n\n{prompt}"

        payload: Dict[str, Any] = {
            "prompt": full_prompt,
            "n_predict": self.config.max_tokens,
            "temperature": self.config.temperature,
            "n_ctx": self.config.context_size,
        }
        if self.config.stop_sequences:
            payload["stop"] = self.config.stop_sequences

        response = await self.client.post(
            f"{self.endpoint}/completion",
            json=payload,
        )
        response.raise_for_status()
        return response.json().get("content", "")

    async def chat(
        self,
        messages: List[Dict[str, str]],
        **kwargs: Any,
    ) -> str:
        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "max_tokens": self.config.max_tokens,
            "temperature": self.config.temperature,
        }
        if self.config.stop_sequences:
            payload["stop"] = self.config.stop_sequences

        response = await self.client.post(
            f"{self.endpoint}/v1/chat/completions",
            json=payload,
        )
        response.raise_for_status()
        result = response.json()
        if result.get("choices"):
            return result["choices"][0].get("message", {}).get("content", "")
        return ""

    async def list_models(self) -> List[str]:
        try:
            response = await self.client.get(f"{self.endpoint}/v1/models")
            response.raise_for_status()
            models = response.json().get("data", [])
            return [m.get("id", "") for m in models]
        except Exception:
            # llama.cpp server may not have models endpoint
            return [self.model] if self.model else []

    async def health_check(self) -> bool:
        try:
            response = await self.client.get(
                f"{self.endpoint}/health",
                timeout=10.0,
            )
            return response.status_code == 200
        except Exception:
            return False


class VLLMBackendClient:
    """Client for vLLM server backend."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        endpoint: str,
        model: str,
        config: LocalLLMConfig,
        logger: Any,
    ) -> None:
        self.client = client
        self.endpoint = endpoint
        self.model = model
        self.config = config
        self._logger = logger

    async def generate(
        self,
        prompt: str,
        system: Optional[str] = None,
        **kwargs: Any,
    ) -> str:
        full_prompt = prompt
        if system:
            full_prompt = f"{system}\n\n{prompt}"

        payload: Dict[str, Any] = {
            "prompt": full_prompt,
            "max_tokens": self.config.max_tokens,
            "temperature": self.config.temperature,
        }
        if self.config.stop_sequences:
            payload["stop"] = self.config.stop_sequences

        response = await self.client.post(
            f"{self.endpoint}/generate",
            json=payload,
        )
        response.raise_for_status()
        result = response.json()
        if isinstance(result, dict) and "text" in result:
            return result["text"][0] if isinstance(result["text"], list) else result["text"]
        return ""

    async def chat(
        self,
        messages: List[Dict[str, str]],
        **kwargs: Any,
    ) -> str:
        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "max_tokens": self.config.max_tokens,
            "temperature": self.config.temperature,
        }
        if self.config.stop_sequences:
            payload["stop"] = self.config.stop_sequences

        response = await self.client.post(
            f"{self.endpoint}/v1/chat/completions",
            json=payload,
        )
        response.raise_for_status()
        result = response.json()
        if result.get("choices"):
            return result["choices"][0].get("message", {}).get("content", "")
        return ""

    async def list_models(self) -> List[str]:
        response = await self.client.get(f"{self.endpoint}/v1/models")
        response.raise_for_status()
        models = response.json().get("data", [])
        return [m.get("id", "") for m in models]

    async def health_check(self) -> bool:
        try:
            response = await self.client.get(
                f"{self.endpoint}/health",
                timeout=10.0,
            )
            return response.status_code == 200
        except Exception:
            return False


class TGIBackendClient:
    """Client for Text Generation Inference (TGI) backend."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        endpoint: str,
        model: str,
        config: LocalLLMConfig,
        logger: Any,
    ) -> None:
        self.client = client
        self.endpoint = endpoint
        self.model = model
        self.config = config
        self._logger = logger

    async def generate(
        self,
        prompt: str,
        system: Optional[str] = None,
        **kwargs: Any,
    ) -> str:
        full_prompt = prompt
        if system:
            full_prompt = f"{system}\n\n{prompt}"

        payload: Dict[str, Any] = {
            "inputs": full_prompt,
            "parameters": {
                "max_new_tokens": self.config.max_tokens,
                "temperature": self.config.temperature,
                "return_full_text": False,
            },
        }
        if self.config.stop_sequences:
            payload["parameters"]["stop_sequences"] = self.config.stop_sequences

        response = await self.client.post(
            f"{self.endpoint}/generate",
            json=payload,
        )
        response.raise_for_status()
        result = response.json()
        return result.get("generated_text", "")

    async def chat(
        self,
        messages: List[Dict[str, str]],
        **kwargs: Any,
    ) -> str:
        # TGI uses OpenAI-compatible chat endpoint
        payload: Dict[str, Any] = {
            "model": self.model or "tgi",
            "messages": messages,
            "max_tokens": self.config.max_tokens,
            "temperature": self.config.temperature,
        }
        if self.config.stop_sequences:
            payload["stop"] = self.config.stop_sequences

        response = await self.client.post(
            f"{self.endpoint}/v1/chat/completions",
            json=payload,
        )
        response.raise_for_status()
        result = response.json()
        if result.get("choices"):
            return result["choices"][0].get("message", {}).get("content", "")
        return ""

    async def list_models(self) -> List[str]:
        try:
            response = await self.client.get(f"{self.endpoint}/v1/models")
            response.raise_for_status()
            models = response.json().get("data", [])
            return [m.get("id", "") for m in models]
        except Exception:
            return [self.model] if self.model else ["tgi"]

    async def health_check(self) -> bool:
        try:
            response = await self.client.get(
                f"{self.endpoint}/health",
                timeout=10.0,
            )
            return response.status_code == 200
        except Exception:
            return False


class LocalAIBackendClient:
    """Client for LocalAI backend."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        endpoint: str,
        model: str,
        config: LocalLLMConfig,
        logger: Any,
    ) -> None:
        self.client = client
        self.endpoint = endpoint
        self.model = model
        self.config = config
        self._logger = logger

    async def generate(
        self,
        prompt: str,
        system: Optional[str] = None,
        **kwargs: Any,
    ) -> str:
        full_prompt = prompt
        if system:
            full_prompt = f"{system}\n\n{prompt}"

        payload: Dict[str, Any] = {
            "model": self.model,
            "prompt": full_prompt,
            "max_tokens": self.config.max_tokens,
            "temperature": self.config.temperature,
        }
        if self.config.stop_sequences:
            payload["stop"] = self.config.stop_sequences

        response = await self.client.post(
            f"{self.endpoint}/v1/completions",
            json=payload,
        )
        response.raise_for_status()
        result = response.json()
        if result.get("choices"):
            return result["choices"][0].get("text", "")
        return ""

    async def chat(
        self,
        messages: List[Dict[str, str]],
        **kwargs: Any,
    ) -> str:
        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "max_tokens": self.config.max_tokens,
            "temperature": self.config.temperature,
        }
        if self.config.stop_sequences:
            payload["stop"] = self.config.stop_sequences

        response = await self.client.post(
            f"{self.endpoint}/v1/chat/completions",
            json=payload,
        )
        response.raise_for_status()
        result = response.json()
        if result.get("choices"):
            return result["choices"][0].get("message", {}).get("content", "")
        return ""

    async def list_models(self) -> List[str]:
        response = await self.client.get(f"{self.endpoint}/v1/models")
        response.raise_for_status()
        models = response.json().get("data", [])
        return [m.get("id", "") for m in models]

    async def health_check(self) -> bool:
        try:
            response = await self.client.get(
                f"{self.endpoint}/readyz",
                timeout=10.0,
            )
            return response.status_code == 200
        except Exception:
            try:
                # Fallback to models endpoint
                response = await self.client.get(
                    f"{self.endpoint}/v1/models",
                    timeout=10.0,
                )
                return response.status_code == 200
            except Exception:
                return False


class LocalLLMEngine(AIEngine):
    """Generic local LLM engine supporting multiple backends.

    This engine provides a unified interface for working with various
    local LLM inference backends. It supports:
    - Ollama
    - llama.cpp server
    - vLLM
    - Text Generation Inference (TGI)
    - LocalAI

    Example:
        >>> config = LocalLLMConfig(backend=LocalLLMBackend.OLLAMA, model="llama3.2")
        >>> engine = LocalLLMEngine(config)
        >>> await engine.initialize()
        >>> analysis = await engine.analyze_incident(incident, logs, metrics)

    Or using constructor parameters:
        >>> engine = LocalLLMEngine(
        ...     backend="ollama",
        ...     endpoint="http://localhost:11434",
        ...     model="llama3.2"
        ... )
    """

    BACKENDS = ["ollama", "llamacpp", "vllm", "tgi", "localai"]

    def __init__(
        self,
        config: Optional[LocalLLMConfig] = None,
        backend: Optional[str] = None,
        endpoint: Optional[str] = None,
        model: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize the local LLM engine.

        Args:
            config: Full configuration object (takes precedence)
            backend: Backend type if not using config
            endpoint: Server endpoint if not using config
            model: Model name if not using config
            **kwargs: Additional configuration options
        """
        if config is not None:
            self.config = config
        else:
            # Build config from individual parameters
            backend_enum = LocalLLMBackend.OLLAMA
            if backend:
                try:
                    backend_enum = LocalLLMBackend(backend.lower())
                except ValueError:
                    raise AIEngineError(
                        f"Unknown backend '{backend}'. Supported: {self.BACKENDS}"
                    )

            self.config = LocalLLMConfig(
                backend=backend_enum,
                endpoint=endpoint or LocalLLMConfig.BACKEND_DEFAULTS.get(
                    backend_enum.value, {}
                ).get("endpoint", "http://localhost:8080"),
                model=model or "llama3.2",
                **{k: v for k, v in kwargs.items() if hasattr(LocalLLMConfig, k)},
            )

        self.client = httpx.AsyncClient(timeout=self.config.timeout)
        self._backend_client: Optional[BackendClient] = None
        self._token_usage = TokenUsage()
        self._logger = self._get_logger()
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

    def _create_backend_client(self) -> BackendClient:
        """Create the appropriate backend client based on configuration."""
        client_classes = {
            LocalLLMBackend.OLLAMA: OllamaBackendClient,
            LocalLLMBackend.LLAMACPP: LlamaCppBackendClient,
            LocalLLMBackend.VLLM: VLLMBackendClient,
            LocalLLMBackend.TGI: TGIBackendClient,
            LocalLLMBackend.LOCALAI: LocalAIBackendClient,
        }

        client_class = client_classes.get(self.config.backend)
        if client_class is None:
            raise AIEngineError(f"Unknown backend: {self.config.backend}")

        return client_class(
            client=self.client,
            endpoint=self.config.endpoint,
            model=self.config.model,
            config=self.config,
            logger=self._logger,
        )

    @property
    def backend_client(self) -> BackendClient:
        """Get or create the backend client."""
        if self._backend_client is None:
            self._backend_client = self._create_backend_client()
        return self._backend_client

    @property
    def token_usage(self) -> TokenUsage:
        """Get current token usage statistics."""
        return self._token_usage

    async def initialize(self) -> None:
        """Initialize and verify backend connection.

        Raises:
            AIEngineError: If backend is not reachable
        """
        self._logger.info(
            "Initializing local LLM engine",
            backend=self.config.backend.value,
            endpoint=self.config.endpoint,
            model=self.config.model,
        )

        # Create backend client
        self._backend_client = self._create_backend_client()

        # Check health
        if not await self.backend_client.health_check():
            raise AIEngineError(
                f"Cannot connect to {self.config.backend.value} at {self.config.endpoint}. "
                "Ensure the server is running."
            )

        # List available models
        try:
            models = await self.backend_client.list_models()
            self._logger.info(
                "Available models",
                backend=self.config.backend.value,
                models=models,
            )
        except Exception as e:
            self._logger.warning(
                "Could not list models",
                error=str(e),
            )

        self._logger.info(
            "Local LLM engine initialized",
            backend=self.config.backend.value,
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
            "Analyzing incident with local LLM",
            incident_id=incident.get("id"),
            log_count=len(logs),
            backend=self.config.backend.value,
            model=self.config.model,
        )

        input_tokens = estimate_token_count(SYSTEM_CONTEXT + prompt)
        response_text = await self._call_with_retry(prompt, system=SYSTEM_CONTEXT)
        response_data = self._parse_json_response(response_text)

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
                "backend": self.config.backend.value,
                "reasoning": response_data.get("analysis_reasoning"),
                "additional_context": response_data.get("additional_context"),
                "estimated_token_usage": {
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                },
                "engine": "local",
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
            "Generating remediation suggestion with local LLM",
            root_cause=analysis.root_cause[:50] if analysis.root_cause else "Unknown",
            backend=self.config.backend.value,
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
            "Generating root cause explanation with local LLM",
            incident_id=incident.get("id"),
            backend=self.config.backend.value,
        )

        input_tokens = estimate_token_count(SYSTEM_CONTEXT + prompt)
        response_text = await self._call_with_retry(prompt, system=SYSTEM_CONTEXT)
        output_tokens = estimate_token_count(response_text)
        self._token_usage.add(input_tokens, output_tokens)

        return response_text.strip()

    async def health_check(self) -> bool:
        """Check if the backend is healthy and operational.

        Returns:
            True if healthy, False otherwise
        """
        try:
            return await self.backend_client.health_check()
        except Exception as e:
            self._logger.error(
                "Health check failed",
                backend=self.config.backend.value,
                error=str(e),
            )
            return False

    async def _call_with_retry(
        self,
        prompt: str,
        system: Optional[str] = None,
    ) -> str:
        """Call backend with retry logic for transient failures.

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
                return await self.backend_client.generate(prompt, system=system)

            except httpx.ConnectError as e:
                last_error = e
                self._logger.warning(
                    "Connection error, retrying",
                    backend=self.config.backend.value,
                    attempt=attempt + 1,
                    retry_delay=retry_delay,
                )

            except httpx.TimeoutException as e:
                last_error = e
                self._logger.warning(
                    "Timeout (model may be loading), retrying",
                    backend=self.config.backend.value,
                    attempt=attempt + 1,
                    retry_delay=retry_delay,
                )

            except httpx.HTTPStatusError as e:
                last_error = e
                if e.response.status_code >= 500:
                    self._logger.warning(
                        "Server error, retrying",
                        backend=self.config.backend.value,
                        status_code=e.response.status_code,
                        attempt=attempt + 1,
                    )
                else:
                    raise AIEngineError(
                        f"Backend API error: {e.response.status_code}",
                        cause=e,
                        retryable=False,
                    )

            except Exception as e:
                self._logger.error(
                    "Unexpected error",
                    backend=self.config.backend.value,
                    error=str(e),
                    error_type=type(e).__name__,
                )
                raise AIEngineError(
                    f"Unexpected error: {e}",
                    cause=e,
                    retryable=False,
                )

            if attempt < self.config.max_retries - 1:
                await asyncio.sleep(retry_delay)
                retry_delay *= self.config.retry_multiplier

        raise AIEngineError(
            f"Failed after {self.config.max_retries} attempts",
            cause=last_error,
            retryable=True,
        )

    def _parse_json_response(self, text: str) -> Dict[str, Any]:
        """Parse JSON from response text.

        Args:
            text: Response text potentially containing JSON

        Returns:
            Parsed JSON dictionary

        Raises:
            InvalidResponseError: If JSON cannot be parsed
        """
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
        self._logger.info(
            "Local LLM engine closed",
            backend=self.config.backend.value,
        )
