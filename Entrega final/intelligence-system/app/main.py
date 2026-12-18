"""FastAPI sólo valida, encola y consulta Redis. La inferencia vive en otro proceso."""

import secrets
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.config import Settings, load_settings
from app.schemas import ApprovalRequest, ConversationResponse, HealthResponse, Job, TaskRequest
from app.store import JobConflict, JobStore


def create_app(settings: Settings | None = None, *, redis: Redis | None = None) -> FastAPI:
    settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if not settings.api_key.get_secret_value() or not settings.approval_key.get_secret_value():
            raise RuntimeError("Configurar API_KEY y APPROVAL_KEY antes de iniciar la API.")
        connection = redis or Redis.from_url(
            settings.redis_url.get_secret_value(),
            decode_responses=True,
            socket_connect_timeout=5,
            socket_timeout=10,
        )
        app.state.store = JobStore(connection, settings)
        await connection.ping()
        await app.state.store.setup()
        yield
        if redis is None:
            await connection.aclose()

    app = FastAPI(title="Intelligence System · RAG y agentes", version="1.0.0", lifespan=lifespan)

    async def client_key(x_api_key: Annotated[str | None, Header()] = None):
        if not x_api_key or not secrets.compare_digest(
            x_api_key, settings.api_key.get_secret_value()
        ):
            raise HTTPException(401, "Credencial de API inválida.")

    async def approval_key(x_approval_key: Annotated[str | None, Header()] = None):
        if not x_approval_key or not secrets.compare_digest(
            x_approval_key, settings.approval_key.get_secret_value()
        ):
            raise HTTPException(401, "Credencial de aprobación inválida.")

    def store(request: Request) -> JobStore:
        return request.app.state.store

    @app.exception_handler(RedisError)
    async def redis_unavailable(request, error):
        from fastapi.responses import JSONResponse

        return JSONResponse(status_code=503, content={"detail": "Redis no está disponible."})

    @app.get("/health", response_model=HealthResponse)
    async def health(jobs: Annotated[JobStore, Depends(store)]):
        await jobs.redis.ping()
        return {"status": "ok", "redis": "ok"}

    @app.post("/tasks", response_model=Job, status_code=202, dependencies=[Depends(client_key)])
    async def submit(task: TaskRequest, jobs: Annotated[JobStore, Depends(store)]):
        try:
            return await jobs.create(task)
        except KeyError:
            raise HTTPException(404, "Conversación inexistente.") from None
        except JobConflict as error:
            raise HTTPException(409, str(error)) from None

    @app.get(
        "/conversations/{conversation_id}",
        response_model=ConversationResponse,
        dependencies=[Depends(client_key)],
    )
    async def get_conversation(conversation_id: UUID, jobs: Annotated[JobStore, Depends(store)]):
        try:
            return ConversationResponse(
                conversation_id=conversation_id, jobs=await jobs.conversation(str(conversation_id))
            )
        except KeyError:
            raise HTTPException(404, "Conversación inexistente.") from None

    @app.get("/tasks/{job_id}", response_model=Job, dependencies=[Depends(client_key)])
    async def get_task(job_id: UUID, jobs: Annotated[JobStore, Depends(store)]):
        job = await jobs.get(str(job_id))
        if job is None:
            raise HTTPException(404, "Trabajo inexistente.")
        return job

    @app.post(
        "/tasks/{job_id}/approve",
        response_model=Job,
        status_code=202,
        dependencies=[Depends(approval_key)],
    )
    async def approve(
        job_id: UUID, decision: ApprovalRequest, jobs: Annotated[JobStore, Depends(store)]
    ):
        try:
            return await jobs.approve(str(job_id), decision)
        except KeyError:
            raise HTTPException(404, "Trabajo inexistente.") from None
        except JobConflict as error:
            raise HTTPException(409, str(error)) from None

    return app


app = create_app()
