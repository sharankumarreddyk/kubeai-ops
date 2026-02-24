"""FastAPI webhook server for the AI incident agent."""

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .alert_ingester import AlertIngester
from .config import Settings, get_settings, create_ai_engine, AIEngine as AIEngineEnum
from .log_correlator import LogCorrelator
from .models import Incident, IncidentStatus
from .models.alert import AlertSeverity
from .notifiers.slack_notifier import (
    Severity as SlackSeverity,
    SlackNotificationPayload,
    SlackNotifier,
    create_slack_notifier,
)
from .utils import get_logger, setup_logging

# AI Engine imports
from .ai_engine import AIEngine as AIEngineBase

# Remediation imports
from .remediation_executor import RemediationExecutor, ExecutionMode

# Privacy/Anonymization imports
from .privacy import Anonymizer, get_default_privacy_config

# Learning system imports
from .learning import (
    FeedbackCollector,
    FeedbackManager,
    PatternMatcher,
    PatternExtractor,
    SuggestionEngine,
    LearningConfig,
)

# Auth imports
from .auth import (
    AuthenticationMiddleware,
    AuthConfig,
    initialize_auth_middleware,
    get_auth_middleware,
)

# Initialize logging
settings = get_settings()
setup_logging(log_level=settings.log_level, json_format=settings.log_json)
logger = get_logger(__name__)

# Global instances
alert_ingester: AlertIngester | None = None
log_correlator: LogCorrelator | None = None
slack_notifier: SlackNotifier | None = None
slack_chatops: "SlackChatOps | None" = None
discord_integration: "DiscordIntegration | None" = None
teams_chatops: "TeamsChatOps | None" = None
background_tasks_queue: asyncio.Queue[Incident] = asyncio.Queue()
shutdown_event: asyncio.Event = asyncio.Event()

# AI and Analysis components
ai_engine: AIEngineBase | None = None
anonymizer: Anonymizer | None = None
remediation_executor: RemediationExecutor | None = None

# Learning system components
feedback_manager: FeedbackManager | None = None
pattern_matcher: PatternMatcher | None = None
suggestion_engine: SuggestionEngine | None = None

# Type hint import for SlackChatOps
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from .chatops.slack import SlackChatOps
    from .chatops.discord.integration import DiscordIntegration
    from .chatops.teams.integration import TeamsChatOps


def _map_alert_severity_to_slack(severity: AlertSeverity) -> SlackSeverity:
    """Map AlertSeverity to SlackSeverity."""
    mapping = {
        AlertSeverity.CRITICAL: SlackSeverity.CRITICAL,
        AlertSeverity.WARNING: SlackSeverity.HIGH,
        AlertSeverity.INFO: SlackSeverity.INFO,
    }
    return mapping.get(severity, SlackSeverity.MEDIUM)


def _incident_to_slack_payload(incident: Incident) -> SlackNotificationPayload:
    """Convert an Incident to a SlackNotificationPayload."""
    # Determine highest severity from alerts
    severity = SlackSeverity.MEDIUM
    if incident.alerts:
        highest_severity = max(
            (a.severity for a in incident.alerts),
            key=lambda s: [AlertSeverity.INFO, AlertSeverity.WARNING, AlertSeverity.CRITICAL].index(s)
            if s in [AlertSeverity.INFO, AlertSeverity.WARNING, AlertSeverity.CRITICAL]
            else 0,
        )
        severity = _map_alert_severity_to_slack(highest_severity)

    # Get primary service
    service = "unknown"
    namespace = None
    if incident.affected_services:
        service = list(incident.affected_services)[0]
    if incident.affected_namespaces:
        namespace = list(incident.affected_namespaces)[0]

    return SlackNotificationPayload(
        incident_id=incident.id,
        title=incident.title,
        service=service,
        severity=severity,
        status=incident.status.value.capitalize(),
        description=incident.description,
        timestamp=incident.created_at,
        ai_analysis=incident.root_cause,
        recommended_action=incident.remediation_action,
        root_cause=incident.root_cause,
        affected_services=list(incident.affected_services),
        namespace=namespace,
        alert_count=len(incident.alerts),
        labels=incident.alerts[0].labels if incident.alerts else {},
    )


