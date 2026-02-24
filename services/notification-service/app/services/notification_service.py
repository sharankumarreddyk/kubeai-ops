"""Notification service implementation."""

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID

from jinja2 import Environment, FileSystemLoader, TemplateNotFound, select_autoescape
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.notification import Notification, NotificationStatus, NotificationType
from app.schemas.notification import (
    NotificationCreate,
    NotificationFilter,
    NotificationResponse,
    NotificationStatus as NotificationStatusEnum,
    NotificationType as NotificationTypeEnum,
    PaginatedNotificationResponse,
)
from app.services.email_provider import EmailProvider, EmailSendError, get_email_provider
from app.services.sms_provider import SMSProvider, SMSSendError, get_sms_provider
from app.services.webhook_provider import WebhookProvider, WebhookSendError

logger = logging.getLogger(__name__)
settings = get_settings()


class NotificationService:
    """Service for managing and sending notifications."""

    def __init__(
        self,
        db: AsyncSession,
        email_provider: Optional[EmailProvider] = None,
        sms_provider: Optional[SMSProvider] = None,
        webhook_provider: Optional[WebhookProvider] = None,
    ):
        self.db = db
        self.email_provider = email_provider or get_email_provider()
        self.sms_provider = sms_provider or get_sms_provider()
        self.webhook_provider = webhook_provider or WebhookProvider()

        # Initialize Jinja2 template environment
        try:
            self.template_env = Environment(
                loader=FileSystemLoader(settings.template_dir),
                autoescape=select_autoescape(["html", "xml"]),
            )
        except Exception:
            self.template_env = None
            logger.warning("Template directory not found, template rendering disabled")

    def render_template(
        self,
        template_name: str,
        template_data: dict[str, Any],
    ) -> str:
        """
        Render a template with the given data.

        Args:
            template_name: Name of the template file
            template_data: Data to render in the template

        Returns:
            Rendered template string

        Raises:
            ValueError: If template not found or rendering fails
        """
        if self.template_env is None:
            raise ValueError("Template environment not initialized")

        try:
            template = self.template_env.get_template(template_name)
            return template.render(**template_data)
        except TemplateNotFound:
            raise ValueError(f"Template '{template_name}' not found")
        except Exception as e:
            raise ValueError(f"Error rendering template: {e}")

    async def create_notification(
        self,
        notification_data: NotificationCreate,
        send_immediately: bool = True,
    ) -> Notification:
        """
        Create a new notification.

        Args:
            notification_data: Notification creation data
            send_immediately: Whether to send immediately

        Returns:
            Created notification
        """
        # Check for idempotency
        if notification_data.idempotency_key:
            existing = await self.get_by_idempotency_key(notification_data.idempotency_key)
            if existing:
                logger.info(f"Returning existing notification for idempotency key: {notification_data.idempotency_key}")
                return existing

        # Render template if specified
        content = notification_data.content
        if notification_data.template_name and notification_data.template_data:
            try:
                content = self.render_template(
                    notification_data.template_name,
                    notification_data.template_data,
                )
            except ValueError as e:
                logger.warning(f"Template rendering failed: {e}, using raw content")

        # Create notification record
        notification = Notification(
            type=notification_data.type.value,
            recipient=notification_data.recipient,
            subject=notification_data.subject,
            content=content,
            status=NotificationStatus.PENDING,
            max_attempts=notification_data.max_attempts,
            extra_data=notification_data.metadata,
            idempotency_key=notification_data.idempotency_key,
        )

        self.db.add(notification)
        await self.db.flush()
        await self.db.refresh(notification)

        logger.info(f"Created notification {notification.id} of type {notification.type}")

        # Send immediately if requested
        if send_immediately:
            await self.send_notification(notification)

        return notification

    async def get_notification(self, notification_id: UUID) -> Optional[Notification]:
        """Get a notification by ID."""
        result = await self.db.execute(
            select(Notification).where(Notification.id == notification_id)
        )
        return result.scalar_one_or_none()

    async def get_by_idempotency_key(self, idempotency_key: str) -> Optional[Notification]:
        """Get a notification by idempotency key."""
        result = await self.db.execute(
            select(Notification).where(Notification.idempotency_key == idempotency_key)
        )
        return result.scalar_one_or_none()

    async def list_notifications(
        self,
        filters: NotificationFilter,
    ) -> PaginatedNotificationResponse:
        """List notifications with filtering and pagination."""
        # Build base query
        query = select(Notification)

        # Apply filters
        if filters.type:
            query = query.where(Notification.type == filters.type.value)
        if filters.status:
            query = query.where(Notification.status == filters.status.value)
        if filters.recipient:
            query = query.where(Notification.recipient.ilike(f"%{filters.recipient}%"))
        if filters.created_after:
            query = query.where(Notification.created_at >= filters.created_after)
        if filters.created_before:
            query = query.where(Notification.created_at <= filters.created_before)

        # Get total count
        count_query = select(func.count()).select_from(query.subquery())
        total_result = await self.db.execute(count_query)
        total = total_result.scalar() or 0

        # Apply pagination
        offset = (filters.page - 1) * filters.page_size
        query = query.order_by(Notification.created_at.desc())
        query = query.offset(offset).limit(filters.page_size)

        # Execute query
        result = await self.db.execute(query)
        notifications = result.scalars().all()

        # Calculate total pages
        pages = (total + filters.page_size - 1) // filters.page_size

        return PaginatedNotificationResponse(
            items=[NotificationResponse.model_validate(n) for n in notifications],
            total=total,
            page=filters.page,
            page_size=filters.page_size,
            pages=pages,
        )

    async def send_notification(self, notification: Notification) -> bool:
        """
        Send a notification using the appropriate provider.

        Args:
            notification: Notification to send

        Returns:
            True if sent successfully, False otherwise
        """
        notification.attempts += 1
        notification.last_attempt_at = datetime.now(timezone.utc)
        notification.status = NotificationStatus.RETRYING

        try:
            if notification.type == NotificationType.EMAIL:
                await self._send_email(notification)
            elif notification.type == NotificationType.SMS:
                await self._send_sms(notification)
            elif notification.type == NotificationType.WEBHOOK:
                await self._send_webhook(notification)
            else:
                raise ValueError(f"Unknown notification type: {notification.type}")

            # Mark as sent
            notification.status = NotificationStatus.SENT
            notification.sent_at = datetime.now(timezone.utc)
            notification.error_message = None

            logger.info(f"Notification {notification.id} sent successfully")
            return True

        except (EmailSendError, SMSSendError, WebhookSendError) as e:
            notification.error_message = str(e)

            if notification.attempts >= notification.max_attempts:
                notification.status = NotificationStatus.FAILED
                logger.error(
                    f"Notification {notification.id} failed after {notification.attempts} attempts: {e}"
                )
            else:
                notification.status = NotificationStatus.RETRYING
                logger.warning(
                    f"Notification {notification.id} attempt {notification.attempts} failed: {e}"
                )

            return False

        except Exception as e:
            notification.error_message = str(e)
            notification.status = NotificationStatus.FAILED
            logger.error(f"Unexpected error sending notification {notification.id}: {e}")
            return False

        finally:
            await self.db.flush()

    async def _send_email(self, notification: Notification) -> None:
        """Send email notification."""
        html_body = None
        metadata = notification.extra_data or {}

        # Check if content is HTML
        if notification.content.strip().startswith("<"):
            html_body = notification.content
            # Use stripped HTML as plain text fallback
            import re
            body = re.sub(r"<[^>]+>", "", notification.content)
        else:
            body = notification.content

        await self.email_provider.send(
            to=notification.recipient,
            subject=notification.subject or "Notification",
            body=body,
            html_body=html_body,
            from_email=metadata.get("from_email"),
            from_name=metadata.get("from_name"),
            reply_to=metadata.get("reply_to"),
            cc=metadata.get("cc"),
            bcc=metadata.get("bcc"),
        )

    async def _send_sms(self, notification: Notification) -> None:
        """Send SMS notification."""
        metadata = notification.extra_data or {}

        await self.sms_provider.send(
            to=notification.recipient,
            message=notification.content,
            from_number=metadata.get("from_number"),
        )

    async def _send_webhook(self, notification: Notification) -> None:
        """Send webhook notification."""
        import json

        metadata = notification.extra_data or {}

        # Parse content as JSON payload or wrap in message
        try:
            payload = json.loads(notification.content)
        except json.JSONDecodeError:
            payload = {"message": notification.content}

        await self.webhook_provider.send(
            url=notification.recipient,
            payload=payload,
            headers=metadata.get("headers"),
            include_signature=metadata.get("include_signature", True),
        )

    async def retry_notification(self, notification_id: UUID) -> Optional[Notification]:
        """
        Retry a failed notification.

        Args:
            notification_id: ID of notification to retry

        Returns:
            Updated notification or None if not found
        """
        notification = await self.get_notification(notification_id)
        if not notification:
            return None

        # Only retry failed or retrying notifications
        if notification.status not in (NotificationStatus.FAILED, NotificationStatus.RETRYING):
            logger.warning(
                f"Cannot retry notification {notification_id} with status {notification.status}"
            )
            return notification

        # Reset attempt count if max attempts reached
        if notification.attempts >= notification.max_attempts:
            notification.attempts = 0
            notification.max_attempts = settings.max_retry_attempts

        await self.send_notification(notification)
        return notification

    async def retry_with_backoff(
        self,
        notification: Notification,
        base_delay: Optional[int] = None,
        max_delay: Optional[int] = None,
    ) -> bool:
        """
        Retry notification with exponential backoff.

        Args:
            notification: Notification to retry
            base_delay: Base delay in seconds
            max_delay: Maximum delay in seconds

        Returns:
            True if eventually successful
        """
        base = base_delay or settings.retry_base_delay
        max_d = max_delay or settings.retry_max_delay

        while notification.attempts < notification.max_attempts:
            # Calculate delay with exponential backoff
            delay = min(base * (2 ** notification.attempts), max_d)

            logger.info(f"Waiting {delay} seconds before retry...")
            await asyncio.sleep(delay)

            success = await self.send_notification(notification)
            if success:
                return True

        return False

    async def get_pending_notifications(self, limit: int = 100) -> list[Notification]:
        """Get pending notifications for processing."""
        result = await self.db.execute(
            select(Notification)
            .where(Notification.status.in_([NotificationStatus.PENDING, NotificationStatus.RETRYING]))
            .where(Notification.attempts < Notification.max_attempts)
            .order_by(Notification.created_at)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def bulk_create_notifications(
        self,
        notifications_data: list[NotificationCreate],
        send_immediately: bool = True,
    ) -> list[Notification]:
        """
        Create multiple notifications.

        Args:
            notifications_data: List of notification creation data
            send_immediately: Whether to send immediately

        Returns:
            List of created notifications
        """
        notifications = []
        for data in notifications_data:
            notification = await self.create_notification(data, send_immediately=False)
            notifications.append(notification)

        if send_immediately:
            # Send all notifications concurrently
            await asyncio.gather(
                *[self.send_notification(n) for n in notifications],
                return_exceptions=True,
            )

        return notifications
