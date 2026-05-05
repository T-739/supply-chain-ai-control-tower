"""Model package for the Operations API.

Importing this package registers every model on `Base.metadata` so that
the Alembic env can reflect the full schema. New model modules added in
later milestones MUST be re-exported here.
"""

from __future__ import annotations

from backend_ops.app.db.base import Base
from backend_ops.app.models.action_outcomes import (
    ActionAttempt,
    ObservedOutcome,
)
from backend_ops.app.models.evidence_exports import EvidenceExport
from backend_ops.app.models.identity import Organization, Role, User
from backend_ops.app.models.operations import (
    AuditLog,
    Event,
    HumanDecision,
    Incident,
)
from backend_ops.app.models.llm_call_logs import LLMCallLog
from backend_ops.app.models.network import (
    Carrier,
    CostPolicy,
    CustomerZone,
    Inventory,
    SlaPolicy,
    Supplier,
    SupplyNetwork,
    Warehouse,
)
from backend_ops.app.models.prompt_versions import PromptVersion
from backend_ops.app.models.recommendations import (
    PolicyDecision,
    Recommendation,
)

__all__ = [
    "Base",
    "Organization",
    "Role",
    "User",
    "Incident",
    "Event",
    "AuditLog",
    "HumanDecision",
    "Recommendation",
    "PolicyDecision",
    "PromptVersion",
    "LLMCallLog",
    "ActionAttempt",
    "ObservedOutcome",
    "EvidenceExport",
    "SupplyNetwork",
    "Supplier",
    "Warehouse",
    "Carrier",
    "CustomerZone",
    "Inventory",
    "CostPolicy",
    "SlaPolicy",
]
