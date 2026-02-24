"""Pydantic schemas for API Gateway requests and responses."""

from datetime import datetime
from enum import Enum
from typing import Any, Generic, Optional, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


# Generic type for pagination
T = TypeVar("T")


class OrderStatus(str, Enum):
    """Order status enumeration."""

    PENDING = "pending"
    CONFIRMED = "confirmed"
    PROCESSING = "processing"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


class NotificationType(str, Enum):
    """Notification type enumeration."""

    EMAIL = "email"
    SMS = "sms"
    PUSH = "push"
    WEBHOOK = "webhook"


class NotificationStatus(str, Enum):
    """Notification status enumeration."""

    PENDING = "pending"
    SENT = "sent"
    DELIVERED = "delivered"
    FAILED = "failed"


# Base schemas
class TimestampMixin(BaseModel):
    """Mixin for timestamp fields."""

    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: Optional[datetime] = None


# Order schemas
class OrderItemBase(BaseModel):
    """Base order item schema."""

    product_id: str = Field(..., min_length=1, max_length=100)
    product_name: str = Field(..., min_length=1, max_length=255)
    quantity: int = Field(..., ge=1, le=1000)
    unit_price: float = Field(..., ge=0)

    model_config = ConfigDict(str_strip_whitespace=True)


class OrderItemCreate(OrderItemBase):
    """Schema for creating an order item."""

    pass


class OrderItemResponse(OrderItemBase):
    """Schema for order item response."""

    total_price: float = Field(..., ge=0)


class OrderBase(BaseModel):
    """Base order schema."""

    customer_id: str = Field(..., min_length=1, max_length=100)
    shipping_address: str = Field(..., min_length=10, max_length=500)
    notes: Optional[str] = Field(None, max_length=1000)

    model_config = ConfigDict(str_strip_whitespace=True)


class OrderCreate(OrderBase):
    """Schema for creating an order."""

    items: list[OrderItemCreate] = Field(..., min_length=1, max_length=100)

    @field_validator("items")
    @classmethod
    def validate_items(cls, v: list[OrderItemCreate]) -> list[OrderItemCreate]:
        """Validate order items."""
        if not v:
            raise ValueError("Order must have at least one item")
        return v


class OrderUpdate(BaseModel):
    """Schema for updating an order."""

    status: Optional[OrderStatus] = None
    shipping_address: Optional[str] = Field(None, min_length=10, max_length=500)
    notes: Optional[str] = Field(None, max_length=1000)

    model_config = ConfigDict(str_strip_whitespace=True)


class OrderResponse(OrderBase, TimestampMixin):
    """Schema for order response."""

    id: UUID
    order_number: str
    status: OrderStatus
    items: list[OrderItemResponse]
    subtotal: float
    tax: float
    total: float

    model_config = ConfigDict(from_attributes=True)


class OrderListResponse(BaseModel):
    """Schema for order list response."""

    id: UUID
    order_number: str
    customer_id: str
    status: OrderStatus
    total: float
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# Notification schemas
class NotificationBase(BaseModel):
    """Base notification schema."""

    recipient: str = Field(..., min_length=1, max_length=255)
    subject: Optional[str] = Field(None, max_length=255)
    message: str = Field(..., min_length=1, max_length=10000)
    notification_type: NotificationType

    model_config = ConfigDict(str_strip_whitespace=True)


class NotificationCreate(NotificationBase):
    """Schema for creating a notification."""

    metadata: Optional[dict[str, Any]] = Field(default_factory=dict)
    scheduled_at: Optional[datetime] = None

    @field_validator("recipient")
    @classmethod
    def validate_recipient(cls, v: str, info) -> str:
        """Validate recipient based on notification type."""
        # Basic validation - more specific validation would depend on type
        return v


class NotificationResponse(NotificationBase, TimestampMixin):
    """Schema for notification response."""

    id: UUID
    status: NotificationStatus
    sent_at: Optional[datetime] = None
    delivered_at: Optional[datetime] = None
    error_message: Optional[str] = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    model_config = ConfigDict(from_attributes=True)


class NotificationBulkCreate(BaseModel):
    """Schema for creating bulk notifications."""

    notifications: list[NotificationCreate] = Field(..., min_length=1, max_length=100)


class NotificationBulkResponse(BaseModel):
    """Schema for bulk notification response."""

    total: int
    successful: int
    failed: int
    notifications: list[NotificationResponse]


# Pagination schemas
class PaginationParams(BaseModel):
    """Pagination parameters."""

    page: int = Field(default=1, ge=1, description="Page number")
    page_size: int = Field(
        default=20, ge=1, le=100, description="Items per page"
    )

    @property
    def offset(self) -> int:
        """Calculate offset for database query."""
        return (self.page - 1) * self.page_size


class PaginatedResponse(BaseModel, Generic[T]):
    """Generic paginated response."""

    items: list[T]
    total: int = Field(..., ge=0, description="Total number of items")
    page: int = Field(..., ge=1, description="Current page number")
    page_size: int = Field(..., ge=1, description="Items per page")
    total_pages: int = Field(..., ge=0, description="Total number of pages")
    has_next: bool = Field(..., description="Whether there is a next page")
    has_previous: bool = Field(..., description="Whether there is a previous page")

    @classmethod
    def create(
        cls,
        items: list[T],
        total: int,
        page: int,
        page_size: int,
    ) -> "PaginatedResponse[T]":
        """Create a paginated response."""
        total_pages = (total + page_size - 1) // page_size if total > 0 else 0
        return cls(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
            has_next=page < total_pages,
            has_previous=page > 1,
        )


# Error schemas
class ErrorDetail(BaseModel):
    """Error detail schema."""

    field: Optional[str] = None
    message: str
    code: Optional[str] = None


class ErrorResponse(BaseModel):
    """Standard error response schema."""

    error: str = Field(..., description="Error type")
    message: str = Field(..., description="Human-readable error message")
    details: Optional[list[ErrorDetail]] = None
    request_id: Optional[str] = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "error": "validation_error",
                "message": "Request validation failed",
                "details": [
                    {
                        "field": "customer_id",
                        "message": "Field is required",
                        "code": "missing",
                    }
                ],
                "request_id": "req_abc123",
                "timestamp": "2024-01-15T10:30:00Z",
            }
        }
    )


# Health check schemas
class ServiceHealth(BaseModel):
    """Individual service health status."""

    name: str
    status: str = Field(..., pattern="^(healthy|unhealthy|degraded)$")
    latency_ms: Optional[float] = None
    message: Optional[str] = None


class HealthResponse(BaseModel):
    """Health check response schema."""

    status: str = Field(..., pattern="^(healthy|unhealthy|degraded)$")
    version: str
    environment: str
    services: list[ServiceHealth] = Field(default_factory=list)
    timestamp: datetime = Field(default_factory=datetime.utcnow)


# User/Auth schemas
class UserInfo(BaseModel):
    """User information extracted from JWT."""

    user_id: str
    username: str
    email: Optional[str] = None
    roles: list[str] = Field(default_factory=list)
    permissions: list[str] = Field(default_factory=list)


class TokenPayload(BaseModel):
    """JWT token payload schema."""

    sub: str  # Subject (user_id)
    username: str
    email: Optional[str] = None
    roles: list[str] = Field(default_factory=list)
    permissions: list[str] = Field(default_factory=list)
    exp: datetime
    iat: datetime
    jti: Optional[str] = None  # JWT ID for token revocation
