"""Data models for RBAC and Multi-Tenancy.

This module defines the core data structures for:
- Users and their associations
- Roles and permissions
- Teams and organizational structure
- Audit entries for compliance tracking
- Configuration models
"""

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, EmailStr, field_validator


def generate_id() -> str:
    """Generate a unique identifier."""
    return str(uuid.uuid4())


def utc_now() -> datetime:
    """Get current UTC timestamp."""
    return datetime.now(timezone.utc)


class PermissionScope(str, Enum):
    """Scope levels for permissions."""

    GLOBAL = "global"  # Access across all resources
    TEAM = "team"  # Access limited to team resources
    NAMESPACE = "namespace"  # Access limited to specific namespaces
    CLUSTER = "cluster"  # Access limited to specific clusters


class AuditOutcome(str, Enum):
    """Outcome of an audited action."""

    SUCCESS = "success"
    FAILURE = "failure"
    DENIED = "denied"
    ERROR = "error"


class PermissionCondition(BaseModel):
    """Conditional permission check.

    Allows fine-grained control over when a permission applies.
    """

    field: str = Field(..., description="Field to check (e.g., 'namespace', 'severity')")
    operator: str = Field(
        ..., description="Comparison operator (eq, ne, in, not_in, gt, lt, regex)"
    )
    value: Any = Field(..., description="Value to compare against")

    def evaluate(self, context: dict[str, Any]) -> bool:
        """Evaluate the condition against a context.

        Args:
            context: Dictionary containing field values to check

        Returns:
            True if condition is satisfied, False otherwise
        """
        actual_value = context.get(self.field)
        if actual_value is None:
            return False

        if self.operator == "eq":
            return actual_value == self.value
        elif self.operator == "ne":
            return actual_value != self.value
        elif self.operator == "in":
            return actual_value in self.value
        elif self.operator == "not_in":
            return actual_value not in self.value
        elif self.operator == "gt":
            return actual_value > self.value
        elif self.operator == "lt":
            return actual_value < self.value
        elif self.operator == "regex":
            import re

            return bool(re.match(self.value, str(actual_value)))
        elif self.operator == "contains":
            return self.value in actual_value
        elif self.operator == "starts_with":
            return str(actual_value).startswith(str(self.value))
        elif self.operator == "ends_with":
            return str(actual_value).endswith(str(self.value))

        return False


class Permission(BaseModel):
    """Permission definition for RBAC.

    Permissions follow the format: resource:action
    Examples: incidents:read, runbooks:execute, remediation:approve
    """

    id: str = Field(default_factory=generate_id)
    resource: str = Field(..., description="Resource type (e.g., 'incidents', 'runbooks')")
    action: str = Field(..., description="Action on resource (e.g., 'read', 'write', 'execute')")
    conditions: list[PermissionCondition] = Field(
        default_factory=list,
        description="Optional conditions that must be met for permission to apply",
    )
    description: str = Field(default="", description="Human-readable description")

    @property
    def name(self) -> str:
        """Get the full permission name."""
        return f"{self.resource}:{self.action}"

    def matches(self, resource: str, action: str, context: dict[str, Any] | None = None) -> bool:
        """Check if this permission matches a requested resource and action.

        Args:
            resource: Requested resource type
            action: Requested action
            context: Optional context for condition evaluation

        Returns:
            True if permission matches and all conditions are satisfied
        """
        # Check resource match (supports wildcards)
        if self.resource != "*" and self.resource != resource:
            return False

        # Check action match (supports wildcards)
        if self.action != "*" and self.action != action:
            return False

        # Evaluate conditions if present
        if self.conditions and context:
            return all(cond.evaluate(context) for cond in self.conditions)

        return True

    class Config:
        """Pydantic model configuration."""

        frozen = True


