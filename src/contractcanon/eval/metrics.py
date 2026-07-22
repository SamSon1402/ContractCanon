"""Field-level evaluation against a golden dataset.

Accuracy is computed *after* normalization, comparing typed values — so a
prediction of '0.42' vs golden 0.42 is a match, and 'fuel_surcharge' resolved
from 'SC' vs golden 'fuel_surcharge' is a match. Numeric fields use a small
tolerance; codes and enums are exact. This is the metric the review loop moves.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from ..schema.canonical import CanonicalContract

_NUMERIC_TOL = Decimal("0.01")


def _get(obj: CanonicalContract, path: str):
    cur = obj
    for part in path.split("."):
        if part.isdigit():
            seq = cur
            idx = int(part)
            cur = seq[idx] if idx < len(seq) else None
        else:
            cur = getattr(cur, part, None)
        if cur is None:
            return None
    return cur


def _equal(a, b) -> bool:  # noqa: ANN001
    if a is None or b is None:
        return a is b
    if isinstance(a, Decimal) or isinstance(b, Decimal):
        try:
            return abs(Decimal(str(a)) - Decimal(str(b))) <= _NUMERIC_TOL
        except Exception:  # noqa: BLE001
            return str(a) == str(b)
    # enums compare by value
    av = a.value if hasattr(a, "value") else a
    bv = b.value if hasattr(b, "value") else b
    return av == bv


@dataclass
class FieldResult:
    path: str
    predicted: str
    golden: str
    match: bool


@dataclass
class DocResult:
    carrier: str
    fields: list[FieldResult] = field(default_factory=list)

    @property
    def accuracy(self) -> float:
        if not self.fields:
            return 0.0
        return round(sum(f.match for f in self.fields) / len(self.fields), 4)


def evaluate(pred: CanonicalContract, golden: CanonicalContract) -> DocResult:
    """Compare on the union of golden field paths (golden defines what must exist)."""
    res = DocResult(carrier=golden.carrier_id)
    for path in golden.field_paths():
        p, g = _get(pred, path), _get(golden, path)
        res.fields.append(FieldResult(
            path=path, predicted=str(p), golden=str(g), match=_equal(p, g)))
    return res


@dataclass
class EvalSummary:
    docs: list[DocResult] = field(default_factory=list)

    @property
    def overall_accuracy(self) -> float:
        all_fields = [f for d in self.docs for f in d.fields]
        if not all_fields:
            return 0.0
        return round(sum(f.match for f in all_fields) / len(all_fields), 4)

    def by_carrier(self) -> dict[str, float]:
        return {d.carrier: d.accuracy for d in self.docs}

    def failures(self) -> list[FieldResult]:
        return [f for d in self.docs for f in d.fields if not f.match]
