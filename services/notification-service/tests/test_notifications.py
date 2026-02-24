"""Tests for notification endpoints and service."""

import pytest
from uuid import uuid4

from httpx import AsyncClient

from app.schemas.notification import NotificationCreate, NotificationType, NotificationStatus
from app.services.notification_service import NotificationService


class TestNotificationEndpoints:
    """Tests for notification API endpoints."""

    @pytest.mark.asyncio
    async def test_create_email_notification(
        self,
        async_client: AsyncClient,
        sample_email_notification: dict,
    ):
        """Test creating an email notification."""
        response = await async_client.post(
            "/notifications",
            json=sample_email_notification,
        )

        assert response.status_code == 201
        data = response.json()
        assert data["type"] == "email"
        assert data["recipient"] == sample_email_notification["recipient"]
        assert data["subject"] == sample_email_notification["subject"]
        assert data["status"] in ["sent", "pending", "retrying"]

    @pytest.mark.asyncio
    async def test_create_sms_notification(
        self,
        async_client: AsyncClient,
        sample_sms_notification: dict,
    ):
        """Test creating an SMS notification."""
        response = await async_client.post(
            "/notifications",
            json=sample_sms_notification,
        )

        assert response.status_code == 201
        data = response.json()
        assert data["type"] == "sms"
        assert data["recipient"] == sample_sms_notification["recipient"]

    @pytest.mark.asyncio
    async def test_create_webhook_notification(
        self,
        async_client: AsyncClient,
        sample_webhook_notification: dict,
    ):
        """Test creating a webhook notification."""
        response = await async_client.post(
            "/notifications",
            json=sample_webhook_notification,
        )

        assert response.status_code == 201
        data = response.json()
        assert data["type"] == "webhook"
        assert data["recipient"] == sample_webhook_notification["recipient"]

    @pytest.mark.asyncio
    async def test_get_notification(
        self,
        async_client: AsyncClient,
        sample_email_notification: dict,
    ):
        """Test getting a notification by ID."""
        # Create notification
        create_response = await async_client.post(
            "/notifications",
            json=sample_email_notification,
        )
        notification_id = create_response.json()["id"]

        # Get notification
        response = await async_client.get(f"/notifications/{notification_id}")

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == notification_id
        assert data["type"] == "email"

    @pytest.mark.asyncio
    async def test_get_notification_not_found(self, async_client: AsyncClient):
        """Test getting a non-existent notification."""
        response = await async_client.get(f"/notifications/{uuid4()}")

        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_list_notifications(
        self,
        async_client: AsyncClient,
        sample_email_notification: dict,
    ):
        """Test listing notifications."""
        # Create a few notifications
        for _ in range(3):
            await async_client.post("/notifications", json=sample_email_notification)

        # List notifications
        response = await async_client.get("/notifications")

        assert response.status_code == 200
        data = response.json()
        assert "items" in data
        assert "total" in data
        assert "page" in data
        assert "page_size" in data
        assert len(data["items"]) >= 3

    @pytest.mark.asyncio
    async def test_list_notifications_with_filters(
        self,
        async_client: AsyncClient,
        sample_email_notification: dict,
        sample_sms_notification: dict,
    ):
        """Test listing notifications with filters."""
        # Create different notification types
        await async_client.post("/notifications", json=sample_email_notification)
        await async_client.post("/notifications", json=sample_sms_notification)

        # Filter by type
        response = await async_client.get("/notifications?type=email")

        assert response.status_code == 200
        data = response.json()
        for item in data["items"]:
            assert item["type"] == "email"

    @pytest.mark.asyncio
    async def test_list_notifications_pagination(
        self,
        async_client: AsyncClient,
        sample_email_notification: dict,
    ):
        """Test notification list pagination."""
        # Create multiple notifications
        for _ in range(5):
            await async_client.post("/notifications", json=sample_email_notification)

        # Get first page
        response = await async_client.get("/notifications?page=1&page_size=2")

        assert response.status_code == 200
        data = response.json()
        assert len(data["items"]) == 2
        assert data["page"] == 1
        assert data["page_size"] == 2

    @pytest.mark.asyncio
    async def test_retry_notification(
        self,
        async_client: AsyncClient,
        sample_email_notification: dict,
    ):
        """Test retrying a notification."""
        # Create notification
        create_response = await async_client.post(
            "/notifications",
            json=sample_email_notification,
        )
        notification_id = create_response.json()["id"]

        # Retry notification
        response = await async_client.post(f"/notifications/{notification_id}/retry")

        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_bulk_create_notifications(
        self,
        async_client: AsyncClient,
        sample_email_notification: dict,
        sample_sms_notification: dict,
    ):
        """Test bulk notification creation."""
        bulk_request = {
            "notifications": [
                sample_email_notification,
                sample_sms_notification,
            ],
            "batch_id": "test-batch-1",
        }

        response = await async_client.post("/notifications/bulk", json=bulk_request)

        assert response.status_code == 201
        data = response.json()
        assert data["batch_id"] == "test-batch-1"
        assert data["total"] == 2
        assert data["created"] == 2
        assert data["failed"] == 0

    @pytest.mark.asyncio
    async def test_idempotency(
        self,
        async_client: AsyncClient,
        sample_email_notification: dict,
    ):
        """Test idempotency key handling."""
        sample_email_notification["idempotency_key"] = "unique-key-123"

        # Create first notification
        response1 = await async_client.post("/notifications", json=sample_email_notification)
        assert response1.status_code == 201
        id1 = response1.json()["id"]

        # Create second with same idempotency key
        response2 = await async_client.post("/notifications", json=sample_email_notification)
        assert response2.status_code == 201
        id2 = response2.json()["id"]

        # Should return same notification
        assert id1 == id2


