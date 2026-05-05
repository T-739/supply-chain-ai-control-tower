"""M7.2b product evidence bundle exporter.

Public surface re-exports the route-free writer plus its small
result / error types from `writer.py` so callers (the future
M7.3b route, fixture tests, the future M7.6 export-fixture
slice) can import them from a stable path.
"""

from backend_ops.app.exporters.evidence_bundle.reports import (
    EvidenceReportConflictError,
    EvidenceReportForbiddenContentError,
    EvidenceReportInvalidBundleError,
    EvidenceReportRenderError,
    EvidenceReportRenderResult,
    render_single_incident_evidence_reports,
)
from backend_ops.app.exporters.evidence_bundle.writer import (
    EXPORTER_VERSION,
    EvidenceBundleAlreadyExistsError,
    EvidenceBundleInvalidIdError,
    EvidenceBundleInvalidTimestampError,
    EvidenceBundleWriteResult,
    EvidenceBundleWriterError,
    generate_single_incident_evidence_bundle_id,
    validate_exported_at_is_utc,
    write_canonical_json,
    write_single_incident_evidence_bundle,
)

__all__ = (
    "EXPORTER_VERSION",
    "EvidenceBundleAlreadyExistsError",
    "EvidenceBundleInvalidIdError",
    "EvidenceBundleInvalidTimestampError",
    "EvidenceBundleWriteResult",
    "EvidenceBundleWriterError",
    "EvidenceReportConflictError",
    "EvidenceReportForbiddenContentError",
    "EvidenceReportInvalidBundleError",
    "EvidenceReportRenderError",
    "EvidenceReportRenderResult",
    "generate_single_incident_evidence_bundle_id",
    "render_single_incident_evidence_reports",
    "validate_exported_at_is_utc",
    "write_canonical_json",
    "write_single_incident_evidence_bundle",
)