async def send_slack_notification_safe(
    incident: Incident,
    notification_type: str = "created",
    extra_message: str | None = None,
) -> None:
    """Send Slack notification without failing the main incident processing.

    This is a fire-and-forget helper that catches all exceptions to ensure
    Slack notification failures don't break incident processing.

    Args:
        incident: The incident to notify about
        notification_type: Type of notification (created, updated, resolved, ai_analysis)
        extra_message: Additional message for updates
    """
    global slack_notifier

    if not slack_notifier or not settings.slack_enabled:
        return

    try:
        payload = _incident_to_slack_payload(incident)

        if notification_type == "created":
            result = await slack_notifier.notify_incident_created(payload)
        elif notification_type == "updated":
            result = await slack_notifier.notify_incident_updated(
                payload, extra_message or "Incident updated"
            )
        elif notification_type == "resolved":
            result = await slack_notifier.notify_incident_resolved(
                payload, extra_message or "Incident resolved"
            )
        elif notification_type == "ai_analysis":
            result = await slack_notifier.notify_ai_analysis_complete(payload)
        elif notification_type == "remediation":
            result = await slack_notifier.notify_remediation_executed(
                payload,
                extra_message or "Remediation executed",
                success=True,
            )
        else:
            logger.warning(f"Unknown notification type: {notification_type}")
            return

        if not result.success:
            logger.warning(
                "Slack notification failed",
                incident_id=incident.id,
                notification_type=notification_type,
                error=result.error,
            )
        else:
            logger.info(
                "Slack notification sent",
                incident_id=incident.id,
                notification_type=notification_type,
            )

    except Exception as e:
        # Never let Slack failures break incident processing
        logger.error(
            "Slack notification error (non-fatal)",
            incident_id=incident.id,
            notification_type=notification_type,
            error=str(e),
        )


# Request/Response models
class HealthResponse(BaseModel):
    """Health check response."""

    status: str
    timestamp: str
    version: str = "0.1.0"
    components: dict[str, str]


class IncidentListResponse(BaseModel):
    """Response for incident list endpoint."""

    incidents: list[dict[str, Any]]
    total: int


class IncidentResolveRequest(BaseModel):
    """Request to resolve an incident."""

    resolution: str | None = None
    actor: str = "manual"


class StatsResponse(BaseModel):
    """Statistics response."""

    alerts: dict[str, Any]
    incidents: dict[str, int]
    uptime_seconds: float


