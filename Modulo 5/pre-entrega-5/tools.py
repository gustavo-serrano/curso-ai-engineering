"""Contratos descriptivos de herramientas; no interpretan ni enrutan prompts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

from langchain_core.tools import BaseTool, tool
from pydantic import Field

from database import read_database


def as_json(value: dict[str, object]) -> str:
    return json.dumps(value, ensure_ascii=False)


def error_result(code: str, message: str) -> str:
    return as_json({"ok": False, "error": {"code": code, "message": message, "retryable": False}})


def make_tools(database_path: Path) -> list[BaseTool]:
    @tool
    async def buscar_cliente(nombre: Annotated[str, Field(min_length=1, max_length=100)]) -> str:
        """Busca clientes ficticios por nombre completo o una parte del nombre.

        Usar cuando el usuario da un nombre y necesitás su cliente_id para consultar pedidos.
        No usar si ya conocés el ID. La búsqueda ignora mayúsculas pero conserva tildes.
        Devuelve candidatos con cliente_id y nombre, y el indicador requiere_aclaracion.
        Si hay más de un candidato, preguntá al usuario cuál es antes de consultar pedidos.
        Si no hay coincidencias, pedí el ID o un nombre corregido; no inventes un cliente.
        Esta herramienta no devuelve pedidos, importes ni estados de envío.
        """
        term = nombre.strip().casefold()
        if not term:
            return error_result("NOMBRE_VACIO", "Pedí un nombre o cliente_id al usuario.")
        async with read_database(database_path) as db:
            async with db.execute(
                "SELECT id, nombre FROM clientes WHERE instr(normalizado, ?) > 0 ORDER BY id",
                (term,),
            ) as cursor:
                rows = list(await cursor.fetchall())
        return as_json(
            {
                "ok": True,
                "clientes": [{"cliente_id": row["id"], "nombre": row["nombre"]} for row in rows],
                "requiere_aclaracion": len(rows) != 1,
            }
        )

    @tool
    async def buscar_pedidos(cliente_id: Annotated[int, Field(strict=True, gt=0)]) -> str:
        """Consulta cantidad y total de pedidos de un cliente identificado por cliente_id.

        Devuelve nombre, cantidad, total_centavos, moneda ARS y ultimo_pedido_id.
        Los importes son centavos enteros: dividí por 100 para expresarlos en pesos.
        ultimo_pedido_id corresponde a la fecha más reciente, con ID como desempate.
        NO incluye el estado ni otros detalles del último pedido: para obtenerlos debés
        llamar después a detalle_pedido usando exactamente el ultimo_pedido_id obtenido.
        Un cliente existente sin pedidos devuelve cantidad=0, total=0 y último ID nulo.
        CLIENTE_NO_ENCONTRADO significa que debés pedir el ID correcto o buscar por nombre.
        No adivines IDs ni reintentes sin cambios un error no recuperable.
        """
        async with read_database(database_path) as db:
            async with db.execute("SELECT nombre FROM clientes WHERE id = ?", (cliente_id,)) as cur:
                client = await cur.fetchone()
            if client is None:
                return error_result("CLIENTE_NO_ENCONTRADO", "Pedí el ID correcto o un nombre.")
            async with db.execute(
                "SELECT COUNT(*) AS cantidad, COALESCE(SUM(total_centavos), 0) AS total "
                "FROM pedidos WHERE cliente_id = ?",
                (cliente_id,),
            ) as cur:
                summary = await cur.fetchone()
            async with db.execute(
                "SELECT id FROM pedidos WHERE cliente_id = ? ORDER BY fecha DESC, id DESC LIMIT 1",
                (cliente_id,),
            ) as cur:
                last = await cur.fetchone()
        assert summary is not None
        return as_json(
            {
                "ok": True,
                "cliente_id": cliente_id,
                "nombre": client["nombre"],
                "cantidad": summary["cantidad"],
                "total_centavos": summary["total"],
                "moneda": "ARS",
                "ultimo_pedido_id": last["id"] if last else None,
            }
        )

    @tool
    async def detalle_pedido(pedido_id: Annotated[str, Field(pattern=r"^P-\d{4}$")]) -> str:
        """Obtiene fecha, importe y estado por ID de pedido: P- seguido de 4 dígitos.

        Usar para responder por el último pedido DESPUÉS de obtener ultimo_pedido_id de
        buscar_pedidos, o cuando el usuario proporciona directamente un pedido_id válido.
        Devuelve pedido_id, cliente_id, fecha, total_centavos, moneda ARS y estado.
        PEDIDO_NO_ENCONTRADO no implica que un cliente no tenga pedidos: si conocés su
        cliente_id, consultá buscar_pedidos para obtener un ID correcto y volvé a intentar
        detalle_pedido con ese ID. Si falta el cliente, pedí aclaración al usuario.
        """
        async with read_database(database_path) as db:
            async with db.execute("SELECT * FROM pedidos WHERE id = ?", (pedido_id,)) as cur:
                row = await cur.fetchone()
        if row is None:
            return error_result(
                "PEDIDO_NO_ENCONTRADO",
                "Si conocés cliente_id, consultá buscar_pedidos y usá su ultimo_pedido_id; "
                "si no, pedí aclaración. No repitas el mismo ID inexistente.",
            )
        return as_json(
            {
                "ok": True,
                "pedido_id": row["id"],
                "cliente_id": row["cliente_id"],
                "fecha": row["fecha"],
                "total_centavos": row["total_centavos"],
                "moneda": "ARS",
                "estado": row["estado"],
            }
        )

    return [buscar_cliente, buscar_pedidos, detalle_pedido]
