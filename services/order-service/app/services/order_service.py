"""Order business logic service."""

import logging
from decimal import Decimal
from typing import Dict, List, Optional, Set
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Order, OrderItem
from app.models.order import OrderStatus as OrderStatusModel
from app.repositories.order_repository import OrderRepository
from app.schemas import (
    OrderCreate,
    OrderFilter,
    OrderItemResponse,
    OrderListResponse,
    OrderResponse,
    OrderStatus,
    OrderUpdate,
    PaginationParams,
)
from app.services.event_publisher import EventPublisher

logger = logging.getLogger(__name__)


class OrderStateMachine:
    """
    State machine for order status transitions.

    Defines valid transitions between order statuses.
    """

    # Define valid transitions: status -> set of allowed next statuses
    TRANSITIONS: Dict[str, Set[str]] = {
        OrderStatusModel.PENDING: {
            OrderStatusModel.CONFIRMED,
            OrderStatusModel.CANCELLED,
        },
        OrderStatusModel.CONFIRMED: {
            OrderStatusModel.PROCESSING,
            OrderStatusModel.CANCELLED,
        },
        OrderStatusModel.PROCESSING: {
            OrderStatusModel.SHIPPED,
            OrderStatusModel.CANCELLED,
        },
        OrderStatusModel.SHIPPED: {
            OrderStatusModel.DELIVERED,
        },
        OrderStatusModel.DELIVERED: {
            OrderStatusModel.REFUNDED,
        },
        OrderStatusModel.CANCELLED: set(),  # Terminal state
        OrderStatusModel.REFUNDED: set(),  # Terminal state
    }

    @classmethod
    def can_transition(cls, current: str, target: str) -> bool:
        """
        Check if transition is valid.

        Args:
            current: Current status.
            target: Target status.

        Returns:
            True if transition is valid.
        """
        allowed = cls.TRANSITIONS.get(current, set())
        return target in allowed

    @classmethod
    def get_allowed_transitions(cls, current: str) -> Set[str]:
        """
        Get allowed transitions from current status.

        Args:
            current: Current status.

        Returns:
            Set of allowed target statuses.
        """
        return cls.TRANSITIONS.get(current, set())


class InventoryService:
    """
    Mock inventory service for checking product availability.

    In production, this would call an external inventory service.
    """

    @staticmethod
    async def check_availability(product_id: UUID, quantity: int) -> bool:
        """
        Check if product is available in requested quantity.

        Args:
            product_id: Product UUID.
            quantity: Requested quantity.

        Returns:
            True if available (always returns True in mock).
        """
        # Mock implementation - always returns True
        logger.debug(f"Checking inventory for product {product_id}, quantity {quantity}")
        return True

    @staticmethod
    async def reserve_inventory(items: List[dict]) -> bool:
        """
        Reserve inventory for order items.

        Args:
            items: List of items with product_id and quantity.

        Returns:
            True if reservation successful.
        """
        # Mock implementation - always succeeds
        logger.debug(f"Reserving inventory for {len(items)} items")
        return True

    @staticmethod
    async def release_inventory(items: List[dict]) -> bool:
        """
        Release reserved inventory (for cancellations).

        Args:
            items: List of items with product_id and quantity.

        Returns:
            True if release successful.
        """
        # Mock implementation - always succeeds
        logger.debug(f"Releasing inventory for {len(items)} items")
        return True


