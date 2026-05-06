# Supply Chain AI Control Tower — Architecture Diagrams

## 1. Purpose and reading guide

This file is the **M8.3 visual companion** to
[`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md). It uses Mermaid
diagrams so each picture stays editable in plain Markdown
and reviewable in any pull-request UI. The diagrams
**summarize** the accepted M8.2 architecture; they do not
redefine it.

This file is **not** a screenshot checklist, **not** a
deployment guide, and **not** production architecture.
v0.1 remains a local portfolio-grade product demo: no
public hosting, no OAuth / SSO, no real ERP / WMS / TMS
integration, no real LLM provider, and no autonomous
execution.

**Where to read what**

- [`README_PRODUCT.md`](README_PRODUCT.md) — product entry
  point and one-screen overview.
- [`PRODUCT_EXPLAINER.md`](PRODUCT_EXPLAINER.md) —
  multi-audience walk-through (operator, reviewer,
  engineer).
- [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md) — engineering
  detail (component responsibilities, persistence,
  boundary tests).
- [`M7_8_DEMO_RUNBOOK.md`](M7_8_DEMO_RUNBOOK.md) — current
  operator walkthrough with concrete commands and ports.
- This file — the canonical Mermaid views.

**Inventory pinned at the time of writing**

- `/ops` route surface: **22 entries** (GET 12 / POST 10),
  no `PUT` / `PATCH` / `DELETE`.
- Alembic head: `0013_evidence_exports`.
- B5 `backend/` is GET-only (route-scan test green).

These numbers are referenced inside the diagrams below; if
the inventory changes, update §3 and §5 first.

---

## 2. Diagram 1 — Local deployment topology

```mermaid
flowchart LR
  OP["Operator"] --> OC["Operator Console<br/>frontend_ops :3100"]
  OC -->|"POST /ops/*"| OPS["Operations API<br/>backend_ops :8002"]
  OPS -->|"SQLAlchemy writes"| PG[("Postgres :5432")]
  OPS -->|"writable mount"| BUNDLES[("Host ./bundles/")]
  BUNDLES -->|"read-only mount"| BFF["B5 BFF<br/>backend :8001"]
  BFF -->|"GET"| EC["B5 Evidence Console<br/>frontend :3000"]
  REV["Reviewer"] --> EC

  classDef writepath fill:#eef9ee,stroke:#3a8a3a;
  classDef readpath  fill:#eef2fb,stroke:#3a5fa8;
  classDef store     fill:#fff6e0,stroke:#a07a2a;
  class OC,OPS writepath;
  class BFF,EC readpath;
  class PG,BUNDLES store;
```

**Explanation.** Five Compose services, two surfaces.
The Operator Console talks only to the Operations API;
the Operations API is the only process that writes to
Postgres or to host `./bundles/`. The B5 BFF reads the
**same host directory** the exporter writes to, but its
mount is **read-only** so B5 cannot mutate evidence.
There is **no direct B5 → Postgres connection** and **no
B5 → Operations-API write connection**. The writable
bundle mount on `operations_api` was added in the M8.0
packaging gate (commit `98150e4`); it does not change
business logic. Source-of-truth: `docker-compose.yml`,
[`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md) §6.

---

## 3. Diagram 2 — Write-path topology

```mermaid
flowchart LR
  OP["Operator"] --> OC["Operator Console<br/>frontend_ops"]
  OC -->|"POST /ops/* with X-Demo-User-Email"| OPS["Operations API<br/>backend_ops"]
  OPS -->|"INSERT business row"| PG[("Postgres")]
  OPS -->|"INSERT one append-only row"| AUDIT[("audit_logs")]
  OPS -->|"INSERT pointer row<br/>only on export"| EE[("evidence_exports")]
  OPS -->|"deterministic write<br/>only on export"| BUNDLE[("Bundle directory")]

  B5["B5 surface<br/>backend / frontend"]:::outside
  B5 -. "no write path<br/>GET-only" .-> OPS

  classDef outside fill:#f6f6f6,stroke:#999,stroke-dasharray:4 2;
  classDef writepath fill:#eef9ee,stroke:#3a8a3a;
  class OC,OPS writepath;
```

