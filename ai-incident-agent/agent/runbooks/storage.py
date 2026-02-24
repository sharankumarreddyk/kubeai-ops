"""Runbook storage and retrieval."""

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, TYPE_CHECKING

import structlog
import yaml

from .models import Runbook, RunbookStatus

if TYPE_CHECKING:
    from ..models.incident import Incident

logger = structlog.get_logger()


class RunbookStorage:
    """Storage for runbooks - file-based and optional database.

    Runbooks are stored as YAML files for version control compatibility,
    with optional database storage for faster queries and statistics.
    """

    def __init__(
        self,
        storage_path: Path,
        db_session: Optional[Any] = None,
    ):
        """Initialize runbook storage.

        Args:
            storage_path: Directory to store runbook YAML files
            db_session: Optional database session for persistence
        """
        self.storage_path = Path(storage_path)
        self.db_session = db_session
        self._cache: dict[str, Runbook] = {}
        self._index: dict[str, list[str]] = {
            "by_service": {},
            "by_tag": {},
            "by_status": {},
        }

        # Ensure storage directory exists
        self.storage_path.mkdir(parents=True, exist_ok=True)

        # Load existing runbooks into cache
        self._load_all()

    def _load_all(self) -> None:
        """Load all runbooks from storage into cache."""
        for file_path in self.storage_path.glob("*.yaml"):
            try:
                yaml_content = file_path.read_text()
                runbook = Runbook.from_yaml(yaml_content)
                self._cache[runbook.id] = runbook
                self._update_index(runbook)
                logger.debug("Loaded runbook", runbook_id=runbook.id, name=runbook.name)
            except Exception as e:
                logger.warning(
                    "Failed to load runbook",
                    file_path=str(file_path),
                    error=str(e),
                )

        logger.info(
            "Loaded runbooks from storage",
            count=len(self._cache),
            path=str(self.storage_path),
        )

    def _update_index(self, runbook: Runbook) -> None:
        """Update search indices for a runbook.

        Args:
            runbook: Runbook to index
        """
        # Index by service
        for service in runbook.services:
            if service not in self._index["by_service"]:
                self._index["by_service"][service] = []
            if runbook.id not in self._index["by_service"][service]:
                self._index["by_service"][service].append(runbook.id)

        # Index by tag
        for tag in runbook.tags:
            if tag not in self._index["by_tag"]:
                self._index["by_tag"][tag] = []
            if runbook.id not in self._index["by_tag"][tag]:
                self._index["by_tag"][tag].append(runbook.id)

        # Index by status
        status = runbook.status.value
        if status not in self._index["by_status"]:
            self._index["by_status"][status] = []
        if runbook.id not in self._index["by_status"][status]:
            self._index["by_status"][status].append(runbook.id)

    def _remove_from_index(self, runbook: Runbook) -> None:
        """Remove a runbook from search indices.

        Args:
            runbook: Runbook to remove
        """
        for service in runbook.services:
            if service in self._index["by_service"]:
                if runbook.id in self._index["by_service"][service]:
                    self._index["by_service"][service].remove(runbook.id)

        for tag in runbook.tags:
            if tag in self._index["by_tag"]:
                if runbook.id in self._index["by_tag"][tag]:
                    self._index["by_tag"][tag].remove(runbook.id)

        status = runbook.status.value
        if status in self._index["by_status"]:
            if runbook.id in self._index["by_status"][status]:
                self._index["by_status"][status].remove(runbook.id)

    async def save(self, runbook: Runbook) -> None:
        """Save runbook to storage.

        Args:
            runbook: Runbook to save
        """
        # Update timestamp
        runbook.updated_at = datetime.now(timezone.utc)

        # Save to file
        file_path = self.storage_path / f"{runbook.id}.yaml"
        file_path.write_text(runbook.to_yaml())

        # Save to database if available
        if self.db_session:
            await self._save_to_db(runbook)

        # Update cache and index
        if runbook.id in self._cache:
            self._remove_from_index(self._cache[runbook.id])
        self._cache[runbook.id] = runbook
        self._update_index(runbook)

        logger.info(
            "Saved runbook",
            runbook_id=runbook.id,
            name=runbook.name,
            file_path=str(file_path),
        )

    async def _save_to_db(self, runbook: Runbook) -> None:
        """Save runbook to database.

        Args:
            runbook: Runbook to save
        """
        # Database save implementation would go here
        # This would use SQLAlchemy or similar ORM
        pass

    async def get(self, runbook_id: str) -> Optional[Runbook]:
        """Get runbook by ID.

        Args:
            runbook_id: Runbook ID

        Returns:
            Runbook if found, None otherwise
        """
        # Check cache first
        if runbook_id in self._cache:
            return self._cache[runbook_id]

        # Try loading from file
        file_path = self.storage_path / f"{runbook_id}.yaml"
        if file_path.exists():
            try:
                yaml_content = file_path.read_text()
                runbook = Runbook.from_yaml(yaml_content)
                self._cache[runbook.id] = runbook
                self._update_index(runbook)
                return runbook
            except Exception as e:
                logger.error(
                    "Failed to load runbook",
                    runbook_id=runbook_id,
                    error=str(e),
                )

        # Try database
        if self.db_session:
            return await self._get_from_db(runbook_id)

        return None

    async def _get_from_db(self, runbook_id: str) -> Optional[Runbook]:
        """Get runbook from database.

        Args:
            runbook_id: Runbook ID

        Returns:
            Runbook if found, None otherwise
        """
        # Database lookup implementation would go here
        return None

    async def list_all(
        self,
        status: Optional[RunbookStatus] = None,
        service: Optional[str] = None,
        tag: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Runbook]:
        """List all runbooks with optional filters.

        Args:
            status: Filter by status
            service: Filter by service
            tag: Filter by tag
            limit: Maximum results
            offset: Result offset for pagination

        Returns:
            List of matching runbooks
        """
        # Start with all runbook IDs
        result_ids = set(self._cache.keys())

        # Apply filters
        if status:
            status_ids = set(self._index["by_status"].get(status.value, []))
            result_ids = result_ids.intersection(status_ids)

        if service:
            service_ids = set(self._index["by_service"].get(service, []))
            result_ids = result_ids.intersection(service_ids)

        if tag:
            tag_ids = set(self._index["by_tag"].get(tag, []))
            result_ids = result_ids.intersection(tag_ids)

        # Get runbooks and sort by updated_at descending
        runbooks = [self._cache[rid] for rid in result_ids if rid in self._cache]
        runbooks.sort(key=lambda r: r.updated_at, reverse=True)

        # Apply pagination
        return runbooks[offset:offset + limit]

    async def find_similar(
        self,
        incident: "Incident",
        limit: int = 5,
    ) -> list[Runbook]:
        """Find runbooks similar to an incident.

        Uses detection rules to match runbooks to the incident's
        alerts, services, and keywords.

        Args:
            incident: Incident to match
            limit: Maximum runbooks to return

        Returns:
            List of similar runbooks sorted by relevance
        """
        scores: dict[str, float] = {}

        for runbook_id, runbook in self._cache.items():
            if runbook.status == RunbookStatus.DEPRECATED:
                continue

            score = self._calculate_similarity(runbook, incident)
            if score > 0:
                scores[runbook_id] = score

        # Sort by score and return top matches
        sorted_ids = sorted(scores.keys(), key=lambda x: scores[x], reverse=True)
        return [self._cache[rid] for rid in sorted_ids[:limit]]

    def _calculate_similarity(
        self,
        runbook: Runbook,
        incident: "Incident",
    ) -> float:
        """Calculate similarity score between runbook and incident.

        Args:
            runbook: Runbook to compare
            incident: Incident to match

        Returns:
            Similarity score (0-1)
        """
        score = 0.0
        max_score = 0.0

        # Match services (high weight)
        max_score += 0.3
        service_match = bool(
            set(runbook.services).intersection(incident.affected_services)
        )
        if service_match:
            score += 0.3

        # Match alert names
        max_score += 0.25
        incident_alert_names = {a.name.lower() for a in incident.alerts}
        for alert_pattern in runbook.detection.alerts:
            pattern_name = alert_pattern.get("name", "").lower()
            if pattern_name and any(pattern_name in name for name in incident_alert_names):
                score += 0.25
                break

        # Match keywords in title/description
        max_score += 0.2
        incident_text = f"{incident.title} {incident.description}".lower()
        keyword_matches = sum(
            1 for kw in runbook.detection.keywords
            if kw.lower() in incident_text
        )
        if runbook.detection.keywords:
            score += 0.2 * min(keyword_matches / len(runbook.detection.keywords), 1.0)

        # Match tags
        max_score += 0.15
        incident_labels = set()
        for alert in incident.alerts:
            incident_labels.update(alert.labels.values())
        tag_matches = sum(
            1 for tag in runbook.tags
            if tag.lower() in {l.lower() for l in incident_labels}
        )
        if runbook.tags:
            score += 0.15 * min(tag_matches / len(runbook.tags), 1.0)

        # Boost for confidence and success rate
        max_score += 0.1
        score += 0.1 * runbook.confidence * (runbook.success_rate if runbook.times_used > 0 else 0.5)

        return score / max_score if max_score > 0 else 0.0

    async def search(
        self,
        query: str,
        limit: int = 10,
    ) -> list[Runbook]:
        """Full-text search runbooks.

        Args:
            query: Search query
            limit: Maximum results

        Returns:
            List of matching runbooks
        """
        query_lower = query.lower()
        query_words = set(re.findall(r'\w+', query_lower))

        scored_runbooks = []
        for runbook in self._cache.values():
            # Search in name, description, tags
            text = f"{runbook.name} {runbook.description} {' '.join(runbook.tags)}".lower()
            text_words = set(re.findall(r'\w+', text))

            # Calculate word overlap
            overlap = len(query_words.intersection(text_words))
            if overlap > 0:
                score = overlap / len(query_words)
                scored_runbooks.append((score, runbook))

        # Sort by score
        scored_runbooks.sort(key=lambda x: x[0], reverse=True)
        return [rb for _, rb in scored_runbooks[:limit]]

    async def delete(self, runbook_id: str) -> bool:
        """Delete a runbook.

        Args:
            runbook_id: ID of runbook to delete

        Returns:
            True if deleted, False if not found
        """
        if runbook_id not in self._cache:
            return False

        runbook = self._cache[runbook_id]

        # Remove from file system
        file_path = self.storage_path / f"{runbook_id}.yaml"
        if file_path.exists():
            file_path.unlink()

        # Remove from database
        if self.db_session:
            await self._delete_from_db(runbook_id)

        # Remove from cache and index
        self._remove_from_index(runbook)
        del self._cache[runbook_id]

        logger.info("Deleted runbook", runbook_id=runbook_id)
        return True

    async def _delete_from_db(self, runbook_id: str) -> None:
        """Delete runbook from database.

        Args:
            runbook_id: Runbook ID
        """
        # Database delete implementation would go here
        pass

    async def update_stats(
        self,
        runbook_id: str,
        success: bool,
        resolution_time: float,
    ) -> Optional[Runbook]:
        """Update runbook usage statistics.

        Args:
            runbook_id: Runbook ID
            success: Whether the execution was successful
            resolution_time: Time to resolve in seconds

        Returns:
            Updated runbook or None if not found
        """
        runbook = await self.get(runbook_id)
        if not runbook:
            return None

        runbook.update_stats(success, resolution_time)
        await self.save(runbook)

        logger.info(
            "Updated runbook stats",
            runbook_id=runbook_id,
            times_used=runbook.times_used,
            success_rate=runbook.success_rate,
        )

        return runbook

    async def get_stats(self) -> dict[str, Any]:
        """Get storage statistics.

        Returns:
            Dictionary with storage stats
        """
        total = len(self._cache)
        by_status = {}
        for status in RunbookStatus:
            by_status[status.value] = len(
                self._index["by_status"].get(status.value, [])
            )

        total_uses = sum(r.times_used for r in self._cache.values())
        total_successes = sum(r.times_successful for r in self._cache.values())

        return {
            "total_runbooks": total,
            "by_status": by_status,
            "total_uses": total_uses,
            "total_successes": total_successes,
            "overall_success_rate": total_successes / total_uses if total_uses > 0 else 0.0,
            "storage_path": str(self.storage_path),
        }

    async def get_top_runbooks(self, limit: int = 10) -> list[Runbook]:
        """Get top performing runbooks.

        Args:
            limit: Maximum runbooks to return

        Returns:
            List of top runbooks sorted by success rate and usage
        """
        # Filter to active runbooks with at least some usage
        active = [
            r for r in self._cache.values()
            if r.status == RunbookStatus.ACTIVE and r.times_used >= 2
        ]

        # Sort by success rate, then by usage count
        active.sort(
            key=lambda r: (r.success_rate, r.times_used),
            reverse=True,
        )

        return active[:limit]

    async def export_all(self, export_path: Path) -> int:
        """Export all runbooks to a directory.

        Args:
            export_path: Directory to export to

        Returns:
            Number of runbooks exported
        """
        export_path.mkdir(parents=True, exist_ok=True)

        count = 0
        for runbook in self._cache.values():
            file_path = export_path / f"{runbook.id}.yaml"
            file_path.write_text(runbook.to_yaml())
            count += 1

        logger.info(
            "Exported runbooks",
            count=count,
            path=str(export_path),
        )

        return count

    async def import_from_directory(self, import_path: Path) -> int:
        """Import runbooks from a directory.

        Args:
            import_path: Directory to import from

        Returns:
            Number of runbooks imported
        """
        import_path = Path(import_path)
        if not import_path.exists():
            raise ValueError(f"Import path does not exist: {import_path}")

        count = 0
        for file_path in import_path.glob("*.yaml"):
            try:
                yaml_content = file_path.read_text()
                runbook = Runbook.from_yaml(yaml_content)
                await self.save(runbook)
                count += 1
            except Exception as e:
                logger.warning(
                    "Failed to import runbook",
                    file_path=str(file_path),
                    error=str(e),
                )

        logger.info(
            "Imported runbooks",
            count=count,
            path=str(import_path),
        )

        return count
