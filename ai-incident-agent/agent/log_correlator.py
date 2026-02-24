"""Loki log correlation for incident analysis."""

import asyncio
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode

import httpx

from .config import Settings, get_settings
from .models import Alert, Incident
from .utils import get_logger

logger = get_logger(__name__)


class LogCorrelator:
    """Correlates logs from Loki with incidents and alerts."""

    # Common error patterns to extract
    ERROR_PATTERNS = [
        r"(?i)error[:\s]+(.+?)(?:\n|$)",
        r"(?i)exception[:\s]+(.+?)(?:\n|$)",
        r"(?i)failed[:\s]+(.+?)(?:\n|$)",
        r"(?i)panic[:\s]+(.+?)(?:\n|$)",
        r"(?i)fatal[:\s]+(.+?)(?:\n|$)",
    ]

    # Trace ID patterns for correlation
    TRACE_ID_PATTERNS = [
        r"trace[_-]?id[\":\s=]+([a-f0-9]{32})",
        r"traceid[\":\s=]+([a-f0-9]{32})",
        r"x-request-id[\":\s=]+([a-f0-9-]{36})",
        r"correlation[_-]?id[\":\s=]+([a-f0-9-]{36})",
    ]

    # Stack trace patterns
    STACK_TRACE_PATTERNS = [
        r"(Traceback \(most recent call last\):[\s\S]+?(?=\n\n|\Z))",  # Python
        r"(at .+\(.+:\d+\)(?:\n\s+at .+\(.+:\d+\))+)",  # Java/JS
        r"(goroutine \d+ \[.+\]:[\s\S]+?(?=\n\n|\Z))",  # Go
    ]

    def __init__(self, settings: Settings | None = None) -> None:
        """Initialize the log correlator.

        Args:
            settings: Application settings
        """
        self.settings = settings or get_settings()
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "LogCorrelator":
        """Async context manager entry."""
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(self.settings.loki_query_timeout),
            headers=self.settings.get_loki_headers(),
        )
        return self

    async def __aexit__(self, *args: Any) -> None:
        """Async context manager exit."""
        if self._client:
            await self._client.aclose()
            self._client = None

    async def correlate_incident_logs(self, incident: Incident) -> dict[str, Any]:
        """Correlate logs for an incident.

        Args:
            incident: Incident to correlate logs for

        Returns:
            Dict containing log findings
        """
        logger.info(
            "Correlating logs for incident",
            incident_id=incident.id,
            alert_count=len(incident.alerts),
        )

        findings: dict[str, Any] = {
            "error_patterns": [],
            "stack_traces": [],
            "trace_ids": set(),
            "related_services": set(),
            "log_summary": [],
            "raw_logs": [],
        }

        # Query logs for each alert
        for alert in incident.alerts:
            try:
                alert_logs = await self.query_logs_for_alert(alert)
                self._extract_findings(alert_logs, findings)
            except Exception as e:
                logger.error(
                    "Failed to query logs for alert",
                    alert_fingerprint=alert.fingerprint,
                    error=str(e),
                )

        # Query logs for affected services
        for service in incident.affected_services:
            try:
                service_logs = await self.query_logs_for_service(
                    service,
                    incident.created_at,
                )
                self._extract_findings(service_logs, findings)
            except Exception as e:
                logger.error(
                    "Failed to query logs for service",
                    service=service,
                    error=str(e),
                )

        # Update incident with findings
        for finding in findings["log_summary"]:
            incident.add_log_finding(finding)

        for trace_id in findings["trace_ids"]:
            incident.add_trace_id(trace_id)

        # Convert sets to lists for JSON serialization
        findings["trace_ids"] = list(findings["trace_ids"])
        findings["related_services"] = list(findings["related_services"])

        logger.info(
            "Log correlation complete",
            incident_id=incident.id,
            error_count=len(findings["error_patterns"]),
            trace_count=len(findings["trace_ids"]),
        )

        return findings

    async def query_logs_for_alert(self, alert: Alert) -> list[dict[str, Any]]:
        """Query Loki for logs around an alert's time window.

        Args:
            alert: Alert to query logs for

        Returns:
            List of log entries
        """
        # Build time window
        start_time = alert.starts_at - timedelta(
            minutes=self.settings.log_correlation_before_minutes
        )
        end_time = alert.starts_at + timedelta(
            minutes=self.settings.log_correlation_after_minutes
        )

        # Build LogQL query
        query = self._build_logql_query(alert)

        return await self._execute_query(query, start_time, end_time)

    async def query_logs_for_service(
        self,
        service: str,
        reference_time: datetime,
    ) -> list[dict[str, Any]]:
        """Query Loki for logs from a specific service.

        Args:
            service: Service name
            reference_time: Reference time for the query window

        Returns:
            List of log entries
        """
        start_time = reference_time - timedelta(
            minutes=self.settings.log_correlation_before_minutes
        )
        end_time = reference_time + timedelta(
            minutes=self.settings.log_correlation_after_minutes
        )

        # Build service-specific query
        query = f'{{service="{service}"}} |~ "(?i)(error|exception|failed|panic)"'

        return await self._execute_query(query, start_time, end_time)

    async def query_logs_by_trace_id(self, trace_id: str) -> list[dict[str, Any]]:
        """Query Loki for logs matching a trace ID.

        Args:
            trace_id: Trace ID to search for

        Returns:
            List of log entries
        """
        # Search last 24 hours for trace
        end_time = datetime.now(timezone.utc)
        start_time = end_time - timedelta(hours=24)

        query = f'{{}} |~ "{trace_id}"'

        return await self._execute_query(query, start_time, end_time)

    def _build_logql_query(self, alert: Alert) -> str:
        """Build a LogQL query for an alert.

        Args:
            alert: Alert to build query for

        Returns:
            LogQL query string
        """
        # Start with label selectors
        label_parts = []

        if alert.namespace:
            label_parts.append(f'namespace="{alert.namespace}"')

        if alert.service:
            label_parts.append(f'service="{alert.service}"')
        elif alert.labels.get("job"):
            label_parts.append(f'job="{alert.labels["job"]}"')

        if alert.pod:
            label_parts.append(f'pod=~"{alert.pod}.*"')

        # Build label selector
        if label_parts:
            label_selector = "{" + ", ".join(label_parts) + "}"
        else:
            label_selector = "{}"

        # Add error filter
        query = f'{label_selector} |~ "(?i)(error|exception|failed|warn|panic|fatal)"'

        return query

    async def _execute_query(
        self,
        query: str,
        start_time: datetime,
        end_time: datetime,
    ) -> list[dict[str, Any]]:
        """Execute a LogQL query against Loki.

        Args:
            query: LogQL query string
            start_time: Query start time
            end_time: Query end time

        Returns:
            List of log entries
        """
        if not self._client:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.settings.loki_query_timeout),
                headers=self.settings.get_loki_headers(),
            )

        # Build query parameters
        params = {
            "query": query,
            "start": str(int(start_time.timestamp() * 1e9)),  # Nanoseconds
            "end": str(int(end_time.timestamp() * 1e9)),
            "limit": str(self.settings.loki_max_entries),
        }

        url = f"{self.settings.loki_url}/loki/api/v1/query_range"

        logger.debug(
            "Executing Loki query",
            query=query,
            start=start_time.isoformat(),
            end=end_time.isoformat(),
        )

        try:
            response = await self._client.get(url, params=params)
            response.raise_for_status()

            data = response.json()
            return self._parse_loki_response(data)

        except httpx.HTTPStatusError as e:
            logger.error(
                "Loki query failed",
                status_code=e.response.status_code,
                query=query,
            )
            raise
        except httpx.RequestError as e:
            logger.error(
                "Loki connection error",
                error=str(e),
                url=url,
            )
            raise

    def _parse_loki_response(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        """Parse Loki API response into log entries.

        Args:
            data: Loki API response

        Returns:
            List of parsed log entries
        """
        logs = []

        if data.get("status") != "success":
            logger.warning("Loki query returned non-success status", data=data)
            return logs

        result = data.get("data", {}).get("result", [])

        for stream in result:
            labels = stream.get("stream", {})
            values = stream.get("values", [])

            for timestamp, line in values:
                entry = {
                    "timestamp": datetime.fromtimestamp(
                        int(timestamp) / 1e9, tz=timezone.utc
                    ),
                    "labels": labels,
                    "line": line,
                    "parsed": self._parse_log_line(line),
                }
                logs.append(entry)

        # Sort by timestamp
        logs.sort(key=lambda x: x["timestamp"])

        return logs

    def _parse_log_line(self, line: str) -> dict[str, Any]:
        """Parse a log line, handling JSON and structured formats.

        Args:
            line: Raw log line

        Returns:
            Parsed log data
        """
        # Try JSON parsing
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            pass

        # Try key=value parsing
        parsed = {}
        kv_pattern = r'(\w+)=(?:"([^"]+)"|(\S+))'
        matches = re.findall(kv_pattern, line)
        if matches:
            for key, quoted_val, unquoted_val in matches:
                parsed[key] = quoted_val or unquoted_val

        if parsed:
            parsed["_raw"] = line
            return parsed

        # Return as plain text
        return {"message": line}

    def _extract_findings(
        self,
        logs: list[dict[str, Any]],
        findings: dict[str, Any],
    ) -> None:
        """Extract error patterns, stack traces, and trace IDs from logs.

        Args:
            logs: List of log entries
            findings: Findings dict to update
        """
        for log in logs:
            line = log.get("line", "")
            parsed = log.get("parsed", {})
            labels = log.get("labels", {})

            # Extract errors
            for pattern in self.ERROR_PATTERNS:
                matches = re.findall(pattern, line, re.IGNORECASE)
                for match in matches:
                    error_entry = {
                        "pattern": match.strip()[:200],
                        "timestamp": log.get("timestamp"),
                        "service": labels.get("service") or labels.get("job"),
                    }
                    if error_entry not in findings["error_patterns"]:
                        findings["error_patterns"].append(error_entry)

            # Extract stack traces
            for pattern in self.STACK_TRACE_PATTERNS:
                matches = re.findall(pattern, line, re.MULTILINE)
                for match in matches:
                    if match not in findings["stack_traces"]:
                        findings["stack_traces"].append(match[:1000])

            # Extract trace IDs
            for pattern in self.TRACE_ID_PATTERNS:
                matches = re.findall(pattern, line, re.IGNORECASE)
                findings["trace_ids"].update(matches)

            # Check parsed JSON for trace IDs
            for key in ["trace_id", "traceId", "traceid", "request_id", "requestId"]:
                if key in parsed:
                    findings["trace_ids"].add(str(parsed[key]))

            # Track related services
            service = labels.get("service") or labels.get("job")
            if service:
                findings["related_services"].add(service)

        # Generate summary
        self._generate_log_summary(findings)

    def _generate_log_summary(self, findings: dict[str, Any]) -> None:
        """Generate a summary of log findings.

        Args:
            findings: Findings dict to update with summary
        """
        summary = []

        error_count = len(findings["error_patterns"])
        if error_count > 0:
            summary.append(f"Found {error_count} error patterns in logs")

            # Group errors by pattern similarity
            unique_errors = set()
            for error in findings["error_patterns"][:10]:
                # Simplify error for grouping
                simplified = re.sub(r"\d+", "N", error["pattern"])[:50]
                unique_errors.add(simplified)

            if unique_errors:
                summary.append(f"Unique error types: {', '.join(list(unique_errors)[:5])}")

        stack_count = len(findings["stack_traces"])
        if stack_count > 0:
            summary.append(f"Found {stack_count} stack traces")

        trace_count = len(findings["trace_ids"])
        if trace_count > 0:
            summary.append(f"Found {trace_count} unique trace IDs for correlation")

        service_count = len(findings["related_services"])
        if service_count > 1:
            summary.append(
                f"Logs from {service_count} services: "
                f"{', '.join(list(findings['related_services'])[:5])}"
            )

        findings["log_summary"] = summary

    async def get_service_error_rate(
        self,
        service: str,
        window_minutes: int = 15,
    ) -> dict[str, Any]:
        """Calculate error rate for a service from logs.

        Args:
            service: Service name
            window_minutes: Time window in minutes

        Returns:
            Error rate statistics
        """
        end_time = datetime.now(timezone.utc)
        start_time = end_time - timedelta(minutes=window_minutes)

        # Query all logs
        all_query = f'{{service="{service}"}}'
        all_logs = await self._execute_query(all_query, start_time, end_time)

        # Query error logs
        error_query = f'{{service="{service}"}} |~ "(?i)(error|exception)"'
        error_logs = await self._execute_query(error_query, start_time, end_time)

        total = len(all_logs)
        errors = len(error_logs)
        rate = (errors / total * 100) if total > 0 else 0

        return {
            "service": service,
            "window_minutes": window_minutes,
            "total_logs": total,
            "error_logs": errors,
            "error_rate_percent": round(rate, 2),
        }

    async def close(self) -> None:
        """Close the HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None
