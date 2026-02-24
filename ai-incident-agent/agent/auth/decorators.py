"""Permission Check Decorators for KubeAI-Ops.

This module provides:
- @require_permission - Check specific permissions
- @require_role - Check role membership
- @require_team_access - Check team access
- @require_namespace_access - Check namespace access
- @audit_action - Audit logging for actions
"""

import functools
import logging
import time
from datetime import datetime, timezone
from typing import Any, Callable, ParamSpec, TypeVar

from fastapi import HTTPException, status

from .models import AuditOutcome, User
from .rbac import RBACEngine, PermissionDeniedError, get_rbac_engine
from .tenancy import TenancyManager, TenantContext, CrossTenantAccessError, get_tenancy_manager
from .audit import AuditLogger, get_audit_logger
from .middleware import RequestContext, get_request_context

logger = logging.getLogger(__name__)

P = ParamSpec("P")
R = TypeVar("R")


def _get_user_from_args(args: tuple, kwargs: dict) -> User | None:
    """Extract user from function arguments.

    Looks for 'user' or 'current_user' in kwargs,
    or RequestContext as first positional argument.
    """
    # Check kwargs
    if "user" in kwargs:
        return kwargs["user"]
    if "current_user" in kwargs:
        return kwargs["current_user"]
    if "context" in kwargs and isinstance(kwargs["context"], RequestContext):
        return kwargs["context"].user

    # Check first positional argument
    if args:
        if isinstance(args[0], User):
            return args[0]
        if isinstance(args[0], RequestContext):
            return args[0].user

    # Try to get from context variable
    ctx = get_request_context()
    if ctx and ctx.user:
        return ctx.user

    return None


def _get_context_from_args(args: tuple, kwargs: dict) -> RequestContext | None:
    """Extract request context from function arguments."""
    if "context" in kwargs and isinstance(kwargs["context"], RequestContext):
        return kwargs["context"]

    if args and isinstance(args[0], RequestContext):
        return args[0]

    return get_request_context()


def require_permission(
    permission: str,
    resource_id_param: str | None = None,
    raise_on_deny: bool = True,
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Decorator to require a specific permission.

    Args:
        permission: Permission name in format "resource:action"
        resource_id_param: Parameter name containing resource ID for audit
        raise_on_deny: Whether to raise HTTPException on denial

    Returns:
        Decorated function

    Example:
        @require_permission("incidents:write")
        async def update_incident(incident_id: str, user: User):
            ...
    """

    def decorator(func: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(func)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            user = _get_user_from_args(args, kwargs)
            context = _get_context_from_args(args, kwargs)

            if not user:
                if raise_on_deny:
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="Authentication required",
                    )
                return None

            # Parse permission
            parts = permission.split(":")
            resource = parts[0] if len(parts) > 0 else "*"
            action = parts[1] if len(parts) > 1 else "*"

            # Build context for permission check
            perm_context: dict[str, Any] = {}
            if context and context.tenant_context:
                perm_context["team_id"] = context.tenant_context.current_team_id
                perm_context["namespace"] = context.tenant_context.current_namespace

            # Get resource ID for audit
            resource_id = None
            if resource_id_param and resource_id_param in kwargs:
                resource_id = str(kwargs[resource_id_param])

            # Check permission
            rbac = get_rbac_engine()
            try:
                await rbac.require_permission(
                    user, resource, action, perm_context, resource_id
                )
            except PermissionDeniedError as e:
                # Log denied access
                audit = get_audit_logger()
                await audit.log_denied(
                    user_id=user.id,
                    action=permission,
                    resource_type=resource,
                    resource_id=resource_id,
                    user_email=user.email,
                    ip_address=context.ip_address if context else None,
                    request_id=context.request_id if context else None,
                )

                if raise_on_deny:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=f"Permission denied: {permission}",
                    )
                return None

            return await func(*args, **kwargs)

        return wrapper

    return decorator


def require_role(
    role_name: str,
    team_id_param: str | None = None,
    raise_on_deny: bool = True,
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Decorator to require a specific role.

    Args:
        role_name: Required role name
        team_id_param: Parameter name containing team ID
        raise_on_deny: Whether to raise HTTPException on denial

    Returns:
        Decorated function

    Example:
        @require_role("admin")
        async def admin_action(user: User):
            ...
    """

    def decorator(func: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(func)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            user = _get_user_from_args(args, kwargs)
            context = _get_context_from_args(args, kwargs)

            if not user:
                if raise_on_deny:
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="Authentication required",
                    )
                return None

            # Get team ID if specified
            team_id = None
            if team_id_param and team_id_param in kwargs:
                team_id = str(kwargs[team_id_param])
            elif context and context.tenant_context:
                team_id = context.tenant_context.current_team_id

            # Check role
            rbac = get_rbac_engine()
            has_role = await rbac.check_role(user, role_name, team_id=team_id)

            if not has_role:
                # Log denied access
                audit = get_audit_logger()
                await audit.log_denied(
                    user_id=user.id,
                    action=f"role:{role_name}",
                    resource_type="role",
                    user_email=user.email,
                    ip_address=context.ip_address if context else None,
                    request_id=context.request_id if context else None,
                    details={"required_role": role_name, "team_id": team_id},
                )

                if raise_on_deny:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=f"Role required: {role_name}",
                    )
                return None

            return await func(*args, **kwargs)

        return wrapper

    return decorator


