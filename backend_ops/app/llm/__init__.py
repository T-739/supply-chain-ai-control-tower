"""LLM provider seam package.

Pure-Python interface point for any future LLM usage. M3.10b ships
only the seam — no provider SDK, no API keys, no real LLM call. The
default `NullLLMProvider` always returns `call_status="SKIPPED"`,
matching the `llm_call_logs.call_status` closed vocabulary from
M3.10a.

Per ADR-006 the M3 product runtime is rules-first; this package is
**not** wired into `run_stockout_recommendation` and the M3.6/M3.9b
service does not write to `llm_call_logs`. Wiring is a future
slice's decision and would require:

- updating the M3.7 evidence-ref contract's forbidden-keys list
  before adding LLM-shaped fields to `audit_logs.after_json`;
- documenting any provider-side prompt / response handling in a
  fresh ADR (hashes only — never raw text);
- reading API keys from a deployment-time secret store (env vars,
  Kubernetes secrets, Vault), never from the DB.
"""
