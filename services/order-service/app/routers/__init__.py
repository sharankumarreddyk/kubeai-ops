"""API routers for the Order Service."""

from app.routers.health import router as health_router
from app.routers.orders import router as orders_router

__all__ = ["health_router", "orders_router"]
