"""Prueba optativa con servidor Redis real, bajo un prefijo aislado y sin LLM remoto."""

import asyncio
import os

import pytest
from redis.asyncio import Redis

from app.schemas import ApprovalRequest, TaskRequest
from app.store import JobStore
from app.worker import Worker
from tests.fakes import ScriptedModel, successful_script
from tests.test_api import settings


@pytest.mark.skipif(os.environ.get("RUN_REDIS_TESTS") != "1", reason="Requiere Redis real.")
def test_redis_real_retains_checkpoint_across_connections(tmp_path):
    async def scenario():
        config = settings(tmp_path)
        redis = Redis.from_url("redis://127.0.0.1:6387/0", decode_responses=True)
        job_id = None
        try:
            store = JobStore(redis, config)
            await store.setup()
            job = await store.create(
                TaskRequest(
                    question="Comparar hybrid contra semantic en RAG", operation="publish_report"
                )
            )
            job_id = str(job.job_id)
            worker = Worker(store, model_factory=lambda _: ScriptedModel(successful_script()))
            await worker.prepare()
            await worker.execute(job_id)
            assert (await store.get(job_id)).status == "WAITING_APPROVAL"
            await redis.aclose()
            # Conexión y worker completamente nuevos; el modelo no tiene respuestas guionadas.
            redis = Redis.from_url("redis://127.0.0.1:6387/0", decode_responses=True)
            store = JobStore(redis, config)
            await store.approve(job_id, ApprovalRequest(approved=True, approver="integration-test"))
            resumed = Worker(store, model_factory=lambda _: ScriptedModel([]))
            await resumed.prepare()
            await resumed.execute(job_id)
            assert (await store.get(job_id)).status == "DONE"
            assert (config.reports_dir / (job_id + ".md")).exists()
        finally:
            # La limpieza sólo abarca el prefijo UUID propio de esta prueba.
            assert config.redis_prefix.startswith("test:")
            keys = [key async for key in redis.scan_iter(match=config.redis_prefix + ":*")]
            if keys:
                await redis.delete(*keys)
            await redis.aclose()

    asyncio.run(scenario())
