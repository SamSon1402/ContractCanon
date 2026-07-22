"""Run the pipeline over a dataset directory and report field-level accuracy.

Layout:
    data/contracts/<carrier>.txt   # raw input
    data/golden/<carrier>.json     # expected CanonicalContract

Runs fully offline with the mock provider, so `make eval` is deterministic in CI.
"""
from __future__ import annotations

import json
from pathlib import Path

from ..extract import ExtractionPipeline
from ..extract.llm_client import LLMClient
from ..schema.canonical import CanonicalContract
from .metrics import DocResult, EvalSummary, evaluate


def run_eval(
    client: LLMClient,
    contracts_dir: str | Path = "data/contracts",
    golden_dir: str | Path = "data/golden",
    review_threshold: float = 0.80,
) -> EvalSummary:
    pipeline = ExtractionPipeline(client, review_threshold=review_threshold)
    golden_dir = Path(golden_dir)
    summary = EvalSummary()

    for gpath in sorted(golden_dir.glob("*.json")):
        carrier = gpath.stem
        raw_text = (Path(contracts_dir) / f"{carrier}.txt").read_text(encoding="utf-8")
        golden = CanonicalContract.model_validate(json.loads(gpath.read_text()))

        result = pipeline.run(raw_text, carrier_hint=carrier)
        if not result.ok:
            # A hard failure counts as 0% for that doc — surfaced explicitly.
            summary.docs.append(DocResult(carrier=carrier))
            continue
        summary.docs.append(evaluate(result.contract, golden))
    return summary


def format_report(summary: EvalSummary) -> str:
    lines = ["", "ContractCanon — evaluation report", "=" * 40]
    for carrier, acc in summary.by_carrier().items():
        lines.append(f"  {carrier:<24} {acc:6.1%}")
    lines.append("-" * 40)
    lines.append(f"  {'OVERALL':<24} {summary.overall_accuracy:6.1%}")
    fails = summary.failures()
    if fails:
        lines += ["", f"  {len(fails)} field mismatch(es):"]
        for f in fails[:12]:
            lines.append(f"    ✗ {f.path:<28} pred={f.predicted!r} golden={f.golden!r}")
    return "\n".join(lines)