class Role(BaseModel):
    """Role definition for RBAC.

    Roles group permissions together and can inherit from other roles.
    """

    id: str = Field(default_factory=generate_id)
    name: str = Field(..., description="Unique role name")
    display_name: str = Field(default="", description="Human-readable display name")
    description: str = Field(default="", description="Role description")
    permissions: list[Permission] = Field(
        default_factory=list, description="Permissions granted by this role"
    )
    inherits_from: list[str] = Field(
        default_factory=list, description="Role names this role inherits from"
    )
    scope: PermissionScope = Field(
        default=PermissionScope.TEAM, description="Default scope for this role"
    )
    is_system: bool = Field(
        default=False, description="Whether this is a built-in system role"
    )
    metadata: dict[str, Any] = Field(default_factory=dict, description="Additional metadata")

    def has_permission(
        self,
        resource: str,
        action: str,
        context: dict[str, Any] | None = None,
    ) -> bool:
        """Check if role has a specific permission.

        Args:
            resource: Resource type to check
            action: Action to check
            context: Optional context for condition evaluation

        Returns:
            True if role grants the permission
        """
        return any(perm.matches(resource, action, context) for perm in self.permissions)

    class Config:
        """Pydantic model configuration."""

        json_encoders = {datetime: lambda v: v.isoformat()}


class TeamMember(BaseModel):
    """Team membership with role assignment."""

    user_id: str = Field(..., description="User ID")
    role: str = Field(default="member", description="Role within the team")
    joined_at: datetime = Field(default_factory=utc_now)
    is_lead: bool = Field(default=False, description="Whether user is team lead")


class Team(BaseModel):
    """Team definition for multi-tenancy.

    Teams group users together and control access to resources.
    """

    id: str = Field(default_factory=generate_id)
    name: str = Field(..., description="Unique team name")
    display_name: str = Field(default="", description="Human-readable display name")
    description: str = Field(default="", description="Team description")
    members: list[TeamMember] = Field(default_factory=list, description="Team members")
    namespaces: list[str] = Field(
        default_factory=list, description="Kubernetes namespaces owned by this team"
    )
    clusters: list[str] = Field(
        default_factory=list, description="Kubernetes clusters this team can access"
    )
    parent_team_id: str | None = Field(
        default=None, description="Parent team for hierarchical structures"
    )
    settings: dict[str, Any] = Field(
        default_factory=dict, description="Team-specific settings"
    )
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    is_active: bool = Field(default=True)

    def has_namespace_access(self, namespace: str) -> bool:
        """Check if team has access to a namespace."""
        # Direct namespace ownership
        if namespace in self.namespaces:
            return True
        # Wildcard namespace patterns
        for ns_pattern in self.namespaces:
            if ns_pattern.endswith("*"):
                prefix = ns_pattern[:-1]
                if namespace.startswith(prefix):
                    return True
        return False

    def has_cluster_access(self, cluster: str) -> bool:
        """Check if team has access to a cluster."""
        return "*" in self.clusters or cluster in self.clusters

    def get_member_ids(self) -> list[str]:
        """Get list of all member user IDs."""
        return [m.user_id for m in self.members]

    def is_member(self, user_id: str) -> bool:
        """Check if a user is a member of this team."""
        return user_id in self.get_member_ids()

    class Config:
        """Pydantic model configuration."""

        json_encoders = {datetime: lambda v: v.isoformat()}


class UserRole(BaseModel):
    """Role assignment for a user with scope."""

    role_name: str = Field(..., description="Name of the assigned role")
    scope: PermissionScope = Field(
        default=PermissionScope.TEAM, description="Scope of the role assignment"
    )
    team_id: str | None = Field(default=None, description="Team ID for team-scoped roles")
    namespace: str | None = Field(
        default=None, description="Namespace for namespace-scoped roles"
    )
    cluster: str | None = Field(default=None, description="Cluster for cluster-scoped roles")
    assigned_at: datetime = Field(default_factory=utc_now)
    assigned_by: str | None = Field(default=None, description="Who assigned this role")
    expires_at: datetime | None = Field(default=None, description="Role expiration time")

    def is_expired(self) -> bool:
        """Check if the role assignment has expired."""
        if self.expires_at is None:
            return False
        return datetime.now(timezone.utc) >= self.expires_at


