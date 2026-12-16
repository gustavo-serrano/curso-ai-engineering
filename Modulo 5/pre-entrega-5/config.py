"""Configuración local del módulo; no busca archivos .env de otras entregas."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

BASE_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Settings:
    api_key: str = field(default="", repr=False)
    model: str = "gpt-5.4-mini"
    recursion_limit: int = 10
    max_context_tokens: int = 6000
    storage_dir: Path = BASE_DIR / "storage"

    def __post_init__(self) -> None:
        if not 2 <= self.recursion_limit <= 50:
            raise ValueError("RECURSION_LIMIT debe estar entre 2 y 50.")
        if not 512 <= self.max_context_tokens <= 16000:
            raise ValueError("MAX_CONTEXT_TOKENS debe estar entre 512 y 16000.")
        if not self.model.strip():
            raise ValueError("OPENAI_MODEL no puede estar vacío.")

    @property
    def checkpoints_path(self) -> Path:
        return self.storage_dir / "checkpoints.sqlite"

    @property
    def orders_path(self) -> Path:
        return self.storage_dir / "pedidos.sqlite"

    def require_key(self) -> str:
        if not self.api_key.strip():
            raise ValueError("Falta OPENAI_API_KEY en el .env local del módulo 5.")
        return self.api_key.strip()


def load_settings() -> Settings:
    values = {**dotenv_values(BASE_DIR / ".env", interpolate=False), **os.environ}
    try:
        return Settings(
            api_key=values.get("OPENAI_API_KEY") or "",
            model=values.get("OPENAI_MODEL") or "gpt-5.4-mini",
            recursion_limit=int(values.get("RECURSION_LIMIT") or "10"),
            max_context_tokens=int(values.get("MAX_CONTEXT_TOKENS") or "6000"),
        )
    except ValueError:
        raise ValueError(
            "Configuración inválida; revisá los valores del .env del módulo 5."
        ) from None
