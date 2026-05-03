"""Pure recommendation kernels for the Operations API.

Kernels are deterministic, side-effect-free functions that consume a
typed input struct and return a typed draft. They MUST NOT:

- open files;
- read environment variables;
- use a SQLAlchemy `Session` or any DB connection;
- import SQLAlchemy models, repositories, services, or API modules;
- write audit logs;
- call an LLM provider;
- import Path B / Path C runtime (`src/event_loop_c.py`,
  `src/session/*`, `src/agent_memory/*`, `src/adaptive/*`,
  `src/correlator/*`, `src/replan/*`);
- import the L1 research core (`data/cases/`, `evaluation.py`,
  `src/evaluation.py`, `action_code_mapper.py`,
  `src/action_code_mapper.py`);
- use `datetime.now`, `datetime.utcnow`, `time.time`, `uuid`,
  `random`, or any network call.

The same input must always produce the same output (modulo stable
Python iteration order). Locked by
`backend_ops/tests/test_stockout_rules_kernel_m3.py` for the M3.4
stockout kernel; future kernels must add their own equivalent
invariants.
"""
