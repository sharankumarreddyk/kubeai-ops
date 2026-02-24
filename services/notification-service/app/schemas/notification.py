"""Pydantic schemas for notifications."""

from datetime import datetime
from enum import Enum
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class NotificationType(str, Enum):
    """Notification type enumeration."""

    EMAIL = "email"
    SMS = "sms"
    WEBHOOK = "webhook"


class NotificationStatus(str, Enum):
    """Notification status enumeration."""

    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    RETRYING = "retrying"


class NotificationBase(BaseModel):
    """Base schema for notifications."""

    type: NotificationType = Field(..., description="Type of notification")
    recipient: str = Field(
        ...,
        min_length=1,
        max_length=255,
        description="Recipient (email, phone number, or webhook URL)",
    )
    subject: Optional[str] = Field(
        None,
        max_length=500,
        description="Subject line (for email)",
    )
    content: str = Field(..., min_length=1, description="Notification content")
    metadata: Optional[dict[str, Any]] = Field(
        default_factory=dict,
        description="Additional metadata",
        alias="extra_data",
    )

    @field_validator("recipient")
    @classmethod
    def validate_recipient(cls, v: str, info) -> str:
        """Validate recipient based on notification type."""
        # Additional validation can be done based on type
        return v.strip()


class NotificationCreate(NotificationBase):
    """Schema for creating a notification."""

    max_attempts: int = Field(
        default=3,
        ge=1,
        le=10,
        description="Maximum number of retry attempts",
    )
    idempotency_key: Optional[str] = Field(
        None,
        max_length=255,
        description="Idempotency key for deduplication",
    )
    template_name: Optional[str] = Field(
        None,
        description="Template name for rendering content",
    )
    template_data: Optional[dict[str, Any]] = Field(
        None,
        description="Data for template rendering",
    )


class NotificationUpdate(BaseModel):
    """Schema for updating a notification."""

    status: Optional[NotificationStatus] = None
    error_message: Optional[str] = None
    extra_data: Optional[dict[str, Any]] = None


class NotificationResponse(BaseModel):
    """Schema for notification response."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    type: NotificationType
    recipient: str
    subject: Optional[str]
    content: str
    status: NotificationStatus
    attempts: int
    max_attempts: int
    last_attempt_at: Optional[datetime]
    error_message: Optional[str]
    extra_data: Optional[dict[str, Any]]
    idempotency_key: Optional[str]
    created_at: datetime
    sent_at: Optional[datetime]


class NotificationFilter(BaseModel):
    """Schema for filtering notifications."""

    type: Optional[NotificationType] = None
    status: Optional[NotificationStatus] = None
    recipient: Optional[str] = None
    created_after: Optional[datetime] = None
    created_before: Optional[datetime] = None
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)


class BulkNotificationCreate(BaseModel):
    """Schema for creating multiple notifications."""

    notifications: list[NotificationCreate] = Field(
        ...,
        min_length=1,
        max_length=100,
        description="List of notifications to create",
    )
    batch_id: Optional[str] = Field(
        None,
        description="Optional batch identifier",
    )


class BulkNotificationResponse(BaseModel):
    """Schema for bulk notification creation response."""

    batch_id: Optional[str]
    total: int
    created: int
    failed: int
    notifications: list[NotificationResponse]
    errors: list[dict[str, Any]]


class PaginatedNotificationResponse(BaseModel):
    """Schema for paginated notification list response."""

    items: list[NotificationResponse]
    total: int
    page: int
    page_size: int
    pages: int
