"""Structured-output LLM client.

Design goals a CTO cares about:
  * provider-agnostic behind a Protocol, so we can swap models without touching
    the pipeline;
  * structured output is *enforced* — we parse into `RawExtraction` and treat a
    schema-invalid response as a retryable failure;
  * every call is timed and retried with bounded exponential backoff;
  * a deterministic `MockLLMClient` lets tests and the eval harness run offline
    and reproducibly (no network, no flakiness, no spend).
"""
from __future__ import annotations

import json
import time
from typing import Protocol

import structlog
from pydantic import ValidationError
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from ..schema.raw import RawExtraction
from .prompts import SYSTEM_PROMPT, build_user_prompt

log = structlog.get_logger(__name__)


class ExtractionResponse:
    __slots__ = ("raw", "latency_ms", "model", "input_tokens", "output_tokens")

    def __init__(self, raw: RawExtraction, latency_ms: float, model: str,
                 input_tokens: int = 0, output_tokens: int = 0) -> None:
        self.raw = raw
        self.latency_ms = latency_ms
        self.model = model
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens


class TransientExtractionError(RuntimeError):
    """Raised on schema-invalid or empty output; triggers a retry."""


class LLMClient(Protocol):
    def extract(self, document_text: str, *, carrier_hint: str | None = None) -> ExtractionResponse:
        ...


def _parse_or_raise(payload: str) -> RawExtraction:
    try:
        data = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise TransientExtractionError(f"non-JSON model output: {exc}") from exc
    try:
        return RawExtraction.model_validate(data)
    except ValidationError as exc:
        # The model returned JSON but not the shape we require — retry with the
        # same prompt; empirically this recovers the large majority of failures.
        raise TransientExtractionError(f"output failed schema: {exc.error_count()} errors") from exc


class AnthropicClient:
    """Default production provider. Uses tool-forced JSON for reliable structure."""

    def __init__(self, model: str, api_key: str, max_tokens: int = 2048,
                 temperature: float = 0.0) -> None:
        import anthropic  # imported lazily so offline/mock usage needs no SDK creds

        self._client = anthropic.Anthropic(api_key=api_key)
        self._model = model
        self._max_tokens = max_tokens
        self._temperature = temperature
        self._tool = {
            "name": "emit_extraction",
            "description": "Return the located contract fields, verbatim.",
            "input_schema": RawExtraction.model_json_schema(),
        }

    @retry(
        retry=retry_if_exception_type(TransientExtractionError),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=0.5, max=4),
        reraise=True,
    )
    def extract(self, document_text: str, *, carrier_hint: str | None = None) -> ExtractionResponse:
        started = time.perf_counter()
        msg = self._client.messages.create(
            model=self._model,
            max_tokens=self._max_tokens,
            temperature=self._temperature,
            system=SYSTEM_PROMPT,
            tools=[self._tool],
            tool_choice={"type": "tool", "name": "emit_extraction"},
            messages=[{"role": "user",
                       "content": build_user_prompt(document_text, carrier_hint)}],
        )
        latency_ms = (time.perf_counter() - started) * 1000

        tool_use = next((b for b in msg.content if b.type == "tool_use"), None)
        if tool_use is None:
            raise TransientExtractionError("model did not call emit_extraction")

        raw = _parse_or_raise(json.dumps(tool_use.input))
        log.info("llm.extract.ok", model=self._model, latency_ms=round(latency_ms, 1),
                 carrier=raw.carrier_name)
        return ExtractionResponse(
            raw=raw, latency_ms=latency_ms, model=self._model,
            input_tokens=msg.usage.input_tokens, output_tokens=msg.usage.output_tokens,
        )


class MockLLMClient:
    """Deterministic offline provider used by tests and the eval harness.

    It recognises the bundled sample contracts by keyword and returns a fixed,
    intentionally *messy* RawExtraction (French decimals, carrier-specific
    surcharge labels) so the normalization + confidence code is fully exercised
    without a network call.
    """

    def __init__(self, model: str = "mock/deterministic-v1") -> None:
        self._model = model

    def extract(self, document_text: str, *, carrier_hint: str | None = None) -> ExtractionResponse:
        started = time.perf_counter()
        raw = _FIXTURES[self._route(document_text)]()
        latency_ms = (time.perf_counter() - started) * 1000
        return ExtractionResponse(raw=raw, latency_ms=latency_ms, model=self._model)

    @staticmethod
    def _route(text: str) -> str:
        t = text.lower()
        if "geodis" in t:
            return "geodis"
        if "dhl" in t:
            return "dhl"
        raise TransientExtractionError("mock provider has no fixture for this document")


# --- fixtures for the mock provider (mirror data/contracts/*.txt) ---------------

def _geodis() -> RawExtraction:
    from ..schema.raw import RawAccessorial, RawLane, RawSurcharge
    return RawExtraction(
        carrier_name="Geodis Road",
        contract_ref="LB-8841",
        mode_hint="road freight",
        lanes=[
            RawLane(origin="Lyon (69)", dest="Paris (75)",
                    rate_text="0,42 €/kg", min_charge_text="min. 85 €"),
            RawLane(origin="Marseille (13)", dest="Lille (59)",
                    rate_text="0,51 €/kg", min_charge_text="min. 110€"),
        ],
        fuel_surcharge=RawSurcharge(raw_label="SC", base_price_text="1,55 €/L",
                                    coefficient_text="0,58%", index_hint="gazole"),
        accessorials=[
            RawAccessorial(raw_label="security fee", amount_text="4,50 €", basis_hint="par envoi"),
            RawAccessorial(raw_label="prise de RDV", amount_text="12 €", basis_hint="forfait"),
        ],
        volumetric_text="1 m3 = 330 kg",
        payment_terms_text="45 jours fin de mois",
        field_confidence={
            "carrier_id": 0.99, "lanes.0.rate": 0.96, "lanes.1.rate": 0.94,
            "fuel_surcharge.coefficient_pct": 0.88, "accessorials.0.code": 0.90,
            "accessorials.1.code": 0.72, "volumetric_factor": 0.95,
        },
    )


def _dhl() -> RawExtraction:
    from ..schema.raw import RawAccessorial, RawLane, RawSurcharge
    return RawExtraction(
        carrier_name="DHL Freight",
        contract_ref="DE-2277",
        mode_hint="LTL road",
        lanes=[
            RawLane(origin="DE Frankfurt", dest="FR Paris",
                    rate_text="0.39 EUR/kg", min_charge_text="MIN 92 EUR"),
            RawLane(origin="NL Rotterdam", dest="DE Berlin",
                    rate_text="0.44 EUR/kg", min_charge_text="MIN 100 EUR"),
        ],
        fuel_surcharge=RawSurcharge(raw_label="FSC", base_price_text="1.60 EUR/L",
                                    coefficient_text="0.55%", index_hint="DE diesel index"),
        accessorials=[
            RawAccessorial(raw_label="Toll / Maut fee", amount_text="3.2%", basis_hint="of linehaul"),
            RawAccessorial(raw_label="Tail-lift", amount_text="18 EUR", basis_hint="flat"),
            RawAccessorial(raw_label="Notification before delivery", amount_text="10 EUR"),
        ],
        volumetric_text="1cbm = 333kg",
        payment_terms_text="net 30 days",
        field_confidence={
            "carrier_id": 0.99, "lanes.0.rate": 0.97, "fuel_surcharge.coefficient_pct": 0.85,
            "accessorials.0.code": 0.89, "accessorials.2.code": 0.68,
        },
    )


_FIXTURES = {"geodis": _geodis, "dhl": _dhl}
