"""Cinco POST concurrentes reales, polling asíncrono y evidencia sin credenciales."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.config import load_settings  # noqa: E402

QUESTION = (
    "Investigá la diferencia entre búsqueda semántica e híbrida RRF. Usá el dataset de "
    "evaluación del módulo 4 para comparar hybrid contra semantic en Precision@5, "
    "Recall@5 y latencia. Recomendá si conviene adoptar el híbrido y explicá las limitaciones."
)


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8078")
    parser.add_argument("--timeout", type=int, default=1800)
    args = parser.parse_args()
    settings = load_settings()
    batch = "load-" + datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    evidence = {
        "batch_id": batch,
        "concurrent_submissions": 5,
        "submitted_at": datetime.now(UTC).isoformat(),
        "model_provider": settings.model_provider,
        "requests": [],
        "jobs": [],
    }
    async with httpx.AsyncClient(
        base_url=args.base_url,
        timeout=15,
        trust_env=False,
        headers={"X-API-Key": settings.api_key.get_secret_value()},
    ) as client:

        async def submit(index):
            start = time.perf_counter()
            response = await client.post("/tasks", json={"question": QUESTION, "batch_id": batch})
            response.raise_for_status()
            assert response.status_code == 202
            job = response.json()
            return {
                "index": index,
                "job_id": job["job_id"],
                "http_status": response.status_code,
                "enqueue_ms": (time.perf_counter() - start) * 1000,
                "initial_status": job["status"],
            }

        evidence["requests"] = await asyncio.gather(*(submit(i) for i in range(5)))
        print("5 peticiones concurrentes aceptadas:", batch, flush=True)
        path = ROOT / "artifacts" / "load_run.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
        previous = {}
        deadline = time.monotonic() + args.timeout
        while time.monotonic() < deadline:
            replies = await asyncio.gather(
                *(client.get("/tasks/" + item["job_id"]) for item in evidence["requests"])
            )
            for reply in replies:
                reply.raise_for_status()
            jobs = [reply.json() for reply in replies]
            for job in jobs:
                if previous.get(job["job_id"]) != job["status"]:
                    print(job["job_id"], job["status"], flush=True)
                    previous[job["job_id"]] = job["status"]
            if all(job["status"] in {"DONE", "FAILED", "REJECTED"} for job in jobs):
                evidence["jobs"] = jobs
                break
            await asyncio.sleep(2)
        else:
            raise TimeoutError("Los trabajos no terminaron dentro del tiempo permitido.")
    evidence["enqueue_p95_ms"] = percentile([r["enqueue_ms"] for r in evidence["requests"]], 0.95)
    evidence["completed_at"] = datetime.now(UTC).isoformat()
    evidence["all_done"] = all(job["status"] == "DONE" for job in evidence["jobs"])
    path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Evidencia en", path, "| todos DONE:", evidence["all_done"], flush=True)
    if not evidence["all_done"]:
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
