"""Exporta sólo las cinco trazas del último load_test y sus métricas verificables."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.load_test import percentile  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--endpoint", default="http://127.0.0.1:6006")
    parser.add_argument("--project", default="coder-intelligence-final")
    parser.add_argument("--cached", action="store_true", help="Usar export local existente.")
    args = parser.parse_args()
    load = json.loads((ROOT / "artifacts/load_run.json").read_text(encoding="utf-8"))
    trace_ids = [job["trace_id"] for job in load["jobs"]]
    if args.cached:
        spans = json.loads((ROOT / "artifacts/phoenix_spans.json").read_text(encoding="utf-8"))
    else:
        os.environ.setdefault("PHOENIX_WORKING_DIR", str(ROOT / "storage/phoenix-client"))
        from phoenix.client import Client

        with httpx.Client(base_url=args.endpoint, trust_env=False, timeout=30) as http:
            spans = Client(http_client=http).spans.get_spans(
                project_identifier=args.project, trace_ids=trace_ids, limit=500
            )
    if {span["context"]["trace_id"] for span in spans} != set(trace_ids):
        raise ValueError("Phoenix no devolvió las cinco trazas solicitadas.")
    roots = []
    roles = defaultdict(lambda: {"calls": 0, "input_tokens": 0, "output_tokens": 0, "seconds": 0.0})
    for span in spans:
        seconds = (
            datetime.fromisoformat(span["end_time"]) - datetime.fromisoformat(span["start_time"])
        ).total_seconds()
        if not span.get("parent_id"):
            roots.append({"trace_id": span["context"]["trace_id"], "seconds": seconds})
        if span["span_kind"] == "LLM":
            role = roles[span["name"]]
            role["calls"] += 1
            role["seconds"] += seconds
            role["input_tokens"] += span["attributes"].get("llm.token_count.prompt", 0)
            role["output_tokens"] += span["attributes"].get("llm.token_count.completion", 0)
    if len(roots) != 5:
        raise ValueError("Se esperaban cinco spans raíz.")
    metrics = {
        "batch_id": load["batch_id"],
        "source": "Phoenix REST export; raw spans included",
        "root_spans": roots,
        "execution_p95_seconds_recomputed": percentile([r["seconds"] for r in roots], 0.95),
        "enqueue_p95_ms": load["enqueue_p95_ms"],
        "llm_roles": dict(roles),
        "note": "Costos: ver captura del dashboard; este script no calcula tarifas ni costos.",
    }
    directory = ROOT / "evidence"
    directory.mkdir(exist_ok=True)
    for name, value in (
        ("load_run.json", load),
        ("phoenix_load_spans.json", spans),
        ("metrics.json", metrics),
    ):
        (directory / name).write_text(
            json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    for name in (
        "hitl_approved.json",
        "hitl_rejected.json",
        "memory_restart.json",
        "rag_real.json",
        "startup_real.json",
    ):
        source = ROOT / "artifacts" / name
        if source.exists():
            (directory / name).write_bytes(source.read_bytes())
    print("Exportadas cinco trazas y métricas a evidence/. Revisar antes de publicar.")


if __name__ == "__main__":
    main()
