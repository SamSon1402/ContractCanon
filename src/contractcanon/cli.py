"""Command line: `contractcanon extract <file>` and `contractcanon eval`."""
from __future__ import annotations

import json
from pathlib import Path

import typer

from .config import get_settings
from .eval import format_report, run_eval
from .extract import ExtractionPipeline
from .ingest import load
from .observability import configure_logging

app = typer.Typer(add_completion=False, help="ContractCanon — carrier contract → canonical schema")


@app.command()
def extract(
    path: Path = typer.Argument(..., help="Contract file (.pdf/.txt)"),
    carrier: str | None = typer.Option(None, help="Optional carrier hint"),
    show_confidence: bool = typer.Option(True, help="Print per-field confidence"),
) -> None:
    """Extract one contract and print the canonical schema + confidence."""
    configure_logging(json_logs=False)
    settings = get_settings()
    pipeline = ExtractionPipeline(settings.build_client(),
                                  review_threshold=settings.review_threshold)
    doc = load(path)
    result = pipeline.run(doc.text, carrier_hint=carrier or path.stem)

    if not result.ok:
        typer.secho(f"extraction failed: {result.errors}", fg="red")
        raise typer.Exit(1)

    typer.echo(result.contract.model_dump_json(indent=2))
    typer.secho(
        f"\nmean_conf={result.confidence.mean}  "
        f"auto_commit={result.confidence.auto_commit_rate:.0%}  "
        f"latency={result.timings.total_ms}ms  model={result.model}",
        fg="green",
    )
    if show_confidence and result.confidence.review_queue:
        typer.secho("needs review:", fg="yellow")
        for path_ in result.confidence.review_queue:
            fc = result.confidence.fields[path_]
            typer.echo(f"  {path_:<30} {fc.value:.2f}")


@app.command("eval")
def eval_cmd(
    contracts: Path = typer.Option(Path("data/contracts")),
    golden: Path = typer.Option(Path("data/golden")),
    json_out: bool = typer.Option(False, "--json", help="Emit machine-readable summary"),
) -> None:
    """Run the offline evaluation harness over the golden dataset."""
    configure_logging(level="WARNING", json_logs=False)
    summary = run_eval(get_settings().build_client(), contracts, golden)
    if json_out:
        typer.echo(json.dumps({
            "overall_accuracy": summary.overall_accuracy,
            "by_carrier": summary.by_carrier(),
            "failures": [f.path for f in summary.failures()],
        }, indent=2))
    else:
        typer.echo(format_report(summary))


if __name__ == "__main__":
    app()
