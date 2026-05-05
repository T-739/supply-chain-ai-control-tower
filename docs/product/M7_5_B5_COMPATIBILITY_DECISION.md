# M7.5 — B5 Compatibility Decision Gate

Slice ID: **M7.5a** (probe + decision-note only).

This document is the M7.5 compatibility verdict required by
the M7.4 closeout audit before downstream M7.6 / M7.7 / M7.8
slices may proceed. It is a documentation-only deliverable —
no production code changes, no test changes, no route
changes, no DB schema changes, no Alembic migration, and no
mutation of any existing bundle.

---

## 1. Executive verdict

- **Decision classification:** `MINOR_ADDITIVE_REQUIRED`.
- **B5 code changes are needed.** Specifically, the B5
  `BundleMetadata` Pydantic model under
  `backend/models/bundle_models.py` currently uses
  `model_config = ConfigDict(extra="forbid")`. The M7
  product evidence bundle's `metadata.json` carries eight
  additive product-export keys that this constraint
  rejects, which in turn surfaces as a
  `MalformedBundleError` from `BundleRepository.load_detail`
  and as silent skipping from `BundleRepository.build_index`.
  The existing **required** field semantics are correct and
  do not need to change.
- **No new route is needed.** B5 stays GET-only; M7.5b (or
  the M7.6-linked patch — see §10) only relaxes the
  metadata model's extra-field posture.
- **No stop condition was found.** B5's required field
  semantics, the read path's null-safety, the source-kind
  acceptance, the variant-set literal acceptance, and the
  sibling-path tolerance all match what M7's exporter
  emits today. Only the strict `extra="forbid"` posture
  blocks pure-superset reading.
- **M7.6 may proceed only after** the M7.5b additive patch
  (a one-line `extra="allow"` change on `BundleMetadata`,
  or an equivalent explicit `Optional[…]` field
  enumeration) is applied to B5. M7.6's fixture + read
  tests are the natural pin for that posture.

---

## 2. Scope

- M7.5a is a **probe + decision-note** slice.
- **No code changes** in `backend/`, `frontend/`,
  `frontend_ops/`, `backend_ops/`, `src/`, `scripts/`, or
  `tools/bundler/`.
- **No persistent fixture bundles** were added; the probe
  used `tempfile.TemporaryDirectory()` and was not
  committed.
- **No route changes.** `/ops` remains 22 entries; `/`
  surface under `backend/` remains GET-only.
- **No DB changes.** No model or Alembic migration was
  added; head remains `0013_evidence_exports`.
- **No mutation** of any existing bundle under
  `bundles/` or anywhere else.
- **No L1 / Path B / Path C / LLM** changes. The probe
  imports only `backend.models.bundle_models`,
  `backend.repository.bundle_repository`, and the M7
  writer / renderer surfaces that landed in M7.2b /
  M7.4a — all of which are already first-party and
  boundary-safe.

---

## 3. Source-of-truth hierarchy

In order of authority for this decision:

1. **Product Evidence Export Contract**
   ([docs/product/PRODUCT_EVIDENCE_EXPORT_CONTRACT.md](PRODUCT_EVIDENCE_EXPORT_CONTRACT.md))
   — owns the product meaning of the bundle, the
   `single_incident` shape, the additive product-export
   metadata keys, the §10 forbidden-content list, and the
   "B5 1.0 pure-superset target" intent that M7.5 is
   asked to confirm.
2. **Productization Roadmap v1.1**
   ([docs/PRODUCTIZATION_ROADMAP_v1_1.md](../PRODUCTIZATION_ROADMAP_v1_1.md))
   — owns the M7 sequence, the "no MAJOR bump" rule, and
   the slice cadence that pins M7.5 as the gate before
   M7.6 / M7.7 / M7.8.
3. **B5 Bundle Contract**
   ([docs/B5_BUNDLE_CONTRACT.md](../B5_BUNDLE_CONTRACT.md))
   — owns the B5 1.0 read contract: the supported
   `bundle_schema_version = "1.0"`, the `metadata.json`
   shape that B5 promises to read, and the optional
   sibling artifacts (`compare_report.json`,
   `thesis_report.md`, `sessions/{tag}/…`).
4. **Productization Boundary**
   ([docs/product/PRODUCTIZATION_BOUNDARY.md](PRODUCTIZATION_BOUNDARY.md))
   — owns the B5 GET-only invariant and the L1 / Path B /
   Path C runtime isolation rules. M7.5a respects all of
   these.
