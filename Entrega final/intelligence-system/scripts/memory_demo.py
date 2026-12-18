"""Verificación en dos fases: preparar, reiniciar el servidor y consultar otra vez."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.config import load_settings  # noqa: E402
from scripts.hitl_demo import wait_for  # noqa: E402


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--base-url", default="http://127.0.0.1:8078")
    args = parser.parse_args()
    settings = load_settings()
    key = settings.api_key.get_secret_value()
    path = ROOT / "artifacts/memory_before_restart.json"
    async with httpx.AsyncClient(base_url=args.base_url, trust_env=False, timeout=20) as client:
        if args.prepare:
            load = json.loads((ROOT / "artifacts/load_run.json").read_text(encoding="utf-8"))
            first = next(job for job in load["jobs"] if job["status"] == "DONE")
            reply = await client.get(
                "/conversations/" + first["conversation_id"], headers={"X-API-Key": key}
            )
            reply.raise_for_status()
            path.write_text(
                json.dumps(reply.json(), ensure_ascii=False, indent=2), encoding="utf-8"
            )
            print("Guardada conversación; reiniciar runner/API/worker y ejecutar sin --prepare.")
            return
        before = json.loads(path.read_text(encoding="utf-8"))
        reply = await client.get(
            "/conversations/" + before["conversation_id"], headers={"X-API-Key": key}
        )
        reply.raise_for_status()
        recovered = reply.json()
        assert recovered == before
        reply = await client.post(
            "/tasks",
            headers={"X-API-Key": key},
            json={
                "question": "¿Qué limitaciones tiene esa comparación y conviene adoptarlo?",
                "conversation_id": before["conversation_id"],
                "batch_id": "memory-after-restart",
            },
        )
        reply.raise_for_status()
        result = await wait_for(client, reply.json()["job_id"], {"DONE"}, key)
        evidence = {
            "before_restart": before,
            "recovered_after_restart": recovered,
            "followup": result,
            "same_conversation": True,
            "restart_step": "Runner detenido y vuelto a iniciar entre las dos fases.",
        }
        (ROOT / "artifacts/memory_restart.json").write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print("Memoria recuperada y nueva consulta completada:", result["job_id"])


if __name__ == "__main__":
    asyncio.run(main())
