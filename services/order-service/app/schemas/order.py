"""Pydantic schemas for order-related data validation and serialization."""

from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator


class OrderStatus(str, Enum):
    """Order status enumeration."""
    PENDING = "pending"
    CONFIRMED = "confirmed"
    PROCESSING = "processing"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"
    REFUNDED = "refunded"


class AddressSchema(BaseModel):
    """Address schema for shipping and billing addresses."""
    street: str = Field(..., min_length=1, max_length=255)
    city: str = Field(..., min_length=1, max_length=100)
    state: Optional[str] = Field(None, max_length=100)
    postal_code: str = Field(..., min_length=1, max_length=20)
    country: str = Field(..., min_length=2, max_length=2)  # ISO 3166-1 alpha-2
    phone: Optional[str] = Field(None, max_length=20)

    class Config:
        json_schema_extra = {
            "example": {
                "street": "123 Main St",
                "city": "New York",
                "state": "NY",
                "postal_code": "10001",
                "country": "US",
                "phone": "+1-555-123-4567",
            }
        }


class OrderItemCreate(BaseModel):
    """Schema for creating an order item."""
    product_id: UUID
    product_name: str = Field(..., min_length=1, max_length=255)
    sku: Optional[str] = Field(None, max_length=100)
    quantity: int = Field(..., ge=1, le=10000)
    unit_price: Decimal = Field(..., ge=0, decimal_places=2)

    @field_validator("unit_price")
    @classmethod
    def validate_price(cls, v: Decimal) -> Decimal:
        if v < 0:
            raise ValueError("Unit price cannot be negative")
        return round(v, 2)

    class Config:
        json_schema_extra = {
            "example": {
                "product_id": "550e8400-e29b-41d4-a716-446655440000",
                "product_name": "Widget Pro",
                "sku": "WGT-PRO-001",
                "quantity": 2,
                "unit_price": "29.99",
            }
        }


class OrderItemResponse(BaseModel):
    """Schema for order item response."""
    id: UUID
    order_id: UUID
    product_id: UUID
    product_name: str
    sku: Optional[str] = None
    quantity: int
    unit_price: Decimal
    subtotal: Decimal

    class Config:
        from_attributes = True


class OrderCreate(BaseModel):
    """Schema for creating a new order."""
    customer_id: UUID
    items: List[OrderItemCreate] = Field(..., min_length=1)
    shipping_address: AddressSchema
    billing_address: Optional[AddressSchema] = None
    currency: str = Field(default="USD", min_length=3, max_length=3)
    notes: Optional[str] = Field(None, max_length=1000)

    @model_validator(mode="after")
    def set_billing_address(self):
        """Set billing address to shipping address if not provided."""
        if self.billing_address is None:
            self.billing_address = self.shipping_address
        return self

    class Config:
        json_schema_extra = {
            "example": {
                "customer_id": "550e8400-e29b-41d4-a716-446655440001",
                "items": [
                    {
                        "product_id": "550e8400-e29b-41d4-a716-446655440000",
                        "product_name": "Widget Pro",
                        "quantity": 2,
                        "unit_price": "29.99",
                    }
                ],
                "shipping_address": {
                    "street": "123 Main St",
                    "city": "New York",
                    "state": "NY",
                    "postal_code": "10001",
                    "country": "US",
                },
                "currency": "USD",
            }
        }


class OrderUpdate(BaseModel):
    """Schema for updating an existing order."""
    status: Optional[OrderStatus] = None
    shipping_address: Optional[AddressSchema] = None
    billing_address: Optional[AddressSchema] = None
    notes: Optional[str] = Field(None, max_length=1000)

    class Config:
        json_schema_extra = {
            "example": {
                "status": "confirmed",
                "notes": "Customer requested express shipping",
            }
        }


class OrderResponse(BaseModel):
    """Schema for order response."""
    id: UUID
    customer_id: UUID
    status: OrderStatus
    total_amount: Decimal
    currency: str
    shipping_address: Optional[dict] = None
    billing_address: Optional[dict] = None
    notes: Optional[str] = None
    items: List[OrderItemResponse] = []
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class PaginationParams(BaseModel):
    """Pagination parameters."""
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size

    @property
    def limit(self) -> int:
        return self.page_size


class OrderFilter(BaseModel):
    """Order filtering parameters."""
    customer_id: Optional[UUID] = None
    status: Optional[OrderStatus] = None
    min_total: Optional[Decimal] = Field(None, ge=0)
    max_total: Optional[Decimal] = Field(None, ge=0)
    created_after: Optional[datetime] = None
    created_before: Optional[datetime] = None

    @model_validator(mode="after")
    def validate_date_range(self):
        if self.created_after and self.created_before:
            if self.created_after > self.created_before:
                raise ValueError("created_after must be before created_before")
        return self

    @model_validator(mode="after")
    def validate_total_range(self):
        if self.min_total and self.max_total:
            if self.min_total > self.max_total:
                raise ValueError("min_total must be less than max_total")
        return self


class OrderListResponse(BaseModel):
    """Paginated list of orders response."""
    items: List[OrderResponse]
    total: int
    page: int
    page_size: int
    total_pages: int

    @classmethod
    def create(
        cls,
        items: List[OrderResponse],
        total: int,
        page: int,
        page_size: int,
    ) -> "OrderListResponse":
        total_pages = (total + page_size - 1) // page_size
        return cls(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )
