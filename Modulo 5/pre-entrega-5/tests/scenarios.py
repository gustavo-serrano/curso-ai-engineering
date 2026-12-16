"""Escenarios guionados para observar el grafo real con herramientas y SQLite reales."""

from __future__ import annotations

import json

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

from agent import agent_session
from config import Settings
from execution import run_turn
from tests.scripted import ScriptedModel, action


def last_detail(messages: list[BaseMessage]) -> AIMessage:
    assert isinstance(messages[-1], ToolMessage)
    result = json.loads(messages[-1].content)
    assert result["cantidad"] == 3
    assert result["total_centavos"] == 1450000
    return action("detalle_pedido", {"pedido_id": result["ultimo_pedido_id"]}, "detalle-1")


def final_answer(messages: list[BaseMessage]) -> AIMessage:
    assert isinstance(messages[-1], ToolMessage)
    result = json.loads(messages[-1].content)
    assert result["pedido_id"] == "P-1003"
    assert result["estado"] == "enviado"
    return AIMessage(
        content="El cliente 102 tuvo 3 pedidos por ARS $14.500. "
        "El último es P-1003, del 14/12/2026, por ARS $4.000 y está enviado."
    )


def memory_answer(messages: list[BaseMessage]) -> AIMessage:
    # La respuesta sólo se permite si el historial restaurado contiene los datos reales.
    observations = [json.loads(m.content) for m in messages if isinstance(m, ToolMessage)]
    assert any(o.get("cliente_id") == 102 and o.get("fecha") == "2026-12-14" for o in observations)
    return AIMessage(content="El último pedido de ese cliente, P-1003, fue del 14/12/2026.")


def after_error(messages: list[BaseMessage]) -> AIMessage:
    assert isinstance(messages[-1], ToolMessage)
    observation = json.loads(messages[-1].content)
    assert observation["ok"] is False
    assert observation["error"]["code"] == "PEDIDO_NO_ENCONTRADO"
    return action("buscar_pedidos", {"cliente_id": 102}, "corregir-1")


async def multistep(settings: Settings) -> dict:
    model = ScriptedModel(
        [
            action("buscar_pedidos", {"cliente_id": 102}, "resumen-1"),
            last_detail,
            final_answer,
        ]
    )
    async with agent_session(settings, model=model) as graph:
        return await run_turn(
            graph,
            "¿Cuántos pedidos tuvo el cliente 102, cuál fue el total "
            "y en qué estado está el último?",
            thread_id="ejemplo-102",
            mode="simulado_modelo_guionado",
        )


async def memory(settings: Settings) -> dict:
    async with agent_session(settings, model=ScriptedModel([memory_answer])) as graph:
        return await run_turn(
            graph,
            "¿Y qué fecha tuvo el último pedido de ese cliente?",
            thread_id="ejemplo-102",
            mode="simulado_modelo_guionado",
        )


async def recovery(settings: Settings) -> dict:
    model = ScriptedModel(
        [
            action("detalle_pedido", {"pedido_id": "P-9999"}, "inexistente-1"),
            after_error,
            last_detail,
            final_answer,
        ]
    )
    async with agent_session(settings, model=model) as graph:
        return await run_turn(
            graph,
            "Consultá P-9999 del cliente 102; si no existe, obtené su último pedido real.",
            thread_id="ejemplo-error",
            mode="simulado_modelo_guionado",
        )
