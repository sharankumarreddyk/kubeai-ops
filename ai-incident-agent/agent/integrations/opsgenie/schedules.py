"""Opsgenie schedule and on-call management.

This module provides functionality to query Opsgenie schedules and rotations
to determine who is currently on-call. This is useful for directing alerts
to the right responders and for displaying on-call information in incidents.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from enum import Enum
from typing import Any

import structlog

from .client import (
    OpsgenieClient,
    OpsgenieClientError,
    OpsgenieNotFoundError,
)

logger = structlog.get_logger(__name__)


class RotationType(str, Enum):
    """Types of schedule rotation."""

    DAILY = "daily"
    WEEKLY = "weekly"
    HOURLY = "hourly"


class ParticipantType(str, Enum):
    """Types of on-call participants."""

    USER = "user"
    TEAM = "team"
    ESCALATION = "escalation"
    NONE = "none"


@dataclass
class OnCallParticipant:
    """Represents an on-call participant.

    Attributes:
        id: Unique identifier for the participant.
        name: Display name of the participant.
        type: Type of participant (user, team, escalation).
        email: Email address (for user participants).
        username: Username (for user participants).
        on_call_since: When this participant started being on-call.
        on_call_until: When this participant's on-call period ends.
        escalation_level: Escalation level in the rotation.
    """

    id: str
    name: str
    type: ParticipantType
    email: str | None = None
    username: str | None = None
    on_call_since: datetime | None = None
    on_call_until: datetime | None = None
    escalation_level: int = 1

    @classmethod
    def from_api_response(cls, data: dict[str, Any]) -> "OnCallParticipant":
        """Create participant from API response.

        Args:
            data: Participant data from Opsgenie API.

        Returns:
            OnCallParticipant instance.
        """
        participant_type = ParticipantType.USER
        type_str = data.get("type", "user").lower()
        try:
            participant_type = ParticipantType(type_str)
        except ValueError:
            pass

        # Parse datetime fields
        on_call_since = None
        on_call_until = None

        since_str = data.get("onCallParticipantsSince") or data.get("startDate")
        if since_str:
            if isinstance(since_str, str):
                on_call_since = datetime.fromisoformat(
                    since_str.replace("Z", "+00:00")
                )
            elif isinstance(since_str, datetime):
                on_call_since = since_str

        until_str = data.get("onCallParticipantsUntil") or data.get("endDate")
        if until_str:
            if isinstance(until_str, str):
                on_call_until = datetime.fromisoformat(
                    until_str.replace("Z", "+00:00")
                )
            elif isinstance(until_str, datetime):
                on_call_until = until_str

        return cls(
            id=data.get("id", ""),
            name=data.get("name", ""),
            type=participant_type,
            email=data.get("email"),
            username=data.get("username"),
            on_call_since=on_call_since,
            on_call_until=on_call_until,
            escalation_level=data.get("escalationLevel", 1),
        )

    def to_responder_dict(self) -> dict[str, str]:
        """Convert to Opsgenie responder format for alert creation.

        Returns:
            Dictionary suitable for alert responders field.
        """
        if self.type == ParticipantType.USER:
            if self.id:
                return {"type": "user", "id": self.id}
            elif self.username:
                return {"type": "user", "username": self.username}
        elif self.type == ParticipantType.TEAM:
            return {"type": "team", "id": self.id}
        elif self.type == ParticipantType.ESCALATION:
            return {"type": "escalation", "id": self.id}

        return {"type": "user", "id": self.id}


@dataclass
class ScheduleRotation:
    """Represents a rotation within a schedule.

    Attributes:
        id: Rotation identifier.
        name: Rotation name.
        type: Type of rotation (daily, weekly, hourly).
        length: Length of rotation in the specified type units.
        participants: List of participants in the rotation.
        start_date: When the rotation starts.
        end_date: When the rotation ends (None if ongoing).
        time_restriction: Time-based restrictions on the rotation.
    """

    id: str
    name: str
    type: RotationType
    length: int
    participants: list[OnCallParticipant]
    start_date: datetime | None = None
    end_date: datetime | None = None
    time_restriction: dict[str, Any] | None = None

    @classmethod
    def from_api_response(cls, data: dict[str, Any]) -> "ScheduleRotation":
        """Create rotation from API response.

        Args:
            data: Rotation data from Opsgenie API.

        Returns:
            ScheduleRotation instance.
        """
        rotation_type = RotationType.WEEKLY
        type_str = data.get("type", "weekly").lower()
        try:
            rotation_type = RotationType(type_str)
        except ValueError:
            pass

        # Parse participants
        participants = []
        for p in data.get("participants", []):
            participants.append(OnCallParticipant.from_api_response(p))

        # Parse dates
        start_date = None
        end_date = None

        if data.get("startDate"):
            start_str = data["startDate"]
            if isinstance(start_str, str):
                start_date = datetime.fromisoformat(
                    start_str.replace("Z", "+00:00")
                )

        if data.get("endDate"):
            end_str = data["endDate"]
            if isinstance(end_str, str):
                end_date = datetime.fromisoformat(
                    end_str.replace("Z", "+00:00")
                )

        return cls(
            id=data.get("id", ""),
            name=data.get("name", ""),
            type=rotation_type,
            length=data.get("length", 1),
            participants=participants,
            start_date=start_date,
            end_date=end_date,
            time_restriction=data.get("timeRestriction"),
        )


@dataclass
class OnCallSchedule:
    """Represents an Opsgenie on-call schedule.

    Attributes:
        id: Schedule identifier.
        name: Schedule name.
        description: Schedule description.
        timezone: Timezone for the schedule.
        enabled: Whether the schedule is enabled.
        owner_team: Team that owns the schedule.
        rotations: List of rotations in the schedule.
    """

    id: str
    name: str
    description: str
    timezone: str
    enabled: bool
    owner_team: dict[str, str] | None
    rotations: list[ScheduleRotation] = field(default_factory=list)

    @classmethod
    def from_api_response(cls, data: dict[str, Any]) -> "OnCallSchedule":
        """Create schedule from API response.

        Args:
            data: Schedule data from Opsgenie API.

        Returns:
            OnCallSchedule instance.
        """
        rotations = []
        for r in data.get("rotations", []):
            rotations.append(ScheduleRotation.from_api_response(r))

        return cls(
            id=data.get("id", ""),
            name=data.get("name", ""),
            description=data.get("description", ""),
            timezone=data.get("timezone", "UTC"),
            enabled=data.get("enabled", True),
            owner_team=data.get("ownerTeam"),
            rotations=rotations,
        )


@dataclass
class OnCallResult:
    """Result of an on-call query.

    Attributes:
        success: Whether the query was successful.
        participants: List of current on-call participants.
        schedule_name: Name of the schedule queried.
        schedule_id: ID of the schedule.
        queried_at: When the query was made.
        message: Additional information or error message.
    """

    success: bool
    participants: list[OnCallParticipant] = field(default_factory=list)
    schedule_name: str = ""
    schedule_id: str = ""
    queried_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    message: str = ""

    @property
    def primary_on_call(self) -> OnCallParticipant | None:
        """Get the primary (first level) on-call participant."""
        level_1 = [p for p in self.participants if p.escalation_level == 1]
        return level_1[0] if level_1 else (self.participants[0] if self.participants else None)

    @property
    def secondary_on_call(self) -> OnCallParticipant | None:
        """Get the secondary (second level) on-call participant."""
        level_2 = [p for p in self.participants if p.escalation_level == 2]
        return level_2[0] if level_2 else None


class OpsgenieScheduleManager:
    """Manager for Opsgenie schedule and on-call operations.

    This class provides methods for querying on-call schedules,
    rotations, and determining who is currently on-call.

    Example:
        client = OpsgenieClient()
        manager = OpsgenieScheduleManager(client)

        # Get current on-call for a schedule
        result = await manager.get_on_call("platform-team-schedule")
        if result.success:
            print(f"On-call: {result.primary_on_call.name}")

        # Get on-call for a specific time
        future_time = datetime.now() + timedelta(hours=6)
        result = await manager.get_on_call_at_time(
            "platform-team-schedule",
            future_time
        )
    """

    def __init__(self, client: OpsgenieClient) -> None:
        """Initialize the schedule manager.

        Args:
            client: Opsgenie API client.
        """
        self.client = client
        self.logger = logger.bind(component="opsgenie_schedule_manager")

        # Cache schedules for performance
        self._schedule_cache: dict[str, OnCallSchedule] = {}
        self._cache_ttl_seconds: int = 300  # 5 minutes
        self._cache_timestamps: dict[str, datetime] = {}

    async def get_schedule(
        self,
        identifier: str,
        identifier_type: str = "name",
    ) -> OnCallSchedule | None:
        """Get a schedule by identifier.

        Args:
            identifier: Schedule ID or name.
            identifier_type: Type of identifier ("id" or "name").

        Returns:
            OnCallSchedule if found, None otherwise.
        """
        # Check cache
        cache_key = f"{identifier_type}:{identifier}"
        if cache_key in self._schedule_cache:
            cached_at = self._cache_timestamps.get(cache_key)
            if cached_at:
                age = (datetime.now(timezone.utc) - cached_at).total_seconds()
                if age < self._cache_ttl_seconds:
                    return self._schedule_cache[cache_key]

        try:
            params = {"identifierType": identifier_type}
            response = await self.client.get(
                f"/v2/schedules/{identifier}",
                params=params,
            )

            data = response.get("data", {})
            if data:
                schedule = OnCallSchedule.from_api_response(data)

                # Update cache
                self._schedule_cache[cache_key] = schedule
                self._cache_timestamps[cache_key] = datetime.now(timezone.utc)

                return schedule

            return None

        except OpsgenieNotFoundError:
            return None
        except OpsgenieClientError as e:
            self.logger.error(
                "Failed to get schedule",
                identifier=identifier,
                error=str(e),
            )
            return None

    async def list_schedules(
        self,
        expand: bool = False,
    ) -> list[OnCallSchedule]:
        """List all schedules.

        Args:
            expand: Whether to include rotation details.

        Returns:
            List of schedules.
        """
        try:
            params: dict[str, Any] = {}
            if expand:
                params["expand"] = "rotation"

            response = await self.client.get("/v2/schedules", params=params)
            data_list = response.get("data", [])

            return [OnCallSchedule.from_api_response(item) for item in data_list]

        except OpsgenieClientError as e:
            self.logger.error("Failed to list schedules", error=str(e))
            return []

    async def get_on_call(
        self,
        schedule_identifier: str,
        identifier_type: str = "name",
        flat: bool = True,
    ) -> OnCallResult:
        """Get current on-call participants for a schedule.

        Args:
            schedule_identifier: Schedule ID or name.
            identifier_type: Type of identifier.
            flat: If True, returns flat list; if False, includes hierarchy.

        Returns:
            OnCallResult with current on-call participants.
        """
        try:
            params: dict[str, Any] = {
                "scheduleIdentifierType": identifier_type,
                "flat": str(flat).lower(),
            }

            response = await self.client.get(
                f"/v2/schedules/{schedule_identifier}/on-calls",
                params=params,
            )

            data = response.get("data", {})
            on_call_participants = data.get("onCallParticipants", [])

            participants = []
            for p in on_call_participants:
                participants.append(OnCallParticipant.from_api_response(p))

            schedule_name = data.get("_parent", {}).get("name", schedule_identifier)

            self.logger.debug(
                "Retrieved on-call participants",
                schedule=schedule_identifier,
                count=len(participants),
            )

            return OnCallResult(
                success=True,
                participants=participants,
                schedule_name=schedule_name,
                schedule_id=data.get("_parent", {}).get("id", ""),
                message=f"Found {len(participants)} on-call participant(s)",
            )

        except OpsgenieNotFoundError:
            return OnCallResult(
                success=False,
                message=f"Schedule '{schedule_identifier}' not found",
            )
        except OpsgenieClientError as e:
            self.logger.error(
                "Failed to get on-call",
                schedule=schedule_identifier,
                error=str(e),
            )
            return OnCallResult(
                success=False,
                message=f"Failed to get on-call: {e}",
            )

    async def get_on_call_at_time(
        self,
        schedule_identifier: str,
        at_time: datetime,
        identifier_type: str = "name",
    ) -> OnCallResult:
        """Get on-call participants at a specific time.

        Args:
            schedule_identifier: Schedule ID or name.
            at_time: Time to check on-call for.
            identifier_type: Type of identifier.

        Returns:
            OnCallResult with on-call participants at the specified time.
        """
        try:
            # Format time for API
            time_str = at_time.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

            params: dict[str, Any] = {
                "scheduleIdentifierType": identifier_type,
                "date": time_str,
                "flat": "true",
            }

            response = await self.client.get(
                f"/v2/schedules/{schedule_identifier}/on-calls",
                params=params,
            )

            data = response.get("data", {})
            on_call_participants = data.get("onCallParticipants", [])

            participants = []
            for p in on_call_participants:
                participants.append(OnCallParticipant.from_api_response(p))

            return OnCallResult(
                success=True,
                participants=participants,
                schedule_name=data.get("_parent", {}).get("name", schedule_identifier),
                schedule_id=data.get("_parent", {}).get("id", ""),
                queried_at=at_time,
                message=f"Found {len(participants)} on-call participant(s) at {time_str}",
            )

        except OpsgenieNotFoundError:
            return OnCallResult(
                success=False,
                queried_at=at_time,
                message=f"Schedule '{schedule_identifier}' not found",
            )
        except OpsgenieClientError as e:
            self.logger.error(
                "Failed to get on-call at time",
                schedule=schedule_identifier,
                at_time=at_time.isoformat(),
                error=str(e),
            )
            return OnCallResult(
                success=False,
                queried_at=at_time,
                message=f"Failed to get on-call: {e}",
            )

    async def get_next_on_call(
        self,
        schedule_identifier: str,
        identifier_type: str = "name",
    ) -> OnCallResult:
        """Get the next on-call rotation (who takes over next).

        Args:
            schedule_identifier: Schedule ID or name.
            identifier_type: Type of identifier.

        Returns:
            OnCallResult with next on-call participants.
        """
        # Get current on-call to find rotation end time
        current = await self.get_on_call(
            schedule_identifier,
            identifier_type=identifier_type,
        )

        if not current.success:
            return current

        # Find when current on-call ends
        next_time = None
        for p in current.participants:
            if p.on_call_until:
                if next_time is None or p.on_call_until < next_time:
                    next_time = p.on_call_until

        if next_time is None:
            # Default to checking 1 day ahead
            next_time = datetime.now(timezone.utc) + timedelta(days=1)

        # Add a small buffer to ensure we get the next rotation
        query_time = next_time + timedelta(minutes=5)

        return await self.get_on_call_at_time(
            schedule_identifier,
            query_time,
            identifier_type=identifier_type,
        )

    async def get_on_call_for_team(
        self,
        team_identifier: str,
        identifier_type: str = "name",
    ) -> OnCallResult:
        """Get on-call for all schedules owned by a team.

        Args:
            team_identifier: Team ID or name.
            identifier_type: Type of identifier.

        Returns:
            OnCallResult with all on-call participants for the team.
        """
        try:
            # Get team schedules
            params = {"expand": "rotation"}
            response = await self.client.get("/v2/schedules", params=params)

            all_participants: list[OnCallParticipant] = []
            team_schedules: list[str] = []

            for schedule_data in response.get("data", []):
                owner_team = schedule_data.get("ownerTeam", {})

                # Check if this schedule belongs to the team
                matches = False
                if identifier_type == "id":
                    matches = owner_team.get("id") == team_identifier
                else:
                    matches = owner_team.get("name") == team_identifier

                if matches:
                    schedule_name = schedule_data.get("name", "")
                    team_schedules.append(schedule_name)

                    # Get on-call for this schedule
                    result = await self.get_on_call(
                        schedule_name,
                        identifier_type="name",
                    )
                    if result.success:
                        all_participants.extend(result.participants)

            if not team_schedules:
                return OnCallResult(
                    success=False,
                    message=f"No schedules found for team '{team_identifier}'",
                )

            # Deduplicate participants by ID
            seen_ids: set[str] = set()
            unique_participants: list[OnCallParticipant] = []
            for p in all_participants:
                if p.id not in seen_ids:
                    seen_ids.add(p.id)
                    unique_participants.append(p)

            return OnCallResult(
                success=True,
                participants=unique_participants,
                message=f"Found {len(unique_participants)} on-call across {len(team_schedules)} schedules",
            )

        except OpsgenieClientError as e:
            self.logger.error(
                "Failed to get team on-call",
                team=team_identifier,
                error=str(e),
            )
            return OnCallResult(
                success=False,
                message=f"Failed to get team on-call: {e}",
            )

    async def get_who_is_on_call(
        self,
        schedule_names: list[str] | None = None,
    ) -> dict[str, OnCallResult]:
        """Get who is on-call for multiple schedules.

        Args:
            schedule_names: List of schedule names. If None, queries all schedules.

        Returns:
            Dictionary mapping schedule names to OnCallResults.
        """
        results: dict[str, OnCallResult] = {}

        if schedule_names is None:
            # Get all schedules
            schedules = await self.list_schedules()
            schedule_names = [s.name for s in schedules if s.enabled]

        for name in schedule_names:
            results[name] = await self.get_on_call(name, identifier_type="name")

        return results

    async def get_escalation_chain(
        self,
        schedule_identifier: str,
        identifier_type: str = "name",
    ) -> list[OnCallParticipant]:
        """Get the full escalation chain for a schedule.

        Returns participants ordered by escalation level.

        Args:
            schedule_identifier: Schedule ID or name.
            identifier_type: Type of identifier.

        Returns:
            List of participants ordered by escalation level.
        """
        result = await self.get_on_call(
            schedule_identifier,
            identifier_type=identifier_type,
            flat=False,
        )

        if not result.success:
            return []

        # Sort by escalation level
        sorted_participants = sorted(
            result.participants,
            key=lambda p: p.escalation_level,
        )

        return sorted_participants

    async def is_user_on_call(
        self,
        user_identifier: str,
        schedule_identifier: str | None = None,
    ) -> bool:
        """Check if a specific user is currently on-call.

        Args:
            user_identifier: User ID, email, or username.
            schedule_identifier: Optional schedule to check (None checks all).

        Returns:
            True if user is on-call, False otherwise.
        """
        if schedule_identifier:
            result = await self.get_on_call(schedule_identifier)
            if result.success:
                for p in result.participants:
                    if (
                        p.id == user_identifier
                        or p.username == user_identifier
                        or p.email == user_identifier
                    ):
                        return True
            return False
        else:
            # Check all schedules
            all_on_call = await self.get_who_is_on_call()
            for result in all_on_call.values():
                if result.success:
                    for p in result.participants:
                        if (
                            p.id == user_identifier
                            or p.username == user_identifier
                            or p.email == user_identifier
                        ):
                            return True
            return False

    async def get_user_on_call_schedules(
        self,
        user_identifier: str,
    ) -> list[str]:
        """Get all schedules where a user is currently on-call.

        Args:
            user_identifier: User ID, email, or username.

        Returns:
            List of schedule names where user is on-call.
        """
        schedules_on_call: list[str] = []
        all_on_call = await self.get_who_is_on_call()

        for schedule_name, result in all_on_call.items():
            if result.success:
                for p in result.participants:
                    if (
                        p.id == user_identifier
                        or p.username == user_identifier
                        or p.email == user_identifier
                    ):
                        schedules_on_call.append(schedule_name)
                        break

        return schedules_on_call

    def clear_cache(self) -> None:
        """Clear the schedule cache."""
        self._schedule_cache.clear()
        self._cache_timestamps.clear()
        self.logger.debug("Cleared schedule cache")

    async def get_timeline(
        self,
        schedule_identifier: str,
        interval: int = 1,
        interval_unit: str = "days",
        identifier_type: str = "name",
    ) -> list[dict[str, Any]]:
        """Get the on-call timeline for a schedule.

        Args:
            schedule_identifier: Schedule ID or name.
            interval: Number of interval units to look ahead.
            interval_unit: Unit of interval ("days", "weeks", "months").
            identifier_type: Type of identifier.

        Returns:
            List of timeline entries with participant and time info.
        """
        try:
            params: dict[str, Any] = {
                "scheduleIdentifierType": identifier_type,
                "interval": interval,
                "intervalUnit": interval_unit,
            }

            response = await self.client.get(
                f"/v2/schedules/{schedule_identifier}/timeline",
                params=params,
            )

            data = response.get("data", {})
            timeline_entries = data.get("finalTimeline", {}).get("rotations", [])

            return timeline_entries

        except OpsgenieClientError as e:
            self.logger.error(
                "Failed to get timeline",
                schedule=schedule_identifier,
                error=str(e),
            )
            return []
