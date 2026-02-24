"""Notification service routing and proxying."""

import logging
from typing import Optional
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from opentelemetry import trace

from app.config import Settings, get_settings
from app.middleware.auth import get_current_user, require_permissions
from app.middleware.circuit_breaker import (
    CircuitBreakerOpenError,
    get_circuit_breaker_registry,
)
from app.schemas import (
    ErrorResponse,
    NotificationBulkCreate,
    NotificationBulkResponse,
    NotificationCreate,
    NotificationResponse,
    NotificationStatus,
    NotificationType,
    PaginatedResponse,
    UserInfo,
)
from app.telemetry import add_span_attributes, set_span_error

logger = logging.getLogger(__name__)
tracer = trace.get_tracer(__name__)

router = APIRouter(
    prefix="/api/v1/notifications",
    tags=["Notifications"],
    responses={
        401: {"model": ErrorResponse, "description": "Unauthorized"},
        403: {"model": ErrorResponse, "description": "Forbidden"},
        500: {"model": ErrorResponse, "description": "Internal Server Error"},
    },
)


async def proxy_request(
    client: httpx.AsyncClient,
    method: str,
    path: str,
    request: Request,
    json_body: Optional[dict] = None,
    params: Optional[dict] = None,
) -> httpx.Response:
    """Proxy a request to the notification service."""
    # Forward relevant headers
    headers = {
        "X-Request-ID": getattr(request.state, "request_id", ""),
        "X-User-ID": getattr(request.state, "user", UserInfo(user_id="", username="")).user_id,
    }

    # Add authorization if present
    if auth_header := request.headers.get("Authorization"):
        headers["Authorization"] = auth_header

    # Get circuit breaker
    registry = get_circuit_breaker_registry()
    cb = await registry.get_or_create("notification-service")

    try:
        async with cb.lock:
            if not await cb._can_execute():
                raise CircuitBreakerOpenError("Notification service circuit is open")

        response = await client.request(
            method=method,
            url=path,
            json=json_body,
            params=params,
            headers=headers,
        )

        # Record success/failure based on response
        if response.status_code >= 500:
            await cb._record_failure()
        else:
            await cb._record_success()

        return response

    except httpx.RequestError as e:
        await cb._record_failure()
        raise


@router.post(
    "",
    response_model=NotificationResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        201: {"description": "Notification created successfully"},
        400: {"model": ErrorResponse, "description": "Invalid request"},
    },
)
async def create_notification(
    notification: NotificationCreate,
    request: Request,
    user: UserInfo = Depends(require_permissions("notifications:write")),
    settings: Settings = Depends(get_settings),
):
    """Create and send a notification.

    Proxies the request to the notification service.
    """
    with tracer.start_as_current_span("create_notification") as span:
        add_span_attributes({
            "notification.type": notification.notification_type.value,
            "notification.recipient": notification.recipient,
            "user.id": user.user_id,
        })

        async with httpx.AsyncClient(
            base_url=settings.notification_service_url,
            timeout=30.0,
        ) as client:
            try:
                response = await proxy_request(
                    client=client,
                    method="POST",
                    path="/notifications",
                    request=request,
                    json_body=notification.model_dump(mode="json"),
                )

                if response.status_code == 201:
                    data = response.json()
                    span.set_attribute("notification.id", data.get("id", ""))
                    return data

                error_detail = response.json() if response.content else {}
                raise HTTPException(
                    status_code=response.status_code,
                    detail=error_detail.get("message", "Failed to create notification"),
                )

            except CircuitBreakerOpenError:
                set_span_error(Exception("Circuit breaker open"))
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Notification service is temporarily unavailable",
                )
            except httpx.RequestError as e:
                logger.error(f"Failed to create notification: {e}")
                set_span_error(e)
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Failed to communicate with notification service",
                )


@router.post(
    "/bulk",
    response_model=NotificationBulkResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_bulk_notifications(
    bulk_request: NotificationBulkCreate,
    request: Request,
    user: UserInfo = Depends(require_permissions("notifications:write")),
    settings: Settings = Depends(get_settings),
):
    """Create multiple notifications at once.

    Useful for sending notifications to multiple recipients.
    """
    with tracer.start_as_current_span("create_bulk_notifications") as span:
        span.set_attribute("notifications.count", len(bulk_request.notifications))

        async with httpx.AsyncClient(
            base_url=settings.notification_service_url,
            timeout=60.0,  # Longer timeout for bulk operations
        ) as client:
            try:
                response = await proxy_request(
                    client=client,
                    method="POST",
                    path="/notifications/bulk",
                    request=request,
                    json_body=bulk_request.model_dump(mode="json"),
                )

                if response.status_code == 201:
                    return response.json()

                raise HTTPException(
                    status_code=response.status_code,
                    detail="Failed to create bulk notifications",
                )

            except CircuitBreakerOpenError:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Notification service is temporarily unavailable",
                )
            except httpx.RequestError as e:
                logger.error(f"Failed to create bulk notifications: {e}")
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Failed to communicate with notification service",
                )


