"""OrderItem SQLAlchemy model."""

import uuid
from decimal import Decimal

from sqlalchemy import Column, ForeignKey, Integer, Numeric, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.database import Base


class OrderItem(Base):
    """
    Order item model representing a line item in an order.

    Attributes:
        id: Unique identifier (UUID).
        order_id: Foreign key to the parent order.
        product_id: Reference to the product.
        product_name: Name of the product (denormalized for history).
        sku: Product SKU.
        quantity: Number of units ordered.
        unit_price: Price per unit.
        subtotal: Total for this line item (quantity * unit_price).
        order: Relationship to parent order.
    """

    __tablename__ = "order_items"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id = Column(
        UUID(as_uuid=True),
        nullable=False,
        index=True,
    )
    product_name = Column(
        String(255),
        nullable=False,
    )
    sku = Column(
        String(100),
        nullable=True,
    )
    quantity = Column(
        Integer,
        nullable=False,
        default=1,
    )
    unit_price = Column(
        Numeric(precision=10, scale=2),
        nullable=False,
    )
    subtotal = Column(
        Numeric(precision=12, scale=2),
        nullable=False,
    )

    # Relationships
    order = relationship(
        "Order",
        back_populates="items",
    )

    def __repr__(self) -> str:
        return f"<OrderItem(id={self.id}, product_id={self.product_id}, quantity={self.quantity})>"

    def calculate_subtotal(self) -> Decimal:
        """Calculate subtotal for this item."""
        self.subtotal = Decimal(str(self.quantity)) * Decimal(str(self.unit_price))
        return self.subtotal
