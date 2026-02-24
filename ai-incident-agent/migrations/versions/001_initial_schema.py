"""Initial schema for AI Incident Agent.

Revision ID: 001
Revises:
Create Date: 2024-01-15 10:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create all tables for the AI Incident Agent."""
    # Create enum types for PostgreSQL
    incident_priority = sa.Enum(
        "P1", "P2", "P3", "P4", "P5",
        name="incidentpriority",
        create_type=True,
    )
    incident_status = sa.Enum(
        "open", "investigating", "identified", "mitigating", "resolved", "closed",
        name="incidentstatus",
        create_type=True,
    )
    alert_status = sa.Enum(
        "firing", "resolved", "suppressed", "acknowledged",
        name="alertstatus",
        create_type=True,
    )
    alert_severity = sa.Enum(
        "critical", "warning", "info",
        name="alertseverity",
        create_type=True,
    )
    event_type = sa.Enum(
        "created", "alert_added", "alert_resolved", "analysis_started",
        "analysis_completed", "root_cause_identified", "remediation_proposed",
        "remediation_approved", "remediation_executed", "remediation_failed",
        "status_changed", "priority_changed", "note_added", "notification_sent",
        "escalated", "resolved", "closed",
        name="eventtype",
        create_type=True,
    )
    remediation_status = sa.Enum(
        "pending", "approved", "in_progress", "completed", "failed", "cancelled",
        "rolled_back",
        name="remediationstatus",
        create_type=True,
    )
    action_type = sa.Enum(
        "restart_pod", "scale_deployment", "rollback_deployment", "cordon_node",
        "drain_node", "apply_config", "execute_runbook", "notify", "custom",
        name="actiontype",
        create_type=True,
    )

    # Create incidents table
    op.create_table(
        "incidents",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("priority", incident_priority, nullable=False, server_default="P3"),
        sa.Column("status", incident_status, nullable=False, server_default="open"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("root_cause", sa.Text, nullable=True),
        sa.Column("remediation_summary", sa.Text, nullable=True),
        sa.Column("metadata", sa.JSON, nullable=True),
    )

    # Create incidents indexes
    op.create_index("ix_incidents_status", "incidents", ["status"])
    op.create_index("ix_incidents_priority", "incidents", ["priority"])
    op.create_index("ix_incidents_created_at", "incidents", ["created_at"])
    op.create_index("ix_incidents_status_priority", "incidents", ["status", "priority"])

    # Create alerts table
    op.create_table(
        "alerts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "incident_id",
            sa.String(36),
            sa.ForeignKey("incidents.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("severity", alert_severity, nullable=False, server_default="info"),
        sa.Column("status", alert_status, nullable=False, server_default="firing"),
        sa.Column("labels", sa.JSON, nullable=True),
        sa.Column("annotations", sa.JSON, nullable=True),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
        ),
    )

    # Create alerts indexes
    op.create_index("ix_alerts_fingerprint", "alerts", ["fingerprint"])
    op.create_index("ix_alerts_status", "alerts", ["status"])
    op.create_index("ix_alerts_severity", "alerts", ["severity"])
    op.create_index("ix_alerts_incident_id", "alerts", ["incident_id"])
    op.create_index("ix_alerts_starts_at", "alerts", ["starts_at"])
    op.create_unique_constraint(
        "uq_alert_fingerprint_time",
        "alerts",
        ["fingerprint", "starts_at"],
    )

    # Create incident_events table
    op.create_table(
        "incident_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "incident_id",
            sa.String(36),
            sa.ForeignKey("incidents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("event_type", event_type, nullable=False),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column(
            "timestamp",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("metadata", sa.JSON, nullable=True),
        sa.Column("actor", sa.String(255), nullable=True),
    )

    # Create incident_events indexes
    op.create_index("ix_incident_events_incident_id", "incident_events", ["incident_id"])
    op.create_index("ix_incident_events_timestamp", "incident_events", ["timestamp"])
    op.create_index("ix_incident_events_event_type", "incident_events", ["event_type"])

    # Create remediation_actions table
    op.create_table(
        "remediation_actions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "incident_id",
            sa.String(36),
            sa.ForeignKey("incidents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("action_type", action_type, nullable=False),
        sa.Column("parameters", sa.JSON, nullable=True),
        sa.Column(
            "status",
            remediation_status,
            nullable=False,
            server_default="pending",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("result", sa.Text, nullable=True),
        sa.Column("error_message", sa.Text, nullable=True),
        sa.Column("approved_by", sa.String(255), nullable=True),
        sa.Column("executed_by", sa.String(255), nullable=True),
    )

    # Create remediation_actions indexes
    op.create_index(
        "ix_remediation_actions_incident_id",
        "remediation_actions",
        ["incident_id"],
    )
    op.create_index("ix_remediation_actions_status", "remediation_actions", ["status"])
    op.create_index(
        "ix_remediation_actions_action_type",
        "remediation_actions",
        ["action_type"],
    )

    # Create cooldown_entries table
    op.create_table(
        "cooldown_entries",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("resource_type", sa.String(100), nullable=False),
        sa.Column("resource_name", sa.String(255), nullable=False),
        sa.Column("action_type", action_type, nullable=False),
        sa.Column(
            "executed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("metadata", sa.JSON, nullable=True),
    )

    # Create cooldown_entries indexes
    op.create_index(
        "ix_cooldown_resource",
        "cooldown_entries",
        ["resource_type", "resource_name"],
    )
    op.create_index("ix_cooldown_action_type", "cooldown_entries", ["action_type"])
    op.create_index("ix_cooldown_expires_at", "cooldown_entries", ["expires_at"])
    op.create_unique_constraint(
        "uq_cooldown_resource_action",
        "cooldown_entries",
        ["resource_type", "resource_name", "action_type"],
    )


def downgrade() -> None:
    """Drop all tables and types."""
    # Drop tables
    op.drop_table("cooldown_entries")
    op.drop_table("remediation_actions")
    op.drop_table("incident_events")
    op.drop_table("alerts")
    op.drop_table("incidents")

    # Drop enum types
    op.execute("DROP TYPE IF EXISTS actiontype")
    op.execute("DROP TYPE IF EXISTS remediationstatus")
    op.execute("DROP TYPE IF EXISTS eventtype")
    op.execute("DROP TYPE IF EXISTS alertseverity")
    op.execute("DROP TYPE IF EXISTS alertstatus")
    op.execute("DROP TYPE IF EXISTS incidentstatus")
    op.execute("DROP TYPE IF EXISTS incidentpriority")
