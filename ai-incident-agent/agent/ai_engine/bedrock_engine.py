"""AWS Bedrock AI engine for AI Incident Agent."""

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
    import boto3
    from botocore.exceptions import (
        ClientError,
        BotoCoreError,
        NoCredentialsError,
        PartialCredentialsError,
    )
    BOTO3_AVAILABLE = True
except ImportError:
    BOTO3_AVAILABLE = False
    boto3 = None
    ClientError = Exception
    BotoCoreError = Exception
    NoCredentialsError = Exception
    PartialCredentialsError = Exception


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
class BedrockConfig:
    """Configuration for AWS Bedrock."""

    region: str = "us-east-1"
    model_id: str = "anthropic.claude-3-sonnet-20240229-v1:0"
    max_tokens: int = 4096
    temperature: float = 0.1
    # Authentication
    profile_name: Optional[str] = None  # AWS profile
    role_arn: Optional[str] = None  # IAM role to assume
    access_key_id: Optional[str] = None  # Static credentials (prefer IAM roles)
    secret_access_key: Optional[str] = None  # Static credentials (prefer IAM roles)
    # Retry settings
    max_retries: int = 3
    retry_delay: float = 1.0
    retry_multiplier: float = 2.0
    timeout: float = 60.0
    # Anonymization
    anonymization_enabled: bool = True

    # Token limits for different models
    MODEL_TOKEN_LIMITS: Dict[str, int] = field(default_factory=lambda: {
        "anthropic.claude-3-opus-20240229-v1:0": 200000,
        "anthropic.claude-3-sonnet-20240229-v1:0": 200000,
        "anthropic.claude-3-haiku-20240307-v1:0": 200000,
        "anthropic.claude-v2:1": 100000,
        "amazon.titan-text-express-v1": 8000,
        "amazon.titan-text-lite-v1": 4000,
        "meta.llama3-70b-instruct-v1:0": 8000,
        "meta.llama3-8b-instruct-v1:0": 8000,
    })

    def get_token_limit(self) -> int:
        """Get the token limit for the configured model."""
        return self.MODEL_TOKEN_LIMITS.get(self.model_id, 4096)


