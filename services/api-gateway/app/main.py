"""FastAPI application entry point for the API Gateway."""

import logging
import sys
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import Settings, get_settings
from app.middleware.auth import JWTAuthMiddleware
from app.middleware.circuit_breaker import CircuitBreakerMiddleware
from app.middleware.rate_limiter import RateLimiter, RateLimiterMiddleware
from app.routers import health_router, notifications_router, orders_router
from app.schemas import ErrorResponse
from app.telemetry import get_telemetry_manager, init_telemetry

# Configure structured logging
def setup_logging(settings: Settings) -> None:
    """Configure structured JSON logging."""
    log_format = (
        '{"timestamp": "%(asctime)s", "level": "%(levelname)s", '
        '"logger": "%(name)s", "message": "%(message)s"}'
        if settings.log_format == "json"
        else "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    )

    logging.basicConfig(
        level=getattr(logging, settings.log_level),
        format=log_format,
        handlers=[logging.StreamHandler(sys.stdout)],
    )

    # Reduce noise from third-party loggers
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


logger = logging.getLogger(__name__)

# Global rate limiter instance
rate_limiter: RateLimiter | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager for startup and shutdown events."""
    global rate_limiter
    settings = get_settings()

    # Startup
    logger.info(
        f"Starting {settings.app_name} v{settings.app_version}",
        extra={"environment": settings.environment},
    )

    # Initialize telemetry
    telemetry = init_telemetry(settings)
    telemetry.instrument_fastapi(app)

    # Initialize rate limiter
    rate_limiter = RateLimiter(
        requests_per_minute=settings.rate_limit_requests_per_minute,
        requests_per_second=settings.rate_limit_requests_per_second,
        global_requests_per_minute=settings.rate_limit_global_requests_per_minute,
        redis_url=settings.redis_url,
    )
    await rate_limiter.init()

    logger.info("Application startup complete")

    yield

    # Shutdown
    logger.info("Shutting down application...")

    # Close rate limiter
    if rate_limiter:
        await rate_limiter.close()

    # Shutdown telemetry
    telemetry_manager = get_telemetry_manager()
    if telemetry_manager:
        telemetry_manager.shutdown()

    logger.info("Application shutdown complete")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()
    setup_logging(settings)

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="API Gateway for the GitOps Platform microservices",
        docs_url="/docs" if settings.environment != "production" else None,
        redoc_url="/redoc" if settings.environment != "production" else None,
        openapi_url="/openapi.json" if settings.environment != "production" else None,
        lifespan=lifespan,
    )

    # Add middleware (order matters - last added is first executed)
    configure_middleware(app, settings)

    # Add exception handlers
    configure_exception_handlers(app)

    # Include routers
    app.include_router(health_router)
    app.include_router(orders_router)
    app.include_router(notifications_router)

    return app


def configure_middleware(app: FastAPI, settings: Settings) -> None:
    """Configure application middleware."""

    # Request ID middleware
    @app.middleware("http")
    async def add_request_id(request: Request, call_next):
        """Add a unique request ID to each request."""
        request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
        request.state.request_id = request_id

        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response

    # Request logging middleware
    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        """Log incoming requests and responses."""
        start_time = datetime.utcnow()

        # Log request
        logger.info(
            f"Request: {request.method} {request.url.path}",
            extra={
                "request_id": getattr(request.state, "request_id", "unknown"),
                "method": request.method,
                "path": request.url.path,
                "client_ip": request.client.host if request.client else "unknown",
            },
        )

        response = await call_next(request)

        # Log response
        duration_ms = (datetime.utcnow() - start_time).total_seconds() * 1000
        logger.info(
            f"Response: {response.status_code} ({duration_ms:.2f}ms)",
            extra={
                "request_id": getattr(request.state, "request_id", "unknown"),
                "status_code": response.status_code,
                "duration_ms": round(duration_ms, 2),
            },
        )

        response.headers["X-Response-Time"] = f"{duration_ms:.2f}ms"
        return response

    # CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=settings.cors_allow_credentials,
        allow_methods=settings.cors_allow_methods,
        allow_headers=settings.cors_allow_headers,
    )

    # Circuit breaker middleware
    if settings.circuit_breaker_enabled:
        app.add_middleware(CircuitBreakerMiddleware, settings=settings)

    # Rate limiter middleware
    if settings.rate_limit_enabled:
        app.add_middleware(RateLimiterMiddleware, settings=settings)

    # JWT Auth middleware (applied last, so it runs first)
    # Uncomment the following line to enable JWT authentication globally
    # app.add_middleware(JWTAuthMiddleware, settings=settings)


def configure_exception_handlers(app: FastAPI) -> None:
    """Configure custom exception handlers."""

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        """Handle request validation errors."""
        errors = []
        for error in exc.errors():
            errors.append({
                "field": ".".join(str(loc) for loc in error.get("loc", [])),
                "message": error.get("msg", "Validation error"),
                "code": error.get("type", "validation_error"),
            })

        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=jsonable_encoder(
                ErrorResponse(
                    error="validation_error",
                    message="Request validation failed",
                    details=errors,
                    request_id=getattr(request.state, "request_id", None),
                )
            ),
        )

    @app.exception_handler(ValidationError)
    async def pydantic_validation_handler(
        request: Request, exc: ValidationError
    ) -> JSONResponse:
        """Handle Pydantic validation errors."""
        errors = []
        for error in exc.errors():
            errors.append({
                "field": ".".join(str(loc) for loc in error.get("loc", [])),
                "message": error.get("msg", "Validation error"),
                "code": error.get("type", "validation_error"),
            })

        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=jsonable_encoder(
                ErrorResponse(
                    error="validation_error",
                    message="Data validation failed",
                    details=errors,
                    request_id=getattr(request.state, "request_id", None),
                )
            ),
        )

    @app.exception_handler(Exception)
    async def general_exception_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        """Handle uncaught exceptions."""
        logger.exception(
            f"Unhandled exception: {exc}",
            extra={"request_id": getattr(request.state, "request_id", None)},
        )

        # Don't expose internal errors in production
        settings = get_settings()
        message = (
            str(exc) if settings.debug else "An internal error occurred"
        )

        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=jsonable_encoder(
                ErrorResponse(
                    error="internal_error",
                    message=message,
                    request_id=getattr(request.state, "request_id", None),
                )
            ),
        )


# Create the application instance
app = create_app()


@app.get("/", include_in_schema=False)
async def root():
    """Root endpoint."""
    settings = get_settings()
    return {
        "name": settings.app_name,
        "version": settings.app_version,
        "status": "running",
    }
