"""PagerDuty on-call schedule and escalation policy management.

This module provides functionality to retrieve on-call information,
schedules, and escalation policies for integration with ChatOps @mentions.
"""

from __future__ import annotations

from datetime import datetime, timezone, timedelta
from typing import Any

import structlog
from pydantic import BaseModel, Field

from .client import PagerDutyClient, PagerDutyAPIError

logger = structlog.get_logger(__name__)


class OnCallUser(BaseModel):
    """Information about an on-call user."""

    id: str = Field(description="PagerDuty user ID")
    name: str = Field(description="User's full name")
    email: str = Field(description="User's email address")
    avatar_url: str | None = Field(default=None, description="URL to user's avatar")
    html_url: str | None = Field(default=None, description="URL to user profile")
    time_zone: str | None = Field(default=None, description="User's time zone")
    contact_methods: list[dict[str, Any]] = Field(
        default_factory=list,
        description="User's contact methods",
    )
    slack_id: str | None = Field(
        default=None,
        description="Slack user ID for @mentions",
    )

    @classmethod
    def from_api_response(cls, data: dict[str, Any]) -> "OnCallUser":
        """Create an OnCallUser from PagerDuty API response.

        Args:
            data: User data from PagerDuty API

        Returns:
            OnCallUser instance
        """
        return cls(
            id=data.get("id", ""),
            name=data.get("name", ""),
            email=data.get("email", ""),
            avatar_url=data.get("avatar_url"),
            html_url=data.get("html_url"),
            time_zone=data.get("time_zone"),
            contact_methods=data.get("contact_methods", []),
        )

    def get_slack_mention(self) -> str:
        """Get Slack mention format for this user.

        Returns:
            Slack mention string (e.g., <@U123456>)
        """
        if self.slack_id:
            return f"<@{self.slack_id}>"
        # Fall back to email if no Slack ID
        return self.email

    def get_discord_mention(self) -> str:
        """Get Discord mention format for this user.

        Returns:
            Discord mention string or fallback
        """
        # Discord integration would need a separate lookup
        # For now, return a displayable format
        return f"@{self.name}"


class Schedule(BaseModel):
    """PagerDuty schedule information."""

    id: str = Field(description="Schedule ID")
    name: str = Field(description="Schedule name")
    description: str | None = Field(default=None, description="Schedule description")
    time_zone: str = Field(description="Schedule time zone")
    html_url: str | None = Field(default=None, description="URL to schedule")
    users: list[OnCallUser] = Field(
        default_factory=list,
        description="Users in this schedule",
    )

    @classmethod
    def from_api_response(cls, data: dict[str, Any]) -> "Schedule":
        """Create a Schedule from PagerDuty API response.

        Args:
            data: Schedule data from PagerDuty API

        Returns:
            Schedule instance
        """
        users = []
        for user_data in data.get("users", []):
            users.append(OnCallUser.from_api_response(user_data))

        return cls(
            id=data.get("id", ""),
            name=data.get("name", ""),
            description=data.get("description"),
            time_zone=data.get("time_zone", "UTC"),
            html_url=data.get("html_url"),
            users=users,
        )


class EscalationLevel(BaseModel):
    """A level in an escalation policy."""

    level: int = Field(description="Escalation level (1-based)")
    escalation_delay_in_minutes: int = Field(
        description="Minutes before escalating to next level",
    )
    targets: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Escalation targets at this level",
    )
    users: list[OnCallUser] = Field(
        default_factory=list,
        description="Users at this escalation level",
    )


class EscalationPolicy(BaseModel):
    """PagerDuty escalation policy information."""

    id: str = Field(description="Escalation policy ID")
    name: str = Field(description="Policy name")
    description: str | None = Field(default=None, description="Policy description")
    html_url: str | None = Field(default=None, description="URL to policy")
    num_loops: int = Field(
        default=0,
        description="Number of times to loop through levels",
    )
    escalation_rules: list[EscalationLevel] = Field(
        default_factory=list,
        description="Escalation levels/rules",
    )
    services: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Services using this policy",
    )

    @classmethod
    def from_api_response(cls, data: dict[str, Any]) -> "EscalationPolicy":
        """Create an EscalationPolicy from PagerDuty API response.

        Args:
            data: Escalation policy data from PagerDuty API

        Returns:
            EscalationPolicy instance
        """
        rules = []
        for i, rule_data in enumerate(data.get("escalation_rules", []), start=1):
            targets = rule_data.get("targets", [])
            users = []
            for target in targets:
                if target.get("type") == "user_reference":
                    users.append(OnCallUser(
                        id=target.get("id", ""),
                        name=target.get("summary", ""),
                        email="",  # Need separate lookup for email
                    ))

            rules.append(EscalationLevel(
                level=i,
                escalation_delay_in_minutes=rule_data.get(
                    "escalation_delay_in_minutes", 30
                ),
                targets=targets,
                users=users,
            ))

        return cls(
            id=data.get("id", ""),
            name=data.get("name", ""),
            description=data.get("description"),
            html_url=data.get("html_url"),
            num_loops=data.get("num_loops", 0),
            escalation_rules=rules,
            services=data.get("services", []),
        )


