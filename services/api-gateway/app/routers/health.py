"""Health check endpoints."""

import asyncio
import logging
import time
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse

from app.config import Settings, get_settings
from app.middleware.circuit_breaker import get_circuit_breaker_registry
from app.schemas import HealthResponse, ServiceHealth

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Health"])


async def check_service_health(
    name: str,
    url: str,
    timeout: float = 5.0,
) -> ServiceHealth:
    """Check the health of an upstream service."""
    start_time = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(f"{url}/health")
            latency = (time.monotonic() - start_time) * 1000

            if response.status_code == 200:
                return ServiceHealth(
                    name=name,
                    status="healthy",
                    latency_ms=round(latency, 2),
                )
            else:
                return ServiceHealth(
                    name=name,
                    status="unhealthy",
                    latency_ms=round(latency, 2),
                    message=f"HTTP {response.status_code}",
                )
    except httpx.TimeoutException:
        latency = (time.monotonic() - start_time) * 1000
        return ServiceHealth(
            name=name,
            status="unhealthy",
            latency_ms=round(latency, 2),
            message="Request timeout",
        )
    except Exception as e:
        latency = (time.monotonic() - start_time) * 1000
        return ServiceHealth(
            name=name,
            status="unhealthy",
            latency_ms=round(latency, 2),
            message=str(e),
        )


@router.get(
    "/health",
    response_model=HealthResponse,
    responses={
        200: {"description": "Service is healthy"},
        503: {"description": "Service is unhealthy"},
    },
)
async def health_check(
    settings: Settings = Depends(get_settings),
    include_services: bool = False,
) -> HealthResponse:
    """Basic health check endpoint.

    Returns the health status of the API Gateway and optionally
    checks upstream services.
    """
    services: list[ServiceHealth] = []

    if include_services:
        # Check upstream services in parallel
        tasks = [
            check_service_health("order-service", settings.order_service_url),
            check_service_health(
                "notification-service", settings.notification_service_url
            ),
        ]
        services = await asyncio.gather(*tasks)

    # Determine overall status
    overall_status = "healthy"
    if services:
        unhealthy_count = sum(1 for s in services if s.status == "unhealthy")
        if unhealthy_count == len(services):
            overall_status = "unhealthy"
        elif unhealthy_count > 0:
            overall_status = "degraded"

    return HealthResponse(
        status=overall_status,
        version=settings.app_version,
        environment=settings.environment,
        services=services,
    )


@router.get("/healthz", include_in_schema=False)
@router.get("/live", include_in_schema=False)
@router.get("/liveness", include_in_schema=False)
async def liveness():
    """Kubernetes liveness probe endpoint."""
    return {"status": "ok"}


@router.get("/ready", include_in_schema=False)
@router.get("/readiness", include_in_schema=False)
async def readiness(
    settings: Settings = Depends(get_settings),
):
    """Kubernetes readiness probe endpoint.

    Checks if the service is ready to receive traffic.
    """
    # Add any readiness checks here (e.g., database connection)
    # For now, just return OK
    return {"status": "ok", "ready": True}


@router.get("/metrics", include_in_schema=False)
async def metrics():
    """Prometheus metrics endpoint placeholder.

    In production, this would be handled by prometheus-fastapi-instrumentator.
    """
    return JSONResponse(
        content={"message": "Metrics endpoint - implement with prometheus client"},
        status_code=status.HTTP_200_OK,
    )


@router.get("/circuit-breakers", tags=["Health"])
async def circuit_breaker_status():
    """Get the status of all circuit breakers."""
    registry = get_circuit_breaker_registry()
    return {
        "circuit_breakers": registry.get_all_stats(),
    }
