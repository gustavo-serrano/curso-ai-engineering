"""Verifica arranque de los cuatro servicios en puertos libres; cerrar el runner antes."""

import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import httpx
from redis.asyncio import Redis

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.run import listening  # noqa: E402


async def main():
    if any(listening(port) for port in (8078, 8079, 6388, 6106)):
        raise RuntimeError("Cerrar el runner; los puertos 8078/8079/6388/6106 deben estar libres.")
    env = {
        **os.environ,
        "REDIS_URL": "redis://127.0.0.1:6388/0",
        "API_PORT": "8079",
        "REDIS_PREFIX": "coder:final:startup:" + uuid4().hex,
        "PHOENIX_ENDPOINT": "http://127.0.0.1:6106/v1/traces",
        "PHOENIX_PROJECT_NAME": "startup-verification",
    }
    (ROOT / ".cache").mkdir(exist_ok=True)
    redis = Redis.from_url(env["REDIS_URL"], decode_responses=True)
    started = time.monotonic()
    with (ROOT / ".cache/startup.log").open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            [sys.executable, "scripts/run.py"],
            cwd=ROOT,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=3) as client:
                for _ in range(180):
                    if process.poll() is not None:
                        raise RuntimeError("Runner terminó; revisar .cache/startup.log.")
                    try:
                        api = await client.get("http://127.0.0.1:8079/health")
                        phoenix = await client.get("http://127.0.0.1:6106/")
                        consumers = await redis.xinfo_consumers(
                            env["REDIS_PREFIX"] + ":queue", "workers"
                        )
                        if api.status_code == phoenix.status_code == 200 and consumers:
                            break
                    except (httpx.HTTPError, ConnectionError, OSError):
                        pass
                    await asyncio.sleep(1)
                else:
                    raise TimeoutError("Servicios no listos dentro de 180 segundos.")
            report = {
                "single_command": "python scripts/run.py",
                "initial_ports_unused": True,
                "api_health": api.json(),
                "phoenix_http_status": phoenix.status_code,
                "redis_ping": await redis.ping(),
                "worker_consumers": len(consumers),
                "startup_seconds": round(time.monotonic() - started, 2),
                "scope": "Native Windows; Redis, Phoenix, API and worker started by runner",
            }
            directory = ROOT / "artifacts"
            directory.mkdir(exist_ok=True)
            (directory / "startup_real.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            print("Arranque completo comprobado:", report["startup_seconds"], "segundos")
        finally:
            await redis.aclose()
            (ROOT / ".cache/stop").touch()
            try:
                await asyncio.to_thread(process.wait, timeout=20)
            except subprocess.TimeoutExpired:
                process.terminate()
                await asyncio.to_thread(process.wait, timeout=10)


if __name__ == "__main__":
    asyncio.run(main())
