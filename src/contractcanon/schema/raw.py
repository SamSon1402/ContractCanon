"""What the LLM is allowed to return.

Deliberately string-typed. We do NOT trust the model to parse French decimals,
do unit math, or pick canonical codes — that is done deterministically in
`normalize/`. The model's job is to *locate and quote* values from the document.
Keeping this boundary is what makes the pipeline auditable.
"""
from __future__ import annotations

from pydantic import BaseModel, Field


class RawLane(BaseModel):
    origin: str
    dest: str
    rate_text: str = Field(description="Verbatim rate, e.g. '0,42 €/kg'")
    min_charge_text: str | None = None


class RawSurcharge(BaseModel):
    raw_label: str = Field(description="Exactly as written: 'SC', 'FSC', 'Diesel Floater'…")
    base_price_text: str | None = None
    coefficient_text: str | None = None      # '0,58%' or '6.8% on base freight'
    index_hint: str | None = None


class RawAccessorial(BaseModel):
    raw_label: str
    amount_text: str
    basis_hint: str | None = None


class RawExtraction(BaseModel):
    """Model output contract. `field_confidence` is the model's own 0–1 self-report,
    later combined with deterministic signals in `confidence.py`."""

    carrier_name: str
    contract_ref: str | None = None
    mode_hint: str
    lanes: list[RawLane]
    fuel_surcharge: RawSurcharge | None = None
    accessorials: list[RawAccessorial] = Field(default_factory=list)
    volumetric_text: str | None = None
    payment_terms_text: str | None = None
    field_confidence: dict[str, float] = Field(default_factory=dict)
