"""HTTP surface. One endpoint that matters: POST /v1/extract."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from .config import get_settings
from .extract import ExtractionPipeline
from .observability import configure_logging
from .schema.canonical import CanonicalContract

configure_logging()
app = FastAPI(title="ContractCanon", version="0.3.2")


class ExtractRequest(BaseModel):
    document_text: str
    carrier_hint: str | None = None


class FieldConfidenceOut(BaseModel):
    path: str
    confidence: float
    needs_review: bool


class ExtractResponse(BaseModel):
    contract: CanonicalContract | None
    mean_confidence: float
    auto_commit_rate: float
    review_queue: list[str]
    field_confidence: list[FieldConfidenceOut]
    timings_ms: dict[str, float]
    model: str
    errors: list[str]


def _pipeline() -> ExtractionPipeline:
    s = get_settings()
    return ExtractionPipeline(s.build_client(), review_threshold=s.review_threshold)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "provider": get_settings().provider}


@app.post("/v1/extract", response_model=ExtractResponse)
def extract(req: ExtractRequest) -> ExtractResponse:
    if not req.document_text.strip():
        raise HTTPException(422, "document_text is empty")
    result = _pipeline().run(req.document_text, carrier_hint=req.carrier_hint)
    return ExtractResponse(
        contract=result.contract,
        mean_confidence=result.confidence.mean,
        auto_commit_rate=result.confidence.auto_commit_rate,
        review_queue=result.confidence.review_queue,
        field_confidence=[
            FieldConfidenceOut(path=f.path, confidence=f.value, needs_review=f.needs_review)
            for f in result.confidence.fields.values()
        ],
        timings_ms={
            "llm": result.timings.llm_ms,
            "normalize": result.timings.normalize_ms,
            "total": result.timings.total_ms,
        },
        model=result.model,
        errors=result.errors,
    )
