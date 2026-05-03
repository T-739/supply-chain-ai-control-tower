# M3 Closeout Addendum — M3.10b No-op LLM Provider Seam

**Slice:** M3.10b — No-op LLM provider seam (interface only).
**Status:** Addendum to [M3_CLOSEOUT_AUDIT.md](M3_CLOSEOUT_AUDIT.md);
no audit verdict changes.
**Date:** 2026-05-03.
**Companion documents:**
[M3_TRUTH_RECOMMENDATION_CONTRACT.md](M3_TRUTH_RECOMMENDATION_CONTRACT.md),
[M3_10_LLM_CALL_LOG_FIELD_MAPPING.md](M3_10_LLM_CALL_LOG_FIELD_MAPPING.md),
[M3_CLOSEOUT_AUDIT.md](M3_CLOSEOUT_AUDIT.md),
[ADR/ADR-006-recommendation-strategy.md](ADR/ADR-006-recommendation-strategy.md).

---

## 1. What this addendum covers

M3.10b is a small follow-up identified by the M3 closeout audit
(§15 follow-up #6, "optional M3.10b no-op LLM seam"). It adds a
pure-Python interface point so the codebase has a swappable seam
for any future LLM usage, without paying the SDK / secret /
provider-config cost until a real provider lands.

The addendum is intentionally tiny:

- A new package `backend_ops/app/llm/` containing `provider.py`.
- A new test file `backend_ops/tests/test_noop_llm_provider_m3.py`.
- This document.

No other code changes. The M3 closeout audit's findings stand
unchanged.

---

## 2. Explicit non-changes

M3.10b does **not**:

- import any provider SDK (`openai`, `anthropic`, `google.genai`,
  `cohere`, `mistralai`, `azure`, ...);
- read any API key, API secret, credential, auth token, or
  provider config;
- make any real LLM call, network IO, file IO, env-var read,
  database call, or system clock read;
- store prompt text, prompt template, rendered prompt, system
  prompt, user prompt, LLM response, completion text, or raw
  request / response JSON;
- modify the recommendation runtime — `run_stockout_recommendation`
  is unchanged;
- write any `llm_call_logs` row — runtime continues to leave the
  table empty in v0.1 demo flows;
- bind `recommendations.llm_call_log_id` — every fresh
  recommendation still inserts the column as `NULL` (the M3.10a
  posture);
- expose the seam in any HTTP route — the 9-route M3.6b surface is
  unchanged;
- create or alter any DB migration — Alembic head stays
  `0008_llm_call_logs`.

These non-changes are locked by the M3.10b test module's parametrized
boundary scans plus the runtime non-wiring tests (one of them runs
the real M3.6a service against a stub session and asserts the new
recommendation's `llm_call_log_id` is `None`).

---

## 3. What the seam ships

`backend_ops/app/llm/provider.py` defines:

| Symbol | Kind | Purpose |
|---|---|---|
| `LLMCallStatus` | `Literal["SKIPPED"]` | Closed-vocabulary status the no-op seam may return. A future real provider will broaden this to also include `RECORDED` / `FAILED` (matching the `llm_call_logs.call_status` CHECK from M3.10a). |
| `LLMProviderRequest` | frozen dataclass | Routing inputs only: `prompt_version_id`, `target_agent`, `model="noop"`, `metadata: dict[str, Any]` (default factory). **No** prompt body field. |
| `LLMProviderResult` | frozen dataclass | Mirror of the M3.10a `llm_call_logs` metadata columns plus `provider_name="null"` and a fixed `notes` string. **No** response text field. |
| `LLMProvider` | `Protocol` | Single method `call(request) -> LLMProviderResult`. |
| `NullLLMProvider` | concrete class | Always returns `call_status="SKIPPED"`, deterministic per request. No IO. |

The seam imports only `dataclasses` and `typing` from the standard
library. Locked by `test_llm_pkg_imports_only_stdlib_helpers`.

---

## 4. Posture vs. the M3 contracts

- **ADR-006 unchanged.** Rules-first remains the M3 default. A
  caller that wants LLM behavior would have to (a) implement a real
  `LLMProvider`, (b) update the M3.7 evidence-ref contract's
  forbidden-keys list before any prompt / response field is stored,
  (c) wire it into a future-slice service, (d) write `llm_call_logs`
  rows, (e) bind `recommendations.llm_call_log_id`, and (f) likely
  update the M3.7 audit `after_json` shape. None of these happen in
  M3.10b.
- **M3.7 evidence-ref contract honored.** No prompt body, no
  response text, no chain-of-thought, no LLM-shaped key in any
  payload.
- **M3.9b prompt-version binding unchanged.** Recommendations still
  bind `prompt_version_id` to the seeded
  `pv_stockout_recommender_1_0` row.
- **M3.10a `llm_call_logs` placeholder unchanged.** The table
  exists per M3.10a but stays unwritten by runtime. The targeted
  M3.10a live test that probes the table via raw SQL is the only
  place anywhere that has ever inserted a row.

---

## 5. Test results

### 5.1 Static

- `python3 -m pytest backend_ops/tests/test_noop_llm_provider_m3.py -q`
  → **38 passed**.
- `python3 -m pytest backend_ops/tests -q` → all green; `backend_ops`
  test count grows from 1200 (M3 closeout) to 1246.
- `python3 -m pytest backend/tests/test_route_scan_get_only.py -q`
  → 2 passed.

### 5.2 Live DB

- `OPS_RUN_LIVE_DB_TESTS=1 OPS_DATABASE_URL=...` →
  16 passed (unchanged from the M3 closeout audit).

### 5.3 Alembic head

- `alembic -c backend_ops/alembic.ini heads` → `0008_llm_call_logs`
  (unchanged).

---

## 6. Roadmap satisfaction

The Roadmap §6 M3 table marks **M3.7 "Optional LLM provider seam"**
as "interface only, no key required; rules default; LLM absent
fallback". M3.10b satisfies that requirement explicitly:

- Interface only — `LLMProvider` Protocol + `NullLLMProvider`
  default.
- No key required — the seam reads no env var and accepts no key
  argument.
- Rules default — the recommendation service does not call the
  seam; rules-first is the only path.
- LLM absent fallback — `NullLLMProvider` returns `SKIPPED` with
  the explicit note `"LLM provider skipped; rules-first mode
  active."`.

Adding a real provider would be a future-slice's call (and would
require an explicit human sign-off given the secret / contract
implications listed in §2).

---

## 7. Follow-ups (unchanged from M3 closeout audit)

This addendum does not change the M3 closeout audit's follow-up
list. The remaining items before M4 are:

1. Wire demo identity into the three remaining M2 write routes
   (M2 carry-over risk M-1).
2. DB-level append-only triggers on `human_decisions`,
   `prompt_versions`, `llm_call_logs` (audit risks M-2, M-3).
3. Closed CHECK on `policy_decisions.reason_code` (audit risk L-1).
4. Decide whether `audit_logs.after_json` should surface
   `prompt_version_id` and (post-M3.10b) `llm_call_log_id`; would
   require an M3.7 contract update in the same PR.
5. Add a dedicated recommendation read route per the M3.1a contract
   §7 (M4 owns the slot).

The "optional M3.10b no-op LLM seam" item is **closed by this
addendum**.

---

*Addendum generated 2026-05-03. The M3 closeout audit's verdict —
M3 complete, ready for M4 — stands unchanged.*
