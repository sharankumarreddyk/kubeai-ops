"""Order service routing and proxying."""

import logging
from typing import Optional
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from opentelemetry import trace

from app.config import Settings, get_settings
from app.middleware.auth import get_current_user, require_permissions
from app.middleware.circuit_breaker import (
    CircuitBreakerOpenError,
    get_circuit_breaker_registry,
)
from app.schemas import (
    ErrorResponse,
    OrderCreate,
    OrderListResponse,
    OrderResponse,
    OrderStatus,
    OrderUpdate,
    PaginatedResponse,
    UserInfo,
)
from app.telemetry import add_span_attributes, set_span_error

logger = logging.getLogger(__name__)
tracer = trace.get_tracer(__name__)

router = APIRouter(
    prefix="/api/v1/orders",
    tags=["Orders"],
    responses={
        401: {"model": ErrorResponse, "description": "Unauthorized"},
        403: {"model": ErrorResponse, "description": "Forbidden"},
        500: {"model": ErrorResponse, "description": "Internal Server Error"},
    },
)


async def get_http_client(
    settings: Settings = Depends(get_settings),
) -> httpx.AsyncClient:
    """Get an HTTP client for upstream requests."""
    return httpx.AsyncClient(
        base_url=settings.order_service_url,
        timeout=30.0,
        headers={"Content-Type": "application/json"},
    )


async def proxy_request(
    client: httpx.AsyncClient,
    method: str,
    path: str,
    request: Request,
    json_body: Optional[dict] = None,
    params: Optional[dict] = None,
) -> httpx.Response:
    """Proxy a request to the order service."""
    # Forward relevant headers
    headers = {
        "X-Request-ID": getattr(request.state, "request_id", ""),
        "X-User-ID": getattr(request.state, "user", UserInfo(user_id="", username="")).user_id,
    }

    # Add authorization if present
    if auth_header := request.headers.get("Authorization"):
        headers["Authorization"] = auth_header

    # Get circuit breaker
    registry = get_circuit_breaker_registry()
    cb = await registry.get_or_create("order-service")

    try:
        async with cb.lock:
            if not await cb._can_execute():
                raise CircuitBreakerOpenError("Order service circuit is open")

        response = await client.request(
            method=method,
            url=path,
            json=json_body,
            params=params,
            headers=headers,
        )

        # Record success/failure based on response
        if response.status_code >= 500:
            await cb._record_failure()
        else:
            await cb._record_success()

        return response

    except httpx.RequestError as e:
        await cb._record_failure()
        raise


@router.post(
    "",
    response_model=OrderResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        201: {"description": "Order created successfully"},
        400: {"model": ErrorResponse, "description": "Invalid request"},
    },
)
async def create_order(
    order: OrderCreate,
    request: Request,
    user: UserInfo = Depends(require_permissions("orders:write")),
    settings: Settings = Depends(get_settings),
):
    """Create a new order.

    Proxies the request to the order service after validation.
    """
    with tracer.start_as_current_span("create_order") as span:
        add_span_attributes({
            "order.customer_id": order.customer_id,
            "order.items_count": len(order.items),
            "user.id": user.user_id,
        })

        async with httpx.AsyncClient(
            base_url=settings.order_service_url,
            timeout=30.0,
        ) as client:
            try:
                response = await proxy_request(
                    client=client,
                    method="POST",
                    path="/orders",
                    request=request,
                    json_body=order.model_dump(),
                )

                if response.status_code == 201:
                    data = response.json()
                    span.set_attribute("order.id", data.get("id", ""))
                    return data

                # Handle error responses
                error_detail = response.json() if response.content else {}
                raise HTTPException(
                    status_code=response.status_code,
                    detail=error_detail.get("message", "Failed to create order"),
                )

            except CircuitBreakerOpenError:
                set_span_error(Exception("Circuit breaker open"))
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Order service is temporarily unavailable",
                )
            except httpx.RequestError as e:
                logger.error(f"Failed to create order: {e}")
                set_span_error(e)
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Failed to communicate with order service",
                )


@router.get(
    "",
    response_model=PaginatedResponse[OrderListResponse],
)
async def list_orders(
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status_filter: Optional[OrderStatus] = Query(default=None, alias="status"),
    customer_id: Optional[str] = None,
    user: UserInfo = Depends(require_permissions("orders:read")),
    settings: Settings = Depends(get_settings),
):
    """List orders with pagination and filtering.

    Supports filtering by status and customer_id.
    """
    with tracer.start_as_current_span("list_orders") as span:
        params = {
            "page": page,
            "page_size": page_size,
        }
        if status_filter:
            params["status"] = status_filter.value
        if customer_id:
            params["customer_id"] = customer_id

        add_span_attributes({
            "orders.page": page,
            "orders.page_size": page_size,
            "orders.status_filter": status_filter.value if status_filter else None,
        })

        async with httpx.AsyncClient(
            base_url=settings.order_service_url,
            timeout=30.0,
        ) as client:
            try:
                response = await proxy_request(
                    client=client,
                    method="GET",
                    path="/orders",
                    request=request,
                    params=params,
                )

                if response.status_code == 200:
                    return response.json()

                raise HTTPException(
                    status_code=response.status_code,
                    detail="Failed to list orders",
                )

            except CircuitBreakerOpenError:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Order service is temporarily unavailable",
                )
            except httpx.RequestError as e:
                logger.error(f"Failed to list orders: {e}")
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Failed to communicate with order service",
                )


