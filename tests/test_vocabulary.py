import pytest

from contractcanon.normalize.vocabulary import resolver
from contractcanon.schema.enums import AccessorialCode, ResolutionMethod


@pytest.mark.parametrize("label,code", [
    ("SC", AccessorialCode.FUEL_SURCHARGE),
    ("FSC", AccessorialCode.FUEL_SURCHARGE),
    ("Diesel Floater", AccessorialCode.FUEL_SURCHARGE),
    ("surcharge carburant", AccessorialCode.FUEL_SURCHARGE),
    ("Toll / Maut fee", AccessorialCode.TOLL_FEE),
    ("prise de RDV", AccessorialCode.DELIVERY_APPOINTMENT),
    ("Notification before delivery", AccessorialCode.DELIVERY_APPOINTMENT),
    ("Tail-lift", AccessorialCode.TAIL_LIFT),
    ("BAF", AccessorialCode.BAF),
    ("THC origin", AccessorialCode.TERMINAL_HANDLING),
    ("frais de surete", AccessorialCode.SECURITY_FEE),
])
def test_exact_aliases_resolve(label, code):
    r = resolver.resolve(label)
    assert r.code == code
    assert r.method == ResolutionMethod.EXACT_ALIAS


def test_fuzzy_recovers_typo():
    # 'tail lft' is not an exact alias but should fuzzy-match tail_lift
    r = resolver.resolve("tail lft")
    assert r.code == AccessorialCode.TAIL_LIFT
    assert r.method == ResolutionMethod.FUZZY
    assert r.score >= 84


def test_unknown_escalates_not_guesses():
    r = resolver.resolve("green logistics offset levy")
    assert r.code == AccessorialCode.UNKNOWN
    assert r.method == ResolutionMethod.UNRESOLVED


def test_accent_and_case_insensitive():
    assert resolver.resolve("FRAIS DE SÛRETÉ").code == AccessorialCode.SECURITY_FEE
