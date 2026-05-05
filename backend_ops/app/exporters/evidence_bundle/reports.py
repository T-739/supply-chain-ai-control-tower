"""M7.4a route-free evidence report renderer.

Reads an already-written single-incident product evidence
bundle directory and writes two top-level Markdown derived
views:

- ``review_report.md``
- ``audit_report.md``

Both reports are fact-grounded projections of the bundle's
JSON files. The renderer is route-free, DB-free, and LLM-free.
It only rephrases what is already present in the JSON, never
fabricates narrative, and never mutates the JSON files.

Per the M7.1 contract §10 the renderer rejects (rather than
silently strips) any forbidden content in either the input
JSON or the generated Markdown.

Per the M7.1 contract §11.3 the renderer is overwrite-safe:
identical bytes are treated as idempotent success, conflicting
bytes raise a deterministic error, and the sibling JSON files
are never modified.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from backend_ops.app.services.evidence_snapshot import (
    FORBIDDEN_L1_PATH_FRAGMENTS,
    FORBIDDEN_PAYLOAD_KEYS,
)


_REQUIRED_PER_INCIDENT_FILES: tuple[str, ...] = (
    "incident.json",
    "events.json",
    "recommendations.json",
    "policy_decisions.json",
    "human_decisions.json",
    "action_attempts.json",
    "observed_outcomes.json",
    "audit_log.json",
)

_REVIEW_REPORT_FILENAME = "review_report.md"
_AUDIT_REPORT_FILENAME = "audit_report.md"

# Substring tokens forbidden anywhere in the rendered Markdown.
# Built from the same contract §10 vocabulary the snapshot
# collector enforces on JSONB payloads, so the two seams agree
# on the same forbidden surface.
_FORBIDDEN_MARKDOWN_TOKENS: tuple[str, ...] = tuple(
    sorted(set(FORBIDDEN_PAYLOAD_KEYS) | set(FORBIDDEN_L1_PATH_FRAGMENTS))
)


# --- Public exception types ----------------------------------------------


class EvidenceReportRenderError(Exception):
    """Base class for M7.4a renderer errors."""


class EvidenceReportInvalidBundleError(EvidenceReportRenderError):
    """Raised when the bundle directory is missing files,
    metadata is malformed, or the bundle is not a
    ``single_incident`` product bundle.

    The renderer refuses to operate on showcase / research
    bundles or on ambiguous shapes — it must not guess.
    """


class EvidenceReportConflictError(EvidenceReportRenderError):
    """Raised when an existing ``review_report.md`` or
    ``audit_report.md`` would be overwritten with different
    bytes. Identical bytes are an idempotent no-op and never
    raise."""


class EvidenceReportForbiddenContentError(EvidenceReportRenderError):
    """Raised when the bundle JSON or the rendered Markdown
    contains content forbidden by the M7.1 contract §10."""


# --- Public result type --------------------------------------------------


@dataclass(frozen=True)
class EvidenceReportRenderResult:
    """Outcome of a successful renderer call.

    ``review_report_path`` and ``audit_report_path`` always
    point inside ``bundle_dir`` and reflect the on-disk paths
    after the call succeeds (whether the call wrote new bytes
    or accepted an existing identical file).
    """

    bundle_dir: Path
    review_report_path: Path
    audit_report_path: Path
    bundle_id: str
    incident_id: str
    audit_log_count: int


# --- Forbidden-content scans --------------------------------------------


def _scan_json_for_forbidden(*, location: str, payload: Any) -> None:
    """Recursively reject forbidden keys / L1 path fragments in
    JSON loaded from the bundle.

    Mirrors the snapshot collector's scan but applies to the
    full loaded JSON tree (not only JSONB blocks), so values
    such as scalar ids and titles also pass under the L1 path
    check.
    """
    if isinstance(payload, Mapping):
        for key, value in payload.items():
            if isinstance(key, str) and key in FORBIDDEN_PAYLOAD_KEYS:
                raise EvidenceReportForbiddenContentError(
                    f"{location}: forbidden key {key!r}"
                )
            _scan_json_for_forbidden(
                location=f"{location}[{key!r}]", payload=value
            )
        return
    if isinstance(payload, list):
        for index, value in enumerate(payload):
            _scan_json_for_forbidden(
                location=f"{location}[{index}]", payload=value
            )
        return
    if isinstance(payload, str):
        for fragment in FORBIDDEN_L1_PATH_FRAGMENTS:
            if fragment in payload:
                raise EvidenceReportForbiddenContentError(
                    f"{location}: forbidden L1 path fragment "
                    f"{fragment!r}"
                )
        return


def _scan_markdown_for_forbidden(*, location: str, text: str) -> None:
    """Reject Markdown text that embeds any contract §10 token.

    Defence in depth: the JSON pre-scan already rejects forbidden
    payload keys and L1 path fragments, but a value sourced from
    the bundle (e.g. an actor id or incident title containing the
    literal substring ``prompt``) would otherwise reach the Markdown
    output. The renderer fails closed in that case rather than
    silently stripping the substring.
    """
    for token in _FORBIDDEN_MARKDOWN_TOKENS:
        if token in text:
            raise EvidenceReportForbiddenContentError(
                f"{location}: rendered Markdown contains forbidden "
                f"token {token!r}"
            )


# --- Bundle validation / loading -----------------------------------------


def _read_json(path: Path, *, location: str) -> Any:
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise EvidenceReportInvalidBundleError(
            f"{location}: required file missing at {path}"
        ) from exc
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise EvidenceReportInvalidBundleError(
            f"{location}: malformed JSON at {path}: {exc}"
        ) from exc


def _validate_metadata(metadata: Any) -> tuple[str, str]:
    """Return ``(bundle_id, incident_id)`` after validating the
    metadata shape required for a single-incident product bundle.
    """
    if not isinstance(metadata, Mapping):
        raise EvidenceReportInvalidBundleError(
            "metadata.json: top-level value must be a JSON object"
        )
    bundle_kind = metadata.get("bundle_kind")
    if bundle_kind != "single_incident":
        raise EvidenceReportInvalidBundleError(
            "metadata.json: bundle_kind must be 'single_incident'; "
            f"got {bundle_kind!r}"
        )
    incident_ids = metadata.get("incident_ids")
    if not isinstance(incident_ids, list):
        raise EvidenceReportInvalidBundleError(
            "metadata.json: incident_ids must be a JSON array; "
            f"got {type(incident_ids).__name__}"
        )
    if len(incident_ids) != 1:
        raise EvidenceReportInvalidBundleError(
            "metadata.json: single_incident bundles must list exactly "
            f"one incident id; got {len(incident_ids)}"
        )
    incident_id = incident_ids[0]
    if not isinstance(incident_id, str) or not incident_id:
        raise EvidenceReportInvalidBundleError(
            "metadata.json: incident_ids[0] must be a non-empty string"
        )
    bundle_id = metadata.get("bundle_id")
    if not isinstance(bundle_id, str) or not bundle_id:
        raise EvidenceReportInvalidBundleError(
            "metadata.json: bundle_id must be a non-empty string"
        )
    return bundle_id, incident_id


def _load_incident_files(
    bundle_dir: Path, incident_id: str
) -> dict[str, Any]:
    incidents_dir = bundle_dir / "incidents" / incident_id
    if not incidents_dir.is_dir():
        raise EvidenceReportInvalidBundleError(
            f"incidents/{incident_id}/: directory missing under "
            f"{bundle_dir}"
        )
    loaded: dict[str, Any] = {}
    for filename in _REQUIRED_PER_INCIDENT_FILES:
        loaded[filename] = _read_json(
            incidents_dir / filename,
            location=f"incidents/{incident_id}/{filename}",
        )
    return loaded


# --- Markdown helpers ----------------------------------------------------


def _scalar(value: Any) -> str:
    """Render a scalar JSON value for Markdown body text.

    ``None`` becomes the literal ``-`` so empty optional fields
    surface visibly without fabricating a value.
    """
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _code(value: Any) -> str:
    """Render a scalar in a Markdown inline-code span."""
    if value is None:
        return "`-`"
    return f"`{value}`"


def _count_line(label: str, items: Any) -> str:
    count = len(items) if isinstance(items, list) else 0
    return f"- {label}: {count}"


def _section(title: str, body_lines: list[str]) -> list[str]:
    out = [f"## {title}", ""]
    out.extend(body_lines)
    out.append("")
    return out


# --- Review report -------------------------------------------------------


def _render_latest_recommendation(
    recommendations: list[Any],
) -> list[str]:
    if not recommendations:
        return ["None recorded."]
    latest = recommendations[-1]
    governance = latest.get("governance_truth_json") or {}
    operations = latest.get("operations_output_json") or {}
    return [
        f"- Recommendation id: {_code(latest.get('id'))}",
        f"- Governance truth risk level: "
        f"{_scalar(governance.get('risk_level'))}",
        f"- Recommended action: "
        f"{_scalar(operations.get('recommended_action'))}",
        f"- Recommended candidate type: "
        f"{_scalar(governance.get('recommended_candidate_type'))}",
        f"- Model version: {_scalar(latest.get('model_version'))}",
        f"- Policy version: {_scalar(latest.get('policy_version'))}",
    ]


def _render_latest_policy_decision(decisions: list[Any]) -> list[str]:
    if not decisions:
        return ["None recorded."]
    latest = decisions[-1]
    return [
        f"- Policy decision id: {_code(latest.get('id'))}",
        f"- Route: {_scalar(latest.get('route'))}",
        f"- Risk level: {_scalar(latest.get('risk_level'))}",
        f"- Reason code: {_scalar(latest.get('reason_code'))}",
        f"- Policy version: {_scalar(latest.get('policy_version'))}",
    ]


def _render_latest_human_decision(decisions: list[Any]) -> list[str]:
    if not decisions:
        return ["None recorded."]
    latest = decisions[-1]
    return [
        f"- Decision id: {_code(latest.get('id'))}",
        f"- Decision type: {_scalar(latest.get('decision_type'))}",
        f"- Selected action type: "
        f"{_scalar(latest.get('selected_action_type'))}",
        f"- Signed at: {_scalar(latest.get('signed_at'))}",
        f"- User id: {_code(latest.get('user_id'))}",
    ]


def _render_latest_action_attempt(attempts: list[Any]) -> list[str]:
    if not attempts:
        return ["None recorded."]
    latest = attempts[-1]
    return [
        f"- Action attempt id: {_code(latest.get('id'))}",
        f"- Action type: {_scalar(latest.get('action_type'))}",
        f"- Status: {_scalar(latest.get('status'))}",
        f"- Created at: {_scalar(latest.get('created_at'))}",
        f"- Completed at: {_scalar(latest.get('completed_at'))}",
    ]


def _render_latest_observed_outcome(outcomes: list[Any]) -> list[str]:
    if not outcomes:
        return ["None recorded."]
    latest = outcomes[-1]
    return [
        f"- Observed outcome id: {_code(latest.get('id'))}",
        f"- Outcome status: {_scalar(latest.get('outcome_status'))}",
        f"- Cost actual: {_scalar(latest.get('cost_actual'))}",
        f"- SLA preserved: {_scalar(latest.get('sla_preserved'))}",
        f"- Delay hours: {_scalar(latest.get('delay_hours'))}",
        f"- Recorded at: {_scalar(latest.get('recorded_at'))}",
    ]


def _render_review_report(
    *,
    metadata: Mapping[str, Any],
    incident: Mapping[str, Any],
    events: list[Any],
    recommendations: list[Any],
    policy_decisions: list[Any],
    human_decisions: list[Any],
    action_attempts: list[Any],
    observed_outcomes: list[Any],
    audit_log: list[Any],
) -> str:
    lines: list[str] = ["# Evidence Review Report", ""]

    lines.extend(
        _section(
            "Bundle",
            [
                f"- Bundle id: {_code(metadata.get('bundle_id'))}",
                f"- Bundle kind: {_code(metadata.get('bundle_kind'))}",
            ],
        )
    )

    incident_lines = [
        f"- Incident id: {_code(incident.get('id'))}",
        f"- Title: {_scalar(incident.get('title'))}",
        f"- Type: {_scalar(incident.get('incident_type'))}",
        f"- Severity: {_scalar(incident.get('severity'))}",
        f"- Status: {_scalar(incident.get('status'))}",
    ]
    network_id = incident.get("network_id")
    if network_id is not None:
        incident_lines.append(f"- Network id: {_code(network_id)}")
    lines.extend(_section("Incident", incident_lines))

    lines.extend(
        _section(
            "Counts",
            [
                _count_line("Events", events),
                _count_line("Recommendations", recommendations),
                _count_line("Policy decisions", policy_decisions),
                _count_line("Human decisions", human_decisions),
                _count_line("Action attempts", action_attempts),
                _count_line("Observed outcomes", observed_outcomes),
                _count_line("Audit log entries", audit_log),
            ],
        )
    )

    lines.extend(
        _section(
            "Latest recommendation",
            _render_latest_recommendation(recommendations),
        )
    )
    lines.extend(
        _section(
            "Latest policy decision",
            _render_latest_policy_decision(policy_decisions),
        )
    )
    lines.extend(
        _section(
            "Latest human decision",
            _render_latest_human_decision(human_decisions),
        )
    )
    lines.extend(
        _section(
            "Latest action attempt",
            _render_latest_action_attempt(action_attempts),
        )
    )
    lines.extend(
        _section(
            "Latest observed outcome",
            _render_latest_observed_outcome(observed_outcomes),
        )
    )

    text = "\n".join(line.rstrip() for line in lines).rstrip("\n") + "\n"
    return text


# --- Audit report --------------------------------------------------------


def _audit_sort_key(row: Mapping[str, Any]) -> tuple[str, str]:
    return (
        str(row.get("created_at") or ""),
        str(row.get("id") or ""),
    )


def _render_audit_report(
    *,
    metadata: Mapping[str, Any],
    incident_id: str,
    audit_log: list[Any],
) -> str:
    lines: list[str] = ["# Evidence Audit Report", ""]

    lines.extend(
        _section(
            "Bundle",
            [
                f"- Bundle id: {_code(metadata.get('bundle_id'))}",
                f"- Incident id: {_code(incident_id)}",
            ],
        )
    )

    lines.append("## Audit log")
    lines.append("")
    lines.append(f"Total entries: {len(audit_log)}")
    lines.append("")
    lines.append(
        "Full before / after payload pointers are retained in "
        "`audit_log.json` and are intentionally not duplicated here."
    )
    lines.append("")

    if not audit_log:
        lines.append("No audit events recorded.")
    else:
        sorted_rows = sorted(
            (r for r in audit_log if isinstance(r, Mapping)),
            key=_audit_sort_key,
        )
        for row in sorted_rows:
            lines.append(
                "- "
                f"{_scalar(row.get('created_at'))} | "
                f"id={_code(row.get('id'))} | "
                f"event={_code(row.get('event_name'))} | "
                f"actor={_scalar(row.get('actor_type'))}:"
                f"{_scalar(row.get('actor_id'))} | "
                f"entity={_scalar(row.get('entity_type'))}:"
                f"{_scalar(row.get('entity_id'))} | "
                f"incident={_scalar(row.get('incident_id'))}"
            )

    text = "\n".join(line.rstrip() for line in lines).rstrip("\n") + "\n"
    return text


# --- Idempotent writer ---------------------------------------------------


def _write_or_check_idempotent(path: Path, text: str) -> None:
    """Write ``text`` to ``path`` unless the file already holds the
    identical bytes.

    - If ``path`` does not exist: write it.
    - If ``path`` exists with byte-identical content: leave it
      untouched (idempotent success).
    - If ``path`` exists with different content: raise
      ``EvidenceReportConflictError`` and do NOT overwrite.
    """
    new_bytes = text.encode("utf-8")
    if path.exists():
        existing = path.read_bytes()
        if existing == new_bytes:
            return
        raise EvidenceReportConflictError(
            f"refusing to overwrite {path}: existing bytes differ "
            "from rendered report"
        )
    path.write_bytes(new_bytes)


# --- Public entry point --------------------------------------------------


def render_single_incident_evidence_reports(
    bundle_dir: Path,
) -> EvidenceReportRenderResult:
    """Render ``review_report.md`` and ``audit_report.md`` for a
    single-incident product evidence bundle directory.

    The bundle must already exist on disk in the M7.1 / M7.2b
    layout. The renderer never reads from the database, never
    calls an LLM, never mutates the JSON files, and never
    overwrites a conflicting report file.
    """
    if not bundle_dir.is_dir():
        raise EvidenceReportInvalidBundleError(
            f"bundle_dir does not exist or is not a directory: "
            f"{bundle_dir}"
        )

    metadata_path = bundle_dir / "metadata.json"
    if not metadata_path.is_file():
        raise EvidenceReportInvalidBundleError(
            f"metadata.json: required file missing at {metadata_path}"
        )
    metadata = _read_json(metadata_path, location="metadata.json")
    bundle_id, incident_id = _validate_metadata(metadata)

    incident_files = _load_incident_files(bundle_dir, incident_id)

    # Reject-on-render: scan the entire loaded payload (metadata
    # + every per-incident file) for contract §10 forbidden keys
    # and L1 path fragments. Raises before any Markdown is built
    # or written.
    _scan_json_for_forbidden(location="metadata.json", payload=metadata)
    for filename, payload in incident_files.items():
        _scan_json_for_forbidden(
            location=f"incidents/{incident_id}/{filename}",
            payload=payload,
        )

    incident = incident_files["incident.json"]
    if not isinstance(incident, Mapping):
        raise EvidenceReportInvalidBundleError(
            "incident.json: top-level value must be a JSON object"
        )

    def _as_list(name: str) -> list[Any]:
        value = incident_files[name]
        if not isinstance(value, list):
            raise EvidenceReportInvalidBundleError(
                f"incidents/{incident_id}/{name}: top-level value "
                "must be a JSON array"
            )
        return value

    events = _as_list("events.json")
    recommendations = _as_list("recommendations.json")
    policy_decisions = _as_list("policy_decisions.json")
    human_decisions = _as_list("human_decisions.json")
    action_attempts = _as_list("action_attempts.json")
    observed_outcomes = _as_list("observed_outcomes.json")
    audit_log = _as_list("audit_log.json")

    review_text = _render_review_report(
        metadata=metadata,
        incident=incident,
        events=events,
        recommendations=recommendations,
        policy_decisions=policy_decisions,
        human_decisions=human_decisions,
        action_attempts=action_attempts,
        observed_outcomes=observed_outcomes,
        audit_log=audit_log,
    )
    audit_text = _render_audit_report(
        metadata=metadata,
        incident_id=incident_id,
        audit_log=audit_log,
    )

    # Defence-in-depth Markdown scan. If any rendered string
    # accidentally embeds a forbidden token sourced from the
    # bundle JSON (e.g. an actor id containing "prompt"), the
    # contract requires reject-on-render rather than redact.
    _scan_markdown_for_forbidden(
        location=_REVIEW_REPORT_FILENAME, text=review_text
    )
    _scan_markdown_for_forbidden(
        location=_AUDIT_REPORT_FILENAME, text=audit_text
    )

    review_path = bundle_dir / _REVIEW_REPORT_FILENAME
    audit_path = bundle_dir / _AUDIT_REPORT_FILENAME

    _write_or_check_idempotent(review_path, review_text)
    _write_or_check_idempotent(audit_path, audit_text)

    return EvidenceReportRenderResult(
        bundle_dir=bundle_dir,
        review_report_path=review_path,
        audit_report_path=audit_path,
        bundle_id=bundle_id,
        incident_id=incident_id,
        audit_log_count=len(audit_log),
    )


__all__ = (
    "EvidenceReportConflictError",
    "EvidenceReportForbiddenContentError",
    "EvidenceReportInvalidBundleError",
    "EvidenceReportRenderError",
    "EvidenceReportRenderResult",
    "render_single_incident_evidence_reports",
)
