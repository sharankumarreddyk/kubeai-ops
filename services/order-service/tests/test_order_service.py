"""Tests for OrderService business logic."""

from decimal import Decimal
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Order
from app.models.order import OrderStatus
from app.schemas import OrderCreate, OrderFilter, OrderItemCreate, OrderUpdate, PaginationParams
from app.schemas.order import AddressSchema, OrderStatus as OrderStatusEnum
from app.services.order_service import OrderService, OrderStateMachine

pytestmark = pytest.mark.asyncio


class TestOrderStateMachine:
    """Tests for order state machine."""

    def test_valid_transitions_from_pending(self):
        """Test valid transitions from pending status."""
        assert OrderStateMachine.can_transition(
            OrderStatus.PENDING, OrderStatus.CONFIRMED
        )
        assert OrderStateMachine.can_transition(
            OrderStatus.PENDING, OrderStatus.CANCELLED
        )

    def test_invalid_transitions_from_pending(self):
        """Test invalid transitions from pending status."""
        assert not OrderStateMachine.can_transition(
            OrderStatus.PENDING, OrderStatus.SHIPPED
        )
        assert not OrderStateMachine.can_transition(
            OrderStatus.PENDING, OrderStatus.DELIVERED
        )

    def test_valid_transitions_from_confirmed(self):
        """Test valid transitions from confirmed status."""
        assert OrderStateMachine.can_transition(
            OrderStatus.CONFIRMED, OrderStatus.PROCESSING
        )
        assert OrderStateMachine.can_transition(
            OrderStatus.CONFIRMED, OrderStatus.CANCELLED
        )

    def test_cancelled_is_terminal(self):
        """Test that cancelled is a terminal state."""
        allowed = OrderStateMachine.get_allowed_transitions(OrderStatus.CANCELLED)
        assert len(allowed) == 0

    def test_delivered_can_be_refunded(self):
        """Test that delivered orders can be refunded."""
        assert OrderStateMachine.can_transition(
            OrderStatus.DELIVERED, OrderStatus.REFUNDED
        )


