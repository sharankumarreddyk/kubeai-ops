"""RBAC and Multi-Tenancy module for KubeAI-Ops AI Incident Agent.

This module provides:
- Role-Based Access Control (RBAC) with built-in roles and permissions
- Multi-tenancy support with namespace and team isolation
- OIDC/SSO integration for authentication
- Audit logging for compliance and security
- FastAPI middleware and decorators for easy integration
"""

from .models import (
    User,
    Role,
    Permission,
    Team,
    AuditEntry,
    AuthConfig,
    OIDCConfig,
    RBACConfig,
    TenancyConfig,
    PermissionScope,
    AuditOutcome,
)
from .rbac import (
    RBACEngine,
    BuiltInRoles,
    PermissionDefinitions,
    PermissionDeniedError,
    RoleNotFoundError,
)
from .tenancy import (
    TenancyManager,
    TenantContext,
    TenantIsolationLevel,
    CrossTenantAccessError,
)
from .audit import (
    AuditLogger,
    AuditDestination,
    FileAuditDestination,
    DatabaseAuditDestination,
    ExternalAuditDestination,
)
from .oidc import (
    OIDCProvider,
    OIDCClient,
    TokenValidationError,
    SessionManager,
)
from .middleware import (
    AuthenticationMiddleware,
    get_current_user,
    get_optional_user,
    RequestContext,
)
from .decorators import (
    require_permission,
    require_role,
    require_team_access,
    require_namespace_access,
    audit_action,
)

__all__ = [
    # Models
    "User",
    "Role",
    "Permission",
    "Team",
    "AuditEntry",
    "AuthConfig",
    "OIDCConfig",
    "RBACConfig",
    "TenancyConfig",
    "PermissionScope",
    "AuditOutcome",
    # RBAC
    "RBACEngine",
    "BuiltInRoles",
    "PermissionDefinitions",
    "PermissionDeniedError",
    "RoleNotFoundError",
    # Tenancy
    "TenancyManager",
    "TenantContext",
    "TenantIsolationLevel",
    "CrossTenantAccessError",
    # Audit
    "AuditLogger",
    "AuditDestination",
    "FileAuditDestination",
    "DatabaseAuditDestination",
    "ExternalAuditDestination",
    # OIDC
    "OIDCProvider",
    "OIDCClient",
    "TokenValidationError",
    "SessionManager",
    # Middleware
    "AuthenticationMiddleware",
    "get_current_user",
    "get_optional_user",
    "RequestContext",
    # Decorators
    "require_permission",
    "require_role",
    "require_team_access",
    "require_namespace_access",
    "audit_action",
]

__version__ = "1.0.0"
