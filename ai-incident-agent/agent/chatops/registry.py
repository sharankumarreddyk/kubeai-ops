"""ChatOps provider registry for managing multiple chat integrations."""

from typing import Any

import structlog

from .base import (
    AnalysisResult,
    ChatOpsProvider,
    ChatOpsResult,
    CommandContext,
    IncidentNotification,
    RemediationResult,
)

logger = structlog.get_logger(__name__)


class ChatOpsRegistry:
    """Registry for managing multiple ChatOps providers."""

    def __init__(self) -> None:
        """Initialize the registry."""
        self._providers: dict[str, ChatOpsProvider] = {}
        self._default_provider: str | None = None
        self.logger = logger.bind(component="chatops_registry")

    def register(
        self,
        name: str,
        provider: ChatOpsProvider,
        set_default: bool = False,
    ) -> None:
        """Register a ChatOps provider.

        Args:
            name: Unique name for the provider
            provider: Provider instance
            set_default: Whether to set as default provider
        """
        self._providers[name] = provider
        if set_default or self._default_provider is None:
            self._default_provider = name
        self.logger.info(
            "Registered ChatOps provider",
            name=name,
            provider_type=provider.provider_name,
            is_default=set_default,
        )

    def unregister(self, name: str) -> None:
        """Unregister a provider.

        Args:
            name: Provider name to remove
        """
        if name in self._providers:
            del self._providers[name]
            if self._default_provider == name:
                self._default_provider = next(iter(self._providers), None)
            self.logger.info("Unregistered ChatOps provider", name=name)

    def get(self, name: str) -> ChatOpsProvider | None:
        """Get a provider by name.

        Args:
            name: Provider name

        Returns:
            Provider instance or None
        """
        return self._providers.get(name)

    def get_default(self) -> ChatOpsProvider | None:
        """Get the default provider.

        Returns:
            Default provider or None
        """
        if self._default_provider:
            return self._providers.get(self._default_provider)
        return None

    def get_all(self) -> dict[str, ChatOpsProvider]:
        """Get all registered providers."""
        return dict(self._providers)

    def get_enabled(self) -> dict[str, ChatOpsProvider]:
        """Get all enabled providers."""
        return {k: v for k, v in self._providers.items() if v.is_enabled}

    async def initialize_all(self) -> dict[str, ChatOpsResult]:
        """Initialize all registered providers.

        Returns:
            Dict of provider name to initialization result
        """
        results: dict[str, ChatOpsResult] = {}
        for name, provider in self._providers.items():
            try:
                result = await provider.initialize()
                results[name] = result
                self.logger.info(
                    "Provider initialized",
                    name=name,
                    success=result.success,
                )
            except Exception as e:
                self.logger.error(
                    "Provider initialization failed",
                    name=name,
                    error=str(e),
                )
                results[name] = ChatOpsResult.fail(
                    f"Initialization failed: {e}",
                    error=str(e),
                )
        return results

    async def shutdown_all(self) -> None:
        """Shutdown all providers."""
        for name, provider in self._providers.items():
            try:
                await provider.shutdown()
                self.logger.info("Provider shutdown", name=name)
            except Exception as e:
                self.logger.error(
                    "Provider shutdown failed",
                    name=name,
                    error=str(e),
                )

    async def broadcast_incident(
        self,
        incident: IncidentNotification,
        providers: list[str] | None = None,
    ) -> dict[str, ChatOpsResult]:
        """Broadcast incident notification to multiple providers.

        Args:
            incident: Incident to notify about
            providers: List of provider names (None = all enabled)

        Returns:
            Dict of provider name to result
        """
        results: dict[str, ChatOpsResult] = {}
        target_providers = (
            self.get_enabled()
            if providers is None
            else {k: self._providers[k] for k in providers if k in self._providers}
        )

        for name, provider in target_providers.items():
            try:
                result = await provider.send_incident_notification(incident)
                results[name] = result
            except Exception as e:
                self.logger.error(
                    "Incident broadcast failed",
                    provider=name,
                    incident_id=incident.id,
                    error=str(e),
                )
                results[name] = ChatOpsResult.fail(
                    f"Broadcast failed: {e}",
                    error=str(e),
                )

        return results

    async def broadcast_analysis(
        self,
        incident: IncidentNotification,
        analysis: AnalysisResult,
        providers: list[str] | None = None,
    ) -> dict[str, ChatOpsResult]:
        """Broadcast analysis result to multiple providers.

        Args:
            incident: Related incident
            analysis: AI analysis result
            providers: List of provider names (None = all enabled)

        Returns:
            Dict of provider name to result
        """
        results: dict[str, ChatOpsResult] = {}
        target_providers = (
            self.get_enabled()
            if providers is None
            else {k: self._providers[k] for k in providers if k in self._providers}
        )

        for name, provider in target_providers.items():
            try:
                result = await provider.send_analysis_result(incident, analysis)
                results[name] = result
            except Exception as e:
                self.logger.error(
                    "Analysis broadcast failed",
                    provider=name,
                    incident_id=incident.id,
                    error=str(e),
                )
                results[name] = ChatOpsResult.fail(
                    f"Analysis broadcast failed: {e}",
                    error=str(e),
                )

        return results

    async def broadcast_remediation(
        self,
        incident: IncidentNotification,
        result: RemediationResult,
        providers: list[str] | None = None,
    ) -> dict[str, ChatOpsResult]:
        """Broadcast remediation result to multiple providers.

        Args:
            incident: Related incident
            result: Remediation result
            providers: List of provider names (None = all enabled)

        Returns:
            Dict of provider name to result
        """
        results: dict[str, ChatOpsResult] = {}
        target_providers = (
            self.get_enabled()
            if providers is None
            else {k: self._providers[k] for k in providers if k in self._providers}
        )

        for name, provider in target_providers.items():
            try:
                res = await provider.send_remediation_result(incident, result)
                results[name] = res
            except Exception as e:
                self.logger.error(
                    "Remediation broadcast failed",
                    provider=name,
                    incident_id=incident.id,
                    error=str(e),
                )
                results[name] = ChatOpsResult.fail(
                    f"Remediation broadcast failed: {e}",
                    error=str(e),
                )

        return results

    async def health_check_all(self) -> dict[str, tuple[bool, str]]:
        """Health check all providers.

        Returns:
            Dict of provider name to (healthy, message)
        """
        results: dict[str, tuple[bool, str]] = {}
        for name, provider in self._providers.items():
            try:
                results[name] = await provider.health_check()
            except Exception as e:
                results[name] = (False, f"Health check failed: {e}")
        return results
