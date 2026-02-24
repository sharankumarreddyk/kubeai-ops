"""Auto-generated runbook system for KubeAI-Ops.

This module provides functionality to:
- Generate runbooks from resolved incidents using AI
- Store and retrieve runbooks
- Match incidents to applicable runbooks
- Execute runbook steps for diagnosis and remediation
"""

from .models import (
    Runbook,
    RunbookStatus,
    StepType,
    DiagnosisStep,
    RemediationAction,
    DetectionRule,
    Prevention,
)
from .generator import RunbookGenerator
from .storage import RunbookStorage
from .matcher import RunbookMatcher
from .executor import RunbookExecutor

__all__ = [
    # Models
    "Runbook",
    "RunbookStatus",
    "StepType",
    "DiagnosisStep",
    "RemediationAction",
    "DetectionRule",
    "Prevention",
    # Core components
    "RunbookGenerator",
    "RunbookStorage",
    "RunbookMatcher",
    "RunbookExecutor",
]
