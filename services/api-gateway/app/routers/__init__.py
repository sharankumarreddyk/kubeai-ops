"""API routers for the API Gateway."""

from app.routers.health import router as health_router
from app.routers.notifications import router as notifications_router
from app.routers.orders import router as orders_router

__all__ = ["health_router", "notifications_router", "orders_router"]
