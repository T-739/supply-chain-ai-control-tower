"""Closed vocabulary constants for the M3 prompt version registry.

Plain-Python constants, no Pydantic / SQLAlchemy dependency. Imported
by the M3.9b repository, seed, service, and tests so the same
identifiers are reusable without pulling unrelated modules in.

Per `M3_9_PROMPT_VERSION_FIELD_MAPPING.md` §5 / RFC §13.3 the
registry stores prompt-version *metadata* only — never prompt text,
prompt templates, system prompts, API keys, or any other
secret-bearing field. Constants here mirror that posture: identifiers
and closed vocabularies, nothing else.
"""

from __future__ import annotations

from typing import Final

# --- Default stockout recommender prompt version (M3.9b seed) -------------
#
# Single deterministic registry entry that the M3.6a service will
# bind every new stockout recommendation to. Picked so the seed is
# stable across reruns and the M3.6 audit `after_json` (per the M3.7
# contract) can reference a specific known id.

STOCKOUT_RECOMMENDER_TARGET_AGENT: Final = "stockout_recommender"
STOCKOUT_RECOMMENDER_PROMPT_ID: Final = "stockout_recommender"
STOCKOUT_RECOMMENDER_PROMPT_VERSION: Final = "1.0"
STOCKOUT_RECOMMENDER_PROMPT_VERSION_ID: Final = (
    "pv_stockout_recommender_1_0"
)
STOCKOUT_RECOMMENDER_CHANGE_NOTE: Final = (
    "Initial rules-first stockout recommendation prompt registry entry."
)

# --- Closed regression-status vocabulary ---------------------------------
#
# Mirrors the `REGRESSION_STATUSES` tuple on the M3.9a model and the
# `ck_prompt_versions_regression_status` DB CHECK from
# `0007_prompt_versions.py`.

PROMPT_REGRESSION_PASSING: Final = "PASSING"
PROMPT_REGRESSION_FAILING: Final = "FAILING"
PROMPT_REGRESSION_UNKNOWN: Final = "UNKNOWN"

PROMPT_REGRESSION_STATUSES: Final[tuple[str, ...]] = (
    PROMPT_REGRESSION_PASSING,
    PROMPT_REGRESSION_FAILING,
    PROMPT_REGRESSION_UNKNOWN,
)