@router.get(
    "/{order_id}",
    response_model=OrderResponse,
    responses={
        404: {"model": ErrorResponse, "description": "Order not found"},
    },
)
async def get_order(
    order_id: UUID,
    request: Request,
    user: UserInfo = Depends(require_permissions("orders:read")),
    settings: Settings = Depends(get_settings),
):
    """Get a specific order by ID."""
    with tracer.start_as_current_span("get_order") as span:
        span.set_attribute("order.id", str(order_id))

        async with httpx.AsyncClient(
            base_url=settings.order_service_url,
            timeout=30.0,
        ) as client:
            try:
                response = await proxy_request(
                    client=client,
                    method="GET",
                    path=f"/orders/{order_id}",
                    request=request,
                )

                if response.status_code == 200:
                    return response.json()

                if response.status_code == 404:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"Order {order_id} not found",
                    )

                raise HTTPException(
                    status_code=response.status_code,
                    detail="Failed to get order",
                )

            except CircuitBreakerOpenError:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Order service is temporarily unavailable",
                )
            except httpx.RequestError as e:
                logger.error(f"Failed to get order {order_id}: {e}")
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Failed to communicate with order service",
                )


@router.patch(
    "/{order_id}",
    response_model=OrderResponse,
    responses={
        404: {"model": ErrorResponse, "description": "Order not found"},
    },
)
async def update_order(
    order_id: UUID,
    order_update: OrderUpdate,
    request: Request,
    user: UserInfo = Depends(require_permissions("orders:write")),
    settings: Settings = Depends(get_settings),
):
    """Update an existing order."""
    with tracer.start_as_current_span("update_order") as span:
        add_span_attributes({
            "order.id": str(order_id),
            "order.update_fields": list(order_update.model_dump(exclude_unset=True).keys()),
        })

        async with httpx.AsyncClient(
            base_url=settings.order_service_url,
            timeout=30.0,
        ) as client:
            try:
                response = await proxy_request(
                    client=client,
                    method="PATCH",
                    path=f"/orders/{order_id}",
                    request=request,
                    json_body=order_update.model_dump(exclude_unset=True),
                )

                if response.status_code == 200:
                    return response.json()

                if response.status_code == 404:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"Order {order_id} not found",
                    )

                raise HTTPException(
                    status_code=response.status_code,
                    detail="Failed to update order",
                )

            except CircuitBreakerOpenError:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Order service is temporarily unavailable",
                )
            except httpx.RequestError as e:
                logger.error(f"Failed to update order {order_id}: {e}")
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Failed to communicate with order service",
                )


@router.delete(
    "/{order_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        404: {"model": ErrorResponse, "description": "Order not found"},
    },
)
async def cancel_order(
    order_id: UUID,
    request: Request,
    user: UserInfo = Depends(require_permissions("orders:delete")),
    settings: Settings = Depends(get_settings),
):
    """Cancel an order.

    This marks the order as cancelled but does not delete it.
    """
    with tracer.start_as_current_span("cancel_order") as span:
        span.set_attribute("order.id", str(order_id))

        async with httpx.AsyncClient(
            base_url=settings.order_service_url,
            timeout=30.0,
        ) as client:
            try:
                response = await proxy_request(
                    client=client,
                    method="DELETE",
                    path=f"/orders/{order_id}",
                    request=request,
                )

                if response.status_code == 204:
                    return

                if response.status_code == 404:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"Order {order_id} not found",
                    )

                raise HTTPException(
                    status_code=response.status_code,
                    detail="Failed to cancel order",
                )

            except CircuitBreakerOpenError:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Order service is temporarily unavailable",
                )
            except httpx.RequestError as e:
                logger.error(f"Failed to cancel order {order_id}: {e}")
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Failed to communicate with order service",
                )


@router.get(
    "/{order_id}/status",
    response_model=dict,
)
async def get_order_status(
    order_id: UUID,
    request: Request,
    user: UserInfo = Depends(require_permissions("orders:read")),
    settings: Settings = Depends(get_settings),
):
    """Get the current status of an order.

    Returns just the status without the full order details.
    """
    with tracer.start_as_current_span("get_order_status") as span:
        span.set_attribute("order.id", str(order_id))

        async with httpx.AsyncClient(
            base_url=settings.order_service_url,
            timeout=30.0,
        ) as client:
            try:
                response = await proxy_request(
                    client=client,
                    method="GET",
                    path=f"/orders/{order_id}/status",
                    request=request,
                )

                if response.status_code == 200:
                    return response.json()

                if response.status_code == 404:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"Order {order_id} not found",
                    )

                raise HTTPException(
                    status_code=response.status_code,
                    detail="Failed to get order status",
                )

            except CircuitBreakerOpenError:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Order service is temporarily unavailable",
                )
            except httpx.RequestError as e:
                logger.error(f"Failed to get order status {order_id}: {e}")
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Failed to communicate with order service",
                )
