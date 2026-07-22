"""Per-field confidence and human-in-the-loop routing.

A field's trustworthiness is not just the model's self-reported number. We fuse
three signals:

  * model_conf     — the LLM's calibrated 0–1 self-report for the field path
  * resolution     — how the vocabulary layer mapped the term
                     (exact alias > fuzzy > unresolved)
  * parse_ok       — whether deterministic number/unit parsing succeeded

Anything below `review_threshold` is routed to the review queue rather than
auto-committed. This is the seam where ContractCanon hands off to the
human-review console (ReviewLoop).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .schema.enums import ResolutionMethod

# Multipliers applied to the base (model) confidence per resolution method.
_RESOLUTION_WEIGHT = {
    ResolutionMethod.EXACT_ALIAS: 1.00,
    ResolutionMethod.FUZZY: 0.90,
    ResolutionMethod.LLM_FALLBACK: 0.80,
    ResolutionMethod.UNRESOLVED: 0.35,
}


@dataclass(frozen=True)
class FieldConfidence:
    path: str
    value: float                    # fused 0–1
    model_conf: float
    resolution: ResolutionMethod | None
    parse_ok: bool
    needs_review: bool


@dataclass
class ConfidenceReport:
    fields: dict[str, FieldConfidence] = field(default_factory=dict)
    review_threshold: float = 0.80

    @property
    def mean(self) -> float:
        vals = [f.value for f in self.fields.values()]
        return round(sum(vals) / len(vals), 4) if vals else 0.0

    @property
    def review_queue(self) -> list[str]:
        return [p for p, f in self.fields.items() if f.needs_review]

    @property
    def auto_commit_rate(self) -> float:
        if not self.fields:
            return 0.0
        auto = sum(1 for f in self.fields.values() if not f.needs_review)
        return round(auto / len(self.fields), 4)


def score_field(
    path: str,
    *,
    model_conf: float,
    resolution: ResolutionMethod | None = None,
    parse_ok: bool = True,
    threshold: float = 0.80,
    fuzzy_score: float | None = None,
) -> FieldConfidence:
    conf = max(0.0, min(1.0, model_conf))
    if resolution is not None:
        conf *= _RESOLUTION_WEIGHT.get(resolution, 0.8)
        # For fuzzy hits, let the actual match score pull confidence down further.
        if resolution is ResolutionMethod.FUZZY and fuzzy_score is not None:
            conf *= fuzzy_score / 100.0
    if not parse_ok:
        conf *= 0.4
    conf = round(conf, 4)
    return FieldConfidence(
        path=path,
        value=conf,
        model_conf=round(model_conf, 4),
        resolution=resolution,
        parse_ok=parse_ok,
        needs_review=conf < threshold,
    )
