"""Event publishing service for order events."""

import asyncio
import json
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID, uuid4

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


class EventType:
    """Event type constants."""
    ORDER_CREATED = "order.created"
    ORDER_UPDATED = "order.updated"
    ORDER_CANCELLED = "order.cancelled"
    ORDER_SHIPPED = "order.shipped"
    ORDER_DELIVERED = "order.delivered"


class DeadLetterQueue:
    """In-memory dead letter queue for failed events."""

    def __init__(self, max_size: int = 1000):
        self._queue: List[Dict[str, Any]] = []
        self._max_size = max_size

    def add(self, event: Dict[str, Any], error: str) -> None:
        """Add failed event to dead letter queue."""
        if len(self._queue) >= self._max_size:
            # Remove oldest event
            self._queue.pop(0)

        self._queue.append({
            "event": event,
            "error": error,
            "failed_at": datetime.utcnow().isoformat(),
        })
        logger.warning(f"Event added to DLQ: {event.get('event_type')}")

    def get_all(self) -> List[Dict[str, Any]]:
        """Get all events in dead letter queue."""
        return self._queue.copy()

    def clear(self) -> int:
        """Clear dead letter queue and return count of cleared events."""
        count = len(self._queue)
        self._queue.clear()
        return count

    def size(self) -> int:
        """Get current queue size."""
        return len(self._queue)


class EventPublisher:
    """
    Service for publishing order events to external services.

    Supports retry logic and dead letter handling for failed events.
    """

    def __init__(
        self,
        notification_url: Optional[str] = None,
        retry_attempts: Optional[int] = None,
        retry_delay: Optional[float] = None,
    ):
        """
        Initialize event publisher.

        Args:
            notification_url: URL of the notification service webhook.
            retry_attempts: Number of retry attempts for failed publishes.
            retry_delay: Delay between retries in seconds.
        """
        self.notification_url = notification_url or settings.notification_service_url
        self.retry_attempts = retry_attempts or settings.event_retry_attempts
        self.retry_delay = retry_delay or settings.event_retry_delay
        self.dlq = DeadLetterQueue()
        self._client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        """Get or create HTTP client."""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(10.0),
                headers={"Content-Type": "application/json"},
            )
        return self._client

    async def close(self) -> None:
        """Close HTTP client."""
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    def _build_event(
        self,
        event_type: str,
        order_id: UUID,
        data: Dict[str, Any],
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Build event payload.

        Args:
            event_type: Type of event.
            order_id: Order UUID.
            data: Event data.
            metadata: Optional metadata.

        Returns:
            Event payload dictionary.
        """
        return {
            "event_id": str(uuid4()),
            "event_type": event_type,
            "timestamp": datetime.utcnow().isoformat(),
            "source": "order-service",
            "order_id": str(order_id),
            "data": data,
            "metadata": metadata or {},
        }

    async def _publish_with_retry(self, event: Dict[str, Any]) -> bool:
        """
        Publish event with retry logic.

        Args:
            event: Event payload.

        Returns:
            True if published successfully, False otherwise.
        """
        client = await self._get_client()
        last_error = None

        for attempt in range(self.retry_attempts):
            try:
                response = await client.post(
                    f"{self.notification_url}/webhooks/orders",
                    json=event,
                )
                response.raise_for_status()
                logger.info(
                    f"Event published successfully: {event['event_type']} "
                    f"(attempt {attempt + 1})"
                )
                return True
            except httpx.HTTPStatusError as e:
                last_error = f"HTTP {e.response.status_code}: {e.response.text}"
                logger.warning(
                    f"Event publish failed (attempt {attempt + 1}): {last_error}"
                )
            except httpx.RequestError as e:
                last_error = f"Request error: {str(e)}"
                logger.warning(
                    f"Event publish failed (attempt {attempt + 1}): {last_error}"
                )
            except Exception as e:
                last_error = f"Unexpected error: {str(e)}"
                logger.error(
                    f"Event publish failed (attempt {attempt + 1}): {last_error}"
                )

            if attempt < self.retry_attempts - 1:
                delay = self.retry_delay * (2 ** attempt)  # Exponential backoff
                await asyncio.sleep(delay)

        # All retries failed, add to dead letter queue
        self.dlq.add(event, last_error or "Unknown error")
        return False

    async def publish_order_created(
        self,
        order_id: UUID,
        customer_id: UUID,
        total_amount: float,
        items_count: int,
    ) -> bool:
        """
        Publish order created event.

        Args:
            order_id: Order UUID.
            customer_id: Customer UUID.
            total_amount: Order total.
            items_count: Number of items.

        Returns:
            True if published successfully.
        """
        event = self._build_event(
            event_type=EventType.ORDER_CREATED,
            order_id=order_id,
            data={
                "customer_id": str(customer_id),
                "total_amount": total_amount,
                "items_count": items_count,
            },
        )
        return await self._publish_with_retry(event)

    async def publish_order_updated(
        self,
        order_id: UUID,
        customer_id: UUID,
        changes: Dict[str, Any],
    ) -> bool:
        """
        Publish order updated event.

        Args:
            order_id: Order UUID.
            customer_id: Customer UUID.
            changes: Dictionary of changed fields.

        Returns:
            True if published successfully.
        """
        event = self._build_event(
            event_type=EventType.ORDER_UPDATED,
            order_id=order_id,
            data={
                "customer_id": str(customer_id),
                "changes": changes,
            },
        )
        return await self._publish_with_retry(event)

    async def publish_order_cancelled(
        self,
        order_id: UUID,
        customer_id: UUID,
        reason: Optional[str] = None,
    ) -> bool:
        """
        Publish order cancelled event.

        Args:
            order_id: Order UUID.
            customer_id: Customer UUID.
            reason: Cancellation reason.

        Returns:
            True if published successfully.
        """
        event = self._build_event(
            event_type=EventType.ORDER_CANCELLED,
            order_id=order_id,
            data={
                "customer_id": str(customer_id),
                "reason": reason,
            },
        )
        return await self._publish_with_retry(event)

    def get_dlq_events(self) -> List[Dict[str, Any]]:
        """Get all events in dead letter queue."""
        return self.dlq.get_all()

    def get_dlq_size(self) -> int:
        """Get dead letter queue size."""
        return self.dlq.size()

    def clear_dlq(self) -> int:
        """Clear dead letter queue."""
        return self.dlq.clear()