class OnCallEntry(BaseModel):
    """An on-call shift entry."""

    user: OnCallUser = Field(description="User on call")
    schedule_id: str | None = Field(default=None, description="Schedule ID")
    schedule_name: str | None = Field(default=None, description="Schedule name")
    escalation_policy_id: str | None = Field(
        default=None,
        description="Escalation policy ID",
    )
    escalation_level: int = Field(default=1, description="Escalation level")
    start: datetime = Field(description="Shift start time")
    end: datetime = Field(description="Shift end time")

    @classmethod
    def from_api_response(cls, data: dict[str, Any]) -> "OnCallEntry":
        """Create an OnCallEntry from PagerDuty API response.

        Args:
            data: On-call entry data from PagerDuty API

        Returns:
            OnCallEntry instance
        """
        user_data = data.get("user", {})
        schedule_data = data.get("schedule", {})
        escalation_policy_data = data.get("escalation_policy", {})

        start = datetime.fromisoformat(
            data.get("start", datetime.now(timezone.utc).isoformat())
            .replace("Z", "+00:00")
        )
        end = datetime.fromisoformat(
            data.get("end", (datetime.now(timezone.utc) + timedelta(days=1)).isoformat())
            .replace("Z", "+00:00")
        )

        return cls(
            user=OnCallUser.from_api_response(user_data),
            schedule_id=schedule_data.get("id"),
            schedule_name=schedule_data.get("summary"),
            escalation_policy_id=escalation_policy_data.get("id"),
            escalation_level=data.get("escalation_level", 1),
            start=start,
            end=end,
        )