def require_team_access(
    team_id_param: str = "team_id",
    raise_on_deny: bool = True,
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Decorator to require access to a team.

    Args:
        team_id_param: Parameter name containing team ID
        raise_on_deny: Whether to raise HTTPException on denial

    Returns:
        Decorated function

    Example:
        @require_team_access()
        async def get_team_incidents(team_id: str, user: User):
            ...
    """

    def decorator(func: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(func)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            user = _get_user_from_args(args, kwargs)
            context = _get_context_from_args(args, kwargs)

            if not user:
                if raise_on_deny:
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="Authentication required",
                    )
                return None

            # Get team ID
            team_id = kwargs.get(team_id_param)
            if not team_id:
                if raise_on_deny:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Missing required parameter: {team_id_param}",
                    )
                return None

            team_id = str(team_id)

            # Check tenant context
            tenant_ctx = context.tenant_context if context else None
            if tenant_ctx:
                if not tenant_ctx.can_access_team(team_id):
                    # Log denied access
                    audit = get_audit_logger()
                    await audit.log_denied(
                        user_id=user.id,
                        action="team:access",
                        resource_type="team",
                        resource_id=team_id,
                        user_email=user.email,
                        ip_address=context.ip_address if context else None,
                        request_id=context.request_id if context else None,
                    )

                    if raise_on_deny:
                        raise HTTPException(
                            status_code=status.HTTP_403_FORBIDDEN,
                            detail=f"Access denied to team: {team_id}",
                        )
                    return None
            else:
                # No tenant context, check team membership
                if team_id not in user.teams:
                    if raise_on_deny:
                        raise HTTPException(
                            status_code=status.HTTP_403_FORBIDDEN,
                            detail=f"Access denied to team: {team_id}",
                        )
                    return None

            return await func(*args, **kwargs)

        return wrapper

    return decorator


def require_namespace_access(
    namespace_param: str = "namespace",
    raise_on_deny: bool = True,
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Decorator to require access to a Kubernetes namespace.

    Args:
        namespace_param: Parameter name containing namespace
        raise_on_deny: Whether to raise HTTPException on denial

    Returns:
        Decorated function

    Example:
        @require_namespace_access()
        async def get_namespace_pods(namespace: str, user: User):
            ...
    """

    def decorator(func: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(func)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            user = _get_user_from_args(args, kwargs)
            context = _get_context_from_args(args, kwargs)

            if not user:
                if raise_on_deny:
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="Authentication required",
                    )
                return None

            # Get namespace
            namespace = kwargs.get(namespace_param)
            if not namespace:
                if raise_on_deny:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Missing required parameter: {namespace_param}",
                    )
                return None

            namespace = str(namespace)

            # Check tenant context
            tenant_ctx = context.tenant_context if context else None
            if tenant_ctx:
                if not tenant_ctx.can_access_namespace(namespace):
                    # Log denied access
                    audit = get_audit_logger()
                    await audit.log_denied(
                        user_id=user.id,
                        action="namespace:access",
                        resource_type="namespace",
                        resource_id=namespace,
                        user_email=user.email,
                        ip_address=context.ip_address if context else None,
                        request_id=context.request_id if context else None,
                    )

                    if raise_on_deny:
                        raise HTTPException(
                            status_code=status.HTTP_403_FORBIDDEN,
                            detail=f"Access denied to namespace: {namespace}",
                        )
                    return None

            return await func(*args, **kwargs)

        return wrapper

    return decorator


