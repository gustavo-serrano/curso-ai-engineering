import asyncio

import fakeredis.aioredis
import httpx

from app.checkpoints import RedisCheckpointSaver
from app.main import create_app
from app.schemas import TaskRequest
from app.store import JobStore
from app.worker import Worker
from tests.fakes import ScriptedModel, successful_script
from tests.test_api import settings


def test_followup_reuses_checkpoint_after_new_worker_and_clears_old_contributions(tmp_path):
    async def scenario():
        redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
        config = settings(tmp_path)
        store = JobStore(redis, config)
        await store.setup()
        first = await store.create(TaskRequest(question="Comparar hybrid contra semantic en RAG"))
        first_worker = Worker(store, model_factory=lambda _: ScriptedModel(successful_script()))
        await first_worker.prepare()
        await first_worker.execute(str(first.job_id))
        assert (await store.get(str(first.job_id))).status == "DONE"
        followup = await store.create(
            TaskRequest(
                question="¿Qué limitaciones tenía esa comparación?",
                conversation_id=first.conversation_id,
            )
        )
        model = ScriptedModel(successful_script())
        seen = []
        original = model.generate

        async def capture(*args, **kwargs):
            seen.append(args[2])
            return await original(*args, **kwargs)

        model.generate = capture
        new_worker = Worker(JobStore(redis, config), model_factory=lambda _: model)
        await new_worker.prepare()
        await new_worker.execute(str(followup.job_id))
        assert (await store.get(str(followup.job_id))).status == "DONE"
        assert first.question in seen[0]["previous_context"]
        checkpoint = await RedisCheckpointSaver(redis, config.redis_prefix).aget_tuple(
            {"configurable": {"thread_id": str(first.conversation_id)}}
        )
        values = checkpoint.checkpoint["channel_values"]
        assert values["job_id"] == str(followup.job_id)
        assert len(values["contributions"]) == 2  # no se reutiliza un análisis obsoleto
        assert len(values["messages"]) == 4
        assert len(await store.conversation(str(first.conversation_id))) == 2
        await redis.aclose()

    asyncio.run(scenario())


def test_conversation_serialization_and_typed_api_contract(tmp_path):
    async def scenario():
        redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
        app = create_app(settings(tmp_path), redis=redis)
        key = {"X-API-Key": "test-client"}
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app), base_url="http://test"
            ) as client:
                first = (
                    await client.post("/tasks", headers=key, json={"question": "Investigar RAG"})
                ).json()
                follow = {"question": "Otra consulta", "conversation_id": first["conversation_id"]}
                assert (await client.post("/tasks", headers=key, json=follow)).status_code == 409
                assert (
                    await client.get("/conversations/" + first["conversation_id"], headers=key)
                ).json()["jobs"][0]["status"] == "PENDING"
                assert (
                    await client.post(
                        "/tasks", headers=key, json={"question": "RAG", "unexpected": 1}
                    )
                ).status_code == 422
                assert (
                    await client.post(
                        "/tasks/" + first["job_id"] + "/approve",
                        headers={"X-Approval-Key": "test-approver"},
                        json={"approved": "yes", "approver": "test"},
                    )
                ).status_code == 422
        await redis.aclose()

    asyncio.run(scenario())