class TestNotificationService:
    """Tests for NotificationService."""

    @pytest.mark.asyncio
    async def test_create_notification(
        self,
        notification_service: NotificationService,
    ):
        """Test creating a notification through the service."""
        notification_data = NotificationCreate(
            type=NotificationType.EMAIL,
            recipient="test@example.com",
            subject="Test",
            content="Test content",
        )

        notification = await notification_service.create_notification(
            notification_data,
            send_immediately=False,
        )

        assert notification is not None
        assert notification.type == "email"
        assert notification.recipient == "test@example.com"
        assert notification.status == "pending"

    @pytest.mark.asyncio
    async def test_send_email_notification(
        self,
        notification_service: NotificationService,
        mock_email_provider,
    ):
        """Test sending an email notification."""
        notification_data = NotificationCreate(
            type=NotificationType.EMAIL,
            recipient="test@example.com",
            subject="Test",
            content="Test content",
        )

        notification = await notification_service.create_notification(
            notification_data,
            send_immediately=True,
        )

        assert notification.status == "sent"
        assert len(mock_email_provider.sent_emails) == 1
        assert mock_email_provider.sent_emails[0]["to"] == "test@example.com"

    @pytest.mark.asyncio
    async def test_send_sms_notification(
        self,
        notification_service: NotificationService,
        mock_sms_provider,
    ):
        """Test sending an SMS notification."""
        notification_data = NotificationCreate(
            type=NotificationType.SMS,
            recipient="+1234567890",
            content="Test SMS",
        )

        notification = await notification_service.create_notification(
            notification_data,
            send_immediately=True,
        )

        assert notification.status == "sent"
        assert len(mock_sms_provider.sent_messages) == 1
        assert mock_sms_provider.sent_messages[0]["to"] == "+1234567890"

    @pytest.mark.asyncio
    async def test_notification_retry_on_failure(
        self,
        notification_service: NotificationService,
        mock_email_provider,
    ):
        """Test notification retry on failure."""
        # Configure mock to fail
        mock_email_provider.set_should_fail(True, "Simulated failure")

        notification_data = NotificationCreate(
            type=NotificationType.EMAIL,
            recipient="test@example.com",
            subject="Test",
            content="Test content",
            max_attempts=3,
        )

        notification = await notification_service.create_notification(
            notification_data,
            send_immediately=True,
        )

        assert notification.status == "retrying"
        assert notification.attempts == 1
        assert notification.error_message == "Simulated failure"

    @pytest.mark.asyncio
    async def test_notification_max_attempts_exceeded(
        self,
        notification_service: NotificationService,
        mock_email_provider,
    ):
        """Test notification fails after max attempts."""
        mock_email_provider.set_should_fail(True, "Simulated failure")

        notification_data = NotificationCreate(
            type=NotificationType.EMAIL,
            recipient="test@example.com",
            subject="Test",
            content="Test content",
            max_attempts=1,
        )

        notification = await notification_service.create_notification(
            notification_data,
            send_immediately=True,
        )

        assert notification.status == "failed"
        assert notification.attempts == 1

    @pytest.mark.asyncio
    async def test_bulk_create(
        self,
        notification_service: NotificationService,
        mock_email_provider,
    ):
        """Test bulk notification creation."""
        notifications_data = [
            NotificationCreate(
                type=NotificationType.EMAIL,
                recipient=f"test{i}@example.com",
                subject=f"Test {i}",
                content=f"Content {i}",
            )
            for i in range(3)
        ]

        notifications = await notification_service.bulk_create_notifications(
            notifications_data,
            send_immediately=True,
        )

        assert len(notifications) == 3
        assert len(mock_email_provider.sent_emails) == 3


class TestOrderEvents:
    """Tests for order event processing."""

    @pytest.mark.asyncio
    async def test_process_order_created_event(
        self,
        async_client: AsyncClient,
        sample_order_event: dict,
    ):
        """Test processing order created event."""
        response = await async_client.post(
            "/events/orders",
            json=sample_order_event,
        )

        assert response.status_code == 201
        data = response.json()
        assert data["status"] == "processed"
        assert data["notifications_created"] >= 1

    @pytest.mark.asyncio
    async def test_process_order_cancelled_event(
        self,
        async_client: AsyncClient,
        sample_order_event: dict,
    ):
        """Test processing order cancelled event."""
        sample_order_event["event_type"] = "order_cancelled"

        response = await async_client.post(
            "/events/orders",
            json=sample_order_event,
        )

        assert response.status_code == 201
        data = response.json()
        assert data["status"] == "processed"

    @pytest.mark.asyncio
    async def test_process_order_event_idempotency(
        self,
        async_client: AsyncClient,
        sample_order_event: dict,
    ):
        """Test order event idempotency."""
        # Process same event twice
        await async_client.post("/events/orders", json=sample_order_event)
        response = await async_client.post("/events/orders", json=sample_order_event)

        assert response.status_code == 201
        # Should not create duplicate notifications due to idempotency key

    @pytest.mark.asyncio
    async def test_process_order_event_batch(
        self,
        async_client: AsyncClient,
        sample_order_event: dict,
    ):
        """Test batch order event processing."""
        events = [
            {**sample_order_event, "event_id": f"evt-{i}"}
            for i in range(3)
        ]

        response = await async_client.post("/events/orders/batch", json=events)

        assert response.status_code == 201
        data = response.json()
        assert len(data) == 3
        for result in data:
            assert result["status"] == "processed"
