"""Application-generated ID helper.

Single, isolated UUID generation seam. The Operations API uses
prefixed string IDs (`inc_<hex>`, `evt_<hex>`, `aud_<hex>`) so log
lines and audit rows are scannable. UUID4 keeps collisions
practically impossible without coordinating a sequence.

Why not generate IDs inside services?

- Services stay deterministic for unit tests — the route generates
  IDs, the service accepts them as explicit arguments. This matches
  the seed-script style (`backend_ops/app/seed/demo_seed.py`) where
  every row has a deterministic ID.
- Tests that need fixed IDs override the route's generator via the
  request body (clients may pass an explicit `id`) or by patching
  this module at the call site.
"""

from __future__ import annotations

import uuid

INCIDENT_ID_PREFIX = "inc"
EVENT_ID_PREFIX = "evt"
AUDIT_LOG_ID_PREFIX = "aud"
HUMAN_DECISION_ID_PREFIX = "hdec"
RECOMMENDATION_ID_PREFIX = "rec"
POLICY_DECISION_ID_PREFIX = "pdec"
# M6.2 — top-level configurable-twin supply network id prefix.
SUPPLY_NETWORK_ID_PREFIX = "net"
# M7.3a — `evidence_exports.id` prefix.
EVIDENCE_EXPORT_ID_PREFIX = "evx"


def generate_id(prefix: str) -> str:
    if not prefix:
        raise ValueError("prefix must be a non-empty string")
    return f"{prefix}_{uuid.uuid4().hex}"


def generate_incident_id() -> str:
    return generate_id(INCIDENT_ID_PREFIX)


def generate_event_id() -> str:
    return generate_id(EVENT_ID_PREFIX)


def generate_audit_log_id() -> str:
    return generate_id(AUDIT_LOG_ID_PREFIX)


def generate_human_decision_id() -> str:
    return generate_id(HUMAN_DECISION_ID_PREFIX)


def generate_recommendation_id() -> str:
    return generate_id(RECOMMENDATION_ID_PREFIX)


def generate_policy_decision_id() -> str:
    return generate_id(POLICY_DECISION_ID_PREFIX)


def generate_supply_network_id() -> str:
    return generate_id(SUPPLY_NETWORK_ID_PREFIX)


def generate_evidence_export_id() -> str:
    return generate_id(EVIDENCE_EXPORT_ID_PREFIX)
