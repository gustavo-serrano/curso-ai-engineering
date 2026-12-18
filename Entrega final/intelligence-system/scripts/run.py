"""Un comando para iniciar el sistema local; Ctrl+C cierra sólo sus procesos hijos."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.config import load_settings  # noqa: E402


def listening(port: int) -> bool:
    with socket.socket() as sock:
        sock.settimeout(1)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def main() -> None:
    os.chdir(ROOT)
    subprocess.run([sys.executable, "scripts/init_env.py"], check=True)
    settings = load_settings()
    if not listening(11434):
        raise SystemExit("Iniciar Ollama primero (ollama serve). El modelo debe estar descargado.")
    (ROOT / ".cache").mkdir(exist_ok=True)
    stop_flag = ROOT / ".cache/stop"
    stop_flag.unlink(missing_ok=True)
    (ROOT / "storage/redis").mkdir(parents=True, exist_ok=True)
    children = []
    handles = []
    env = {
        **os.environ,
        "PYTHONUTF8": "1",
        "LANGSMITH_TRACING": "false",
        "LANGCHAIN_TRACING_V2": "false",
        "PHOENIX_HOST": "127.0.0.1",
        "PHOENIX_WORKING_DIR": str(ROOT / "storage/phoenix"),
        "PHOENIX_ALLOW_EXTERNAL_RESOURCES": "false",
        "PHOENIX_TELEMETRY_ENABLED": "false",
        "PHOENIX_DISABLE_AGENT_ASSISTANT": "true",
        "PHOENIX_ENABLE_MCP_SERVER": "false",
        "PHOENIX_ALLOWED_SANDBOX_PROVIDERS": "NONE",
    }

    def start(name: str, command: list[str]) -> None:
        log = (ROOT / ".cache" / (name + ".log")).open("a", encoding="utf-8")
        handles.append(log)
        process = subprocess.Popen(
            command,
            cwd=ROOT,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        children.append((name, process))

    try:
        redis_url = urlparse(settings.redis_url.get_secret_value())
        redis_port = redis_url.port or 6379
        if redis_url.hostname not in {"127.0.0.1", "localhost"}:
            raise SystemExit(
                "El runner nativo usa Redis local; para otro host iniciar servicios a mano."
            )
        if not listening(redis_port):
            executable = shutil.which("redis-server")
            if executable is None and sys.platform == "win32":
                portable = ROOT / ".cache/redis/Redis-8.12.2-Windows-x64-msys2/redis-server.exe"
                if not portable.exists():
                    subprocess.run(["pwsh", "-File", "scripts/setup_redis_windows.ps1"], check=True)
                executable = str(portable)
            if executable is None:
                raise SystemExit("Instalar redis-server o usar Docker Compose.")
            config_file = ROOT / ".cache/redis-local.conf"
            config_file.write_text(
                f"bind 127.0.0.1\nport {redis_port}\nprotected-mode yes\n"
                'dir storage/redis\nappendonly yes\nappendfsync always\nsave ""\n',
                encoding="utf-8",
            )
            start("redis", [executable, ".cache/redis-local.conf"])
        phoenix_port = urlparse(settings.phoenix_endpoint).port or 6006
        env.setdefault("PHOENIX_GRPC_PORT", str(phoenix_port + 1))
        if not listening(phoenix_port):
            start(
                "phoenix",
                [sys.executable, "-m", "phoenix.server.main", "serve", "--port", str(phoenix_port)],
            )
        # Redis necesita unos instantes antes del lifespan de FastAPI.
        deadline = time.monotonic() + 30
        while not listening(redis_port):
            if any(process.poll() is not None for _, process in children):
                raise RuntimeError("Un servicio no inició; revisar los logs de .cache/.")
            if time.monotonic() > deadline:
                raise RuntimeError("Redis no inició; revisar .cache/redis.log.")
            time.sleep(0.2)
        if listening(settings.api_port):
            raise RuntimeError("El puerto de la API está ocupado; detenerla o cambiar API_PORT.")
        start(
            "api",
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(settings.api_port),
                "--no-access-log",
            ],
        )
        start("worker", [sys.executable, "-m", "app.worker"])
        print(f"API: http://127.0.0.1:{settings.api_port}/docs", flush=True)
        print(
            f"Phoenix: http://127.0.0.1:{phoenix_port} · proyecto {settings.phoenix_project_name}",
            flush=True,
        )
        print("El worker prepara los embeddings. Logs en .cache/. Ctrl+C para cerrar.", flush=True)
        while not stop_flag.exists():
            for name, process in children:
                if process.poll() is not None:
                    raise RuntimeError(f"Terminó {name}; revisar .cache/{name}.log.")
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        for _, process in reversed(children):
            if process.poll() is None:
                process.terminate()
        for _, process in children:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        for handle in handles:
            handle.close()


if __name__ == "__main__":
    main()