**Explanation.** `backend_ops/` is the **only business
write path**. The `/ops` surface offers exactly **22
path-method entries — 12 GET and 10 POST**, with **no
`PUT` / `PATCH` / `DELETE`** anywhere. Every write attaches
the `X-Demo-User-Email` demo identity header (ADR-005
posture). Per request, the API writes the business row,
the matching append-only `audit_logs` row, and — only on
the export route — one `evidence_exports` pointer row
plus one deterministic bundle directory under the
configured export root. The dashed arrow from the B5
surface is **forbidden**; B5 is GET-only and lives outside
the write path. Source-of-truth: §5 of
[`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md), §7 write path
design.

---

## 4. Diagram 3 — Read-path topology

```mermaid
flowchart LR
  subgraph A["A. Operator read path"]
    direction LR
    OP["Operator"] --> OC["Operator Console"]
    OC -->|"GET /ops/*"| OPS["Operations API"]
    OPS -->|"SELECT"| PG[("Postgres")]
  end

  subgraph B["B. Evidence read path"]
    direction LR
    REV["Reviewer"] --> EC["B5 Evidence Console"]
    EC -->|"GET /bundles*"| BFF["B5 BFF"]
    BFF -->|"read JSON files"| BUNDLE[("Host ./bundles/")]
  end

  PG -. "no B5 connection" .- BFF
  OC -. "no direct bundle read" .- BUNDLE

  classDef readpath fill:#eef2fb,stroke:#3a5fa8;
  class OC,OPS,EC,BFF readpath;
```

**Explanation.** Two **independent** read paths. Operators
read live operational state through the Operations API
against Postgres; reviewers read evidence-as-frozen
through the B5 BFF against the host bundle directory.
**B5 does not query Postgres** and **does not call
`backend_ops`**. The Operator Console **does not read
bundle artifacts directly** — its only data source is the
Operations API. The two dashed arrows are intentional
forbidden edges, drawn here only to make the boundary
visible. Source-of-truth: [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md)
§8 read path design.

---

## 5. Diagram 4 — Stockout lifecycle sequence

```mermaid
sequenceDiagram
  autonumber
  participant Op as Operator
  participant OC as Operator Console
  participant OPS as Operations API
  participant PG as Postgres
  participant FS as Host ./bundles/
  participant Rev as Reviewer
  participant B5 as B5 Evidence Console

  Op->>OC: pick stockout candidate
  OC->>OPS: POST /ops/networks/{id}/stockout-incidents
  OPS->>PG: INSERT incident + event + audit row
  Op->>OC: open incident detail
  OC->>OPS: POST /ops/incidents/{id}/run-recommendation
  OPS->>PG: INSERT recommendation (GovernanceTruth) + policy decision + audit
  alt policy route = HUMAN_REQUIRED
    Op->>OC: sign decision (approve / override)
    OC->>OPS: POST /ops/incidents/{id}/human-decision
    OPS->>PG: INSERT human_decisions + audit (GovernanceTruth unchanged)
  end
  Op->>OC: execute simulated action
  OC->>OPS: POST /ops/incidents/{id}/execute-action
  OPS->>PG: INSERT action_attempts + audit
  Op->>OC: record observed outcome
  OC->>OPS: POST /ops/incidents/{id}/record-outcome
  OPS->>PG: INSERT observed_outcomes + audit (ObservedOutcome, not OracleTruth)
  Op->>OC: resolve / close incident
  OC->>OPS: POST /ops/incidents/{id}/status-transition
  OPS->>PG: UPDATE incident.status + audit (M5.6 lifecycle guard)
  Op->>OC: export evidence bundle
  OC->>OPS: POST /ops/incidents/{id}/export-bundle
  OPS->>PG: INSERT evidence_exports + audit (evidence.exported)
  OPS->>FS: write deterministic bundle directory
  Rev->>B5: open Evidence Console
  B5->>FS: GET /bundles* (read-only)
  B5-->>Rev: catalog + detail (read-only)
```

**Explanation.** The 11 numbered steps line up with the
M7.8 runbook walkthrough. A few invariants the diagram
encodes:

- **`GovernanceTruth` is produced at recommendation time**
  (step 5) and is **not rewritten** by a later human
  override — the override adds a separate signed decision
  row (step 7) but leaves the original recommendation
  intact.
- **Evidence export only happens after `RESOLVED` /
  `CLOSED`** — the M7.2a collector rejects other
  statuses with the closed reason code
  `INCIDENT_STATUS_NOT_EXPORTABLE`, and the panel disables
  the submit button until the lifecycle reaches step 11.
- **`ObservedOutcome` is operational evidence** — the
  recorded outcome is what actually happened in the demo
  simulator; it is never auto-promoted to `OracleTruth`.
- **B5 review (final two steps) is read-only** — the
  Evidence Console never writes back to Postgres or the
  bundle directory.

Source-of-truth: [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md)
§7 (write path), §10 (truth model),
[`M7_8_DEMO_RUNBOOK.md`](M7_8_DEMO_RUNBOOK.md) (concrete
runbook).

---

## 6. Diagram 5 — Truth / decision / evidence record map

```mermaid
flowchart LR
  L1[("OracleTruth<br/>L1 research core<br/>data/cases")]:::frozen
  GT["GovernanceTruth"]:::truth
  PD["PolicyDecision"]:::decision
  HSD["HumanSignedDecision"]:::decision
  ED["EffectiveDecision"]:::decision
  AA["ActionAttempt"]:::evidence
  OO["ObservedOutcome"]:::evidence
  AL[("AuditLog<br/>append-only")]:::audit
  EE[("EvidenceExport<br/>pointer row")]:::audit
  B[("Bundle<br/>derived package")]:::audit
  B5["B5 review<br/>read-only"]:::readonly

  GT --> PD
  PD --> HSD
  HSD --> ED
  PD --> ED
  ED --> AA
  AA --> OO
  GT --> AL
  PD --> AL
  HSD --> AL
  AA --> AL
  OO --> AL
  AL --> EE
  EE --> B
  B --> B5

  HSD -. "does not rewrite" .- GT
  OO -. "does not promote" .- L1
  EE -. "is not a replacement for" .- AL
  B  -. "is not a replacement for" .- AL

  classDef truth     fill:#fff6e0,stroke:#a07a2a;
  classDef decision  fill:#eef2fb,stroke:#3a5fa8;
  classDef evidence  fill:#eef9ee,stroke:#3a8a3a;
  classDef audit     fill:#f6f0fa,stroke:#7a3a8a;
  classDef readonly  fill:#f6f6f6,stroke:#666;
  classDef frozen    fill:#eee,stroke:#999,stroke-dasharray:4 2;
```

**Legend.** Solid arrows are **allowed** data flow.
Dashed arrows labelled `does not rewrite`, `does not
promote`, or `is not a replacement for` are
**forbidden** relationships drawn deliberately to make
the boundary visible.

**Explanation.** The product carries seven distinct
record types (`GovernanceTruth`, `PolicyDecision`,
`HumanSignedDecision`, `EffectiveDecision`,
`ActionAttempt`, `ObservedOutcome`, `AuditLog`) plus the
two evidence-package artifacts (`EvidenceExport`,
`Bundle`). They are **not** collapsed into each other:

- `HumanSignedDecision` (and any override) **does not
  rewrite** `GovernanceTruth`.
- `ObservedOutcome` **does not auto-promote** to
  `OracleTruth`. The L1 box is dashed because it is a
  reference dataset — frozen, never written by the
  product runtime.
- `EvidenceExport` is a **pointer row**, not an audit
  log replacement. The bundle is a **derived package**,
  not a Postgres replacement. Postgres remains the
  operations store; the bundle is regeneratable from
  Postgres + the deterministic exporter.

Source-of-truth: [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md)
§10 truth/decision/evidence model;
[`PRODUCTIZATION_BOUNDARY.md`](PRODUCTIZATION_BOUNDARY.md)
§2.5 / §2.7;
[Productization RFC v0.1](../Supply_Chain_AI_Control_Tower_Productization_RFC_v0_1.md)
§6.

---

## 7. Diagram 6 — Boundary map: Path P, B5, L1, Path B/C

```mermaid
flowchart LR
  subgraph P["Path P (production event path)"]
    direction LR
    FOPS["frontend_ops"]
    BOPS["backend_ops"]
    PG[("Postgres")]
    EXP["Evidence exporter"]
    FOPS --> BOPS
    BOPS --> PG
    BOPS --> EXP
  end

  subgraph EV["B5 evidence surface"]
    direction LR
    BBE["backend"]
    FE["frontend"]
    BBE --> FE
  end

  subgraph L1G["L1 research core (frozen reference)"]
    direction LR
    DC[("data/cases")]
    EV1["evaluation.py"]
    ACM["action_code_mapper.py"]
  end

  subgraph BC["Path B/C research runtime (reference only in v0.1)"]
    direction LR
    SRC["src/ session, event loop, overlays"]
  end

  BUN[("Host ./bundles/")]
  EXP -->|"allowed: write"| BUN
  BUN -->|"allowed: read-only mount"| BBE

  EV ==>|"forbidden: B5 → operations write"| BOPS
  EV  -.- BOPS
  P  ==>|"forbidden: Path P runtime → L1 core"| L1G
  P   -.- L1G
  P  ==>|"forbidden: ObservedOutcome → OracleTruth"| L1G

  classDef writepath fill:#eef9ee,stroke:#3a8a3a;
  classDef readpath  fill:#eef2fb,stroke:#3a5fa8;
  classDef frozen    fill:#eee,stroke:#999,stroke-dasharray:4 2;
  classDef refonly   fill:#f6f6f6,stroke:#666,stroke-dasharray:4 2;
  class FOPS,BOPS,EXP writepath;
  class BBE,FE readpath;
  class DC,EV1,ACM frozen;
  class SRC refonly;
```

**Legend.** Solid arrows are allowed data flow. Thick
labelled arrows annotated `forbidden:` are **not** real
edges — they are drawn so a reader can immediately see
what the boundary enforces.

**Explanation.**

- **Allowed** — Path P writes the bundle; B5 reads the
  bundle through its read-only mount. The two surfaces
  meet **only** through the frozen file artifact.
- **Forbidden** — B5 has no write path into
  `backend_ops`; Path P runtime never imports the L1
  research core; `ObservedOutcome` is never promoted to
  `OracleTruth`.
- **Reference-only** — Path B / Path C research runtime
  under `src/` is documented for context but is **not**
  wired into the Path P runtime in v0.1; `backend_ops`
  does not import `src/` (AST-checked by
  `backend_ops/tests/test_runtime_boundary.py`).

Source-of-truth:
[`PRODUCTIZATION_BOUNDARY.md`](PRODUCTIZATION_BOUNDARY.md)
§2.4 / §2.7,
[`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md) §15 boundary
enforcement and tests.

