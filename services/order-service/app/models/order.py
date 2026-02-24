"""Order SQLAlchemy model."""

import uuid
from datetime import datetime
from typing import List

from sqlalchemy import Column, DateTime, Enum, Numeric, String, Text
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship

from app.database import Base


class OrderStatus:
    """Order status constants."""
    PENDING = "pending"
    CONFIRMED = "confirmed"
    PROCESSING = "processing"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"
    REFUNDED = "refunded"

    @classmethod
    def all(cls) -> List[str]:
        return [
            cls.PENDING,
            cls.CONFIRMED,
            cls.PROCESSING,
            cls.SHIPPED,
            cls.DELIVERED,
            cls.CANCELLED,
            cls.REFUNDED,
        ]


class Order(Base):
    """
    Order model representing a customer order.

    Attributes:
        id: Unique identifier (UUID).
        customer_id: Reference to the customer who placed the order.
        status: Current order status.
        total_amount: Total order amount.
        currency: Currency code (e.g., USD, EUR).
        shipping_address: JSON object with shipping address details.
        billing_address: JSON object with billing address details.
        notes: Optional order notes.
        created_at: Timestamp when order was created.
        updated_at: Timestamp when order was last updated.
        items: Relationship to order items.
    """

    __tablename__ = "orders"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )
    customer_id = Column(
        UUID(as_uuid=True),
        nullable=False,
        index=True,
    )
    status = Column(
        String(50),
        nullable=False,
        default=OrderStatus.PENDING,
        index=True,
    )
    total_amount = Column(
        Numeric(precision=12, scale=2),
        nullable=False,
        default=0,
    )
    currency = Column(
        String(3),
        nullable=False,
        default="USD",
    )
    shipping_address = Column(
        JSONB,
        nullable=True,
    )
    billing_address = Column(
        JSONB,
        nullable=True,
    )
    notes = Column(
        Text,
        nullable=True,
    )
    created_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        index=True,
    )
    updated_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )

    # Relationships
    items = relationship(
        "OrderItem",
        back_populates="order",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    def __repr__(self) -> str:
        return f"<Order(id={self.id}, customer_id={self.customer_id}, status={self.status})>"

    def calculate_total(self) -> None:
        """Calculate and update total amount from order items."""
        self.total_amount = sum(item.subtotal for item in self.items)