def audit_action(
    action_name: str,
    resource_type: str = "unknown",
    resource_id_param: str | None = None,
    include_result: bool = False,
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Decorator to audit an action.

    Args:
        action_name: Name of the action being audited
        resource_type: Type of resource being accessed
        resource_id_param: Parameter name containing resource ID
        include_result: Whether to include function result in audit

    Returns:
        Decorated function

    Example:
        @audit_action("incident.resolve", resource_type="incident", resource_id_param="incident_id")
        async def resolve_incident(incident_id: str, user: User):
            ...
    """

    def decorator(func: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(func)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            user = _get_user_from_args(args, kwargs)
            context = _get_context_from_args(args, kwargs)

            # Get resource ID
            resource_id = None
            if resource_id_param and resource_id_param in kwargs:
                resource_id = str(kwargs[resource_id_param])

            # Prepare audit details
            audit_details = {
                "function": func.__name__,
                "args_count": len(args),
                "kwargs_keys": list(kwargs.keys()),
            }

            start_time = time.time()
            outcome = AuditOutcome.SUCCESS
            error_message = None
            result = None

            try:
                result = await func(*args, **kwargs)
                return result

            except HTTPException as e:
                outcome = AuditOutcome.DENIED if e.status_code == 403 else AuditOutcome.FAILURE
                error_message = str(e.detail)
                raise

            except Exception as e:
                outcome = AuditOutcome.ERROR
                error_message = str(e)
                raise

            finally:
                duration_ms = int((time.time() - start_time) * 1000)

                # Log audit entry
                audit = get_audit_logger()
                if user:
                    if include_result and result is not None:
                        audit_details["result"] = str(result)[:500]  # Truncate result

                    await audit.log(
                        user_id=user.id,
                        action=action_name,
                        resource_type=resource_type,
                        resource_id=resource_id,
                        outcome=outcome,
                        error_message=error_message,
                        duration_ms=duration_ms,
                        details=audit_details,
                        user_email=user.email,
                        user_name=user.name,
                        ip_address=context.ip_address if context else None,
                        user_agent=context.user_agent if context else None,
                        request_id=context.request_id if context else None,
                        team_id=context.tenant_context.current_team_id
                        if context and context.tenant_context
                        else None,
                        namespace=context.tenant_context.current_namespace
                        if context and context.tenant_context
                        else None,
                    )

        return wrapper

    return decorator


def require_super_admin(
    raise_on_deny: bool = True,
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Decorator to require super-admin role.

    Args:
        raise_on_deny: Whether to raise HTTPException on denial

    Returns:
        Decorated function

    Example:
        @require_super_admin()
        async def system_config(user: User):
            ...
    """
    return require_role("super-admin", raise_on_deny=raise_on_deny)


def require_any_permission(
    *permissions: str,
    raise_on_deny: bool = True,
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Decorator to require any of the specified permissions.

    Args:
        permissions: Permission names to check (any must match)
        raise_on_deny: Whether to raise HTTPException on denial

    Returns:
        Decorated function

    Example:
        @require_any_permission("incidents:write", "incidents:resolve")
        async def update_incident(incident_id: str, user: User):
            ...
    """

    def decorator(func: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(func)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            user = _get_user_from_args(args, kwargs)
            context = _get_context_from_args(args, kwargs)

            if not user:
                if raise_on_deny:
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="Authentication required",
                    )
                return None

            # Build context for permission check
            perm_context: dict[str, Any] = {}
            if context and context.tenant_context:
                perm_context["team_id"] = context.tenant_context.current_team_id
                perm_context["namespace"] = context.tenant_context.current_namespace

            # Check permissions
            rbac = get_rbac_engine()
            has_any = False

            for permission in permissions:
                parts = permission.split(":")
                resource = parts[0] if len(parts) > 0 else "*"
                action = parts[1] if len(parts) > 1 else "*"

                if await rbac.check_permission(user, resource, action, perm_context):
                    has_any = True
                    break

            if not has_any:
                # Log denied access
                audit = get_audit_logger()
                await audit.log_denied(
                    user_id=user.id,
                    action="|".join(permissions),
                    resource_type="multiple",
                    user_email=user.email,
                    ip_address=context.ip_address if context else None,
                    request_id=context.request_id if context else None,
                    details={"required_permissions": list(permissions)},
                )

                if raise_on_deny:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=f"One of these permissions required: {', '.join(permissions)}",
                    )
                return None

            return await func(*args, **kwargs)

        return wrapper

    return decorator


def require_all_permissions(
    *permissions: str,
    raise_on_deny: bool = True,
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Decorator to require all of the specified permissions.

    Args:
        permissions: Permission names to check (all must match)
        raise_on_deny: Whether to raise HTTPException on denial

    Returns:
        Decorated function

    Example:
        @require_all_permissions("incidents:read", "runbooks:execute")
        async def execute_runbook_for_incident(incident_id: str, runbook_id: str, user: User):
            ...
    """

    def decorator(func: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(func)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            user = _get_user_from_args(args, kwargs)
            context = _get_context_from_args(args, kwargs)

            if not user:
                if raise_on_deny:
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="Authentication required",
                    )
                return None

            # Build context for permission check
            perm_context: dict[str, Any] = {}
            if context and context.tenant_context:
                perm_context["team_id"] = context.tenant_context.current_team_id
                perm_context["namespace"] = context.tenant_context.current_namespace

            # Check all permissions
            rbac = get_rbac_engine()
            missing_permissions = []

            for permission in permissions:
                parts = permission.split(":")
                resource = parts[0] if len(parts) > 0 else "*"
                action = parts[1] if len(parts) > 1 else "*"

                if not await rbac.check_permission(user, resource, action, perm_context):
                    missing_permissions.append(permission)

            if missing_permissions:
                # Log denied access
                audit = get_audit_logger()
                await audit.log_denied(
                    user_id=user.id,
                    action="&".join(permissions),
                    resource_type="multiple",
                    user_email=user.email,
                    ip_address=context.ip_address if context else None,
                    request_id=context.request_id if context else None,
                    details={
                        "required_permissions": list(permissions),
                        "missing_permissions": missing_permissions,
                    },
                )

                if raise_on_deny:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=f"Missing permissions: {', '.join(missing_permissions)}",
                    )
                return None

            return await func(*args, **kwargs)

        return wrapper

    return decorator