class User(BaseModel):
    """User model for authentication and authorization.

    Represents a user in the system with their roles and team memberships.
    """

    id: str = Field(default_factory=generate_id)
    email: EmailStr = Field(..., description="User email address")
    name: str = Field(..., description="Display name")
    username: str | None = Field(default=None, description="Username (if different from email)")
    avatar_url: str | None = Field(default=None, description="Profile picture URL")

    # Roles and permissions
    roles: list[UserRole] = Field(default_factory=list, description="Assigned roles")
    teams: list[str] = Field(default_factory=list, description="Team IDs the user belongs to")

    # OIDC/SSO integration
    external_id: str | None = Field(
        default=None, description="External identity provider user ID"
    )
    provider: str | None = Field(default=None, description="Identity provider name")
    groups: list[str] = Field(
        default_factory=list, description="Groups from identity provider"
    )

    # Account status
    is_active: bool = Field(default=True)
    is_service_account: bool = Field(default=False, description="Whether this is a service account")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    last_login_at: datetime | None = Field(default=None)

    # Session management
    session_id: str | None = Field(default=None, description="Current session ID")
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("username", mode="before")
    @classmethod
    def set_username(cls, v: str | None, info) -> str:
        """Set username to email prefix if not provided."""
        if v is None and info.data.get("email"):
            return info.data["email"].split("@")[0]
        return v

    def get_active_roles(self) -> list[UserRole]:
        """Get list of non-expired roles."""
        return [r for r in self.roles if not r.is_expired()]

    def has_role(self, role_name: str, scope: PermissionScope | None = None) -> bool:
        """Check if user has a specific role.

        Args:
            role_name: Name of the role to check
            scope: Optional scope to filter by

        Returns:
            True if user has the role
        """
        for role in self.get_active_roles():
            if role.role_name == role_name:
                if scope is None or role.scope == scope:
                    return True
        return False

    def get_roles_for_team(self, team_id: str) -> list[UserRole]:
        """Get roles scoped to a specific team."""
        return [
            r
            for r in self.get_active_roles()
            if r.team_id == team_id or r.scope == PermissionScope.GLOBAL
        ]

    def get_roles_for_namespace(self, namespace: str) -> list[UserRole]:
        """Get roles that apply to a specific namespace."""
        return [
            r
            for r in self.get_active_roles()
            if r.namespace == namespace
            or r.scope in (PermissionScope.GLOBAL, PermissionScope.TEAM)
        ]

    class Config:
        """Pydantic model configuration."""

        json_encoders = {datetime: lambda v: v.isoformat()}


class AuditEntry(BaseModel):
    """Audit log entry for tracking user actions.

    Captures who did what, when, where, and the outcome.
    """

    id: str = Field(default_factory=generate_id)
    timestamp: datetime = Field(default_factory=utc_now)

    # Who
    user_id: str = Field(..., description="User who performed the action")
    user_email: str | None = Field(default=None, description="User email for display")
    user_name: str | None = Field(default=None, description="User name for display")
    session_id: str | None = Field(default=None, description="Session ID")

    # What
    action: str = Field(..., description="Action performed (e.g., 'incident.resolve')")
    resource_type: str = Field(..., description="Type of resource affected")
    resource_id: str | None = Field(default=None, description="ID of affected resource")
    resource_name: str | None = Field(default=None, description="Name of affected resource")

    # Details
    details: dict[str, Any] = Field(
        default_factory=dict, description="Additional action details"
    )
    changes: dict[str, Any] | None = Field(
        default=None, description="Before/after values for updates"
    )

    # Where
    ip_address: str | None = Field(default=None, description="Client IP address")
    user_agent: str | None = Field(default=None, description="Client user agent")
    request_id: str | None = Field(default=None, description="Request correlation ID")

    # Context
    team_id: str | None = Field(default=None, description="Team context")
    namespace: str | None = Field(default=None, description="Kubernetes namespace context")
    cluster: str | None = Field(default=None, description="Kubernetes cluster context")

    # Outcome
    outcome: AuditOutcome = Field(default=AuditOutcome.SUCCESS)
    error_message: str | None = Field(default=None, description="Error message if failed")
    duration_ms: int | None = Field(default=None, description="Action duration in milliseconds")

    class Config:
        """Pydantic model configuration."""

        json_encoders = {datetime: lambda v: v.isoformat()}

    def to_log_format(self) -> str:
        """Convert to a single-line log format."""
        return (
            f"[{self.timestamp.isoformat()}] "
            f"{self.outcome.value.upper()} "
            f"user={self.user_email or self.user_id} "
            f"action={self.action} "
            f"resource={self.resource_type}/{self.resource_id or 'N/A'} "
            f"ip={self.ip_address or 'unknown'}"
        )


# Configuration Models


