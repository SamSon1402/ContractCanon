"""End-to-end extraction pipeline.

    raw document
        └─ LLM (locate + quote)      -> RawExtraction
            └─ normalize (units)     -> typed numbers
            └─ normalize (vocab)     -> canonical codes
                └─ validate          -> CanonicalContract  (Pydantic, strict)
                    └─ confidence     -> per-field score + review routing

The pipeline never lets the model's output reach a consumer unvalidated, and it
records a latency breakdown for every stage so we can defend an SLA.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from decimal import Decimal

import structlog
from pydantic import ValidationError

from ..confidence import ConfidenceReport, score_field
from ..normalize import units, resolver
from ..schema.canonical import (
    Accessorial,
    CanonicalContract,
    FuelSurcharge,
    Lane,
)
from ..schema.enums import Currency, SurchargeType, TransportMode
from ..schema.raw import RawExtraction
from .llm_client import LLMClient

log = structlog.get_logger(__name__)

_MODE_MAP = {
    "road": TransportMode.ROAD, "ltl": TransportMode.ROAD, "ftl": TransportMode.ROAD,
    "ocean": TransportMode.OCEAN, "sea": TransportMode.OCEAN,
    "air": TransportMode.AIR, "rail": TransportMode.RAIL, "parcel": TransportMode.PARCEL,
}


@dataclass
class Timings:
    ingest_ms: float = 0.0
    llm_ms: float = 0.0
    normalize_ms: float = 0.0
    total_ms: float = 0.0


@dataclass
class ExtractionResult:
    contract: CanonicalContract | None
    confidence: ConfidenceReport
    timings: Timings
    model: str
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.contract is not None


def _slugify_carrier(name: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in name.strip().lower()).strip("_")


def _infer_mode(hint: str) -> TransportMode:
    h = hint.lower()
    for key, mode in _MODE_MAP.items():
        if key in h:
            return mode
    return TransportMode.ROAD


class ExtractionPipeline:
    def __init__(self, client: LLMClient, *, review_threshold: float = 0.80) -> None:
        self._client = client
        self._threshold = review_threshold

    def run(self, document_text: str, *, carrier_hint: str | None = None) -> ExtractionResult:
        t0 = time.perf_counter()
        report = ConfidenceReport(review_threshold=self._threshold)
        timings = Timings()

        # 1. LLM extraction (timed inside the client)
        resp = self._client.extract(document_text, carrier_hint=carrier_hint)
        timings.llm_ms = round(resp.latency_ms, 1)
        raw = resp.raw

        # 2. deterministic normalization + validation
        n0 = time.perf_counter()
        try:
            contract = self._to_canonical(raw, report)
        except ValidationError as exc:
            timings.total_ms = round((time.perf_counter() - t0) * 1000, 1)
            log.warning("pipeline.validation_failed", errors=exc.error_count())
            return ExtractionResult(None, report, timings, resp.model,
                                    errors=[f"schema validation: {exc.error_count()} errors"])
        timings.normalize_ms = round((time.perf_counter() - n0) * 1000, 1)
        timings.total_ms = round((time.perf_counter() - t0) * 1000, 1)

        log.info("pipeline.ok", carrier=contract.carrier_id, mean_conf=report.mean,
                 review=len(report.review_queue), total_ms=timings.total_ms)
        return ExtractionResult(contract, report, timings, resp.model)

    # -- normalization -------------------------------------------------------

    def _to_canonical(self, raw: RawExtraction, report: ConfidenceReport) -> CanonicalContract:
        mode = _infer_mode(raw.mode_hint)
        mc = raw.field_confidence  # model self-report shorthand

        lanes, doc_ccy = self._build_lanes(raw, report, mc)
        currency = doc_ccy or Currency.EUR
        fuel = self._build_fuel(raw, report, mc)
        accessorials = self._build_accessorials(raw, report, mc, currency)

        vol = units.parse_volumetric_factor(raw.volumetric_text)
        if vol is not None:
            report.fields["volumetric_factor"] = score_field(
                "volumetric_factor", model_conf=mc.get("volumetric_factor", 0.9),
                parse_ok=True, threshold=self._threshold)

        days, eom = units.parse_payment_terms(raw.payment_terms_text)

        # Pydantic is the gate: anything malformed raises here and is escalated.
        return CanonicalContract(
            carrier_id=_slugify_carrier(raw.carrier_name),
            contract_ref=raw.contract_ref,
            mode=mode,
            currency=currency,
            lanes=lanes,
            fuel_surcharge=fuel,
            accessorials=accessorials,
            volumetric_factor=vol,
            payment_terms_days=days,
            payment_end_of_month=eom,
        )

    def _build_lanes(self, raw, report, mc) -> tuple[list[Lane], Currency | None]:  # noqa: ANN001
        lanes: list[Lane] = []
        doc_ccy: Currency | None = None
        for i, rl in enumerate(raw.lanes):
            parse_ok = True
            try:
                money = units.parse_money(rl.rate_text)
                doc_ccy = doc_ccy or money.currency
                minc = units.parse_money(rl.min_charge_text).amount if rl.min_charge_text else None
                lanes.append(Lane(
                    origin=rl.origin, dest=rl.dest, rate=money.amount,
                    unit=units.rate_unit_label(money, doc_ccy), min_charge=minc,
                ))
            except ValueError:
                parse_ok = False
            report.fields[f"lanes.{i}.rate"] = score_field(
                f"lanes.{i}.rate", model_conf=mc.get(f"lanes.{i}.rate", 0.9),
                parse_ok=parse_ok, threshold=self._threshold)
        return lanes, doc_ccy

    def _build_fuel(self, raw, report, mc) -> FuelSurcharge | None:  # noqa: ANN001
        if not raw.fuel_surcharge:
            return None
        fs = raw.fuel_surcharge
        coeff = units.parse_percentage(fs.coefficient_text)
        base = None
        if fs.base_price_text:
            try:
                base = units.parse_money(fs.base_price_text).amount
            except ValueError:
                base = None
        # INDEXED when there's a base price + index; else a flat percentage.
        if base is not None and fs.index_hint:
            fuel = FuelSurcharge(type=SurchargeType.INDEXED, base_price=base,
                                 coefficient_pct=coeff, index=_norm_index(fs.index_hint))
        else:
            fuel = FuelSurcharge(type=SurchargeType.PERCENTAGE, value_pct=coeff,
                                 index=_norm_index(fs.index_hint))
        report.fields["fuel_surcharge.coefficient_pct"] = score_field(
            "fuel_surcharge.coefficient_pct",
            model_conf=mc.get("fuel_surcharge.coefficient_pct", 0.85),
            parse_ok=coeff is not None, threshold=self._threshold)
        return fuel

    def _build_accessorials(self, raw, report, mc, currency) -> list[Accessorial]:  # noqa: ANN001
        out: list[Accessorial] = []
        for i, ra in enumerate(raw.accessorials):
            res = resolver.resolve(ra.raw_label)
            parse_ok = True
            try:
                money = units.parse_money(ra.amount_text)
                amount = money.amount
                ccy = money.currency or currency
            except ValueError:
                parse_ok = False
                amount, ccy = Decimal("0"), currency
            out.append(Accessorial(code=res.code, basis=res.basis, amount=amount, currency=ccy))
            report.fields[f"accessorials.{i}.code"] = score_field(
                f"accessorials.{i}.code",
                model_conf=mc.get(f"accessorials.{i}.code", 0.85),
                resolution=res.method, fuzzy_score=res.score,
                parse_ok=parse_ok, threshold=self._threshold)
        return out


def _norm_index(hint: str | None) -> str | None:
    if not hint:
        return None
    h = hint.lower()
    if "gazole" in h or "diesel" in h:
        return "diesel_fr" if ("fr" in h or "gazole" in h) else "diesel_de"
    if "bunker" in h or "baf" in h:
        return "bunker_baf"
    return h.strip().replace(" ", "_")
