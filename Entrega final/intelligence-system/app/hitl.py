"""Pausa antes de publicar. interrupt se mantiene fuera de bloques try/except."""

from __future__ import annotations

import asyncio
from pathlib import Path

from langgraph.types import interrupt


async def human_approval(state: dict) -> dict:
    if state["operation"] != "publish_report":
        return {"human_decision": "not_required"}
    answer = interrupt(
        {
            "action": "publish_report",
            "critical": True,
            "reason": "Escribir un informe es un efecto secundario.",
            "job_id": state["job_id"],
            "preview": state["final_answer"][:500],
        }
    )
    # Sólo se acepta una decisión explícita reanudada por el endpoint protegido.
    if not isinstance(answer, dict) or type(answer.get("approved")) is not bool:
        raise ValueError("La aprobación requiere un booleano explícito.")
    return {"human_decision": "approved" if answer["approved"] else "rejected"}


async def publish_report(state: dict, directory: Path) -> dict:
    if state["operation"] == "publish_report":
        if state["human_decision"] != "approved":
            raise ValueError("No se puede escribir un informe sin aprobación.")
        name = state["job_id"] + ".md"
        destination = directory / name

        def write() -> None:
            directory.mkdir(parents=True, exist_ok=True)
            # Escritura idempotente: un mismo trabajo siempre utiliza el mismo destino.
            temporary = destination.with_suffix(".tmp")
            temporary.write_text(state["final_answer"], encoding="utf-8")
            temporary.replace(destination)

        await asyncio.to_thread(write)
        return {"report_path": name}
    return {"report_path": ""}
