"""Health check endpoints."""

import logging
from datetime import datetime
from typing import Dict

from fastapi import APIRouter, Response, status

from app.config import get_settings
from app.database import check_database_health

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Health"])


@router.get(
    "/health",
    response_model=Dict,
    summary="Health check",
    description="Basic health check endpoint",
)
async def health_check() -> Dict:
    """
    Basic health check.

    Returns:
        dict: Health status with timestamp.
    """
    return {
        "status": "healthy",
        "timestamp": datetime.utcnow().isoformat(),
        "service": get_settings().app_name,
        "version": get_settings().app_version,
    }


@router.get(
    "/health/ready",
    response_model=Dict,
    summary="Readiness check",
    description="Check if service is ready to accept traffic",
)
async def readiness_check(response: Response) -> Dict:
    """
    Readiness check including database connectivity.

    Returns:
        dict: Detailed health status including dependencies.
    """
    db_health = await check_database_health()

    is_healthy = db_health.get("status") == "healthy"

    result = {
        "status": "ready" if is_healthy else "not_ready",
        "timestamp": datetime.utcnow().isoformat(),
        "checks": {
            "database": db_health,
        },
    }

    if not is_healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        logger.warning(f"Readiness check failed: {result}")

    return result


@router.get(
    "/health/live",
    response_model=Dict,
    summary="Liveness check",
    description="Check if service is alive",
)
async def liveness_check() -> Dict:
    """
    Liveness check (lightweight).

    Returns:
        dict: Simple alive status.
    """
    return {
        "status": "alive",
        "timestamp": datetime.utcnow().isoformat(),
    }
