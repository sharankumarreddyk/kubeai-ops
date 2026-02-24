"""Order events consumer for generating notifications."""

import hashlib
import logging
from datetime import datetime
from enum import Enum
from typing import Any, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Header, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.schemas.notification import NotificationCreate, NotificationType
from app.services.notification_service import NotificationService

logger = logging.getLogger(__name__)
router = APIRouter()
settings = get_settings()


class OrderEventType(str, Enum):
    """Order event types."""

    ORDER_CREATED = "order_created"
    ORDER_UPDATED = "order_updated"
    ORDER_CANCELLED = "order_cancelled"
    ORDER_SHIPPED = "order_shipped"
    ORDER_DELIVERED = "order_delivered"
    ORDER_REFUNDED = "order_refunded"


class OrderEventPayload(BaseModel):
    """Order event payload schema."""

    event_id: str = Field(..., description="Unique event identifier")
    event_type: OrderEventType = Field(..., description="Type of order event")
    timestamp: datetime = Field(..., description="Event timestamp")
    order_id: UUID = Field(..., description="Order ID")
    customer_email: Optional[str] = Field(None, description="Customer email")
    customer_phone: Optional[str] = Field(None, description="Customer phone")
    order_data: dict[str, Any] = Field(default_factory=dict, description="Order details")
    metadata: dict[str, Any] = Field(default_factory=dict, description="Additional metadata")


class OrderEventResponse(BaseModel):
    """Response for order event processing."""

    event_id: str
    status: str
    notifications_created: int
    message: str


def get_notification_service(db: AsyncSession = Depends(get_db)) -> NotificationService:
    """Dependency to get notification service."""
    return NotificationService(db)


def generate_idempotency_key(event_id: str, notification_type: str) -> str:
    """Generate an idempotency key for an event notification."""
    return hashlib.sha256(f"{event_id}:{notification_type}".encode()).hexdigest()


def get_email_template(event_type: OrderEventType, order_data: dict) -> tuple[str, str]:
    """
    Get email subject and content for an order event.

    Returns:
        Tuple of (subject, content)
    """
    order_id = order_data.get("order_id", "N/A")
    order_total = order_data.get("total", "N/A")

    templates = {
        OrderEventType.ORDER_CREATED: (
            f"Order Confirmation - #{order_id}",
            f"""
Thank you for your order!

Order Details:
- Order ID: {order_id}
- Total: ${order_total}

We'll send you an update when your order ships.

Thank you for shopping with us!
            """.strip(),
        ),
        OrderEventType.ORDER_UPDATED: (
            f"Order Update - #{order_id}",
            f"""
Your order has been updated.

Order ID: {order_id}

Please check your account for the latest details.
            """.strip(),
        ),
        OrderEventType.ORDER_CANCELLED: (
            f"Order Cancelled - #{order_id}",
            f"""
Your order has been cancelled.

Order ID: {order_id}

If you did not request this cancellation, please contact support.
            """.strip(),
        ),
        OrderEventType.ORDER_SHIPPED: (
            f"Your Order Has Shipped - #{order_id}",
            f"""
Great news! Your order has shipped.

Order ID: {order_id}
Tracking Number: {order_data.get("tracking_number", "N/A")}

You can track your package using the tracking number above.
            """.strip(),
        ),
        OrderEventType.ORDER_DELIVERED: (
            f"Order Delivered - #{order_id}",
            f"""
Your order has been delivered!

Order ID: {order_id}

We hope you enjoy your purchase. Please let us know if you have any questions.
            """.strip(),
        ),
        OrderEventType.ORDER_REFUNDED: (
            f"Refund Processed - #{order_id}",
            f"""
Your refund has been processed.

Order ID: {order_id}
Refund Amount: ${order_data.get("refund_amount", order_total)}

The refund should appear in your account within 5-10 business days.
            """.strip(),
        ),
    }

    return templates.get(
        event_type,
        (f"Order Update - #{order_id}", f"Your order {order_id} has been updated."),
    )