---

## 8. Diagram 7 — M8 documentation map

```mermaid
flowchart LR
  README["README_PRODUCT.md<br/>landed (M8.1)"]
  EXPLAIN["PRODUCT_EXPLAINER.md<br/>landed (M8.1)"]
  DESIGN["SYSTEM_DESIGN.md<br/>landed (M8.2)"]
  ARCH["ARCHITECTURE_DIAGRAMS.md<br/>this slice (M8.3)"]
  RUN["M7_8_DEMO_RUNBOOK.md<br/>landed (M7.8)"]
  DEMO["DEMO_SCRIPT.md<br/>planned (M8.4)"]:::planned
  LRUN["LOCAL_RUNBOOK.md<br/>planned (M8.5)"]:::planned
  SHOTS["screenshots/<br/>planned (M8.6)"]:::planned
  SAFE["SAFE_CLAIMS.md<br/>planned (M8.7)"]:::planned

  README --> EXPLAIN
  README --> DESIGN
  EXPLAIN --> DESIGN
  DESIGN --> ARCH
  README --> RUN
  ARCH --> SHOTS
  README --> DEMO
  DESIGN --> LRUN
  README --> SAFE

  classDef planned fill:#fff6e0,stroke:#a07a2a,stroke-dasharray:4 2;
```

