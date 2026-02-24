"""OpenTelemetry setup for distributed tracing and metrics."""

import logging
from typing import Optional

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


def setup_telemetry(app=None, engine=None) -> Optional[trace.Tracer]:
    """
    Configure OpenTelemetry tracing.

    Args:
        app: FastAPI application instance for instrumentation.
        engine: SQLAlchemy engine for database tracing.

    Returns:
        Tracer instance or None if telemetry is disabled.
    """
    # Create resource with service information
    resource = Resource.create(
        {
            "service.name": settings.otel_service_name,
            "service.version": settings.app_version,
            "deployment.environment": settings.environment,
        }
    )

    # Create tracer provider
    provider = TracerProvider(resource=resource)

    # Configure exporter based on environment
    if settings.otel_exporter_otlp_endpoint:
        # Production: Use OTLP exporter
        exporter = OTLPSpanExporter(
            endpoint=settings.otel_exporter_otlp_endpoint,
            insecure=True,
        )
        logger.info(f"OTLP exporter configured: {settings.otel_exporter_otlp_endpoint}")
    elif settings.debug:
        # Development: Use console exporter
        exporter = ConsoleSpanExporter()
        logger.info("Console span exporter configured for debug mode")
    else:
        # No telemetry
        logger.info("Telemetry disabled - no exporter configured")
        return None

    # Add span processor
    processor = BatchSpanProcessor(exporter)
    provider.add_span_processor(processor)

    # Set global tracer provider
    trace.set_tracer_provider(provider)

    # Instrument FastAPI
    if app:
        FastAPIInstrumentor.instrument_app(
            app,
            excluded_urls="health,healthz,ready,readyz,metrics",
        )
        logger.info("FastAPI instrumentation enabled")

    # Instrument SQLAlchemy
    if engine:
        SQLAlchemyInstrumentor().instrument(engine=engine.sync_engine)
        logger.info("SQLAlchemy instrumentation enabled")

    # Instrument HTTPX for outgoing HTTP calls
    HTTPXClientInstrumentor().instrument()
    logger.info("HTTPX instrumentation enabled")

    return trace.get_tracer(settings.otel_service_name)


def get_tracer() -> trace.Tracer:
    """Get the current tracer instance."""
    return trace.get_tracer(settings.otel_service_name)