def get_sms_content(event_type: OrderEventType, order_data: dict) -> str:
    """Get SMS content for an order event."""
    order_id = order_data.get("order_id", "N/A")

    templates = {
        OrderEventType.ORDER_CREATED: f"Order #{order_id} confirmed! Thank you for your purchase.",
        OrderEventType.ORDER_UPDATED: f"Order #{order_id} has been updated. Check your email for details.",
        OrderEventType.ORDER_CANCELLED: f"Order #{order_id} has been cancelled.",
        OrderEventType.ORDER_SHIPPED: f"Order #{order_id} shipped! Track: {order_data.get('tracking_number', 'N/A')}",
        OrderEventType.ORDER_DELIVERED: f"Order #{order_id} delivered! Enjoy your purchase.",
        OrderEventType.ORDER_REFUNDED: f"Refund for order #{order_id} processed.",
    }

    return templates.get(event_type, f"Order #{order_id} update. Check your email.")


@router.post(
    "/orders",
    response_model=OrderEventResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Process order event",
    description="Receive and process order events to generate notifications.",
)
async def process_order_event(
    event: OrderEventPayload,
    x_idempotency_key: Optional[str] = Header(None),
    service: NotificationService = Depends(get_notification_service),
):
    """
    Process an order event and generate appropriate notifications.

    This endpoint receives events from the order service and generates
    email and/or SMS notifications based on the event type.
    """
    logger.info(f"Processing order event: {event.event_type} for order {event.order_id}")

    notifications_created = 0
    order_data = {
        "order_id": str(event.order_id),
        **event.order_data,
    }

    # Generate email notification if customer email is available
    if event.customer_email:
        subject, content = get_email_template(event.event_type, order_data)
        idempotency_key = generate_idempotency_key(event.event_id, "email")

        try:
            notification = NotificationCreate(
                type=NotificationType.EMAIL,
                recipient=event.customer_email,
                subject=subject,
                content=content,
                metadata={
                    "event_id": event.event_id,
                    "event_type": event.event_type.value,
                    "order_id": str(event.order_id),
                },
                idempotency_key=idempotency_key,
            )
            await service.create_notification(notification)
            notifications_created += 1
            logger.info(f"Email notification created for event {event.event_id}")
        except Exception as e:
            logger.error(f"Failed to create email notification: {e}")

    # Generate SMS notification if customer phone is available
    if event.customer_phone:
        content = get_sms_content(event.event_type, order_data)
        idempotency_key = generate_idempotency_key(event.event_id, "sms")

        try:
            notification = NotificationCreate(
                type=NotificationType.SMS,
                recipient=event.customer_phone,
                content=content,
                metadata={
                    "event_id": event.event_id,
                    "event_type": event.event_type.value,
                    "order_id": str(event.order_id),
                },
                idempotency_key=idempotency_key,
            )
            await service.create_notification(notification)
            notifications_created += 1
            logger.info(f"SMS notification created for event {event.event_id}")
        except Exception as e:
            logger.error(f"Failed to create SMS notification: {e}")

    # Handle webhook notifications from metadata
    webhook_url = event.metadata.get("webhook_url")
    if webhook_url:
        idempotency_key = generate_idempotency_key(event.event_id, "webhook")

        try:
            import json

            notification = NotificationCreate(
                type=NotificationType.WEBHOOK,
                recipient=webhook_url,
                content=json.dumps({
                    "event_type": event.event_type.value,
                    "order_id": str(event.order_id),
                    "timestamp": event.timestamp.isoformat(),
                    "data": order_data,
                }),
                metadata={
                    "event_id": event.event_id,
                    "event_type": event.event_type.value,
                    "order_id": str(event.order_id),
                },
                idempotency_key=idempotency_key,
            )
            await service.create_notification(notification)
            notifications_created += 1
            logger.info(f"Webhook notification created for event {event.event_id}")
        except Exception as e:
            logger.error(f"Failed to create webhook notification: {e}")

    return OrderEventResponse(
        event_id=event.event_id,
        status="processed",
        notifications_created=notifications_created,
        message=f"Successfully processed event and created {notifications_created} notification(s)",
    )


@router.post(
    "/orders/batch",
    response_model=list[OrderEventResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Process multiple order events",
    description="Receive and process multiple order events in a single request.",
)
async def process_order_events_batch(
    events: list[OrderEventPayload],
    service: NotificationService = Depends(get_notification_service),
):
    """Process multiple order events."""
    if len(events) > 100:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Maximum 100 events per batch",
        )

    results = []
    for event in events:
        try:
            result = await process_order_event(event, service=service)
            results.append(result)
        except Exception as e:
            logger.error(f"Failed to process event {event.event_id}: {e}")
            results.append(
                OrderEventResponse(
                    event_id=event.event_id,
                    status="failed",
                    notifications_created=0,
                    message=str(e),
                )
            )

    return results
