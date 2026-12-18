"""Checkpointer asíncrono real sobre Redis estándar, sin requerir RedisJSON/RediSearch.

Implementa el contrato BaseCheckpointSaver y serialización JsonPlus con lista explícita
de modelos admitidos. Usa hashes y sorted sets; no depende de SQLite ni de memoria local.
"""

from __future__ import annotations

import base64
import json
from collections.abc import AsyncIterator, Sequence
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    WRITES_IDX_MAP,
    BaseCheckpointSaver,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
)
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from redis.asyncio import Redis

import app.orchestrator.state as state_models


class RedisCheckpointSaver(BaseCheckpointSaver[int]):
    def __init__(self, redis: Redis, prefix: str):
        allowed = [
            (state_models.__name__, name)
            for name in (
                "Source",
                "MethodMetrics",
                "AnalysisReport",
                "Contribution",
                "Decision",
                "ResearchPlan",
                "AnalysisPlan",
                "Synthesis",
            )
        ]
        super().__init__(serde=JsonPlusSerializer(allowed_msgpack_modules=allowed))
        self.redis = redis
        self.prefix = prefix + ":cp"

    def _keys(self, config: RunnableConfig) -> tuple[str, str, str | None]:
        values = config["configurable"]
        thread = str(values["thread_id"])
        namespace = str(values.get("checkpoint_ns", ""))
        # Componentes codificados para evitar colisiones entre separadores de namespaces.
        encoded = base64.urlsafe_b64encode(json.dumps([thread, namespace]).encode()).decode()
        return self.prefix + ":" + encoded, namespace, values.get("checkpoint_id")

    def _encode(self, value: Any) -> str:
        kind, content = self.serde.dumps_typed(value)
        return json.dumps([kind, base64.b64encode(content).decode()])

    def _decode(self, value: str) -> Any:
        kind, content = json.loads(value)
        return self.serde.loads_typed((kind, base64.b64decode(content)))

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: dict,
    ) -> RunnableConfig:
        base, namespace, parent_id = self._keys(config)
        checkpoint_id = checkpoint["id"]
        payload = {
            "checkpoint": self._encode(checkpoint),
            "metadata": self._encode(metadata),
            "parent_id": parent_id or "",
        }
        async with self.redis.pipeline(transaction=True) as pipe:
            pipe.hset(base + ":" + checkpoint_id, mapping=payload)
            # UUIDv6/7 de LangGraph son ordenables; lexicographic ordering sin redondeo temporal.
            pipe.zadd(base + ":history", {checkpoint_id: 0})
            await pipe.execute()
        return {
            "configurable": {
                "thread_id": config["configurable"]["thread_id"],
                "checkpoint_ns": namespace,
                "checkpoint_id": checkpoint_id,
            }
        }

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        base, namespace, checkpoint_id = self._keys(config)
        if checkpoint_id is None:
            latest = await self.redis.zrevrange(base + ":history", 0, 0)
            if not latest:
                return None
            checkpoint_id = latest[0]
        data = await self.redis.hgetall(base + ":" + checkpoint_id)
        if not data:
            return None
        resolved: RunnableConfig = {
            "configurable": {
                "thread_id": config["configurable"]["thread_id"],
                "checkpoint_ns": namespace,
                "checkpoint_id": checkpoint_id,
            }
        }
        parent = None
        if data["parent_id"]:
            parent = {
                "configurable": {**resolved["configurable"], "checkpoint_id": data["parent_id"]}
            }
        writes = await self.redis.hgetall(base + ":" + checkpoint_id + ":writes")
        pending = [
            (item["task_id"], item["channel"], self._decode(item["value"]))
            for item in (json.loads(value) for _, value in sorted(writes.items()))
        ]
        return CheckpointTuple(
            resolved,
            self._decode(data["checkpoint"]),
            self._decode(data["metadata"]),
            parent,
            pending,
        )

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        base, _, checkpoint_id = self._keys(config)
        if checkpoint_id is None:
            raise ValueError("Falta checkpoint_id para escrituras pendientes.")
        async with self.redis.pipeline(transaction=True) as pipe:
            for index, (channel, value) in enumerate(writes):
                write_index = WRITES_IDX_MAP.get(channel, index)
                payload = json.dumps(
                    {
                        "task_id": task_id,
                        "channel": channel,
                        "value": self._encode(value),
                        "task_path": task_path,
                    }
                )
                field = f"{task_id}:{write_index}"
                key = base + ":" + checkpoint_id + ":writes"
                if write_index < 0:
                    pipe.hset(key, field, payload)
                else:
                    pipe.hsetnx(key, field, payload)
            await pipe.execute()

    async def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        if config is None:
            raise ValueError("La consulta de checkpoints requiere thread_id.")
        base, _, _ = self._keys(config)
        ids = await self.redis.zrevrange(base + ":history", 0, -1)
        before_id = before["configurable"].get("checkpoint_id") if before else None
        count = 0
        for checkpoint_id in ids:
            if before_id and checkpoint_id >= before_id:
                continue
            result = await self.aget_tuple(
                {"configurable": {**config["configurable"], "checkpoint_id": checkpoint_id}}
            )
            if result and (
                not filter or all(result.metadata.get(k) == v for k, v in filter.items())
            ):
                if limit is not None and count >= limit:
                    break
                yield result
                count += 1

    async def adelete_thread(self, thread_id: str) -> None:
        # Sólo elimina claves del hilo explícito, nunca FLUSHDB/FLUSHALL.
        async for key in self.redis.scan_iter(match=self.prefix + ":*:history"):
            encoded = key.removeprefix(self.prefix + ":").removesuffix(":history")
            stored_thread, namespace = json.loads(base64.urlsafe_b64decode(encoded))
            if stored_thread == thread_id:
                base, _, _ = self._keys(
                    {"configurable": {"thread_id": thread_id, "checkpoint_ns": namespace}}
                )
                ids = await self.redis.zrange(key, 0, -1)
                keys = [
                    key,
                    *[base + ":" + cid for cid in ids],
                    *[base + ":" + cid + ":writes" for cid in ids],
                ]
                await self.redis.delete(*keys)