class OrderService:
    """
    Service for order business logic.

    Handles order creation, updates, validation, and event publishing.
    """

    def __init__(self, db: AsyncSession):
        """
        Initialize order service.

        Args:
            db: Async database session.
        """
        self.db = db
        self.repository = OrderRepository(db)
        self.event_publisher = EventPublisher()
        self.inventory = InventoryService()

    def _to_response(self, order: Order) -> OrderResponse:
        """Convert Order model to OrderResponse schema."""
        return OrderResponse(
            id=order.id,
            customer_id=order.customer_id,
            status=OrderStatus(order.status),
            total_amount=order.total_amount,
            currency=order.currency,
            shipping_address=order.shipping_address,
            billing_address=order.billing_address,
            notes=order.notes,
            items=[
                OrderItemResponse(
                    id=item.id,
                    order_id=item.order_id,
                    product_id=item.product_id,
                    product_name=item.product_name,
                    sku=item.sku,
                    quantity=item.quantity,
                    unit_price=item.unit_price,
                    subtotal=item.subtotal,
                )
                for item in order.items
            ],
            created_at=order.created_at,
            updated_at=order.updated_at,
        )

    async def get_order(self, order_id: UUID) -> Optional[OrderResponse]:
        """
        Get order by ID.

        Args:
            order_id: Order UUID.

        Returns:
            Order response or None if not found.
        """
        order = await self.repository.get_by_id(order_id)
        if order:
            return self._to_response(order)
        return None

    async def list_orders(
        self,
        pagination: PaginationParams,
        filters: Optional[OrderFilter] = None,
    ) -> OrderListResponse:
        """
        List orders with pagination and filtering.

        Args:
            pagination: Pagination parameters.
            filters: Optional filter parameters.

        Returns:
            Paginated order list response.
        """
        orders, total = await self.repository.get_all(pagination, filters)

        return OrderListResponse.create(
            items=[self._to_response(order) for order in orders],
            total=total,
            page=pagination.page,
            page_size=pagination.page_size,
        )

    async def create_order(self, data: OrderCreate) -> OrderResponse:
        """
        Create a new order.

        Args:
            data: Order creation data.

        Returns:
            Created order response.

        Raises:
            ValueError: If validation or inventory check fails.
        """
        # Validate items
        if not data.items:
            raise ValueError("Order must have at least one item")

        # Check inventory availability
        for item in data.items:
            available = await self.inventory.check_availability(
                item.product_id,
                item.quantity,
            )
            if not available:
                raise ValueError(
                    f"Product {item.product_id} not available in quantity {item.quantity}"
                )

        # Calculate total
        total_amount = Decimal("0")
        order_items = []

        for item_data in data.items:
            subtotal = Decimal(str(item_data.quantity)) * item_data.unit_price
            total_amount += subtotal

            order_item = OrderItem(
                product_id=item_data.product_id,
                product_name=item_data.product_name,
                sku=item_data.sku,
                quantity=item_data.quantity,
                unit_price=item_data.unit_price,
                subtotal=subtotal,
            )
            order_items.append(order_item)

        # Create order
        order = Order(
            customer_id=data.customer_id,
            status=OrderStatusModel.PENDING,
            total_amount=total_amount,
            currency=data.currency,
            shipping_address=data.shipping_address.model_dump(),
            billing_address=data.billing_address.model_dump() if data.billing_address else None,
            notes=data.notes,
        )

        # Reserve inventory
        await self.inventory.reserve_inventory([
            {"product_id": item.product_id, "quantity": item.quantity}
            for item in data.items
        ])

        # Save order with items
        order = await self.repository.create_with_items(order, order_items)

        # Publish event (fire and forget)
        try:
            await self.event_publisher.publish_order_created(
                order_id=order.id,
                customer_id=order.customer_id,
                total_amount=float(order.total_amount),
                items_count=len(order.items),
            )
        except Exception as e:
            logger.error(f"Failed to publish order created event: {e}")

        return self._to_response(order)

    async def update_order(
        self,
        order_id: UUID,
        data: OrderUpdate,
    ) -> Optional[OrderResponse]:
        """
        Update an existing order.

        Args:
            order_id: Order UUID.
            data: Order update data.

        Returns:
            Updated order response or None if not found.

        Raises:
            ValueError: If invalid status transition.
        """
        order = await self.repository.get_by_id(order_id)
        if not order:
            return None

        changes = {}

        # Handle status transition
        if data.status and data.status.value != order.status:
            if not OrderStateMachine.can_transition(order.status, data.status.value):
                allowed = OrderStateMachine.get_allowed_transitions(order.status)
                raise ValueError(
                    f"Cannot transition from {order.status} to {data.status.value}. "
                    f"Allowed transitions: {allowed}"
                )
            changes["status"] = {"from": order.status, "to": data.status.value}
            order.status = data.status.value

        # Update addresses
        if data.shipping_address:
            changes["shipping_address"] = "updated"
            order.shipping_address = data.shipping_address.model_dump()

        if data.billing_address:
            changes["billing_address"] = "updated"
            order.billing_address = data.billing_address.model_dump()

        # Update notes
        if data.notes is not None:
            changes["notes"] = "updated"
            order.notes = data.notes

        order = await self.repository.update(order)

        # Publish event if there were changes
        if changes:
            try:
                await self.event_publisher.publish_order_updated(
                    order_id=order.id,
                    customer_id=order.customer_id,
                    changes=changes,
                )
            except Exception as e:
                logger.error(f"Failed to publish order updated event: {e}")

        return self._to_response(order)

    async def delete_order(self, order_id: UUID) -> bool:
        """
        Delete an order.

        Args:
            order_id: Order UUID.

        Returns:
            True if deleted, False if not found.

        Raises:
            ValueError: If order cannot be deleted.
        """
        order = await self.repository.get_by_id(order_id)
        if not order:
            return False

        # Only allow deletion of pending or cancelled orders
        if order.status not in [OrderStatusModel.PENDING, OrderStatusModel.CANCELLED]:
            raise ValueError(
                f"Cannot delete order in status {order.status}. "
                f"Only pending or cancelled orders can be deleted."
            )

        # Release inventory if pending
        if order.status == OrderStatusModel.PENDING:
            await self.inventory.release_inventory([
                {"product_id": item.product_id, "quantity": item.quantity}
                for item in order.items
            ])

        return await self.repository.delete(order)

    async def cancel_order(
        self,
        order_id: UUID,
        reason: Optional[str] = None,
    ) -> Optional[OrderResponse]:
        """
        Cancel an order.

        Args:
            order_id: Order UUID.
            reason: Cancellation reason.

        Returns:
            Cancelled order response or None if not found.

        Raises:
            ValueError: If order cannot be cancelled.
        """
        order = await self.repository.get_by_id(order_id)
        if not order:
            return None

        # Check if cancellation is allowed
        if not OrderStateMachine.can_transition(order.status, OrderStatusModel.CANCELLED):
            raise ValueError(
                f"Cannot cancel order in status {order.status}. "
                f"Only pending, confirmed, or processing orders can be cancelled."
            )

        # Update status
        order.status = OrderStatusModel.CANCELLED
        if reason:
            order.notes = f"{order.notes or ''}\nCancellation reason: {reason}".strip()

        # Release inventory
        await self.inventory.release_inventory([
            {"product_id": item.product_id, "quantity": item.quantity}
            for item in order.items
        ])

        order = await self.repository.update(order)

        # Publish event
        try:
            await self.event_publisher.publish_order_cancelled(
                order_id=order.id,
                customer_id=order.customer_id,
                reason=reason,
            )
        except Exception as e:
            logger.error(f"Failed to publish order cancelled event: {e}")

        return self._to_response(order)
