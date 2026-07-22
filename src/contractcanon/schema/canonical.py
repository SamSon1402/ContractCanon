"""The canonical contract schema.

This model is the contract between the extraction pipeline and every consumer
(invoice audit, analytics, the human-review console). It is intentionally
strict: if the pipeline cannot produce a value that validates here, that field
is escalated rather than silently coerced.
"""
from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .enums import (
    AccessorialCode,
    ChargeBasis,
    Currency,
    SurchargeType,
    TransportMode,
)

SCHEMA_VERSION = "3.2"


class _Strict(BaseModel):
    # Reject unknown keys — a new field in the model output is a signal, not noise.
    model_config = ConfigDict(extra="forbid", frozen=False)


class Lane(_Strict):
    origin: str = Field(description="ISO-ish location code, e.g. 'FR-69' or 'CN-SHA'")
    dest: str
    rate: Decimal = Field(gt=0)
    unit: str = Field(description="Rate unit, e.g. 'EUR/kg' or 'USD/40HC'")
    min_charge: Decimal | None = Field(default=None, ge=0)

    @field_validator("rate", "min_charge")
    @classmethod
    def _quantize(cls, v: Decimal | None) -> Decimal | None:
        return None if v is None else v.quantize(Decimal("0.01"))


class FuelSurcharge(_Strict):
    type: SurchargeType
    # INDEXED
    base_price: Decimal | None = Field(default=None, ge=0)
    coefficient_pct: Decimal | None = Field(default=None, ge=0)
    index: str | None = None
    # PERCENTAGE
    value_pct: Decimal | None = Field(default=None, ge=0)
    revision: str | None = Field(default="monthly")

    @field_validator("*")
    @classmethod
    def _q(cls, v):  # noqa: ANN001
        return v.quantize(Decimal("0.001")) if isinstance(v, Decimal) else v


class Accessorial(_Strict):
    code: AccessorialCode
    basis: ChargeBasis
    amount: Decimal = Field(ge=0)
    currency: Currency | None = None


class CanonicalContract(_Strict):
    carrier_id: str
    contract_ref: str | None = None
    mode: TransportMode
    currency: Currency
    lanes: list[Lane] = Field(min_length=1)
    fuel_surcharge: FuelSurcharge | None = None
    accessorials: list[Accessorial] = Field(default_factory=list)
    volumetric_factor: int | None = Field(default=None, gt=0, description="kg per m³")
    payment_terms_days: int | None = Field(default=None, ge=0)
    payment_end_of_month: bool = False
    schema_version: str = SCHEMA_VERSION

    def field_paths(self) -> list[str]:
        """Flat, dotted paths used by confidence scoring and evaluation."""
        paths = ["carrier_id", "contract_ref", "mode", "currency", "payment_terms_days"]
        for i in range(len(self.lanes)):
            paths += [f"lanes.{i}.rate", f"lanes.{i}.min_charge"]
        if self.fuel_surcharge:
            paths += ["fuel_surcharge.type", "fuel_surcharge.coefficient_pct",
                      "fuel_surcharge.value_pct", "fuel_surcharge.index"]
        for i in range(len(self.accessorials)):
            paths += [f"accessorials.{i}.code", f"accessorials.{i}.amount"]
        if self.volumetric_factor is not None:
            paths.append("volumetric_factor")
        return paths