5. **M7.4 Closeout Audit**
   ([docs/product/M7_4_CLOSEOUT_AUDIT.md](M7_4_CLOSEOUT_AUDIT.md))
   — frames the open question this gate answers and
   records the deliberate non-goal that "B5 compatibility
   is not decided in M7.4".

---

## 4. Product bundle shape inspected

The probe used the real M7.2b writer
(`write_single_incident_evidence_bundle`) plus the real
M7.4a renderer
(`render_single_incident_evidence_reports`) to produce a
representative `single_incident` product bundle inside a
`tempfile.TemporaryDirectory()`. The on-disk layout was:

```
ops_export_<incident_id>_<12-hex-suffix>/
├── metadata.json
├── review_report.md
├── audit_report.md
└── incidents/
    └── <incident_id>/
        ├── incident.json
        ├── events.json
        ├── recommendations.json
        ├── policy_decisions.json
        ├── human_decisions.json
        ├── action_attempts.json
        ├── observed_outcomes.json
        └── audit_log.json
```

`metadata.json` carried these 18 top-level keys (sorted):

```
b5_compatibility, bundle_id, bundle_kind, bundle_schema_version,
created_at, created_from, has_compare_report, has_thesis_report,
incident_ids, network_id, operation_export_version, organization_id,
produced_by, session_ids, source, variant_set, variant_tags, warnings
```

Of those, the 10 **B5-1.0 inherited** keys (those B5's
`BundleMetadata` model declares) are:

```
bundle_schema_version, bundle_id, variant_set, variant_tags,
session_ids, has_compare_report, has_thesis_report, source,
produced_by, warnings
```

The remaining 8 keys are M7 **product-additive** and have no
counterpart on B5's `BundleMetadata`:

```
b5_compatibility, bundle_kind, created_at, created_from,
incident_ids, network_id, operation_export_version, organization_id
```

The probe's representative emitted values were:

| Field | Value |
|---|---|
| `bundle_schema_version` | `"1.0"` |
| `variant_set` | `"custom"` |
| `variant_tags` | `["operations_export"]` |
| `session_ids` | `{}` |
| `has_compare_report` | `false` |
| `has_thesis_report` | `false` |
| `source.kind` | `"unknown"` |
| `source.origin` | `"operations_export:<incident_id>"` |
| `source.notes` | `"M7 product evidence export from the Operations DB; this bundle is not a research harness bundle."` |
| `produced_by` | `"0.1.0"` (i.e. `EXPORTER_VERSION`) |
| `warnings` | `[]` |
| `bundle_kind` | `"single_incident"` |
| `b5_compatibility.decision_gate` | `"M7.5_pending"` |

These match the M7.2b writer module docstring's "B5 1.0
compatibility posture" section verbatim.

---

## 5. Compatibility checks and results

All probe code ran inside an inline Python heredoc against
the real M7 writer, the real M7 renderer, and the real B5
`BundleRepository` and Pydantic models. No file outside
`tempfile.TemporaryDirectory()` was written.

### 5.1 B5 metadata required fields

- **Probe method:** validate the B5-1.0-inherited subset of
  the M7 metadata (10 keys above) against
  `BundleMetadata.model_validate(...)`.
- **Result:** **PASS.**
- **Observed:** No `ValidationError`. Every B5-required
  field is present on the M7 metadata with a value of the
  type and literal that B5 declares (e.g. `variant_set =
  "custom"` matches the closed `Literal[…]`,
  `bundle_schema_version = "1.0"` matches B5's
  `SUPPORTED_BUNDLE_SCHEMA_VERSION`).
- **Implication:** Required field semantics are correct.
  No required-field change is needed in B5.

### 5.2 Product metadata extra fields

- **Probe method:** validate the **full** M7 metadata
  (all 18 keys) against `BundleMetadata.model_validate(...)`.
- **Result:** **FAIL** (8 validation errors).
- **Observed:** Each of the 8 product-additive keys
  (`b5_compatibility`, `bundle_kind`, `created_at`,
  `created_from`, `incident_ids`, `network_id`,
  `operation_export_version`, `organization_id`) raised
  `extra_forbidden`. Verified at the model itself:
  `BundleMetadata.model_config == {"extra": "forbid"}`.
- **Implication:** Rejection is caused by `extra="forbid"`
  on `BundleMetadata`, **not** by closed-literal validation
  on any individual field. No closed literal in the B5
  model needs to be widened.

### 5.3 `variant_tags` / `session_ids` compatibility

- **Probe method:** read the M7 bundle through
  `BundleRepository.load_detail(...)` after scrubbing only
  the additive keys (so the metadata model itself
  passes), then inspect the resulting
  `BundleDetailResponse.sessions` and
  `BundleRepository.load_session_artifact("operations_export")`.