class TestOrderService:
    """Tests for OrderService."""

    @pytest_asyncio.fixture
    async def order_service(self, async_session: AsyncSession):
        """Create OrderService instance."""
        return OrderService(async_session)

    @pytest.fixture
    def sample_address_schema(self):
        """Sample address schema."""
        return AddressSchema(
            street="123 Test St",
            city="Test City",
            state="TS",
            postal_code="12345",
            country="US",
        )

    @pytest.fixture
    def sample_item_schema(self):
        """Sample order item schema."""
        return OrderItemCreate(
            product_id=uuid4(),
            product_name="Test Product",
            sku="TEST-001",
            quantity=2,
            unit_price=Decimal("29.99"),
        )

    async def test_create_order(
        self,
        order_service: OrderService,
        sample_address_schema,
        sample_item_schema,
    ):
        """Test creating an order through service."""
        order_data = OrderCreate(
            customer_id=uuid4(),
            items=[sample_item_schema],
            shipping_address=sample_address_schema,
            currency="USD",
        )

        result = await order_service.create_order(order_data)

        assert result.status == OrderStatusEnum.PENDING
        assert result.total_amount == Decimal("59.98")
        assert len(result.items) == 1

    async def test_create_order_calculates_total(
        self,
        order_service: OrderService,
        sample_address_schema,
    ):
        """Test that order total is calculated correctly."""
        items = [
            OrderItemCreate(
                product_id=uuid4(),
                product_name="Product 1",
                quantity=2,
                unit_price=Decimal("10.00"),
            ),
            OrderItemCreate(
                product_id=uuid4(),
                product_name="Product 2",
                quantity=1,
                unit_price=Decimal("25.50"),
            ),
        ]

        order_data = OrderCreate(
            customer_id=uuid4(),
            items=items,
            shipping_address=sample_address_schema,
            currency="USD",
        )

        result = await order_service.create_order(order_data)

        # 2 * 10.00 + 1 * 25.50 = 45.50
        assert result.total_amount == Decimal("45.50")

    async def test_get_order_not_found(self, order_service: OrderService):
        """Test getting non-existent order returns None."""
        result = await order_service.get_order(uuid4())
        assert result is None

    async def test_list_orders_pagination(
        self,
        order_service: OrderService,
        sample_address_schema,
        sample_item_schema,
    ):
        """Test order listing with pagination."""
        # Create multiple orders
        for _ in range(5):
            order_data = OrderCreate(
                customer_id=uuid4(),
                items=[sample_item_schema],
                shipping_address=sample_address_schema,
            )
            await order_service.create_order(order_data)

        # Get first page
        pagination = PaginationParams(page=1, page_size=2)
        result = await order_service.list_orders(pagination)

        assert result.page == 1
        assert result.page_size == 2
        assert len(result.items) == 2
        assert result.total >= 5

    async def test_list_orders_filter_by_customer(
        self,
        order_service: OrderService,
        sample_address_schema,
        sample_item_schema,
    ):
        """Test filtering orders by customer ID."""
        customer_id = uuid4()

        # Create orders for specific customer
        for _ in range(2):
            order_data = OrderCreate(
                customer_id=customer_id,
                items=[sample_item_schema],
                shipping_address=sample_address_schema,
            )
            await order_service.create_order(order_data)

        # Create order for different customer
        order_data = OrderCreate(
            customer_id=uuid4(),
            items=[sample_item_schema],
            shipping_address=sample_address_schema,
        )
        await order_service.create_order(order_data)

        # Filter by customer
        pagination = PaginationParams(page=1, page_size=10)
        filters = OrderFilter(customer_id=customer_id)
        result = await order_service.list_orders(pagination, filters)

        assert result.total == 2
        for order in result.items:
            assert order.customer_id == customer_id

    async def test_update_order_status(
        self,
        order_service: OrderService,
        sample_address_schema,
        sample_item_schema,
    ):
        """Test updating order status."""
        # Create order
        order_data = OrderCreate(
            customer_id=uuid4(),
            items=[sample_item_schema],
            shipping_address=sample_address_schema,
        )
        created = await order_service.create_order(order_data)

        # Update status
        update_data = OrderUpdate(status=OrderStatusEnum.CONFIRMED)
        updated = await order_service.update_order(created.id, update_data)

        assert updated.status == OrderStatusEnum.CONFIRMED

    async def test_update_order_invalid_transition(
        self,
        order_service: OrderService,
        sample_address_schema,
        sample_item_schema,
    ):
        """Test invalid status transition raises error."""
        # Create order
        order_data = OrderCreate(
            customer_id=uuid4(),
            items=[sample_item_schema],
            shipping_address=sample_address_schema,
        )
        created = await order_service.create_order(order_data)

        # Try invalid transition
        update_data = OrderUpdate(status=OrderStatusEnum.DELIVERED)

        with pytest.raises(ValueError) as exc_info:
            await order_service.update_order(created.id, update_data)

        assert "Cannot transition" in str(exc_info.value)

    async def test_cancel_order(
        self,
        order_service: OrderService,
        sample_address_schema,
        sample_item_schema,
    ):
        """Test cancelling an order."""
        # Create order
        order_data = OrderCreate(
            customer_id=uuid4(),
            items=[sample_item_schema],
            shipping_address=sample_address_schema,
        )
        created = await order_service.create_order(order_data)

        # Cancel order
        cancelled = await order_service.cancel_order(
            created.id, reason="Test cancellation"
        )

        assert cancelled.status == OrderStatusEnum.CANCELLED
        assert "Test cancellation" in cancelled.notes

    async def test_cancel_delivered_order_fails(
        self,
        order_service: OrderService,
        async_session: AsyncSession,
        sample_address_schema,
        sample_item_schema,
    ):
        """Test that delivered orders cannot be cancelled."""
        # Create order and set to delivered
        order_data = OrderCreate(
            customer_id=uuid4(),
            items=[sample_item_schema],
            shipping_address=sample_address_schema,
        )
        created = await order_service.create_order(order_data)

        # Manually set status to delivered (bypassing state machine)
        order = await order_service.repository.get_by_id(created.id)
        order.status = OrderStatus.DELIVERED
        await async_session.commit()

        # Try to cancel
        with pytest.raises(ValueError) as exc_info:
            await order_service.cancel_order(created.id)

        assert "Cannot cancel" in str(exc_info.value)

    async def test_delete_pending_order(
        self,
        order_service: OrderService,
        sample_address_schema,
        sample_item_schema,
    ):
        """Test deleting a pending order."""
        # Create order
        order_data = OrderCreate(
            customer_id=uuid4(),
            items=[sample_item_schema],
            shipping_address=sample_address_schema,
        )
        created = await order_service.create_order(order_data)

        # Delete order
        result = await order_service.delete_order(created.id)
        assert result is True

        # Verify deleted
        deleted = await order_service.get_order(created.id)
        assert deleted is None

    async def test_delete_shipped_order_fails(
        self,
        order_service: OrderService,
        async_session: AsyncSession,
        sample_address_schema,
        sample_item_schema,
    ):
        """Test that shipped orders cannot be deleted."""
        # Create order and set to shipped
        order_data = OrderCreate(
            customer_id=uuid4(),
            items=[sample_item_schema],
            shipping_address=sample_address_schema,
        )
        created = await order_service.create_order(order_data)

        # Manually set status to shipped
        order = await order_service.repository.get_by_id(created.id)
        order.status = OrderStatus.SHIPPED
        await async_session.commit()

        # Try to delete
        with pytest.raises(ValueError) as exc_info:
            await order_service.delete_order(created.id)

        assert "Cannot delete" in str(exc_info.value)