# Background task processor
async def process_incidents_background() -> None:
    """Background task to process incidents with log correlation and AI analysis."""
    global log_correlator

    logger.info("Starting background incident processor")

    async with LogCorrelator() as correlator:
        log_correlator = correlator

        while not shutdown_event.is_set():
            try:
                # Wait for incidents with timeout
                try:
                    incident = await asyncio.wait_for(
                        background_tasks_queue.get(),
                        timeout=5.0,
                    )
                except asyncio.TimeoutError:
                    continue

                logger.info(
                    "Processing incident in background",
                    incident_id=incident.id,
                )

                # Send Slack notification for new incident
                await send_slack_notification_safe(incident, "created")

                # Send Discord notification if enabled
                if discord_integration and discord_integration.is_running:
                    try:
                        await discord_integration.send_incident_notification(
                            incident, "created"
                        )
                    except Exception as e:
                        logger.error(
                            "Discord notification failed",
                            incident_id=incident.id,
                            error=str(e),
                        )

                # Correlate logs
                findings: dict[str, Any] = {}
                try:
                    findings = await correlator.correlate_incident_logs(incident)
                    logger.info(
                        "Log correlation complete",
                        incident_id=incident.id,
                        error_count=len(findings.get("error_patterns", [])),
                    )

                    # Update incident with log findings
                    if findings.get("error_patterns"):
                        for pattern in findings["error_patterns"][:5]:
                            incident.add_log_finding(pattern.get("message", str(pattern)))

                except Exception as e:
                    logger.error(
                        "Log correlation failed",
                        incident_id=incident.id,
                        error=str(e),
                    )

                # AI Analysis with anonymization
                if ai_engine and settings.ai_engine.value != "mock":
                    try:
                        # Prepare incident data for AI analysis
                        incident_data = incident.model_dump(mode="json")

                        # Anonymize data before sending to AI if enabled
                        if anonymizer and settings.anonymization_enabled:
                            incident_data, _, _, anon_report = anonymizer.anonymize_for_ai(
                                incident=incident_data,
                                logs=findings.get("logs", []),
                                metrics=findings.get("metrics"),
                            )
                            if anon_report.total_anonymizations > 0:
                                logger.info(
                                    "Data anonymized for AI analysis",
                                    incident_id=incident.id,
                                    anonymizations=anon_report.total_anonymizations,
                                )

                        # Perform AI analysis
                        analysis = await ai_engine.analyze_incident(
                            incident=incident_data,
                            logs=findings.get("logs", []),
                            metrics=findings.get("metrics", {}),
                        )

                        if analysis:
                            # Update incident with AI analysis results
                            if hasattr(analysis, "root_cause") and analysis.root_cause:
                                incident.root_cause = analysis.root_cause
                            if hasattr(analysis, "recommendation") and analysis.recommendation:
                                incident.remediation_action = analysis.recommendation

                            logger.info(
                                "AI analysis complete",
                                incident_id=incident.id,
                                has_root_cause=bool(incident.root_cause),
                                has_recommendation=bool(incident.remediation_action),
                            )

                            # Send AI analysis complete notification
                            await send_slack_notification_safe(incident, "ai_analysis")

                            # Send Discord notification for AI analysis
                            if discord_integration and discord_integration.is_running:
                                try:
                                    # Convert analysis to dict (dataclass uses to_dict, pydantic uses model_dump)
                                    analysis_dict = {}
                                    if hasattr(analysis, "to_dict"):
                                        analysis_dict = analysis.to_dict()
                                    elif hasattr(analysis, "model_dump"):
                                        analysis_dict = analysis.model_dump()
                                    await discord_integration.send_analysis_notification(
                                        incident,
                                        analysis_dict,
                                    )
                                except Exception as e:
                                    logger.error(
                                        "Discord analysis notification failed",
                                        incident_id=incident.id,
                                        error=str(e),
                                    )

                            # Get suggestions from learning system
                            if suggestion_engine:
                                try:
                                    suggestions = await suggestion_engine.get_suggestions(
                                        incident=incident_data,
                                        max_suggestions=3,
                                    )
                                    if suggestions:
                                        logger.info(
                                            "Suggestions generated",
                                            incident_id=incident.id,
                                            suggestion_count=len(suggestions),
                                        )
                                except Exception as e:
                                    logger.error(
                                        "Suggestion generation failed",
                                        incident_id=incident.id,
                                        error=str(e),
                                    )

                    except Exception as e:
                        logger.error(
                            "AI analysis failed",
                            incident_id=incident.id,
                            error=str(e),
                        )

                background_tasks_queue.task_done()

            except asyncio.CancelledError:
                logger.info("Background processor cancelled")
                break
            except Exception as e:
                logger.error(
                    "Error in background processor",
                    error=str(e),
                )

    logger.info("Background incident processor stopped")


