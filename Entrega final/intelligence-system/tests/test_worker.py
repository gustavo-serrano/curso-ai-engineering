import asyncio

import fakeredis.aioredis

from app.checkpoints import RedisCheckpointSaver
from app.schemas import ApprovalRequest, TaskRequest
from app.store import JobStore
from app.worker import Worker
from tests.fakes import ScriptedModel, successful_script
from tests.test_api import settings


def test_graph_and_job_survive_new_worker_with_redis_checkpoint(tmp_path):
    async def scenario():
        redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
        config = settings(tmp_path)
        store = JobStore(redis, config)
        await store.setup()
        job = await store.create(
            TaskRequest(
                question="Comparar hybrid contra semantic en módulo cuatro",
                operation="publish_report",
            )
        )
        job_id = str(job.job_id)
        worker = Worker(store, model_factory=lambda _: ScriptedModel(successful_script()))
        await worker.prepare()
        await worker.execute(job_id)
        paused = await store.get(job_id)
        assert paused.status == "WAITING_APPROVAL" and paused.interrupt.critical
        assert not (config.reports_dir / (job_id + ".md")).exists()
        snapshot = await RedisCheckpointSaver(redis, config.redis_prefix).aget_tuple(
            {"configurable": {"thread_id": str(job.conversation_id)}}
        )
        assert snapshot and snapshot.checkpoint["channel_values"]["final_answer"]
        await store.approve(job_id, ApprovalRequest(approved=True, approver="test-human"))
        # Nueva instancia, sin acceso a las respuestas del modelo anterior.
        resumed = Worker(JobStore(redis, config), model_factory=lambda _: ScriptedModel([]))
        await resumed.prepare()
        await resumed.execute(job_id)
        done = await store.get(job_id)
        assert done.status == "DONE"
        assert (config.reports_dir / done.report_path).read_text(encoding="utf-8") == done.answer
        history = [
            item
            async for item in RedisCheckpointSaver(redis, config.redis_prefix).alist(
                {"configurable": {"thread_id": str(job.conversation_id)}}, limit=2
            )
        ]
        assert len(history) == 2
        await redis.aclose()

    asyncio.run(scenario())


def test_rejection_never_writes_report(tmp_path):
    async def scenario():
        redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
        config = settings(tmp_path)
        store = JobStore(redis, config)
        await store.setup()
        job = await store.create(
            TaskRequest(question="Comparar hybrid y semantic en RAG", operation="publish_report")
        )
        worker = Worker(store, model_factory=lambda _: ScriptedModel(successful_script()))
        await worker.prepare()
        await worker.execute(str(job.job_id))
        await store.approve(str(job.job_id), ApprovalRequest(approved=False, approver="test-human"))
        resumed = Worker(store, model_factory=lambda _: ScriptedModel([]))
        await resumed.prepare()
        await resumed.execute(str(job.job_id))
        assert (await store.get(str(job.job_id))).status == "REJECTED"
        assert not list(config.reports_dir.glob("*.md"))
        await redis.aclose()

    asyncio.run(scenario())


def test_failed_worker_marks_terminal_state(tmp_path, monkeypatch):
    async def scenario():
        redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
        config = settings(tmp_path)
        store = JobStore(redis, config)
        await store.setup()
        job = await store.create(TaskRequest(question="Forzar fallo controlado en test"))
        messages = await redis.xreadgroup(
            store.group, "test-consumer", {store.stream: ">"}, count=1
        )
        message_id, fields = messages[0][1][0]
        worker = Worker(store)

        async def fail(_):
            raise RuntimeError("DATO-SENSIBLE-NO-PUBLICAR")

        async def release_lock(*args):
            return 1

        monkeypatch.setattr(worker, "execute", fail)
        monkeypatch.setattr(redis, "eval", release_lock)
        await worker.process_message(message_id, fields)
        saved = await store.get(str(job.job_id))
        assert saved.status == "FAILED" and saved.error == "RuntimeError"
        assert "DATO-SENSIBLE" not in saved.model_dump_json()
        assert (await redis.xpending(store.stream, store.group))["pending"] == 0
        await redis.aclose()

    asyncio.run(scenario())
