"""Configuración independiente. El backend local predeterminado no requiere API key."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from app.config import ROOT
from app.config import Settings as ServiceSettings

DEFAULTS = ServiceSettings()


@dataclass(frozen=True)
class Settings:
    provider: str = DEFAULTS.model_provider
    ollama_model: str = DEFAULTS.ollama_model
    ollama_base_url: str = DEFAULTS.ollama_base_url
    openai_model: str = DEFAULTS.openai_model
    api_key: str = field(default="", repr=False)
    max_delegations: int = 6
    recursion_limit: int = 24
    max_input_tokens: int = 5500
    max_model_calls: int = 16
    data_dir: Path = ROOT / "data"
    storage_dir: Path = ROOT / "storage"

    def __post_init__(self) -> None:
        if self.provider not in {"ollama", "openai"}:
            raise ValueError("MODEL_PROVIDER debe ser ollama u openai.")
        if not 2 <= self.max_delegations <= 10 or not 8 <= self.recursion_limit <= 40:
            raise ValueError("Límites de delegación o recursión fuera de rango.")
        if not 1000 <= self.max_input_tokens <= 5500 or not 4 <= self.max_model_calls <= 30:
            raise ValueError("Presupuesto de contexto o llamadas fuera de rango.")
        url = urlparse(self.ollama_base_url)
        if (
            url.scheme != "http"
            or url.hostname not in {"localhost", "127.0.0.1", "::1", "host.docker.internal"}
            or url.username
            or url.password
            or url.query
            or url.fragment
            or url.path not in {"", "/"}
        ):
            raise ValueError("Ollama debe usar una URL HTTP local sin credenciales.")
