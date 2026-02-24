"""Notification API endpoints."""

import logging
from datetime import datetime
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.schemas.notification import (
    BulkNotificationCreate,
    BulkNotificationResponse,
    NotificationCreate,
    NotificationFilter,
    NotificationResponse,
    NotificationStatus,
    NotificationType,
    PaginatedNotificationResponse,
)
from app.services.notification_service import NotificationService

logger = logging.getLogger(__name__)
router = APIRouter()


def get_notification_service(db: AsyncSession = Depends(get_db)) -> NotificationService:
    """Dependency to get notification service."""
    return NotificationService(db)


@router.post(
    "",
    response_model=NotificationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Send a notification",
    description="Create and send a single notification via email, SMS, or webhook.",
)
async def create_notification(
    notification: NotificationCreate,
    send_async: bool = Query(
        default=False,
        description="If true, return immediately and send in background",
    ),
    service: NotificationService = Depends(get_notification_service),
):
    """
    Create and send a notification.

    - **type**: Notification type (email, sms, webhook)
    - **recipient**: Email address, phone number (E.164), or webhook URL
    - **subject**: Subject line (for email)
    - **content**: Notification content
    - **max_attempts**: Maximum retry attempts (1-10)
    - **idempotency_key**: Optional key for deduplication
    - **template_name**: Optional template name
    - **template_data**: Data for template rendering
    """
    try:
        result = await service.create_notification(
            notification,
            send_immediately=not send_async,
        )
        return NotificationResponse.model_validate(result)
    except Exception as e:
        logger.error(f"Error creating notification: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create notification: {str(e)}",
        )


@router.post(
    "/bulk",
    response_model=BulkNotificationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Send multiple notifications",
    description="Create and send multiple notifications in a single request.",
)
async def create_bulk_notifications(
    bulk_request: BulkNotificationCreate,
    send_async: bool = Query(
        default=True,
        description="If true, return immediately and send in background",
    ),
    service: NotificationService = Depends(get_notification_service),
):
    """
    Create and send multiple notifications.

    - **notifications**: List of notifications to create (max 100)
    - **batch_id**: Optional batch identifier for tracking
    """
    notifications = []
    errors = []

    for i, notification_data in enumerate(bulk_request.notifications):
        try:
            notification = await service.create_notification(
                notification_data,
                send_immediately=not send_async,
            )
            notifications.append(NotificationResponse.model_validate(notification))
        except Exception as e:
            errors.append({
                "index": i,
                "error": str(e),
                "notification": notification_data.model_dump(),
            })

    return BulkNotificationResponse(
        batch_id=bulk_request.batch_id,
        total=len(bulk_request.notifications),
        created=len(notifications),
        failed=len(errors),
        notifications=notifications,
        errors=errors,
    )


@router.get(
    "/{notification_id}",
    response_model=NotificationResponse,
    summary="Get notification by ID",
    description="Retrieve a specific notification by its ID.",
)
async def get_notification(
    notification_id: UUID,
    service: NotificationService = Depends(get_notification_service),
):
    """Get a notification by ID."""
    notification = await service.get_notification(notification_id)
    if not notification:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Notification {notification_id} not found",
        )
    return NotificationResponse.model_validate(notification)


@router.get(
    "",
    response_model=PaginatedNotificationResponse,
    summary="List notifications",
    description="List notifications with filtering and pagination.",
)
async def list_notifications(
    type: Optional[NotificationType] = Query(None, description="Filter by type"),
    status_filter: Optional[NotificationStatus] = Query(
        None, alias="status", description="Filter by status"
    ),
    recipient: Optional[str] = Query(None, description="Filter by recipient (partial match)"),
    created_after: Optional[datetime] = Query(None, description="Filter by creation date"),
    created_before: Optional[datetime] = Query(None, description="Filter by creation date"),
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, description="Items per page"),
    service: NotificationService = Depends(get_notification_service),
):
    """
    List notifications with optional filtering.

    - **type**: Filter by notification type
    - **status**: Filter by notification status
    - **recipient**: Filter by recipient (partial match)
    - **created_after**: Filter notifications created after this date
    - **created_before**: Filter notifications created before this date
    - **page**: Page number (default: 1)
    - **page_size**: Items per page (default: 20, max: 100)
    """
    filters = NotificationFilter(
        type=type,
        status=status_filter,
        recipient=recipient,
        created_after=created_after,
        created_before=created_before,
        page=page,
        page_size=page_size,
    )
    return await service.list_notifications(filters)


@router.post(
    "/{notification_id}/retry",
    response_model=NotificationResponse,
    summary="Retry a notification",
    description="Retry sending a failed or pending notification.",
)
async def retry_notification(
    notification_id: UUID,
    service: NotificationService = Depends(get_notification_service),
):
    """
    Retry sending a notification.

    Only failed or retrying notifications can be retried.
    """
    notification = await service.retry_notification(notification_id)
    if not notification:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Notification {notification_id} not found",
        )
    return NotificationResponse.model_validate(notification)


@router.get(
    "/{notification_id}/status",
    summary="Get notification status",
    description="Get the current status of a notification.",
)
async def get_notification_status(
    notification_id: UUID,
    service: NotificationService = Depends(get_notification_service),
):
    """Get the current status of a notification."""
    notification = await service.get_notification(notification_id)
    if not notification:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Notification {notification_id} not found",
        )
    return {
        "id": str(notification.id),
        "status": notification.status,
        "attempts": notification.attempts,
        "max_attempts": notification.max_attempts,
        "last_attempt_at": notification.last_attempt_at,
        "sent_at": notification.sent_at,
        "error_message": notification.error_message,
    }
