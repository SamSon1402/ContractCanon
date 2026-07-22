"""Controlled vocabularies for the canonical schema.

Everything downstream of extraction reasons over these codes, never over the
free-text a carrier happened to write. Adding a value here is a deliberate,
reviewable schema change — that is the point.
"""
from __future__ import annotations

from enum import Enum


class TransportMode(str, Enum):
    ROAD = "road"
    OCEAN = "ocean"
    AIR = "air"
    RAIL = "rail"
    PARCEL = "parcel"


class Currency(str, Enum):
    EUR = "EUR"
    USD = "USD"
    GBP = "GBP"
    CNY = "CNY"


class SurchargeType(str, Enum):
    """How a surcharge is computed, so the audit engine knows how to recompute it."""

    INDEXED = "indexed"        # base price + coefficient against a published index
    PERCENTAGE = "percentage"  # flat % of linehaul
    FLAT = "flat"              # fixed amount per shipment/container


class AccessorialCode(str, Enum):
    """Canonical accessorial catalogue. Carrier aliases resolve into these."""

    FUEL_SURCHARGE = "fuel_surcharge"
    BAF = "baf"                          # bunker adjustment (ocean)
    TOLL_FEE = "toll_fee"
    SECURITY_FEE = "security_fee"
    ISPS = "isps"
    TAIL_LIFT = "tail_lift"
    DELIVERY_APPOINTMENT = "delivery_appointment"
    DANGEROUS_GOODS = "dangerous_goods"
    TERMINAL_HANDLING = "terminal_handling"
    PEAK_SEASON = "peak_season"
    WAITING_TIME = "waiting_time"
    CUSTOMS_CLEARANCE = "customs_clearance"
    UNKNOWN = "unknown"                  # resolver could not map; forces human review


class ChargeBasis(str, Enum):
    FLAT = "flat"
    PERCENT = "pct"
    PER_CONTAINER = "per_container"
    PER_KG = "per_kg"
    SEASONAL = "seasonal"


class ResolutionMethod(str, Enum):
    """How a raw term became a canonical code — used in confidence scoring."""

    EXACT_ALIAS = "exact_alias"
    FUZZY = "fuzzy"
    LLM_FALLBACK = "llm_fallback"
    UNRESOLVED = "unresolved"
