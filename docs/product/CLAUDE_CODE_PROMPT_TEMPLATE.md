# Claude Code Prompt Template

**Slice:** M0.6 — Claude Code Prompt Template
**Status:** Required format for every productization coding slice from M1
onward.

Every coding slice is a **single Claude Code session** that produces one
slice-sized PR. The session prompt MUST follow the structure below. Do not
use a chat-style free-form prompt for code work; the boundary docs only
protect the project if every slice is briefed the same way.

---

## How to use this template

1. Copy the template in §2 into the slice prompt.
2. Fill every section. Do not delete sections; if a section truly does not
   apply, say `N/A` and briefly say why.
3. Cite this file, `PRODUCTIZATION_BOUNDARY.md`, and `FILE_OWNERSHIP_MAP.md`
   under "Source of truth".
4. Keep slices small. One milestone slice from the Roadmap = one prompt =
   one PR.

---

## 1. Required sections

| Section | Purpose |
|---|---|
| Context | One paragraph: what this slice is and which milestone it belongs to. |
| Source of truth | Pointers to RFC, Roadmap, boundary docs, ADRs. |
| Slice ID | Roadmap slice identifier, e.g. `M2.7 Human decision endpoint`. |
| Task | What to build, in concrete terms. |
| Files to read first | Paths Claude must read before writing anything. |
| Allowed files / directories to modify | Exhaustive list. Anything not listed is off-limits. |
| Forbidden files / directories | Paths that this slice MUST NOT touch. |
| Required implementation details | Field names, response shapes, error semantics, audit behavior, prompt-versioning behavior — anything pinned by the RFC. |
| Tests to run | The pytest / vitest commands that must pass before the slice is considered done. |
| Acceptance criteria | The pass conditions. Bullet list, falsifiable. |
| Stop conditions | When to halt and ask the human instead of pressing on. |
| Final response format | What Claude returns at the end of the slice. |

---

## 2. The template (copy from here)

