"""OpenTelemetry instrumentation setup for the API Gateway."""

import logging
from typing import Optional

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.instrumentation.logging import LoggingInstrumentor
from opentelemetry.propagate import set_global_textmap
from opentelemetry.propagators.b3 import B3MultiFormat
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
from opentelemetry.semconv.resource import ResourceAttributes
from opentelemetry.trace import Status, StatusCode, Tracer

from app.config import Settings

logger = logging.getLogger(__name__)


class TelemetryManager:
    """Manages OpenTelemetry instrumentation and tracing."""

    def __init__(self, settings: Settings):
        """Initialize the telemetry manager."""
        self.settings = settings
        self._tracer: Optional[Tracer] = None
        self._tracer_provider: Optional[TracerProvider] = None
        self._initialized = False

    def setup(self) -> None:
        """Set up OpenTelemetry instrumentation."""
        if not self.settings.telemetry_enabled:
            logger.info("Telemetry is disabled")
            return

        if self._initialized:
            logger.warning("Telemetry already initialized")
            return

        try:
            # Create resource with service information
            resource = Resource.create(
                {
                    ResourceAttributes.SERVICE_NAME: self.settings.service_name,
                    ResourceAttributes.SERVICE_VERSION: self.settings.app_version,
                    ResourceAttributes.DEPLOYMENT_ENVIRONMENT: self.settings.environment,
                    "service.instance.id": f"{self.settings.service_name}-{self.settings.environment}",
                }
            )

            # Create tracer provider
            self._tracer_provider = TracerProvider(resource=resource)

            # Add OTLP exporter for production
            if self.settings.environment != "development":
                otlp_exporter = OTLPSpanExporter(
                    endpoint=self.settings.otlp_endpoint,
                    insecure=True,
                )
                self._tracer_provider.add_span_processor(
                    BatchSpanProcessor(otlp_exporter)
                )
            else:
                # Use console exporter for development
                console_exporter = ConsoleSpanExporter()
                self._tracer_provider.add_span_processor(
                    BatchSpanProcessor(console_exporter)
                )

            # Set the tracer provider
            trace.set_tracer_provider(self._tracer_provider)

            # Set up B3 propagation for distributed tracing
            set_global_textmap(B3MultiFormat())

            # Get tracer
            self._tracer = trace.get_tracer(
                self.settings.service_name,
                self.settings.app_version,
            )

            # Instrument HTTPX client
            HTTPXClientInstrumentor().instrument()

            # Instrument logging
            LoggingInstrumentor().instrument(set_logging_format=True)

            self._initialized = True
            logger.info(
                "Telemetry initialized",
                extra={
                    "otlp_endpoint": self.settings.otlp_endpoint,
                    "service_name": self.settings.service_name,
                },
            )

        except Exception as e:
            logger.error(f"Failed to initialize telemetry: {e}")
            raise

    def instrument_fastapi(self, app) -> None:
        """Instrument FastAPI application."""
        if not self.settings.telemetry_enabled:
            return

        FastAPIInstrumentor.instrument_app(
            app,
            excluded_urls="health,healthz,ready,readiness,live,liveness,metrics",
        )
        logger.info("FastAPI instrumentation enabled")

    def shutdown(self) -> None:
        """Shutdown telemetry and flush spans."""
        if self._tracer_provider:
            self._tracer_provider.shutdown()
            logger.info("Telemetry shutdown complete")

    @property
    def tracer(self) -> Optional[Tracer]:
        """Get the tracer instance."""
        return self._tracer

    def get_tracer(self, name: Optional[str] = None) -> Tracer:
        """Get a tracer with optional custom name."""
        if not self._initialized or not self.settings.telemetry_enabled:
            return trace.get_tracer(name or self.settings.service_name)
        return trace.get_tracer(
            name or self.settings.service_name,
            self.settings.app_version,
        )


def create_span(
    tracer: Tracer,
    name: str,
    attributes: Optional[dict] = None,
):
    """Create a new span with optional attributes.

    Usage:
        with create_span(tracer, "operation_name", {"key": "value"}) as span:
            # do work
            span.set_attribute("result", "success")
    """
    span = tracer.start_span(name)
    if attributes:
        for key, value in attributes.items():
            span.set_attribute(key, value)
    return span


def add_span_attributes(attributes: dict) -> None:
    """Add attributes to the current span."""
    span = trace.get_current_span()
    if span:
        for key, value in attributes.items():
            if value is not None:
                span.set_attribute(key, value)


def set_span_error(exception: Exception, message: Optional[str] = None) -> None:
    """Set error status on the current span."""
    span = trace.get_current_span()
    if span:
        span.set_status(Status(StatusCode.ERROR, message or str(exception)))
        span.record_exception(exception)


def get_current_trace_id() -> Optional[str]:
    """Get the current trace ID."""
    span = trace.get_current_span()
    if span:
        context = span.get_span_context()
        if context.is_valid:
            return format(context.trace_id, "032x")
    return None


def get_current_span_id() -> Optional[str]:
    """Get the current span ID."""
    span = trace.get_current_span()
    if span:
        context = span.get_span_context()
        if context.is_valid:
            return format(context.span_id, "016x")
    return None


# Global telemetry manager instance
_telemetry_manager: Optional[TelemetryManager] = None


def get_telemetry_manager() -> Optional[TelemetryManager]:
    """Get the global telemetry manager."""
    return _telemetry_manager


def init_telemetry(settings: Settings) -> TelemetryManager:
    """Initialize the global telemetry manager."""
    global _telemetry_manager
    _telemetry_manager = TelemetryManager(settings)
    _telemetry_manager.setup()
    return _telemetry_manager
