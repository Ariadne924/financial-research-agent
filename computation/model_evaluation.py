"""Deterministic evaluation seam for normalized financial-model packages."""

import json
from pathlib import Path

from computation.three_statement_model import load_model_input


def evaluate_model(input_path: Path, golden_path: Path, output_path: Path | None = None) -> dict:
    model = load_model_input(input_path)
    golden = json.loads(Path(golden_path).read_text(encoding="utf-8"))
    results = []
    for sample in golden["samples"]:
        actual = (
            model.historicals.get(sample["period"], {})
            .get(sample["statement"], {})
            .get(sample["metric"])
        )
        source = model.sources.get(sample["source_id"])
        value_ok = actual is not None and abs(float(actual) - float(sample["expected"])) <= 1e-6
        citation_ok = (
            source is not None
            and source.page == sample["page"]
            and source.statement == sample["statement"]
        )
        results.append(
            {**sample, "actual": actual, "value_ok": value_ok, "citation_ok": citation_ok}
        )
    count = len(results)
    metrics = {
        "sample_count": count,
        "extraction_accuracy": sum(item["value_ok"] for item in results) / count if count else 0.0,
        "citation_location_accuracy": sum(item["citation_ok"] for item in results) / count
        if count
        else 0.0,
        "field_coverage": sum(item["actual"] is not None for item in results) / count
        if count
        else 0.0,
        "failed_sample_ids": [
            item["id"] for item in results if not item["value_ok"] or not item["citation_ok"]
        ],
    }
    payload = {"schema_version": 1, "metrics": metrics, "samples": results}
    if output_path:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload
