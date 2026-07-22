from decimal import Decimal

import pytest

from contractcanon.normalize import units
from contractcanon.schema.enums import Currency


@pytest.mark.parametrize("text,amount,ccy,unit", [
    ("0,42 €/kg", Decimal("0.42"), Currency.EUR, "kg"),
    ("USD 2 150", Decimal("2150"), Currency.USD, None),
    ("min. 85 €", Decimal("85"), Currency.EUR, None),
    ("0.39 EUR/kg", Decimal("0.39"), Currency.EUR, "kg"),
    ("MIN 100 EUR", Decimal("100"), Currency.EUR, None),
    ("1.234,56 €", Decimal("1234.56"), Currency.EUR, None),
    ("1,234.56 USD", Decimal("1234.56"), Currency.USD, None),
])
def test_parse_money(text, amount, ccy, unit):
    m = units.parse_money(text)
    assert m.amount == amount
    assert m.currency == ccy
    assert m.unit == unit


def test_rate_unit_label():
    m = units.parse_money("0,42 €/kg")
    assert units.rate_unit_label(m) == "EUR/kg"


@pytest.mark.parametrize("text,expected", [
    ("0,58%", Decimal("0.580")),
    ("6.8% on base freight", Decimal("6.800")),
    ("3.2 pct", Decimal("3.200")),
    (None, None),
])
def test_parse_percentage(text, expected):
    assert units.parse_percentage(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("1 m3 = 330 kg", 330),
    ("1cbm=333kg", 333),
    ("billed as 330 kg", 330),
])
def test_volumetric(text, expected):
    assert units.parse_volumetric_factor(text) == expected


def test_payment_terms():
    assert units.parse_payment_terms("45 jours fin de mois") == (45, True)
    assert units.parse_payment_terms("net 30 days") == (30, False)
    assert units.parse_payment_terms(None) == (None, False)


def test_unparseable_raises():
    with pytest.raises(ValueError):
        units.parse_money("no number here")
