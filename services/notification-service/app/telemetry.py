"""OpenTelemetry configuration for distributed tracing and metrics."""

import logging
from typing import Optional

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.semconv.resource import ResourceAttributes

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

_tracer: Optional[trace.Tracer] = None


def setup_telemetry(app=None) -> None:
    """Set up OpenTelemetry tracing."""
    global _tracer

    if not settings.otel_enabled:
        logger.info("OpenTelemetry is disabled")
        return

    try:
        # Create resource with service information
        resource = Resource.create({
            ResourceAttributes.SERVICE_NAME: settings.otel_service_name,
            ResourceAttributes.SERVICE_VERSION: settings.app_version,
            ResourceAttributes.DEPLOYMENT_ENVIRONMENT: settings.environment,
        })

        # Create tracer provider
        provider = TracerProvider(resource=resource)

        # Configure OTLP exporter
        otlp_exporter = OTLPSpanExporter(
            endpoint=settings.otel_exporter_otlp_endpoint,
            insecure=True,
        )

        # Add batch processor
        provider.add_span_processor(BatchSpanProcessor(otlp_exporter))

        # Set as global tracer provider
        trace.set_tracer_provider(provider)

        # Get tracer
        _tracer = trace.get_tracer(__name__)

        # Instrument FastAPI
        if app:
            FastAPIInstrumentor.instrument_app(app)

        # Instrument SQLAlchemy
        SQLAlchemyInstrumentor().instrument()

        # Instrument HTTPX
        HTTPXClientInstrumentor().instrument()

        logger.info("OpenTelemetry initialized successfully")

    except Exception as e:
        logger.error(f"Failed to initialize OpenTelemetry: {e}")


def get_tracer() -> trace.Tracer:
    """Get the tracer instance."""
    global _tracer
    if _tracer is None:
        _tracer = trace.get_tracer(__name__)
    return _tracer


def create_span(name: str, attributes: Optional[dict] = None):
    """Create a new span for tracing."""
    tracer = get_tracer()
    return tracer.start_as_current_span(name, attributes=attributes)