class BedrockEngine(AIEngine):
    """AI Engine using AWS Bedrock.

    This engine supports multiple model providers available on Bedrock:
    - Anthropic Claude models (Claude 3 Opus, Sonnet, Haiku, and Claude v2)
    - Amazon Titan models
    - Meta Llama models

    Authentication methods supported:
    - IAM roles (recommended for EKS with IRSA)
    - AWS profiles
    - Assumed roles
    - Static credentials (least preferred)
    """

    SUPPORTED_MODELS = {
        # Claude models
        "anthropic.claude-3-opus-20240229-v1:0": {"max_tokens": 4096, "provider": "anthropic"},
        "anthropic.claude-3-sonnet-20240229-v1:0": {"max_tokens": 4096, "provider": "anthropic"},
        "anthropic.claude-3-haiku-20240307-v1:0": {"max_tokens": 4096, "provider": "anthropic"},
        "anthropic.claude-v2:1": {"max_tokens": 4096, "provider": "anthropic"},
        # Amazon Titan
        "amazon.titan-text-express-v1": {"max_tokens": 8192, "provider": "amazon"},
        "amazon.titan-text-lite-v1": {"max_tokens": 4096, "provider": "amazon"},
        # Llama
        "meta.llama3-70b-instruct-v1:0": {"max_tokens": 2048, "provider": "meta"},
        "meta.llama3-8b-instruct-v1:0": {"max_tokens": 2048, "provider": "meta"},
    }

    def __init__(self, config: Optional[BedrockConfig] = None) -> None:
        """Initialize the Bedrock AI engine.

        Args:
            config: Configuration for the engine

        Raises:
            AIEngineError: If boto3 library is not installed
        """
        if not BOTO3_AVAILABLE:
            raise AIEngineError(
                "boto3 library is not installed. "
                "Install it with: pip install boto3"
            )

        self.config = config or BedrockConfig()
        self._runtime_client = None
        self._session = None
        self._token_usage = TokenUsage()
        self._logger = self._get_logger()
        self._anonymizer = self._get_anonymizer() if self.config.anonymization_enabled else None
        self._initialized = False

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

    async def initialize(self) -> None:
        """Initialize Bedrock client with boto3.

        This method sets up the AWS session and Bedrock Runtime client.
        It supports multiple authentication methods:
        1. IAM roles (automatic in EKS with IRSA)
        2. AWS profiles
        3. Assumed roles
        4. Static credentials
        """
        if self._initialized:
            return

        try:
            session_kwargs = {}

            # Use profile if specified
            if self.config.profile_name:
                session_kwargs["profile_name"] = self.config.profile_name
                self._logger.info(
                    "Using AWS profile for authentication",
                    profile=self.config.profile_name,
                )

            # Use static credentials if provided (not recommended)
            if self.config.access_key_id and self.config.secret_access_key:
                session_kwargs["aws_access_key_id"] = self.config.access_key_id
                session_kwargs["aws_secret_access_key"] = self.config.secret_access_key
                self._logger.warning(
                    "Using static credentials for Bedrock. "
                    "Consider using IAM roles for better security."
                )

            self._session = boto3.Session(**session_kwargs)

            # Assume role if specified
            if self.config.role_arn:
                self._logger.info(
                    "Assuming IAM role for Bedrock access",
                    role_arn=self.config.role_arn,
                )
                sts = self._session.client("sts", region_name=self.config.region)
                assumed = sts.assume_role(
                    RoleArn=self.config.role_arn,
                    RoleSessionName="ai-incident-agent-bedrock",
                    DurationSeconds=3600,  # 1 hour
                )
                credentials = assumed["Credentials"]
                self._runtime_client = boto3.client(
                    "bedrock-runtime",
                    region_name=self.config.region,
                    aws_access_key_id=credentials["AccessKeyId"],
                    aws_secret_access_key=credentials["SecretAccessKey"],
                    aws_session_token=credentials["SessionToken"],
                )
            else:
                # Use session credentials directly (IAM role, profile, or static)
                self._runtime_client = self._session.client(
                    "bedrock-runtime",
                    region_name=self.config.region,
                )

            self._initialized = True
            self._logger.info(
                "Bedrock client initialized",
                region=self.config.region,
                model_id=self.config.model_id,
            )

        except NoCredentialsError as e:
            raise AIEngineError(
                "No AWS credentials found. Configure credentials via IAM role, "
                "AWS profile, or environment variables.",
                cause=e,
            )
        except PartialCredentialsError as e:
            raise AIEngineError(
                "Incomplete AWS credentials. Both access key and secret key are required.",
                cause=e,
            )
        except ClientError as e:
            error_code = e.response.get("Error", {}).get("Code", "Unknown")
            raise AIEngineError(
                f"Failed to initialize Bedrock client: {error_code} - {str(e)}",
                cause=e,
            )
        except Exception as e:
            raise AIEngineError(
                f"Unexpected error initializing Bedrock: {str(e)}",
                cause=e,
            )

    @property
    def runtime_client(self) -> Any:
        """Get the Bedrock Runtime client, initializing if needed."""
        if self._runtime_client is None:
            # Synchronous initialization fallback
            loop = asyncio.get_event_loop()
            if loop.is_running():
                raise AIEngineError(
                    "Bedrock client not initialized. Call initialize() first."
                )
            loop.run_until_complete(self.initialize())
        return self._runtime_client

    @property
    def token_usage(self) -> TokenUsage:
        """Get current token usage statistics."""
        return self._token_usage

    async def _call_api(
        self,
        prompt: str,
        system: str = SYSTEM_CONTEXT,
    ) -> Dict[str, Any]:
        """Make an API call to Bedrock with retry logic.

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
        await self.initialize()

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
                    "Calling Bedrock API",
                    model_id=self.config.model_id,
                    attempt=attempt + 1,
                    estimated_tokens=estimated_tokens,
                )

                response_text = await self._invoke_model(prompt, system)

                return {
                    "text": response_text,
                    "model": self.config.model_id,
                    "stop_reason": "end_turn",
                    "usage": None,  # Bedrock doesn't always return usage info
                }

            except ClientError as e:
                error_code = e.response.get("Error", {}).get("Code", "Unknown")
                last_error = e

                # Handle throttling/rate limiting
                if error_code in ("ThrottlingException", "TooManyRequestsException"):
                    self._logger.warning(
                        "Rate limited by Bedrock",
                        error_code=error_code,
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

                # Handle validation errors
                elif error_code == "ValidationException":
                    self._logger.error(
                        "Bedrock validation error",
                        error=str(e),
                    )
                    raise AIEngineError(
                        f"Invalid request to Bedrock: {str(e)}",
                        cause=e,
                        retryable=False,
                    )

                # Handle access denied
                elif error_code == "AccessDeniedException":
                    self._logger.error(
                        "Access denied to Bedrock model",
                        model_id=self.config.model_id,
                        error=str(e),
                    )
                    raise AIEngineError(
                        f"Access denied to model {self.config.model_id}. "
                        "Ensure you have requested model access in the AWS console.",
                        cause=e,
                        retryable=False,
                    )

                # Handle model not found
                elif error_code == "ResourceNotFoundException":
                    raise AIEngineError(
                        f"Model {self.config.model_id} not found in region {self.config.region}.",
                        cause=e,
                        retryable=False,
                    )

                # Retry other errors
                else:
                    self._logger.error(
                        "Bedrock API error",
                        error_code=error_code,
                        error=str(e),
                        attempt=attempt + 1,
                    )
                    if attempt < self.config.max_retries - 1:
                        await asyncio.sleep(retry_delay)
                        retry_delay *= self.config.retry_multiplier
                    else:
                        raise AIEngineError(
                            f"Bedrock API error after {self.config.max_retries} attempts: {e}",
                            cause=e,
                            retryable=True,
                        )

            except BotoCoreError as e:
                last_error = e
                self._logger.error(
                    "Boto core error",
                    error=str(e),
                    attempt=attempt + 1,
                )
                if attempt < self.config.max_retries - 1:
                    await asyncio.sleep(retry_delay)
                    retry_delay *= self.config.retry_multiplier
                else:
                    raise AIEngineError(
                        f"Bedrock connection error after {self.config.max_retries} attempts: {e}",
                        cause=e,
                        retryable=True,
                    )

            except Exception as e:
                self._logger.error(
                    "Unexpected error calling Bedrock",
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

    async def _invoke_model(self, prompt: str, system: Optional[str] = None) -> str:
        """Invoke Bedrock model based on provider.

        Args:
            prompt: The user prompt
            system: The system prompt

        Returns:
            Response text from the model
        """
        model_info = self.SUPPORTED_MODELS.get(self.config.model_id, {})
        provider = model_info.get("provider", "anthropic")

        if provider == "anthropic":
            return await self._invoke_claude(prompt, system)
        elif provider == "amazon":
            return await self._invoke_titan(prompt, system)
        elif provider == "meta":
            return await self._invoke_llama(prompt, system)
        else:
            raise ValueError(f"Unsupported provider: {provider}")

    async def _invoke_claude(self, prompt: str, system: Optional[str] = None) -> str:
        """Invoke Claude on Bedrock.

        Args:
            prompt: The user prompt
            system: The system prompt

        Returns:
            Response text from Claude
        """
        body = {
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": self.config.max_tokens,
            "temperature": self.config.temperature,
            "messages": [{"role": "user", "content": prompt}]
        }
        if system:
            body["system"] = system

        # Run synchronous boto3 call in executor
        loop = asyncio.get_event_loop()
        response = await loop.run_in_executor(
            None,
            lambda: self._runtime_client.invoke_model(
                modelId=self.config.model_id,
                body=json.dumps(body),
                contentType="application/json",
                accept="application/json"
            )
        )

        result = json.loads(response["body"].read())

        # Track token usage if available
        if "usage" in result:
            self._token_usage.add(
                result["usage"].get("input_tokens", 0),
                result["usage"].get("output_tokens", 0),
            )

        return result["content"][0]["text"]

    async def _invoke_titan(self, prompt: str, system: Optional[str] = None) -> str:
        """Invoke Amazon Titan.

        Args:
            prompt: The user prompt
            system: The system prompt

        Returns:
            Response text from Titan
        """
        full_prompt = f"{system}\n\n{prompt}" if system else prompt
        body = {
            "inputText": full_prompt,
            "textGenerationConfig": {
                "maxTokenCount": self.config.max_tokens,
                "temperature": self.config.temperature,
                "topP": 0.9,
            }
        }

        # Run synchronous boto3 call in executor
        loop = asyncio.get_event_loop()
        response = await loop.run_in_executor(
            None,
            lambda: self._runtime_client.invoke_model(
                modelId=self.config.model_id,
                body=json.dumps(body),
                contentType="application/json",
                accept="application/json"
            )
        )

        result = json.loads(response["body"].read())
        return result["results"][0]["outputText"]

    async def _invoke_llama(self, prompt: str, system: Optional[str] = None) -> str:
        """Invoke Llama on Bedrock.

        Args:
            prompt: The user prompt
            system: The system prompt

        Returns:
            Response text from Llama
        """
        # Format prompt for Llama instruction format
        if system:
            full_prompt = (
                f"<|begin_of_text|><|start_header_id|>system<|end_header_id|>\n"
                f"{system}<|eot_id|><|start_header_id|>user<|end_header_id|>\n"
                f"{prompt}<|eot_id|><|start_header_id|>assistant<|end_header_id|>"
            )
        else:
            full_prompt = (
                f"<|begin_of_text|><|start_header_id|>user<|end_header_id|>\n"
                f"{prompt}<|eot_id|><|start_header_id|>assistant<|end_header_id|>"
            )

        body = {
            "prompt": full_prompt,
            "max_gen_len": self.config.max_tokens,
            "temperature": self.config.temperature,
            "top_p": 0.9,
        }

        # Run synchronous boto3 call in executor
        loop = asyncio.get_event_loop()
        response = await loop.run_in_executor(
            None,
            lambda: self._runtime_client.invoke_model(
                modelId=self.config.model_id,
                body=json.dumps(body),
                contentType="application/json",
                accept="application/json"
            )
        )

        result = json.loads(response["body"].read())
        return result["generation"]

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
        """Analyze an incident using Bedrock.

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
            "Analyzing incident with Bedrock",
            incident_id=incident.get("id"),
            log_count=len(logs),
            model_id=self.config.model_id,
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
            model_id=self.config.model_id,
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
            model_id=self.config.model_id,
        )

        response = await self._call_api(prompt)
        return response["text"].strip()

    async def health_check(self) -> bool:
        """Check Bedrock connectivity.

        Returns:
            True if healthy, False otherwise
        """
        try:
            await self.initialize()

            # Make a minimal API call to check connectivity
            model_info = self.SUPPORTED_MODELS.get(self.config.model_id, {})
            provider = model_info.get("provider", "anthropic")

            if provider == "anthropic":
                body = {
                    "anthropic_version": "bedrock-2023-05-31",
                    "max_tokens": 10,
                    "messages": [{"role": "user", "content": "Reply with 'ok'"}]
                }
            elif provider == "amazon":
                body = {
                    "inputText": "Reply with 'ok'",
                    "textGenerationConfig": {"maxTokenCount": 10}
                }
            elif provider == "meta":
                body = {
                    "prompt": "Reply with 'ok'",
                    "max_gen_len": 10,
                }
            else:
                body = {"prompt": "Reply with 'ok'", "max_tokens": 10}

            # Run synchronous boto3 call in executor
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(
                None,
                lambda: self._runtime_client.invoke_model(
                    modelId=self.config.model_id,
                    body=json.dumps(body),
                    contentType="application/json",
                    accept="application/json"
                )
            )
            return True

        except Exception as e:
            self._logger.error(
                "Bedrock health check failed",
                error=str(e),
                model_id=self.config.model_id,
            )
            return False

    async def close(self) -> None:
        """Close clients and cleanup resources."""
        self._runtime_client = None
        self._session = None
        self._initialized = False
        self._logger.info("Bedrock client closed")

    def get_supported_models(self) -> Dict[str, Dict[str, Any]]:
        """Get list of supported models.

        Returns:
            Dictionary of supported models with their configurations
        """
        return self.SUPPORTED_MODELS.copy()

    def is_model_supported(self, model_id: str) -> bool:
        """Check if a model is supported.

        Args:
            model_id: The Bedrock model ID

        Returns:
            True if the model is supported
        """
        return model_id in self.SUPPORTED_MODELS
