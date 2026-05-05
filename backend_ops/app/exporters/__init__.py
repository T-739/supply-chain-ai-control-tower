"""Operations API exporters.

Route-free exporter packages. Exporters take in-memory snapshot
shapes (e.g. M7.2a's `SingleIncidentEvidenceSnapshot`) and produce
on-disk artifacts (e.g. M7.2b's product evidence bundle directory).

Exporters MUST NOT:

- register HTTP routes (M7.3b owns the export endpoint);
- create / read / write the `evidence_exports` table
  (M7.3a owns persistence);
- append `audit_logs` rows (the M7.3b route does that around the
  exporter call);
- mutate any existing bundle directory under the repository
  `bundles/` (per the M7.1 contract §11.3 the writer creates
  new directories only);
- import the L1 research core, the Path B/C runtime, the B5 BFF,
  or `tools/bundler/`.

Exporters are pure write seams. Transaction / route ownership lives
in the future M7.3b route.
"""
