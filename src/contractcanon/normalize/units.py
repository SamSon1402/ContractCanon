"""Deterministic parsing of money, rates, percentages and volumetric factors.

Carriers write numbers in mutually incompatible ways in the same document:
'0,42 €/kg', 'USD 2 150', 'min. 85 €', '6.8% on base freight'. This module is
the single place that turns any of those into a typed value. It is pure and
fully unit-tested, which is exactly why we don't let the LLM do it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from ..schema.enums import Currency

_SYMBOL_TO_CCY = {"€": Currency.EUR, "$": Currency.USD, "£": Currency.GBP}
_CODE_RE = re.compile(r"\b(EUR|USD|GBP|CNY)\b", re.I)
_SYMBOL_RE = re.compile(r"[€$£]")
# A number that may use ',' or '.' as decimal sep and spaces/'.' as thousands sep.
_NUM_RE = re.compile(r"\d[\d\s.,]*\d|\d")
_UNIT_RE = re.compile(r"/\s*(kg|km|m3|cbm|40hc|20dc|shipment|envoi|cntr|container)", re.I)

_UNIT_CANON = {
    "cbm": "m3", "40hc": "40HC", "20dc": "20DC",
    "envoi": "shipment", "cntr": "container",
}


@dataclass(frozen=True)
class Money:
    amount: Decimal
    currency: Currency | None
    unit: str | None  # e.g. 'kg' for a per-kg rate; None for a flat amount


def _to_decimal(token: str) -> Decimal:
    """Normalise a European or Anglo numeric token to Decimal.

    '2 150'      -> 2150
    '0,42'       -> 0.42
    '1.234,56'   -> 1234.56
    '1,234.56'   -> 1234.56
    """
    t = token.strip().replace(" ", "").replace("\u00a0", "")
    if "," in t and "." in t:
        # last separator seen is the decimal one
        if t.rfind(",") > t.rfind("."):
            t = t.replace(".", "").replace(",", ".")
        else:
            t = t.replace(",", "")
    elif "," in t:
        # comma is decimal if it precedes exactly 1–2 trailing digits, else thousands
        frac = t.split(",")[-1]
        t = t.replace(",", "." if len(frac) <= 2 else "")
    try:
        return Decimal(t)
    except InvalidOperation as exc:  # pragma: no cover - defensive
        raise ValueError(f"unparseable number: {token!r}") from exc


def parse_money(text: str) -> Money:
    """Parse a monetary/rate expression into (amount, currency, unit)."""
    if not text or not (m := _NUM_RE.search(text)):
        raise ValueError(f"no number in {text!r}")
    amount = _to_decimal(m.group())

    currency: Currency | None = None
    if code := _CODE_RE.search(text):
        currency = Currency[code.group(1).upper()]
    elif sym := _SYMBOL_RE.search(text):
        currency = _SYMBOL_TO_CCY[sym.group()]

    unit: str | None = None
    if u := _UNIT_RE.search(text):
        raw = u.group(1).lower()
        unit = _UNIT_CANON.get(raw, raw)

    return Money(amount=amount, currency=currency, unit=unit)


def rate_unit_label(money: Money, fallback_ccy: Currency | None = None) -> str:
    """Render a canonical rate unit like 'EUR/kg' or 'USD/40HC'."""
    ccy = (money.currency or fallback_ccy or Currency.EUR).value
    return f"{ccy}/{money.unit}" if money.unit else ccy


def parse_percentage(text: str | None) -> Decimal | None:
    """'0,58%' -> 0.58 ; '6.8% on base freight' -> 6.8 ; None -> None."""
    if not text:
        return None
    if not (m := _NUM_RE.search(text)):
        return None
    return _to_decimal(m.group()).quantize(Decimal("0.001"))


_VOL_RE = re.compile(r"(\d[\d\s.,]*)\s*kg", re.I)


def parse_volumetric_factor(text: str | None) -> int | None:
    """'1 m3 = 330 kg' -> 330 ; 'billed as 333 kg' -> 333."""
    if not text or not (m := _VOL_RE.search(text)):
        return None
    return int(_to_decimal(m.group(1)))


_DAYS_RE = re.compile(r"(\d+)\s*(?:days?|jours?|net)", re.I)


def parse_payment_terms(text: str | None) -> tuple[int | None, bool]:
    """Return (days, end_of_month). '45 jours fin de mois' -> (45, True)."""
    if not text:
        return None, False
    days = int(m.group(1)) if (m := _DAYS_RE.search(text)) else None
    eom = bool(re.search(r"fin de mois|end of month|eom", text, re.I))
    return days, eom
