"""Resolve a carrier's free-text label to a canonical accessorial code.

The core normalization problem: 'SC', 'FSC', 'FS', 'Diesel Floater' and
'surcharge carburant' are all the same thing. We resolve in three tiers, most
trustworthy first:

  1. exact alias  (curated registry, multilingual)   -> confidence 1.00
  2. fuzzy match  (rapidfuzz over the alias space)    -> confidence = score/100
  3. unresolved   (forces human review downstream)

Tier 3 is a feature, not a bug: an unknown surcharge should never be silently
dropped or guessed — it should reach a person.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass

from rapidfuzz import fuzz, process

from ..schema.enums import AccessorialCode, ChargeBasis, ResolutionMethod

# code -> (aliases, default charge basis). Aliases are lower-cased, accent-free.
_REGISTRY: dict[AccessorialCode, tuple[list[str], ChargeBasis]] = {
    AccessorialCode.FUEL_SURCHARGE: (
        ["sc", "fsc", "fs", "fl sur", "df", "diesel floater", "fuel surcharge",
         "surcharge carburant", "surcharge gazole", "fuel"],
        ChargeBasis.PERCENT,
    ),
    AccessorialCode.BAF: (
        ["baf", "bunker adjustment factor", "bunker adjustment", "bunker"],
        ChargeBasis.PER_CONTAINER,
    ),
    AccessorialCode.TOLL_FEE: (
        ["toll", "toll fee", "maut", "maut fee", "peage", "toll / maut fee"],
        ChargeBasis.PERCENT,
    ),
    AccessorialCode.SECURITY_FEE: (
        ["security fee", "frais de surete", "surete", "security"],
        ChargeBasis.FLAT,
    ),
    AccessorialCode.ISPS: (["isps", "isps security"], ChargeBasis.FLAT),
    AccessorialCode.TAIL_LIFT: (
        ["tail-lift", "tail lift", "taillift", "lift-gate", "lift gate",
         "hayon", "lift-gate service"],
        ChargeBasis.FLAT,
    ),
    AccessorialCode.DELIVERY_APPOINTMENT: (
        ["prise de rdv", "rdv", "appointment", "appointment booking",
         "notification before delivery", "notification", "prise de rendez-vous"],
        ChargeBasis.FLAT,
    ),
    AccessorialCode.DANGEROUS_GOODS: (
        ["adr", "dangerous goods", "matieres dangereuses", "imo", "dg"],
        ChargeBasis.FLAT,
    ),
    AccessorialCode.TERMINAL_HANDLING: (
        ["thc", "terminal handling", "terminal handling charge",
         "thc origin", "thc dest"],
        ChargeBasis.FLAT,
    ),
    AccessorialCode.PEAK_SEASON: (
        ["pss", "peak season surcharge", "peak season"],
        ChargeBasis.SEASONAL,
    ),
    AccessorialCode.WAITING_TIME: (
        ["waiting time", "attente", "detention", "waiting time surcharge"],
        ChargeBasis.FLAT,
    ),
    AccessorialCode.CUSTOMS_CLEARANCE: (
        ["customs clearance", "dedouanement", "customs"],
        ChargeBasis.FLAT,
    ),
}

FUZZY_THRESHOLD = 84  # below this we refuse to guess and escalate


@dataclass(frozen=True)
class Resolution:
    code: AccessorialCode
    basis: ChargeBasis
    method: ResolutionMethod
    score: float          # 0–100
    matched_alias: str | None


def _fold(s: str) -> str:
    """Lower-case, strip accents and punctuation noise for robust matching."""
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = s.lower().strip()
    return " ".join(c for c in s.replace("/", " ").split() if c not in {"-", "."})


# Build a flat alias -> (code, basis) index once at import time.
_ALIAS_INDEX: dict[str, tuple[AccessorialCode, ChargeBasis]] = {}
for _code, (_aliases, _basis) in _REGISTRY.items():
    for _a in _aliases:
        _ALIAS_INDEX[_fold(_a)] = (_code, _basis)
_ALIAS_KEYS = list(_ALIAS_INDEX.keys())


class VocabularyResolver:
    """Stateless resolver; construct once and reuse (import-time index is shared)."""

    def resolve(self, raw_label: str) -> Resolution:
        key = _fold(raw_label)

        # Tier 1 — exact alias (also catches substring hits like 'fuel surcharge (fsc)')
        if key in _ALIAS_INDEX:
            code, basis = _ALIAS_INDEX[key]
            return Resolution(code, basis, ResolutionMethod.EXACT_ALIAS, 100.0, key)
        for alias, (code, basis) in _ALIAS_INDEX.items():
            if alias in key.split() or (len(alias) > 3 and alias in key):
                return Resolution(code, basis, ResolutionMethod.EXACT_ALIAS, 100.0, alias)

        # Tier 2 — fuzzy
        match = process.extractOne(key, _ALIAS_KEYS, scorer=fuzz.token_set_ratio)
        if match and match[1] >= FUZZY_THRESHOLD:
            alias, score, _ = match
            code, basis = _ALIAS_INDEX[alias]
            return Resolution(code, basis, ResolutionMethod.FUZZY, float(score), alias)

        # Tier 3 — unresolved -> review
        return Resolution(
            AccessorialCode.UNKNOWN, ChargeBasis.FLAT,
            ResolutionMethod.UNRESOLVED, float(match[1]) if match else 0.0, None,
        )


resolver = VocabularyResolver()