**Explanation.** The M8 docs package is layered for
different audiences:

- `README_PRODUCT.md` — single product entry point;
  every other doc is reachable from it.
- `PRODUCT_EXPLAINER.md` — multi-audience explainer
  (operator / reviewer / engineer).
- `SYSTEM_DESIGN.md` — engineering design of record.
- **`ARCHITECTURE_DIAGRAMS.md` (this file)** — the
  visual companion; canonical source for the diagrams.
- `M7_8_DEMO_RUNBOOK.md` — the current operator
  walkthrough, kept authoritative for the technical demo
  flow.
- **Planned (M8.4 – M8.7)** — `DEMO_SCRIPT.md` (5–10
  minute presenter script, planned **M8.4**),
  `LOCAL_RUNBOOK.md` (consumer-friendly local runbook,
  planned **M8.5**), `screenshots/` (image assets
  exported from a real local run, planned **M8.6**), and
  `SAFE_CLAIMS.md` (what the demo is and is not, planned
  **M8.7**). These are **not** delivered by this slice.

---

## 9. Notes for future image exports

- **Mermaid is canonical in M8.3.** The seven diagrams
  above are the architectural source of truth for the
  M8 package; any future image export must derive from
  them.
- **PNG / SVG export and screenshots are deferred to
  M8.6.** This slice does **not** create image files —
  no `.png`, `.svg`, `.jpg`, `.webp`, or other binary
  asset is added to the repo here.
- **If images are exported later, they must preserve
  the same labels and the same allowed / forbidden
  relationships.** In particular: `Operator Console`,
  `Operations API`, `Postgres`, `Bundle`, `B5 BFF`,
  `B5 Evidence Console`, `L1 research core`,
  `Path B/C research runtime`, `GovernanceTruth`,
  `ObservedOutcome`, `OracleTruth`, and `EvidenceExport`
  must keep the same names, and the dashed
  forbidden-relationship arrows
  (`does not rewrite`, `does not promote`,
  `is not a replacement for`, `forbidden:` boundary
  edges) must remain visible.
- **Do not edit a rendered image without
  re-deriving** the Mermaid source first; the Markdown
  is the editable canonical view.

---

*Last verified at slice landing: `/ops` surface = 22
entries (GET 12 / POST 10), no `PUT` / `PATCH` /
`DELETE`; Alembic head = `0013_evidence_exports`; B5
GET-only route-scan green.*