@router.get(
    "",
    response_model=PaginatedResponse[NotificationResponse],
)
async def list_notifications(
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    notification_type: Optional[NotificationType] = Query(default=None, alias="type"),
    notification_status: Optional[NotificationStatus] = Query(default=None, alias="status"),
    recipient: Optional[str] = None,
    user: UserInfo = Depends(require_permissions("notifications:read")),
    settings: Settings = Depends(get_settings),
):
    """List notifications with pagination and filtering."""
    with tracer.start_as_current_span("list_notifications") as span:
        params = {
            "page": page,
            "page_size": page_size,
        }
        if notification_type:
            params["type"] = notification_type.value
        if notification_status:
            params["status"] = notification_status.value
        if recipient:
            params["recipient"] = recipient

        add_span_attributes({
            "notifications.page": page,
            "notifications.page_size": page_size,
        })

        async with httpx.AsyncClient(
            base_url=settings.notification_service_url,
            timeout=30.0,
        ) as client:
            try:
                response = await proxy_request(
                    client=client,
                    method="GET",
                    path="/notifications",
                    request=request,
                    params=params,
                )

                if response.status_code == 200:
                    return response.json()

                raise HTTPException(
                    status_code=response.status_code,
                    detail="Failed to list notifications",
                )

            except CircuitBreakerOpenError:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Notification service is temporarily unavailable",
                )
            except httpx.RequestError as e:
                logger.error(f"Failed to list notifications: {e}")
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Failed to communicate with notification service",
                )


@router.get(
    "/{notification_id}",
    response_model=NotificationResponse,
    responses={
        404: {"model": ErrorResponse, "description": "Notification not found"},
    },
)
async def get_notification(
    notification_id: UUID,
    request: Request,
    user: UserInfo = Depends(require_permissions("notifications:read")),
    settings: Settings = Depends(get_settings),
):
    """Get a specific notification by ID."""
    with tracer.start_as_current_span("get_notification") as span:
        span.set_attribute("notification.id", str(notification_id))

        async with httpx.AsyncClient(
            base_url=settings.notification_service_url,
            timeout=30.0,
        ) as client:
            try:
                response = await proxy_request(
                    client=client,
                    method="GET",
                    path=f"/notifications/{notification_id}",
                    request=request,
                )

                if response.status_code == 200:
                    return response.json()

                if response.status_code == 404:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"Notification {notification_id} not found",
                    )

                raise HTTPException(
                    status_code=response.status_code,
                    detail="Failed to get notification",
                )

            except CircuitBreakerOpenError:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Notification service is temporarily unavailable",
                )
            except httpx.RequestError as e:
                logger.error(f"Failed to get notification {notification_id}: {e}")
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Failed to communicate with notification service",
                )


@router.post(
    "/{notification_id}/retry",
    response_model=NotificationResponse,
    responses={
        404: {"model": ErrorResponse, "description": "Notification not found"},
    },
)
async def retry_notification(
    notification_id: UUID,
    request: Request,
    user: UserInfo = Depends(require_permissions("notifications:write")),
    settings: Settings = Depends(get_settings),
):
    """Retry sending a failed notification."""
    with tracer.start_as_current_span("retry_notification") as span:
        span.set_attribute("notification.id", str(notification_id))

        async with httpx.AsyncClient(
            base_url=settings.notification_service_url,
            timeout=30.0,
        ) as client:
            try:
                response = await proxy_request(
                    client=client,
                    method="POST",
                    path=f"/notifications/{notification_id}/retry",
                    request=request,
                )

                if response.status_code == 200:
                    return response.json()

                if response.status_code == 404:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"Notification {notification_id} not found",
                    )

                raise HTTPException(
                    status_code=response.status_code,
                    detail="Failed to retry notification",
                )

            except CircuitBreakerOpenError:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Notification service is temporarily unavailable",
                )
            except httpx.RequestError as e:
                logger.error(f"Failed to retry notification {notification_id}: {e}")
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Failed to communicate with notification service",
                )


@router.delete(
    "/{notification_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        404: {"model": ErrorResponse, "description": "Notification not found"},
    },
)
async def cancel_notification(
    notification_id: UUID,
    request: Request,
    user: UserInfo = Depends(require_permissions("notifications:delete")),
    settings: Settings = Depends(get_settings),
):
    """Cancel a pending notification.

    Only pending notifications can be cancelled.
    """
    with tracer.start_as_current_span("cancel_notification") as span:
        span.set_attribute("notification.id", str(notification_id))

        async with httpx.AsyncClient(
            base_url=settings.notification_service_url,
            timeout=30.0,
        ) as client:
            try:
                response = await proxy_request(
                    client=client,
                    method="DELETE",
                    path=f"/notifications/{notification_id}",
                    request=request,
                )

                if response.status_code == 204:
                    return

                if response.status_code == 404:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"Notification {notification_id} not found",
                    )

                raise HTTPException(
                    status_code=response.status_code,
                    detail="Failed to cancel notification",
                )

            except CircuitBreakerOpenError:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Notification service is temporarily unavailable",
                )
            except httpx.RequestError as e:
                logger.error(f"Failed to cancel notification {notification_id}: {e}")
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Failed to communicate with notification service",
                )
