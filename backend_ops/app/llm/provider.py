"""M3.10b no-op LLM provider seam.

Pure-Python interface only. The `LLMProvider` Protocol describes the
shape any future provider implementation must honor; the
`NullLLMProvider` is the default no-op binding that always returns
`call_status="SKIPPED"`.

This module deliberately:

- imports nothing beyond the standard library and the standard-library
  typing helpers (`dataclasses`, `typing`);
- does **no** network IO, file IO, env-var read, DB call, service
  call, or repository call;
- does **no** clock / random / uuid call (deterministic by design);
- imports **no** provider SDK (`openai` / `anthropic` /
  `google.genai` / `cohere` / `mistralai` / `azure`);
- carries **no** prompt text, prompt template, rendered prompt,
  system prompt, user prompt, LLM response, completion text, or
  raw request/response JSON;
- carries **no** API key, API secret, credential, auth token, or
  provider config field.

The seam is a placeholder. Wiring into `run_stockout_recommendation`
is a future-slice decision and not in M3.10b's scope.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

LLMCallStatus = Literal["SKIPPED"]
"""Closed vocabulary for M3.10b only.

The `llm_call_logs.call_status` DB CHECK from M3.10a permits
`RECORDED` / `FAILED` / `SKIPPED`; the no-op seam ships with the
narrowest possible Literal so any caller that tries to construct a
result with a status the seam cannot honestly produce fails at the
type layer. A future provider implementation may broaden this
Literal as part of its own slice.
"""


@dataclass(frozen=True)
class LLMProviderRequest:
    """Inputs to an LLM provider call.

    Carries **only** routing identifiers — `prompt_version_id`
    (FK target on the M3.9a / M3.10a schema), `target_agent`
    (matches the M3.9b registry), `model` (provider model id), and
    a small `metadata` dict for non-secret hints. The body of the
    prompt is intentionally NOT a field; the provider implementation
    (when one ships) renders the prompt from source code, not from
    a DB-shaped struct.
    """

    prompt_version_id: str
    target_agent: str
    model: str = "noop"
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class LLMProviderResult:
    """Output of an LLM provider call.

    Mirror of the `llm_call_logs` metadata columns from M3.10a
    plus a small `provider_name` / `notes` pair so a future audit
    can distinguish providers without joining tables. **No** prompt
    body and **no** response text — see the module docstring.
    """

    call_status: LLMCallStatus
    model: str
    prompt_version_id: str
    token_estimate: int | None = None
    latency_ms: int | None = None
    provider_name: str = "null"
    notes: str = "LLM provider skipped; rules-first mode active."


class LLMProvider(Protocol):
    """Provider interface contract.

    A future real provider lives in its own module under
    `backend_ops/app/llm/`, reads its API key from the deployment
    secret store at startup (never from the DB), and returns an
    `LLMProviderResult` with `call_status` either `RECORDED` or
    `FAILED` (Literal would be broadened in that slice). The
    contract here is the minimum shape required to make the seam
    swappable.
    """

    def call(
        self, request: LLMProviderRequest
    ) -> LLMProviderResult: ...


class NullLLMProvider:
    """Deterministic no-op provider.

    Always returns `call_status="SKIPPED"`. The same
    `LLMProviderRequest` always produces a byte-identical
    `LLMProviderResult`. The provider does no IO, no clock read,
    and is safe to call from any pure context — though M3.10b does
    NOT call it from the recommendation service.
    """

    provider_name: str = "null"

    def call(
        self, request: LLMProviderRequest
    ) -> LLMProviderResult:
        return LLMProviderResult(
            call_status="SKIPPED",
            model=request.model,
            prompt_version_id=request.prompt_version_id,
            token_estimate=None,
            latency_ms=None,
            provider_name=self.provider_name,
        )


__all__ = [
    "LLMCallStatus",
    "LLMProviderRequest",
    "LLMProviderResult",
    "LLMProvider",
    "NullLLMProvider",
]
