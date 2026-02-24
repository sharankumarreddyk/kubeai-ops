"""Database module for AI Incident Agent."""

from agent.database.database import (
    AsyncSessionLocal,
    async_session,
    check_database_health,
    engine,
    get_session,
    init_database,
)
from agent.database.models import (
    Alert,
    Base,
    CooldownEntry,
    Incident,
    IncidentEvent,
    RemediationAction,
)
from agent.database.repositories import (
    AlertRepository,
    CooldownRepository,
    IncidentRepository,
    RemediationRepository,
)

__all__ = [
    # Database
    "engine",
    "AsyncSessionLocal",
    "get_session",
    "async_session",
    "init_database",
    "check_database_health",
    # Models
    "Base",
    "Incident",
    "Alert",
    "IncidentEvent",
    "RemediationAction",
    "CooldownEntry",
    # Repositories
    "IncidentRepository",
    "AlertRepository",
    "RemediationRepository",
    "CooldownRepository",
]
