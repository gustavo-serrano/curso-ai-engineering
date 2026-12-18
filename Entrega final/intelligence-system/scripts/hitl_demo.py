"""Cliente externo: verifica la pausa antes de aprobar una publicación de práctica."""

import argparse
import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.config import load_settings  # noqa: E402


async def wait_for(client, job_id, statuses, key):
    for _ in range(450):
        response = await client.get("/tasks/" + job_id, headers={"X-API-Key": key})
        response.raise_for_status()
        job = response.json()
        if job["status"] in statuses:
            return job
        if job["status"] == "FAILED":
            raise RuntimeError("El trabajo falló: " + job["error"])
        await asyncio.sleep(2)
    raise TimeoutError("El trabajo no llegó al estado esperado.")


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reject", action="store_true")
    parser.add_argument("--base-url", default="http://127.0.0.1:8078")
    args = parser.parse_args()
    settings = load_settings()
    key = settings.api_key.get_secret_value()
    async with httpx.AsyncClient(base_url=args.base_url, timeout=15, trust_env=False) as client:
        response = await client.post(
            "/tasks",
            headers={"X-API-Key": key},
            json={
                "question": (
                    "Investigá RRF y compará hybrid contra semantic con las métricas del módulo 4."
                ),
                "operation": "publish_report",
                "batch_id": "hitl-demo",
            },
        )
        response.raise_for_status()
        job_id = response.json()["job_id"]
        print("Trabajo crítico:", job_id, flush=True)
        paused = await wait_for(client, job_id, {"WAITING_APPROVAL"}, key)
        assert not (settings.reports_dir / (job_id + ".md")).exists()
        print("WAITING_APPROVAL comprobado; el archivo todavía no existe.", flush=True)
        # Decisión externa explícita para demostrar el protocolo con un informe ficticio.
        response = await client.post(
            f"/tasks/{job_id}/approve",
            headers={"X-Approval-Key": settings.approval_key.get_secret_value()},
            json={"approved": not args.reject, "approver": "demo-external-reviewer"},
        )
        response.raise_for_status()
        result = await wait_for(client, job_id, {"DONE", "REJECTED"}, key)
        if args.reject:
            assert result["status"] == "REJECTED"
            assert not (settings.reports_dir / (job_id + ".md")).exists()
        else:
            assert result["status"] == "DONE"
            assert (settings.reports_dir / result["report_path"]).exists()
        evidence = {
            "created_at": datetime.now(UTC).isoformat(),
            "paused": paused,
            "result": result,
            "approval_from": "external_demo_client",
        }
        path = ROOT / "artifacts" / ("hitl_rejected.json" if args.reject else "hitl_approved.json")
        path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("HITL verificado:", result["status"], flush=True)


if __name__ == "__main__":
    asyncio.run(main())