class OnCallManager:
    """Manager for PagerDuty on-call information.

    This class provides methods to retrieve on-call schedules, users,
    and escalation policies for ChatOps integration.

    Example:
        ```python
        manager = OnCallManager(client)

        # Get current on-call
        on_call = await manager.get_current_on_call(service_id="ABC123")

        # Format for Slack
        for entry in on_call:
            mention = entry.user.get_slack_mention()
        ```
    """

    def __init__(
        self,
        client: PagerDutyClient,
        slack_user_mapping: dict[str, str] | None = None,
    ) -> None:
        """Initialize the on-call manager.

        Args:
            client: PagerDuty API client
            slack_user_mapping: Mapping of PagerDuty email to Slack user ID
        """
        self.client = client
        self.slack_user_mapping = slack_user_mapping or {}
        self.logger = logger.bind(component="pd_oncall_manager")

        # Cache for user data
        self._user_cache: dict[str, OnCallUser] = {}
        self._cache_ttl = timedelta(minutes=5)
        self._cache_updated: datetime | None = None

    def _is_cache_valid(self) -> bool:
        """Check if the user cache is still valid.

        Returns:
            True if cache is valid, False otherwise
        """
        if not self._cache_updated:
            return False
        return datetime.now(timezone.utc) - self._cache_updated < self._cache_ttl

    def _enrich_user_with_slack(self, user: OnCallUser) -> OnCallUser:
        """Add Slack ID to user if available in mapping.

        Args:
            user: User to enrich

        Returns:
            User with Slack ID if available
        """
        if user.email in self.slack_user_mapping:
            user.slack_id = self.slack_user_mapping[user.email]
        return user

    async def get_user(self, user_id: str) -> OnCallUser | None:
        """Get a PagerDuty user by ID.

        Args:
            user_id: PagerDuty user ID

        Returns:
            OnCallUser if found, None otherwise
        """
        # Check cache
        if self._is_cache_valid() and user_id in self._user_cache:
            return self._user_cache[user_id]

        try:
            response = await self.client.api_get(
                f"/users/{user_id}",
                params={"include[]": ["contact_methods"]},
            )
            user_data = response.get("user", {})
            if user_data:
                user = OnCallUser.from_api_response(user_data)
                user = self._enrich_user_with_slack(user)
                self._user_cache[user_id] = user
                return user
            return None

        except PagerDutyAPIError as e:
            self.logger.error(
                "Failed to get PagerDuty user",
                user_id=user_id,
                error=str(e),
            )
            return None

    async def get_current_on_call(
        self,
        service_id: str | None = None,
        schedule_id: str | None = None,
        escalation_policy_id: str | None = None,
        include_resolved: bool = False,
    ) -> list[OnCallEntry]:
        """Get current on-call entries.

        Args:
            service_id: Filter by service ID
            schedule_id: Filter by schedule ID
            escalation_policy_id: Filter by escalation policy ID
            include_resolved: Include resolved on-call entries

        Returns:
            List of current on-call entries
        """
        params: dict[str, Any] = {
            "time_zone": "UTC",
        }

        if schedule_id:
            params["schedule_ids[]"] = [schedule_id]
        if escalation_policy_id:
            params["escalation_policy_ids[]"] = [escalation_policy_id]

        try:
            response = await self.client.api_get("/oncalls", params=params)
            oncalls_data = response.get("oncalls", [])

            entries = []
            for data in oncalls_data:
                entry = OnCallEntry.from_api_response(data)
                entry.user = self._enrich_user_with_slack(entry.user)
                entries.append(entry)

            # Filter by service if specified
            if service_id:
                # Get service to find its escalation policy
                service_response = await self.client.api_get(
                    f"/services/{service_id}"
                )
                service_data = service_response.get("service", {})
                policy_id = service_data.get("escalation_policy", {}).get("id")
                if policy_id:
                    entries = [
                        e for e in entries
                        if e.escalation_policy_id == policy_id
                    ]

            self.logger.debug(
                "Retrieved on-call entries",
                count=len(entries),
                service_id=service_id,
            )

            return entries

        except PagerDutyAPIError as e:
            self.logger.error(
                "Failed to get on-call entries",
                error=str(e),
            )
            return []

    async def get_on_call_for_service(
        self,
        service_id: str,
        level: int | None = None,
    ) -> list[OnCallUser]:
        """Get on-call users for a specific service.

        Args:
            service_id: PagerDuty service ID
            level: Optional escalation level filter (1-based)

        Returns:
            List of on-call users
        """
        entries = await self.get_current_on_call(service_id=service_id)

        if level is not None:
            entries = [e for e in entries if e.escalation_level == level]

        # Deduplicate users
        seen_ids: set[str] = set()
        users: list[OnCallUser] = []
        for entry in entries:
            if entry.user.id not in seen_ids:
                seen_ids.add(entry.user.id)
                users.append(entry.user)

        return users

    async def get_schedule(self, schedule_id: str) -> Schedule | None:
        """Get a PagerDuty schedule by ID.

        Args:
            schedule_id: Schedule ID

        Returns:
            Schedule if found, None otherwise
        """
        try:
            response = await self.client.api_get(f"/schedules/{schedule_id}")
            schedule_data = response.get("schedule", {})
            if schedule_data:
                return Schedule.from_api_response(schedule_data)
            return None

        except PagerDutyAPIError as e:
            self.logger.error(
                "Failed to get schedule",
                schedule_id=schedule_id,
                error=str(e),
            )
            return None

    async def list_schedules(
        self,
        query: str | None = None,
        limit: int = 25,
    ) -> list[Schedule]:
        """List PagerDuty schedules.

        Args:
            query: Optional search query
            limit: Maximum number of schedules to return

        Returns:
            List of schedules
        """
        params: dict[str, Any] = {"limit": limit}
        if query:
            params["query"] = query

        try:
            response = await self.client.api_get("/schedules", params=params)
            schedules_data = response.get("schedules", [])
            return [
                Schedule.from_api_response(data)
                for data in schedules_data
            ]

        except PagerDutyAPIError as e:
            self.logger.error("Failed to list schedules", error=str(e))
            return []

    async def get_escalation_policy(
        self,
        policy_id: str,
    ) -> EscalationPolicy | None:
        """Get an escalation policy by ID.

        Args:
            policy_id: Escalation policy ID

        Returns:
            EscalationPolicy if found, None otherwise
        """
        try:
            response = await self.client.api_get(
                f"/escalation_policies/{policy_id}"
            )
            policy_data = response.get("escalation_policy", {})
            if policy_data:
                return EscalationPolicy.from_api_response(policy_data)
            return None

        except PagerDutyAPIError as e:
            self.logger.error(
                "Failed to get escalation policy",
                policy_id=policy_id,
                error=str(e),
            )
            return None

    async def list_escalation_policies(
        self,
        query: str | None = None,
        limit: int = 25,
    ) -> list[EscalationPolicy]:
        """List escalation policies.

        Args:
            query: Optional search query
            limit: Maximum number of policies to return

        Returns:
            List of escalation policies
        """
        params: dict[str, Any] = {"limit": limit}
        if query:
            params["query"] = query

        try:
            response = await self.client.api_get(
                "/escalation_policies",
                params=params,
            )
            policies_data = response.get("escalation_policies", [])
            return [
                EscalationPolicy.from_api_response(data)
                for data in policies_data
            ]

        except PagerDutyAPIError as e:
            self.logger.error("Failed to list escalation policies", error=str(e))
            return []

    async def get_users_at_escalation_level(
        self,
        policy_id: str,
        level: int = 1,
    ) -> list[OnCallUser]:
        """Get users at a specific escalation level.

        Args:
            policy_id: Escalation policy ID
            level: Escalation level (1-based)

        Returns:
            List of users at that escalation level
        """
        policy = await self.get_escalation_policy(policy_id)
        if not policy:
            return []

        for rule in policy.escalation_rules:
            if rule.level == level:
                # Enrich users with full details and Slack IDs
                enriched_users = []
                for user in rule.users:
                    full_user = await self.get_user(user.id)
                    if full_user:
                        enriched_users.append(full_user)
                    else:
                        enriched_users.append(self._enrich_user_with_slack(user))
                return enriched_users

        return []

    async def format_on_call_for_slack(
        self,
        service_id: str | None = None,
        include_schedule: bool = True,
    ) -> str:
        """Format on-call information for Slack display.

        Args:
            service_id: Optional service filter
            include_schedule: Whether to include schedule info

        Returns:
            Formatted string for Slack
        """
        entries = await self.get_current_on_call(service_id=service_id)

        if not entries:
            return "No on-call information available."

        lines = ["*Current On-Call:*"]

        # Group by escalation level
        by_level: dict[int, list[OnCallEntry]] = {}
        for entry in entries:
            level = entry.escalation_level
            if level not in by_level:
                by_level[level] = []
            by_level[level].append(entry)

        for level in sorted(by_level.keys()):
            level_entries = by_level[level]
            lines.append(f"\n*Level {level}:*")

            for entry in level_entries:
                mention = entry.user.get_slack_mention()
                schedule_info = ""
                if include_schedule and entry.schedule_name:
                    schedule_info = f" ({entry.schedule_name})"
                lines.append(f"  - {mention}{schedule_info}")

        return "\n".join(lines)

    async def format_on_call_for_discord(
        self,
        service_id: str | None = None,
    ) -> str:
        """Format on-call information for Discord display.

        Args:
            service_id: Optional service filter

        Returns:
            Formatted string for Discord
        """
        entries = await self.get_current_on_call(service_id=service_id)

        if not entries:
            return "No on-call information available."

        lines = ["**Current On-Call:**"]

        # Group by escalation level
        by_level: dict[int, list[OnCallEntry]] = {}
        for entry in entries:
            level = entry.escalation_level
            if level not in by_level:
                by_level[level] = []
            by_level[level].append(entry)

        for level in sorted(by_level.keys()):
            level_entries = by_level[level]
            lines.append(f"\n**Level {level}:**")

            for entry in level_entries:
                mention = entry.user.get_discord_mention()
                lines.append(f"  - {mention}")

        return "\n".join(lines)

    def update_slack_mapping(self, mapping: dict[str, str]) -> None:
        """Update the Slack user ID mapping.

        Args:
            mapping: Dictionary of PagerDuty email to Slack user ID
        """
        self.slack_user_mapping.update(mapping)
        # Invalidate cache to force re-enrichment
        self._user_cache.clear()
        self._cache_updated = None