- **Result:** **PASS** (null-safe).
- **Observed:** With the inherited-only metadata,
  `load_detail` returns one
  `SessionSummary(variant_tag="operations_export",
  session_artifact_loadable=False, …, warnings=[…])`.
  No exception. `load_session_artifact("operations_export")`
  similarly returns `SessionArtifactResponse(…,
  session_artifact_loadable=False, session_artifact_raw=None,
  load_warnings=[…])` rather than raising. `session_ids =
  {}` is accepted.
- **Implication:** The repository's own null-safety rule
  ("missing optional artifacts produce Optional/None
  fields, not errors") already covers the `sessions/`
  subtree absence. No B5 code change is needed for the
  `variant_tags`-without-sessions shape.

### 5.4 `source.kind` compatibility

- **Probe method:** validate the M7 `source` block alone
  against `BundleSourceRef.model_validate(...)`; grep
  `backend/` for any branching on `source.kind`.
- **Result:** **PASS.**
- **Observed:** `BundleSourceRef` declares `kind: str`
  (no closed `Literal[…]`), so `"unknown"` validates
  cleanly. A grep for `source.kind`, `kind ==`, and
  similar idioms in `backend/` returned no business-logic
  branches — `kind` is documented as "a hint, not a gate"
  in the model docstring. No code path conditions
  behavior on `"operations_export"` either.
- **Implication:** The chosen
  `source.kind = "unknown"` posture from the M7.1 contract
  is read-compatible with B5 today. No B5 change needed
  for `source`.

### 5.5 Sibling path compatibility

- **Probe method:** with inherited-only metadata
  (so 5.2's `extra="forbid"` issue is bypassed), call
  `BundleRepository.load_detail(...)` on a bundle whose
  siblings of `metadata.json` include `incidents/`,
  `review_report.md`, and `audit_report.md`.
- **Result:** **PASS.**
- **Observed:** No exception raised. `BundleRepository`
  iterates only the artifacts it knows about
  (`metadata.json`, `compare_report.json`,
  `thesis_report.md`, `sessions/{tag}/session_artifact.json`,
  `sessions/{tag}/memory.jsonl`); unrelated siblings are
  ignored.
- **Implication:** B5 already tolerates the new
  product-export siblings. No B5 read-path change needed
  to surface or hide them.

### 5.6 Optional B5 files absence

- **Probe method:** examine repository behavior when
  `compare_report.json`, `thesis_report.md`, and
  `sessions/` are all absent (the M7 bundle ships with
  `has_compare_report = false` and `has_thesis_report =
  false`, and never writes a `sessions/` subtree).
- **Result:** **PASS.**
- **Observed:** `load_detail` only attempts to read
  `compare_report.json` / `thesis_report.md` when the
  metadata flag is `True`. Since M7 emits both flags as
  `false`, neither file is consulted. The `sessions/`
  absence surfaces as `session_artifact_loadable=False`
  on each variant summary (with a warning), not as an
  exception. The product exporter therefore does **not**
  need to synthesise fake `sessions/`, fake compare, or
  fake thesis files.
- **Implication:** The contract §6 "no fake sessions"
  rule and B5's null-safety together are already
  consistent. No B5 change needed.

### 5.7 B5 GET-only invariant

- **Probe method:** run
  `python3 -m pytest backend/tests/test_route_scan_get_only.py -q`
  and enumerate the `/ops` surface.
- **Result:** **PASS.**
- **Observed:** 2 passed. No `POST` / `PUT` / `PATCH` /
  `DELETE` under `backend/`. The `/ops` surface remains
  exactly 22 path-method entries with no
  `PUT` / `PATCH` / `DELETE`.
- **Implication:** This decision gate does not perturb
  the GET-only invariant.

### 5.8 Existing showcase bundles unchanged

- **Probe method:** the only filesystem writes occurred
  under `tempfile.TemporaryDirectory()`; `git status
  --short` after the probe returned clean apart from the
  one new doc file this slice owns.
- **Result:** **PASS.**
- **Observed:** Repo `bundles/` was not touched at any
  point. No file in `bundles/` is staged or modified.
- **Implication:** The "no showcase mutation" rule is
  preserved.

---

## 6. B5 metadata / model findings

- `BundleMetadata.model_config == {"extra": "forbid"}` —
  this is the single root cause of the rejection in 5.2.
- `BundleSourceRef.model_config == {"extra": "forbid"}`
  too, but the M7 `source` block emits exactly the three
  keys B5 declares (`kind`, `origin`, `notes`) and no
  others, so this constraint is **not** tripped today.
- `source.kind` is declared as plain `str` (not
  `Literal[…]`), so the chosen
  `source.kind = "unknown"` posture passes.
- `variant_set` is declared as
  `Literal["default_3_mode", "b4_experiment_triplet",
  "custom"]`. The M7 emission of `"custom"` is in-set,
  so this closed literal is **not** tripped.
- `BundleMetadata` declares `variant_tags: list[str]`
  (open) and `session_ids: dict[str, str]` (open) — both
  accept the M7 values (`["operations_export"]` and
  `{}` respectively).
- `bundle_schema_version` is open `str`. The M7
  emission of `"1.0"` matches B5's
  `SUPPORTED_BUNDLE_SCHEMA_VERSION`, so the per-entry
  drift indicator on `BundleIndexEntry` will not flag it.
- All eight product-additive keys (`bundle_kind`,
  `incident_ids`, `operation_export_version`,
  `organization_id`, `network_id`, `created_from`,
  `created_at`, `b5_compatibility`) are rejected solely
  by the `extra="forbid"` clause. Once that posture is
  relaxed (M7.5b), the underlying schema accepts the
  shape.

---

## 7. B5 repository / read-path findings

- **`BundleRepository.list_bundle_ids()`**: sees the M7
  bundle directory because it has a `metadata.json` —
  PASS.
- **`BundleRepository.build_index()`**: silently **skips**
  the M7 bundle today, because `_load_metadata` raises
  `MalformedBundleError` (from §5.2) and the index path
  catches that and continues. The M7 bundle is
  *addressable* but invisible in the index — confirmed
  empirically (`bundle_ids_in_index == []` under the
  probe's temp root). After M7.5b's additive patch, the
  same call returns the M7 bundle as a regular index
  entry.
- **`BundleRepository.load_detail(<m7_bundle_id>)`**:
  raises `MalformedBundleError` today (caused by §5.2).
  After the additive patch, the same call returns a
  `BundleDetailResponse` whose `metadata` carries the
  M7-additive keys (under `extra="allow"`) or stays
  `BundleMetadata`-shaped (under explicit Optional
  field declaration), `sessions=[SessionSummary(
  variant_tag="operations_export",
  session_artifact_loadable=False, …)]`,
  `compare_report_raw=None`, `thesis_report_raw_markdown=None`,
  and `load_warnings=[]` — confirmed empirically by
  scrubbing the additive keys on a temp copy.
- **`BundleRepository.load_session_artifact(<m7_bundle_id>,
  "operations_export")`**: raises `MalformedBundleError`
  today (same root cause). After the additive patch, it
  returns `SessionArtifactResponse(…,
  session_artifact_loadable=False, session_artifact_raw=None,
  load_warnings=["session_artifact.json is missing for
  variant 'operations_export'"])`, which is the
  contract's null-safety behavior.
- **Sibling tolerance**: `incidents/`, `review_report.md`,
  and `audit_report.md` are not consulted by
  `BundleRepository` and do not perturb any read-path
  behavior.
- **No literal branching on `"operations_export"` or
  `source.kind`**: a `grep -rn "operations_export"
  backend/` returned no hits; a grep for `source.kind`,
  `kind ==`, `kind==`, etc. also returned no hits in
  `backend/`. The model docstring even says "kind is a
  hint, not a gate — consumers MUST NOT condition
  behavior on it", so this matches code reality.

---

## 8. Route and boundary verification

- **`/ops` route surface** remains exactly **22**
  path-method entries with no `PUT` / `PATCH` / `DELETE`.
  Verified by enumerating `app.routes` in
  `backend_ops.app.main`.
- **`backend/` GET-only invariant** intact —
  `python3 -m pytest backend/tests/test_route_scan_get_only.py
  -q` → **2 passed**.
- **Alembic head** remains `0013_evidence_exports` —
  verified via `alembic -c backend_ops/alembic.ini heads`.
- **No L1 / Path B / Path C / LLM changes**. The probe
  imports nothing under `data/cases/`, no
  `evaluation.py`, no `action_code_mapper.py`, no Path B
  / Path C runtime, no LLM SDK, no API key handling, and
  no prompt / response storage. The only first-party
  imports are `backend_ops.app.exporters.evidence_bundle`,
  `backend_ops.app.services.evidence_snapshot`,
  `backend_ops.app.models.{operations,recommendations,
  action_outcomes}`, `backend.models.bundle_models`, and
  `backend.repository.bundle_repository`.
- **No bundle mutation**. All probe writes are confined
  to `tempfile.TemporaryDirectory()`; repo `bundles/` is
  unchanged.

---

## 9. Decision rationale

The selected classification is **`MINOR_ADDITIVE_REQUIRED`**
because:

1. **The blocker is real.** With `extra="forbid"` on
   `BundleMetadata`, the M7 product bundle is unreadable
   today — `load_detail` raises and the index silently
   skips it. This is not a hypothetical: the probe
   reproduced an 8-error `MalformedBundleError`.
2. **The blocker is not `STOP_AND_REPORT`-shaped.**
   - No B5 **required** field semantics need to change.
     Every B5-required key on the M7 metadata is present
     with a valid value of the declared type.
   - No closed literal needs to be widened
     (`variant_set = "custom"` is in-set;
     `source.kind: str` is open).
   - No new write-side route is needed (the fix is a
     model-config change, not an endpoint).
   - No bundle mutation is needed (the fix lives in
     B5's reader, not in the bundle on disk).
   - The M7 exporter does not need to drop or rename any
     of its additive keys; the contract intentionally
     introduces them as a pure superset.
3. **The blocker is not `PURE_SUPERSET_PASS`-shaped.**
   B5 today does not read the bundle without code
   changes. The "pure-superset target" is correct in
   intent, but the existing
   `extra="forbid"` posture on `BundleMetadata` violates
   the *additive* half of pure-supersetness. This must
   be fixed in B5 before M7.6 fixture/read tests can
   prove pure-superset behavior.
4. **The required additive change is minimal and safe.**
   The minimal patch is one of the two equivalents below
   (M7.5b will choose one; this gate does not):
   - **Option A (recommended for minimality):** change
     `BundleMetadata.model_config` from
     `ConfigDict(extra="forbid")` to
     `ConfigDict(extra="allow")`. This preserves all
     existing required-field validation, leaves all B5
     showcase bundles passing, and silently accepts the
     M7 additive keys without surfacing them on the
     `BundleMetadata` model (consumers can read them off
     `model_extra` if needed).
   - **Option B (recommended for explicitness):** keep
     `extra="forbid"` and add the M7 additive keys as
     `Optional[…]` fields on `BundleMetadata` (e.g.
     `bundle_kind: Optional[str] = None`,
     `incident_ids: Optional[list[str]] = None`,
     `b5_compatibility: Optional[dict[str, Any]] = None`,
     etc.). This is more typed and closer to the M7.1
     contract surface, at the cost of an additive-key
     enumeration that must stay in sync with the
     contract.
5. **No existing test pins `extra="forbid"`.** A grep of
   `backend/tests/` for `extra="forbid"`,
   `extra=.forbid.`, and `extra_forbidden` returned no
   hits. Either option above is therefore safe to land
   without breaking any existing B5 test.

---

## 10. Recommended next step

**M7.5b — B5 Metadata Additive-Field Patch (minimal).**

A narrow patch slice that:

- Modifies exactly one B5 file:
  `backend/models/bundle_models.py`.
- Either (Option A) flips `BundleMetadata.model_config`
  from `extra="forbid"` to `extra="allow"`, or
  (Option B) declares the eight M7 additive keys as
  `Optional[…]` fields with `None` defaults and keeps
  `extra="forbid"`. The choice is M7.5b's; this gate
  documents both as compatible.
- Adds one focused test asserting that the post-patch
  `BundleMetadata.model_validate(...)` accepts an M7
  product `metadata.json` shape (and, under Option B,
  asserts the additive fields are surfaced).
- Does **not** add or change any HTTP route.
- Does **not** change the `BundleSourceRef` model
  (M7's `source` block emits no extras today).
- Does **not** change the `BundleRepository` read path —
  the probe confirmed it is already null-safe for the M7
  sibling layout.
- Does **not** widen any closed literal.
- Does **not** introduce write-side B5 behavior; B5
  remains GET-only.

Once M7.5b lands, **M7.6 — Export Fixture + B5 Read
Tests** may proceed: M7.6 should (a) pin a deterministic
M7 product bundle fixture under a test-only path, (b) pin
B5 read-path behavior against that fixture (index entry,
detail read, session-artifact null-safety), and (c)
re-assert the §10 forbidden-content scan over the fixture
bytes. The current `b5_compatibility.decision_gate`
sentinel on the bundle's metadata (`"M7.5_pending"`) can
then be retired in a follow-up doc, since the gate will
have decided.

If M7.5b is deferred, M7.6 must be deferred with it: the
current B5 reader **cannot** read the M7 product bundle
today, and writing fixture tests against the broken state
would either pin the bug or force a workaround that
sidesteps the real read path.
