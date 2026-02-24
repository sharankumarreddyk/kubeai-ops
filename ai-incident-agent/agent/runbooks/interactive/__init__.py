"""Interactive runbook execution engine for KubeAI-Ops.

This module provides functionality for executing runbooks as decision trees
with human-in-the-loop approval for dangerous actions.

Features:
- Interactive step-by-step execution
- Human approval workflow for dangerous actions
- State persistence for execution recovery
- Condition evaluation with Prometheus/Loki/K8s
- Context-aware variable interpolation
- Timeout management for stuck executions
- Safe vs dangerous action classification
- Audit logging of all remediation actions
"""

from .engine import (
    InteractiveRunbookEngine,
    ExecutionStatus,
    StepResult,
    ExecutionState,
)
from .state import StateManager
from .conditions import ConditionEvaluator
from .actions import (
    ActionExecutor,
    ActionType,
    ActionRisk,
    ActionResult,
    ActionAuditEntry,
    SAFE_ACTIONS,
    DANGEROUS_ACTIONS,
)

__all__ = [
    # Engine
    "InteractiveRunbookEngine",
    "ExecutionStatus",
    "StepResult",
    "ExecutionState",
    # State management
    "StateManager",
    # Conditions
    "ConditionEvaluator",
    # Actions
    "ActionExecutor",
    "ActionType",
    "ActionRisk",
    "ActionResult",
    "ActionAuditEntry",
    "SAFE_ACTIONS",
    "DANGEROUS_ACTIONS",
]
