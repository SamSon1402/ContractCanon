# ContractCanon

**Turn messy carrier contracts into one clean, validated canonical schema.**

Every carrier writes rate cards, fuel surcharges and accessorials differently —
`0,42 €/kg` vs `0.39 EUR/kg`, `SC` vs `FSC` vs `Diesel Floater` vs
`surcharge carburant`. ContractCanon reads any format (road / ocean / air /
rail, EN or FR), resolves the vocabulary, and emits a single **strictly
validated** `CanonicalContract` that the rest of the platform (invoice audit,
analytics, review console) can reason over.

This repo is the extraction + normalization core. It runs **fully offline** via a
deterministic mock provider, so tests and the eval harness are reproducible with
no API key and no spend.

---

## Why it's built this way

The central design decision is a hard boundary between *what the LLM does* and
*what deterministic code does*:

> **The model locates and quotes. It never computes.**

The LLM returns string-typed `RawExtraction` — verbatim spans from the document.
All arithmetic, currency/unit parsing, and canonical-code mapping happen in
`normalize/`, which is pure and unit-tested. We don't ask a language model to do
French-decimal math or to decide that `SC == fuel_surcharge`; we ask it to find
the text, then resolve it deterministically. That's what makes the output
auditable enough to run money against.

```
 raw document (.pdf/.txt)
   │  ingest/loader.py         native-text PDF, OCR fallback seam
   ▼
 LLM: locate + quote           extract/llm_client.py  (retries, structured output, latency)
   │  -> RawExtraction (strings)
   ▼
 normalize/units.py            "0,42 €/kg" -> Decimal(0.42), EUR, kg
 normalize/vocabulary.py       "SC" -> AccessorialCode.FUEL_SURCHARGE  (exact ▸ fuzzy ▸ escalate)
   │
   ▼
 validate                      schema/canonical.py  (Pydantic, extra="forbid")
   │
   ▼
 confidence.py                 fuse model_conf × resolution × parse_ok
   │                           < threshold  ->  human-review queue  (hands off to ReviewLoop)
   ▼
 ExtractionResult              canonical contract + per-field confidence + latency breakdown
```

### Three-tier normalization (the interesting part)

`normalize/vocabulary.py` resolves a carrier's label most-trustworthy-first:

1. **exact alias** — curated multilingual registry → confidence 1.00
2. **fuzzy** — `rapidfuzz` over the alias space, thresholded → confidence = score/100
3. **unresolved** — refuse to guess, force human review

Tier 3 is deliberate: an unknown surcharge is escalated, never silently dropped
or hallucinated.

### Confidence-gated human-in-the-loop

A field's trust score fuses the model's self-report with deterministic signals
(how the term resolved, whether parsing succeeded). Anything under
`CC_REVIEW_THRESHOLD` is routed to review instead of auto-committed — this is the
seam where ContractCanon hands off to the review console.

---

## Quickstart

```bash
make install                       # pip install -e ".[dev]"
make test                          # unit + e2e (offline, ~1s)
make eval                          # field-level accuracy over the golden set
make demo                          # extract one bundled contract, print schema + confidence
make serve                         # FastAPI on :8080  ->  POST /v1/extract
```

Switch to a real model by setting `CC_PROVIDER=anthropic` and
`CC_ANTHROPIC_API_KEY` (see `.env.example`). The pipeline is unchanged — only the
client swaps.

## Evaluation

`make eval` runs the pipeline over `data/golden/*.json` and reports per-carrier
and overall field accuracy, listing every mismatch. It's the metric the review
loop is designed to move: corrections feed the golden set, accuracy is measured
per carrier, and drift after a rate-card layout change is visible instead of
assumed.

## Layout

```
src/contractcanon/
  schema/        canonical.py (source of truth), raw.py (model output), enums.py
  normalize/     units.py (numbers), vocabulary.py (alias resolution)
  extract/       llm_client.py (provider-agnostic), prompts.py, pipeline.py
  ingest/        loader.py (PDF + OCR seam)
  eval/          metrics.py, harness.py
  confidence.py  scoring + HITL routing
  api.py         FastAPI  ·  cli.py  Typer  ·  config.py  settings
tests/           units, vocabulary, end-to-end pipeline + eval
data/            sample contracts + golden canonical outputs
```

## Status / scope

This is the extraction core (~80%). Clearly-marked seams left for a full
deployment: the OCR body (`ingest/loader._ocr_pdf`, behind the `ocr` extra),
streaming token-level confidence from the provider, and a persistence layer for
committed contracts + the review queue. The schema, normalization, confidence
routing and eval harness are complete and tested.