```markdown
### Context

Slice {SLICE_ID} of the Supply Chain AI Control Tower productization. This
slice belongs to {MILESTONE} ({MILESTONE_GOAL_ONE_LINER}). The workspace is
`supply-chain-ai-control-tower`, copied from the final course baseline
`supply-chain-twin-D3_pathc`. The B5 evidence stack already exists and must
remain read-only.

### Source of truth

- RFC (product spec):
  `docs/Supply_Chain_AI_Control_Tower_Productization_RFC_v0_1.md`
- Roadmap (execution plan): `docs/PRODUCTIZATION_ROADMAP_v1_1.md`
- Boundary: `docs/product/PRODUCTIZATION_BOUNDARY.md`
- File ownership: `docs/product/FILE_OWNERSHIP_MAP.md`
- Recon report: `docs/product/CODE_RECON_REPORT.md`
- Relevant ADR(s): {ADR_LIST or N/A}
- Path C boundaries (research-core protection): `PATH_C_BOUNDARY.md`,
  `PATH_C_SCHEMA_REGISTRY.md`

Conflict rule: For WHAT to build (fields, API, truth semantics, invariants),
RFC wins. For HOW and WHEN (slice order, PR size, test cadence), Roadmap
wins. If the two cannot be reconciled, STOP and surface the conflict.

### Slice ID

{e.g. M2.7 — Human decision endpoint (`POST /ops/incidents/{id}/human-decision`)}

### Task

{One paragraph stating what the slice must produce. Example: "Add a
write-enabled endpoint that records a `HumanSignedDecision` for an incident,
appends an `audit_logs` entry, and returns the persisted decision. The
decision type is one of APPROVE / REJECT / OVERRIDE / REQUEST_MORE_INFO;
REJECT and OVERRIDE require a non-empty rationale."}

### Files to read first

- {paths Claude must read before writing anything}
- {include the relevant RFC sections by line number when possible}
- {include any sibling endpoint already implemented for stylistic reference}

### Allowed files / directories to modify

- {explicit, exhaustive list — e.g. `backend_ops/app/routes/human_decision.py`,
  `backend_ops/app/services/human_decision.py`,
  `backend_ops/app/schemas/human_decision.py`,
  `backend_ops/tests/test_human_decision.py`}

### Forbidden files / directories

- `backend/**` (B5 BFF, GET-only)
- `frontend/**` (B5 Evidence Console)
- `bundles/**` (existing showcase bundles)
- `tools/bundler/**`
- `data/cases/**`
- `evaluation.py`, `action_code_mapper.py` (root and `src/`)
- `src/event_loop_c.py`, `src/session/**`, `src/agent_memory/**`,
  `src/adaptive/**`, `src/correlator/**`, `src/replan/**`
- `scripts/**`, `tests/**`, `legacy_v2/**`, `app.py`
- Any path not explicitly listed under "Allowed files / directories to
  modify".

### Required implementation details

- {Field names matched to RFC §X.Y. Include the field map.}
- {Audit behavior — every write appends an `audit_logs` row with
  `{actor_user_id, actor_role, action_type, target_table, target_id,
  before_state, after_state, signed_at}`.}
- {Authentication: read `X-Demo-User-Email` header, look up seeded user;
  reject with 401 if header missing or user unknown. No password handling.}
- {Validation: REJECT and OVERRIDE must include a non-empty `rationale`.}
- {Idempotency / immutability: prior decisions on the same incident remain
  immutable; appending a new decision creates a new row, never an UPDATE.}
- {Prompt versioning (when the slice involves a prompt): record `prompt_id`,
  `prompt_version`, `target_agent`, `created_at`, `change_note`,
  `regression_status`.}

### Tests to run

- `pytest backend_ops/tests/ -x`
- `pytest backend/tests/test_route_scan_get_only.py` (must still pass)
- {Any other suite the slice's acceptance depends on, e.g.
  `pytest tests/ -k product_invariant`.}

### Acceptance criteria

- {Falsifiable bullet list. Examples:}
- New endpoint returns 201 + persisted record on the happy path.
- REJECT / OVERRIDE without rationale returns 422.
- Each successful write appends exactly one `audit_logs` row.
- `backend/tests/test_route_scan_get_only.py` still passes.
- No file under any "Forbidden" path was modified.
- No new POST / PUT / PATCH / DELETE route exists on the B5 backend.
- `git diff --stat` shows changes only under "Allowed files / directories to
  modify".

### Stop conditions

Halt and ask the human instead of pressing on if any of these happen:

- The task as written would require modifying a forbidden file.
- The RFC and the Roadmap appear to contradict each other on this slice.
- An RFC field name or invariant is ambiguous and the slice cannot proceed
  without inventing a meaning.
- The B5 GET-only test would fail.
- The slice would need to write to `data/cases/`, `evaluation.py`, or
  `action_code_mapper.py`.
- The slice would need to treat `ObservedOutcome` as `OracleTruth`, or
  auto-promote production data into the benchmark.
- The slice would need to add a UI / API / DB path that updates or deletes
  an `audit_logs` row.
- A required dependency is missing and adding it would expand the slice's
  scope beyond the Roadmap entry.

### Final response format

At the end of the session, return a single message containing:

1. The list of files created or modified.
2. The output of `git diff --stat`.
3. The pytest / vitest commands run and their final summary lines (pass/fail
   counts).
4. A short "Acceptance criteria" checklist with each item ticked or marked
   as not met (with reason).
5. Any deviations from this prompt, with explanation.

Do not push, do not tag, do not open a PR unless the prompt explicitly says
so.
```

---

## 3. Standing rules every future Claude Code session must obey

These rules are not slice-specific. They apply to **every** prompt produced
from this template and override any contrary inference from the slice text.

1. **If you would need to modify a forbidden file, stop and explain.** Do
   not relocate the change to a different directory to dodge the rule. Do
   not add an indirection that effectively edits the forbidden file at run
   time.
2. **If RFC and Roadmap conflict, RFC governs WHAT, Roadmap governs HOW and
   WHEN.** If they cannot be reconciled, stop and surface the conflict.
3. **Do not add `POST` / `PUT` / `PATCH` / `DELETE` routes to the existing
   B5 backend (`backend/`).** All write paths belong in `backend_ops/`.
4. **Do not write to the L1 research core**: `data/cases/`, `evaluation.py`,
   `action_code_mapper.py` (root or `src/`).
5. **Do not treat `ObservedOutcome` as `OracleTruth`.** Production runtime
   never auto-promotes outcomes into benchmark data.
6. **Every write path must eventually append an `audit_logs` entry.** No
   "we'll add audit later" shortcuts in product write slices.
7. **No update or delete on `audit_logs` rows**, ever — neither via UI, API,
   service, repository helper, raw SQL, nor migration. From M2.10 onward
   the database itself enforces this.
8. **`HUMAN_REQUIRED` cannot be bypassed.** Code paths that execute actions
   must verify policy routing before execution and must require a signed
   human decision when policy says so.
9. **LLMs propose; humans or the deterministic policy gate dispose.** No
   slice may add an LLM-direct execution path for business actions.
10. **Bundles are evidence packages, not the live store.** Do not write
    operations data into `bundles/` directly; production data flows through
    Postgres, and bundles are produced by the M7 evidence exporter.
11. **B5 stays read-only.** `backend/tests/test_route_scan_get_only.py` is
    the structural enforcement; keep it green.
12. **Stay within the slice.** Do not refactor adjacent code "while you're
    in there". Do not add features beyond the Roadmap entry. If you find a
    real defect outside the slice, note it for a follow-up slice; do not
    fix it inline.