# Startup tracking
startup_time: datetime | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager for startup and shutdown."""
    global alert_ingester, startup_time, slack_notifier, slack_chatops
    global discord_integration, teams_chatops
    global ai_engine, anonymizer, remediation_executor
    global feedback_manager, pattern_matcher, suggestion_engine

    logger.info(
        "Starting AI Incident Agent",
        host=settings.host,
        port=settings.port,
        ai_engine=settings.ai_engine.value,
        slack_enabled=settings.slack_enabled,
        chatops_enabled=settings.chatops_enabled,
        discord_enabled=settings.is_discord_enabled(),
        teams_enabled=settings.is_teams_enabled(),
    )

    # Initialize components
    alert_ingester = AlertIngester(settings)
    startup_time = datetime.now(timezone.utc)

    # Initialize AI Engine based on settings
    try:
        ai_engine = create_ai_engine(settings)
        logger.info(
            "AI engine initialized",
            engine_type=settings.ai_engine.value,
        )
    except ValueError as e:
        logger.warning(
            "AI engine initialization failed, using mock",
            error=str(e),
        )
        from .ai_engine import MockAIEngine
        ai_engine = MockAIEngine()
    except Exception as e:
        logger.error(
            "Unexpected error initializing AI engine",
            error=str(e),
        )
        from .ai_engine import MockAIEngine
        ai_engine = MockAIEngine()

    # Store AI engine in app state for access by handlers
    app.state.ai_engine = ai_engine

    # Initialize Privacy/Anonymization
    if settings.anonymization_enabled:
        try:
            privacy_config = settings.get_privacy_config()
            anonymizer = Anonymizer(config=privacy_config)
            app.state.anonymizer = anonymizer
            logger.info(
                "Anonymizer initialized",
                rules_count=len(privacy_config.rules) if privacy_config.rules else 0,
            )
        except Exception as e:
            logger.error(
                "Failed to initialize anonymizer",
                error=str(e),
            )
            anonymizer = None
    else:
        logger.info("Anonymization disabled")

    # Initialize RemediationExecutor
    try:
        execution_mode = ExecutionMode.SEMI_AUTO  # Default to semi-auto for safety
        remediation_executor = RemediationExecutor(
            execution_mode=execution_mode,
            enable_validation=True,
        )
        await remediation_executor.initialize()
        app.state.remediation_executor = remediation_executor
        logger.info(
            "Remediation executor initialized",
            execution_mode=execution_mode.value,
        )
    except Exception as e:
        logger.error(
            "Failed to initialize remediation executor",
            error=str(e),
        )
        remediation_executor = None

    # Initialize Learning System
    try:
        learning_config = LearningConfig()
        feedback_manager = FeedbackManager(config=learning_config)
        pattern_matcher = PatternMatcher(config=learning_config)
        suggestion_engine = SuggestionEngine(config=learning_config)
        app.state.feedback_manager = feedback_manager
        app.state.pattern_matcher = pattern_matcher
        app.state.suggestion_engine = suggestion_engine
        logger.info("Learning system initialized")
    except Exception as e:
        logger.error(
            "Failed to initialize learning system",
            error=str(e),
        )
        feedback_manager = None
        pattern_matcher = None
        suggestion_engine = None

    # Initialize Auth/RBAC middleware if configured
    try:
        auth_config = AuthConfig(
            enabled=False,  # Disabled by default, enable via env var
        )
        # Check if auth should be enabled via environment
        import os
        if os.environ.get("INCIDENT_AGENT_AUTH_ENABLED", "").lower() == "true":
            auth_config = AuthConfig(enabled=True)
            auth_middleware = initialize_auth_middleware(config=auth_config)
            app.state.auth_middleware = auth_middleware
            logger.info("Authentication middleware initialized")
        else:
            logger.info("Authentication middleware disabled")
    except Exception as e:
        logger.error(
            "Failed to initialize auth middleware",
            error=str(e),
        )

    # Initialize Slack notifier (legacy webhook-based)
    if settings.slack_enabled:
        slack_notifier = create_slack_notifier(settings)
        logger.info(
            "Slack notifications enabled",
            channel=settings.slack_channel,
        )
    else:
        logger.info("Slack notifications disabled")

    # Initialize Slack ChatOps (Bolt-based)
    if settings.chatops_enabled and settings.slack_bot_token:
        try:
            from .chatops.slack import SlackChatOps, create_slack_chatops

            slack_chatops = create_slack_chatops(
                settings=settings,
                alert_ingester=alert_ingester,
                ai_engine=ai_engine,
                remediation_executor=remediation_executor,
                log_correlator=None,  # Will be set after log_correlator is initialized
            )

            if slack_chatops:
                # Initialize the Slack app
                init_result = await slack_chatops.initialize()
                if init_result.success:
                    # Mount Slack routes
                    app.include_router(slack_chatops.router)
                    logger.info(
                        "Slack ChatOps initialized",
                        channel=settings.slack_default_channel,
                    )
                else:
                    logger.error(
                        "Slack ChatOps initialization failed",
                        error=init_result.error,
                    )
                    slack_chatops = None
        except ImportError as e:
            logger.warning(
                "slack-bolt not installed, ChatOps disabled",
                error=str(e),
            )
            slack_chatops = None
        except Exception as e:
            logger.error(
                "Failed to initialize Slack ChatOps",
                error=str(e),
            )
            slack_chatops = None
    else:
        logger.info("Slack ChatOps disabled")

    # Initialize Discord ChatOps
    if settings.is_discord_enabled():
        try:
            from .chatops.discord.integration import (
                DiscordIntegration,
                start_discord_integration,
            )

            discord_integration = await start_discord_integration(settings)
            app.state.discord_integration = discord_integration
            logger.info("Discord ChatOps initialized")
        except ImportError as e:
            logger.warning(
                "discord.py not installed, Discord integration disabled",
                error=str(e),
            )
            discord_integration = None
        except Exception as e:
            logger.error(
                "Failed to initialize Discord ChatOps",
                error=str(e),
            )
            discord_integration = None
    else:
        logger.info("Discord ChatOps disabled")

    # Initialize Microsoft Teams ChatOps
    if settings.is_teams_enabled():
        try:
            from .chatops.teams.integration import TeamsChatOps, create_teams_chatops

            teams_config = {
                "teams_app_id": settings.teams_app_id,
                "teams_app_password": settings.teams_app_password,
                "teams_notification_channel_id": settings.teams_notification_channel_id,
                "teams_tenant_id": settings.teams_tenant_id,
            }
            teams_chatops = create_teams_chatops(
                config=teams_config,
                ai_engine=ai_engine,
            )
            init_result = await teams_chatops.initialize()
            if init_result.success:
                # Mount Teams webhook routes
                teams_app = teams_chatops.get_aiohttp_app()
                # Note: For production, mount aiohttp app alongside FastAPI
                app.state.teams_chatops = teams_chatops
                logger.info("Microsoft Teams ChatOps initialized")
            else:
                logger.error(
                    "Teams ChatOps initialization failed",
                    error=init_result.error,
                )
                teams_chatops = None
        except ImportError as e:
            logger.warning(
                "botbuilder-core not installed, Teams integration disabled",
                error=str(e),
            )
            teams_chatops = None
        except Exception as e:
            logger.error(
                "Failed to initialize Teams ChatOps",
                error=str(e),
            )
            teams_chatops = None
    else:
        logger.info("Microsoft Teams ChatOps disabled")

    # Start background processor
    processor_task = asyncio.create_task(process_incidents_background())

    logger.info("AI Incident Agent started successfully")

    yield

    # Shutdown
    logger.info("Shutting down AI Incident Agent")
    shutdown_event.set()

    # Cancel background task
    processor_task.cancel()
    try:
        await processor_task
    except asyncio.CancelledError:
        pass

    # Cleanup
    if log_correlator:
        await log_correlator.close()

    if slack_notifier:
        await slack_notifier.close()

    if slack_chatops:
        await slack_chatops.shutdown()

    # Cleanup Discord
    if discord_integration:
        try:
            from .chatops.discord.integration import stop_discord_integration
            await stop_discord_integration()
        except Exception as e:
            logger.error("Error stopping Discord integration", error=str(e))

    # Cleanup Teams
    if teams_chatops:
        try:
            await teams_chatops.shutdown()
        except Exception as e:
            logger.error("Error stopping Teams integration", error=str(e))

    logger.info("AI Incident Agent shutdown complete")


# Create FastAPI app
app = FastAPI(
    title="AI Incident Agent",
    description="Automated incident detection and response agent",
    version="0.1.0",
    lifespan=lifespan,
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Health endpoints
@app.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    """Health check endpoint."""
    # Determine Slack notifier status
    slack_status = "disabled"
    if settings.slack_enabled:
        slack_status = "healthy" if slack_notifier else "unavailable"

    # Determine ChatOps status
    chatops_status = "disabled"
    if settings.chatops_enabled:
        if slack_chatops:
            healthy, _ = await slack_chatops.health_check()
            chatops_status = "healthy" if healthy else "unhealthy"
        else:
            chatops_status = "unavailable"

    # Determine Discord status
    discord_status = "disabled"
    if settings.is_discord_enabled():
        if discord_integration:
            healthy, _ = await discord_integration.health_check()
            discord_status = "healthy" if healthy else "unhealthy"
        else:
            discord_status = "unavailable"

    # Determine Teams status
    teams_status = "disabled"
    if settings.is_teams_enabled():
        if teams_chatops:
            healthy, _ = await teams_chatops.health_check()
            teams_status = "healthy" if healthy else "unhealthy"
        else:
            teams_status = "unavailable"

    # Determine AI Engine status
    ai_engine_status = "disabled"
    if settings.ai_engine.value != "mock":
        ai_engine_status = "healthy" if ai_engine else "unavailable"
    else:
        ai_engine_status = "mock"

    components = {
        "alert_ingester": "healthy" if alert_ingester else "unavailable",
        "log_correlator": "healthy" if log_correlator else "unavailable",
        "background_processor": "healthy" if not shutdown_event.is_set() else "stopped",
        "slack_notifier": slack_status,
        "slack_chatops": chatops_status,
        "discord_chatops": discord_status,
        "teams_chatops": teams_status,
        "ai_engine": ai_engine_status,
        "anonymizer": "healthy" if anonymizer else "disabled",
        "remediation_executor": "healthy" if remediation_executor else "unavailable",
        "learning_system": "healthy" if feedback_manager and pattern_matcher else "unavailable",
    }

    return HealthResponse(
        status="healthy",
        timestamp=datetime.now(timezone.utc).isoformat(),
        components=components,
    )


@app.get("/ready")
async def readiness_check() -> dict[str, str]:
    """Readiness check for Kubernetes."""
    if alert_ingester is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Alert ingester not initialized",
        )
    return {"status": "ready"}


@app.get("/live")
async def liveness_check() -> dict[str, str]:
    """Liveness check for Kubernetes."""
    return {"status": "alive"}


# Webhook endpoints
@app.post("/webhook/alertmanager")
async def alertmanager_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
) -> dict[str, Any]:
    """Receive AlertManager webhook notifications.

    Expected payload format:
    {
        "receiver": "ai-incident-agent",
        "status": "firing",
        "alerts": [...],
        "groupLabels": {...},
        "commonLabels": {...},
        "commonAnnotations": {...},
        "externalURL": "...",
        "groupKey": "..."
    }
    """
    if not alert_ingester:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Alert ingester not ready",
        )

    try:
        payload = await request.json()
    except Exception as e:
        logger.error("Failed to parse webhook payload", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid JSON payload: {e}",
        )

    logger.info(
        "Received AlertManager webhook",
        receiver=payload.get("receiver"),
        status=payload.get("status"),
        alert_count=len(payload.get("alerts", [])),
    )

    try:
        incidents = await alert_ingester.process_alertmanager_webhook(payload)

        # Queue incidents for background processing
        for incident in incidents:
            if incident.status == IncidentStatus.OPEN:
                await background_tasks_queue.put(incident)

        return {
            "status": "accepted",
            "incidents_affected": len(incidents),
            "incident_ids": [i.id for i in incidents],
        }

    except Exception as e:
        logger.error("Failed to process webhook", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to process alerts: {e}",
        )


@app.post("/webhook/prometheus")
async def prometheus_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
) -> dict[str, Any]:
    """Receive direct Prometheus alert notifications."""
    if not alert_ingester:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Alert ingester not ready",
        )

    try:
        payload = await request.json()
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid JSON payload: {e}",
        )

    logger.info(
        "Received Prometheus alert",
        alert_name=payload.get("labels", {}).get("alertname"),
    )

    try:
        incident = await alert_ingester.process_prometheus_alert(payload)

        if incident and incident.status == IncidentStatus.OPEN:
            await background_tasks_queue.put(incident)

        return {
            "status": "accepted",
            "incident_id": incident.id if incident else None,
        }

    except Exception as e:
        logger.error("Failed to process Prometheus alert", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to process alert: {e}",
        )


# Incident endpoints
@app.get("/incidents", response_model=IncidentListResponse)
async def list_incidents(
    status: str | None = None,
    limit: int = 100,
) -> IncidentListResponse:
    """List all incidents."""
    if not alert_ingester:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Alert ingester not ready",
        )

    # Parse status filter
    status_filter = None
    if status:
        try:
            status_filter = IncidentStatus(status)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid status: {status}",
            )

    incidents = alert_ingester.get_all_incidents(status=status_filter, limit=limit)

    return IncidentListResponse(
        incidents=[i.to_summary() for i in incidents],
        total=len(incidents),
    )


@app.get("/incidents/{incident_id}")
async def get_incident(incident_id: str) -> dict[str, Any]:
    """Get detailed incident information."""
    if not alert_ingester:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Alert ingester not ready",
        )

    incident = alert_ingester.get_incident(incident_id)
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident {incident_id} not found",
        )

    # Return full incident data
    return incident.model_dump(mode="json")


@app.post("/incidents/{incident_id}/resolve")
async def resolve_incident(
    incident_id: str,
    request: IncidentResolveRequest,
) -> dict[str, Any]:
    """Manually resolve an incident."""
    if not alert_ingester:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Alert ingester not ready",
        )

    incident = await alert_ingester.resolve_incident(
        incident_id,
        resolution=request.resolution,
        actor=request.actor,
    )

    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident {incident_id} not found",
        )

    logger.info(
        "Incident resolved via API",
        incident_id=incident_id,
        actor=request.actor,
    )

    # Send Slack notification for resolution
    resolution_message = request.resolution or f"Manually resolved by {request.actor}"
    await send_slack_notification_safe(incident, "resolved", resolution_message)

    return {
        "status": "resolved",
        "incident": incident.to_summary(),
    }


# Stats endpoint
@app.get("/stats", response_model=StatsResponse)
async def get_stats() -> StatsResponse:
    """Get agent statistics."""
    if not alert_ingester or not startup_time:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Agent not ready",
        )

    ingester_stats = alert_ingester.get_stats()
    uptime = (datetime.now(timezone.utc) - startup_time).total_seconds()

    return StatsResponse(
        alerts=ingester_stats,
        incidents={
            "total": ingester_stats["total_incidents"],
            "open": ingester_stats["open_incidents"],
        },
        uptime_seconds=uptime,
    )


# Error handlers
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Global exception handler."""
    logger.error(
        "Unhandled exception",
        path=request.url.path,
        method=request.method,
        error=str(exc),
    )

    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": "Internal server error",
            "detail": str(exc) if settings.debug else "An unexpected error occurred",
        },
    )


def main() -> None:
    """Run the server with uvicorn."""
    import uvicorn

    uvicorn.run(
        "agent.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
        log_level=settings.log_level.lower(),
    )


if __name__ == "__main__":
    main()
