from decimal import Decimal
from pathlib import Path

import pytest

from contractcanon.eval import run_eval
from contractcanon.extract import ExtractionPipeline, MockLLMClient
from contractcanon.schema.enums import AccessorialCode, SurchargeType, TransportMode

DATA = Path(__file__).resolve().parents[1] / "data"


@pytest.fixture
def pipeline() -> ExtractionPipeline:
    return ExtractionPipeline(MockLLMClient(), review_threshold=0.80)


def test_geodis_extracts_to_canonical(pipeline):
    text = (DATA / "contracts/geodis.txt").read_text()
    res = pipeline.run(text, carrier_hint="geodis")

    assert res.ok
    c = res.contract
    assert c.carrier_id == "geodis_road"
    assert c.mode == TransportMode.ROAD
    assert c.lanes[0].rate == Decimal("0.42")
    assert c.fuel_surcharge.type == SurchargeType.INDEXED
    # 'SC' normalised to the canonical code
    assert c.accessorials[0].code == AccessorialCode.SECURITY_FEE
    assert c.volumetric_factor == 330
    assert c.payment_end_of_month is True


def test_low_confidence_routes_to_review(pipeline):
    text = (DATA / "contracts/geodis.txt").read_text()
    res = pipeline.run(text, carrier_hint="geodis")
    # 'prise de RDV' had model_conf 0.72 -> below 0.80 threshold -> review
    assert "accessorials.1.code" in res.confidence.review_queue
    assert 0.0 <= res.confidence.auto_commit_rate <= 1.0


def test_latency_is_recorded(pipeline):
    res = pipeline.run((DATA / "contracts/dhl.txt").read_text(), carrier_hint="dhl")
    assert res.timings.total_ms >= 0
    assert res.timings.llm_ms >= 0


def test_eval_harness_meets_bar():
    summary = run_eval(MockLLMClient(), DATA / "contracts", DATA / "golden")
    # Deterministic offline run: both bundled contracts should score highly.
    assert summary.overall_accuracy >= 0.95, summary.failures()
