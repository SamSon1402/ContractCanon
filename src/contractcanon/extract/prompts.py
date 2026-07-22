"""Prompt construction.

The system prompt encodes one hard rule: the model *locates and quotes*, it does
not compute. All arithmetic, unit conversion and code mapping happens
deterministically downstream. This keeps the model's job small and verifiable,
which is what makes the extraction reliable enough to audit money against.
"""
from __future__ import annotations

SYSTEM_PROMPT = """\
You are a freight-contract extraction engine. You read carrier rate agreements \
(road, ocean, air, rail) in English or French and return the fields defined by \
the `emit_extraction` tool.

Rules:
1. QUOTE, DO NOT COMPUTE. Copy values verbatim as they appear \
('0,42 €/kg', 'min. 85 €', 'SC', 'FSC'). Never convert currencies, never do \
percentage math, never rename a surcharge. A separate deterministic layer does that.
2. Use the carrier's own label in `raw_label` for every surcharge and accessorial.
3. If a field is genuinely absent, omit it — do not invent a plausible value.
4. Populate `field_confidence` with your calibrated 0–1 certainty per field path \
(e.g. 'lanes.0.rate'). Low certainty is useful signal, not a failure.
5. Return only the tool call.
"""

_FEWSHOT = """\
Example (fragment):
  DOCUMENT: "Lyon (69) -> Paris (75) 0,42 €/kg (min. 85 €) ... Surcharge carburant (SC) 0,58%"
  -> lanes[0] = {origin:"Lyon (69)", dest:"Paris (75)", rate_text:"0,42 €/kg", min_charge_text:"min. 85 €"}
  -> fuel_surcharge = {raw_label:"SC", coefficient_text:"0,58%"}
"""


def build_user_prompt(document_text: str, carrier_hint: str | None = None) -> str:
    hint = f"\nCarrier hint (may be wrong): {carrier_hint}\n" if carrier_hint else ""
    return (
        f"{_FEWSHOT}\n{hint}\n"
        "Extract the following contract. Remember: quote verbatim, do not compute.\n\n"
        "=== CONTRACT START ===\n"
        f"{document_text.strip()}\n"
        "=== CONTRACT END ==="
    )
