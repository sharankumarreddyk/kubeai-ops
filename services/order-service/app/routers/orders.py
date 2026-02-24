"""Order CRUD endpoints."""

import logging
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.schemas import (
    OrderCreate,
    OrderFilter,
    OrderListResponse,
    OrderResponse,
    OrderStatus,
    OrderUpdate,
    PaginationParams,
)
from app.services.order_service import OrderService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/orders", tags=["Orders"])


def get_order_service(db: AsyncSession = Depends(get_db)) -> OrderService:
    """Dependency to get OrderService instance."""
    return OrderService(db)


@router.get(
    "",
    response_model=OrderListResponse,
    summary="List orders",
    description="Get a paginated list of orders with optional filtering",
)
async def list_orders(
    customer_id: Optional[UUID] = Query(None, description="Filter by customer ID"),
    status: Optional[OrderStatus] = Query(None, description="Filter by status"),
    min_total: Optional[float] = Query(None, ge=0, description="Minimum total amount"),
    max_total: Optional[float] = Query(None, ge=0, description="Maximum total amount"),
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, description="Items per page"),
    order_service: OrderService = Depends(get_order_service),
) -> OrderListResponse:
    """
    List orders with pagination and filtering.

    Args:
        customer_id: Filter by customer ID.
        status: Filter by order status.
        min_total: Minimum total amount filter.
        max_total: Maximum total amount filter.
        page: Page number (1-indexed).
        page_size: Number of items per page.
        order_service: Injected order service.

    Returns:
        Paginated list of orders.
    """
    pagination = PaginationParams(page=page, page_size=page_size)
    filters = OrderFilter(
        customer_id=customer_id,
        status=status,
        min_total=min_total,
        max_total=max_total,
    )

    return await order_service.list_orders(pagination, filters)


@router.get(
    "/{order_id}",
    response_model=OrderResponse,
    summary="Get order",
    description="Get a specific order by ID",
)
async def get_order(
    order_id: UUID,
    order_service: OrderService = Depends(get_order_service),
) -> OrderResponse:
    """
    Get order by ID.

    Args:
        order_id: Order UUID.
        order_service: Injected order service.

    Returns:
        Order details.

    Raises:
        HTTPException: If order not found.
    """
    order = await order_service.get_order(order_id)
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order {order_id} not found",
        )
    return order


@router.post(
    "",
    response_model=OrderResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create order",
    description="Create a new order",
)
async def create_order(
    order_data: OrderCreate,
    order_service: OrderService = Depends(get_order_service),
) -> OrderResponse:
    """
    Create a new order.

    Args:
        order_data: Order creation data.
        order_service: Injected order service.

    Returns:
        Created order details.

    Raises:
        HTTPException: If validation or inventory check fails.
    """
    try:
        return await order_service.create_order(order_data)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.put(
    "/{order_id}",
    response_model=OrderResponse,
    summary="Update order",
    description="Update an existing order",
)
async def update_order(
    order_id: UUID,
    order_data: OrderUpdate,
    order_service: OrderService = Depends(get_order_service),
) -> OrderResponse:
    """
    Update an existing order.

    Args:
        order_id: Order UUID.
        order_data: Order update data.
        order_service: Injected order service.

    Returns:
        Updated order details.

    Raises:
        HTTPException: If order not found or invalid status transition.
    """
    try:
        order = await order_service.update_order(order_id, order_data)
        if not order:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Order {order_id} not found",
            )
        return order
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.delete(
    "/{order_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete order",
    description="Delete an order",
)
async def delete_order(
    order_id: UUID,
    order_service: OrderService = Depends(get_order_service),
) -> None:
    """
    Delete an order.

    Args:
        order_id: Order UUID.
        order_service: Injected order service.

    Raises:
        HTTPException: If order not found or cannot be deleted.
    """
    try:
        success = await order_service.delete_order(order_id)
        if not success:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Order {order_id} not found",
            )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.post(
    "/{order_id}/cancel",
    response_model=OrderResponse,
    summary="Cancel order",
    description="Cancel an order",
)
async def cancel_order(
    order_id: UUID,
    reason: Optional[str] = Query(None, max_length=500, description="Cancellation reason"),
    order_service: OrderService = Depends(get_order_service),
) -> OrderResponse:
    """
    Cancel an order.

    Args:
        order_id: Order UUID.
        reason: Optional cancellation reason.
        order_service: Injected order service.

    Returns:
        Cancelled order details.

    Raises:
        HTTPException: If order not found or cannot be cancelled.
    """
    try:
        order = await order_service.cancel_order(order_id, reason)
        if not order:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Order {order_id} not found",
            )
        return order
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.get(
    "/customer/{customer_id}",
    response_model=OrderListResponse,
    summary="Get customer orders",
    description="Get all orders for a specific customer",
)
async def get_customer_orders(
    customer_id: UUID,
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, description="Items per page"),
    order_service: OrderService = Depends(get_order_service),
) -> OrderListResponse:
    """
    Get orders for a specific customer.

    Args:
        customer_id: Customer UUID.
        page: Page number.
        page_size: Items per page.
        order_service: Injected order service.

    Returns:
        Paginated list of customer orders.
    """
    pagination = PaginationParams(page=page, page_size=page_size)
    filters = OrderFilter(customer_id=customer_id)

    return await order_service.list_orders(pagination, filters)