class OIDCConfig(BaseModel):
    """OIDC provider configuration."""

    issuer: str = Field(..., description="OIDC issuer URL")
    client_id: str = Field(..., description="OAuth client ID")
    client_secret: str = Field(default="", description="OAuth client secret")
    scopes: list[str] = Field(
        default=["openid", "profile", "email"],
        description="OAuth scopes to request",
    )
    audience: str | None = Field(default=None, description="Expected token audience")
    claims_mapping: dict[str, str] = Field(
        default_factory=lambda: {"email": "email", "name": "name", "groups": "groups"},
        description="Mapping from OIDC claims to user fields",
    )
    jwks_uri: str | None = Field(default=None, description="JWKS URI (auto-discovered if not set)")
    authorization_endpoint: str | None = Field(default=None)
    token_endpoint: str | None = Field(default=None)
    userinfo_endpoint: str | None = Field(default=None)
    end_session_endpoint: str | None = Field(default=None)
    token_expiry_buffer_seconds: int = Field(
        default=60, description="Buffer time before token expiry to trigger refresh"
    )


class RBACConfig(BaseModel):
    """RBAC configuration."""

    enabled: bool = Field(default=True, description="Whether RBAC is enabled")
    default_role: str = Field(default="viewer", description="Default role for new users")
    group_mappings: dict[str, str] = Field(
        default_factory=dict,
        description="Mapping from OIDC groups to role names",
    )
    role_hierarchy: dict[str, list[str]] = Field(
        default_factory=dict,
        description="Role inheritance hierarchy",
    )
    cache_ttl_seconds: int = Field(
        default=300, description="Permission cache TTL in seconds"
    )
    super_admin_groups: list[str] = Field(
        default_factory=list,
        description="Groups that automatically get super-admin role",
    )


class TenancyConfig(BaseModel):
    """Multi-tenancy configuration."""

    enabled: bool = Field(default=True, description="Whether multi-tenancy is enabled")
    isolation_level: str = Field(
        default="namespace",
        description="Isolation level: namespace, team, or cluster",
    )
    allow_cross_tenant_read: bool = Field(
        default=False,
        description="Allow reading incidents across tenants for visibility",
    )
    cross_tenant_roles: list[str] = Field(
        default_factory=lambda: ["super-admin"],
        description="Roles that can access cross-tenant resources",
    )
    default_team: str | None = Field(
        default=None, description="Default team for users without team assignment"
    )
    enforce_namespace_labels: bool = Field(
        default=True,
        description="Require namespace labels for tenant identification",
    )


class AuditConfig(BaseModel):
    """Audit logging configuration."""

    enabled: bool = Field(default=True, description="Whether audit logging is enabled")
    destinations: list[str] = Field(
        default_factory=lambda: ["file"],
        description="Audit log destinations: file, database, external",
    )
    file_path: str = Field(
        default="/var/log/kubeai-ops/audit.log",
        description="Path for file-based audit logs",
    )
    external_url: str | None = Field(
        default=None, description="URL for external audit log destination"
    )
    retention_days: int = Field(default=90, description="Audit log retention in days")
    include_request_body: bool = Field(
        default=False, description="Include request body in audit logs"
    )
    include_response_body: bool = Field(
        default=False, description="Include response body in audit logs"
    )
    exclude_actions: list[str] = Field(
        default_factory=lambda: ["incidents:read", "health:check"],
        description="Actions to exclude from audit logging",
    )


class AuthConfig(BaseModel):
    """Complete authentication and authorization configuration."""

    enabled: bool = Field(default=True, description="Whether auth is enabled")
    provider: str = Field(default="oidc", description="Auth provider: oidc, local, or none")
    oidc: OIDCConfig | None = Field(default=None, description="OIDC configuration")
    rbac: RBACConfig = Field(default_factory=RBACConfig, description="RBAC configuration")
    tenancy: TenancyConfig = Field(
        default_factory=TenancyConfig, description="Multi-tenancy configuration"
    )
    audit: AuditConfig = Field(default_factory=AuditConfig, description="Audit configuration")
    session_timeout_minutes: int = Field(
        default=480, description="Session timeout in minutes (8 hours default)"
    )
    api_key_enabled: bool = Field(
        default=True, description="Allow API key authentication"
    )
    api_key_header: str = Field(
        default="X-API-Key", description="Header name for API key"
    )

    @classmethod
    def from_yaml(cls, config_dict: dict[str, Any]) -> "AuthConfig":
        """Create config from YAML configuration dict."""
        auth_config = config_dict.get("auth", {})
        return cls(**auth_config)
