"""Order repository for data access operations."""

import logging
from decimal import Decimal
from typing import List, Optional, Tuple
from uuid import UUID

from sqlalchemy import func, select, and_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Order, OrderItem
from app.schemas import OrderFilter, PaginationParams

logger = logging.getLogger(__name__)


class OrderRepository:
    """
    Repository for Order data access operations.

    Provides CRUD operations and query methods for orders.
    """

    def __init__(self, db: AsyncSession):
        """
        Initialize repository with database session.

        Args:
            db: Async database session.
        """
        self.db = db

    async def get_by_id(self, order_id: UUID) -> Optional[Order]:
        """
        Get order by ID with items loaded.

        Args:
            order_id: Order UUID.

        Returns:
            Order if found, None otherwise.
        """
        query = (
            select(Order)
            .options(selectinload(Order.items))
            .where(Order.id == order_id)
        )
        result = await self.db.execute(query)
        return result.scalar_one_or_none()

    async def get_all(
        self,
        pagination: PaginationParams,
        filters: Optional[OrderFilter] = None,
    ) -> Tuple[List[Order], int]:
        """
        Get all orders with pagination and filtering.

        Args:
            pagination: Pagination parameters.
            filters: Optional filter parameters.

        Returns:
            Tuple of (orders list, total count).
        """
        # Build base query
        query = select(Order).options(selectinload(Order.items))
        count_query = select(func.count(Order.id))

        # Apply filters
        if filters:
            conditions = []

            if filters.customer_id:
                conditions.append(Order.customer_id == filters.customer_id)

            if filters.status:
                conditions.append(Order.status == filters.status.value)

            if filters.min_total is not None:
                conditions.append(Order.total_amount >= filters.min_total)

            if filters.max_total is not None:
                conditions.append(Order.total_amount <= filters.max_total)

            if filters.created_after:
                conditions.append(Order.created_at >= filters.created_after)

            if filters.created_before:
                conditions.append(Order.created_at <= filters.created_before)

            if conditions:
                query = query.where(and_(*conditions))
                count_query = count_query.where(and_(*conditions))

        # Get total count
        count_result = await self.db.execute(count_query)
        total = count_result.scalar() or 0

        # Apply pagination and ordering
        query = (
            query
            .order_by(Order.created_at.desc())
            .offset(pagination.offset)
            .limit(pagination.limit)
        )

        result = await self.db.execute(query)
        orders = result.scalars().all()

        return list(orders), total

    async def get_by_customer_id(
        self,
        customer_id: UUID,
        pagination: PaginationParams,
    ) -> Tuple[List[Order], int]:
        """
        Get orders by customer ID.

        Args:
            customer_id: Customer UUID.
            pagination: Pagination parameters.

        Returns:
            Tuple of (orders list, total count).
        """
        filters = OrderFilter(customer_id=customer_id)
        return await self.get_all(pagination, filters)

    async def create(self, order: Order) -> Order:
        """
        Create a new order.

        Args:
            order: Order instance to create.

        Returns:
            Created order with ID.
        """
        self.db.add(order)
        await self.db.flush()
        await self.db.refresh(order)
        logger.info(f"Created order {order.id}")
        return order

    async def create_with_items(
        self,
        order: Order,
        items: List[OrderItem],
    ) -> Order:
        """
        Create order with items in a transaction.

        Args:
            order: Order instance.
            items: List of order items.

        Returns:
            Created order with items.
        """
        self.db.add(order)
        await self.db.flush()

        for item in items:
            item.order_id = order.id
            self.db.add(item)

        await self.db.flush()
        await self.db.refresh(order)

        logger.info(f"Created order {order.id} with {len(items)} items")
        return order

    async def update(self, order: Order) -> Order:
        """
        Update an existing order.

        Args:
            order: Order instance with updates.

        Returns:
            Updated order.
        """
        await self.db.flush()
        await self.db.refresh(order)
        logger.info(f"Updated order {order.id}")
        return order

    async def delete(self, order: Order) -> bool:
        """
        Delete an order.

        Args:
            order: Order to delete.

        Returns:
            True if deleted successfully.
        """
        await self.db.delete(order)
        await self.db.flush()
        logger.info(f"Deleted order {order.id}")
        return True

    async def exists(self, order_id: UUID) -> bool:
        """
        Check if order exists.

        Args:
            order_id: Order UUID.

        Returns:
            True if order exists.
        """
        query = select(func.count(Order.id)).where(Order.id == order_id)
        result = await self.db.execute(query)
        count = result.scalar() or 0
        return count > 0

    async def get_total_by_customer(self, customer_id: UUID) -> Decimal:
        """
        Get total order amount for a customer.

        Args:
            customer_id: Customer UUID.

        Returns:
            Total amount.
        """
        query = (
            select(func.sum(Order.total_amount))
            .where(Order.customer_id == customer_id)
        )
        result = await self.db.execute(query)
        return result.scalar() or Decimal("0")
