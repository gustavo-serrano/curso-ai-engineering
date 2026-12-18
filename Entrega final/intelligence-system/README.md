# The Intelligence System · Entrega final

Sistema local de investigación técnica: **RAG híbrido + supervisor multiagente +
FastAPI asíncrona + memoria Redis + trazas Phoenix**. Integra y refactoriza los
módulos 3/4, 6 y 7 en un proyecto independiente con Python 3.12.

Caso de uso: investigar recuperación RAG, calcular métricas sobre el experimento
del curso y recomendar una estrategia con fuentes y limitaciones. Por ejemplo:

> Investigá la diferencia entre búsqueda semántica e híbrida RRF. Usá el dataset
> del módulo 4 para comparar Precision@5, Recall@5 y latencia. ¿Conviene adoptar
> el híbrido? Explicá las limitaciones.

El investigador recupera conocimiento específico; el analista calcula desde los
datos, y el supervisor decide delegar, pedir refinamientos o sintetizar. La API
devuelve un identificador sin esperar la inferencia. Una consulta posterior puede
continuar la conversación usando `conversation_id`, incluso después de reiniciar.

## Inicio con una instrucción

Requisitos: Python **3.12**, PowerShell 7 en Windows, y
[Ollama](https://ollama.com/download) ejecutándose con `qwen2.5:3b` descargado
(`ollama pull qwen2.5:3b`). Entrar a esta carpeta y ejecutar:

```powershell
pwsh -File run.ps1
```

El script crea el venv e instala dependencias si todavía no existe, genera `.env`
con dos credenciales aleatorias, prepara Redis portátil cuando es necesario e
inicia Redis, Phoenix, API y worker. La primera preparación de E5 descarga pesos
públicos de Hugging Face. No se necesita una API key de inferencia paga.

| Servicio | Dirección local predeterminada |
|---|---|
| Swagger / OpenAPI | [http://127.0.0.1:8078/docs](http://127.0.0.1:8078/docs) |
| Health | [http://127.0.0.1:8078/health](http://127.0.0.1:8078/health) |
| Phoenix | [http://127.0.0.1:6006](http://127.0.0.1:6006) |
| Redis | `127.0.0.1:6387`, prefijo `coder:final` |

Esperar el arranque de la API y la carga del encoder en `.cache/worker.log`.
Durante esa carga los trabajos pueden permanecer `PENDING`. Los logs están en
`.cache/`; Ctrl+C cierra los procesos iniciados por el runner. También se puede
crear el archivo `.cache/stop` para pedir su cierre. Servicios que ya estaban
escuchando, como un Redis existente, se reutilizan y no se detienen.

En Linux, con `redis-server`, Python 3.12 y Ollama instalados: `sh run.sh`.
El recorrido verificado es Windows. Redis portátil es un
[port comunitario](https://github.com/redis-windows/redis-windows/releases/tag/8.12.2)
descargado dentro de `.cache` con SHA-256 verificado; no instala servicios del SO.

### Instalación manual o Docker

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe scripts/init_env.py
.\.venv\Scripts\python.exe scripts/run.py
```

Para Docker, después de generar `.env`: `docker compose up --build`. Incluye
Redis oficial con AOF, Phoenix, API, worker y volúmenes para datos y modelos.
Ollama sigue en el host, accesible desde el contenedor mediante
`host.docker.internal:11434`; ajustar su red si fuera necesario. **Compose no se
ejecutó en el equipo de verificación**, que no tiene Docker. La evidencia usa el
runner nativo. Phoenix queda sin login con su puerto publicado sólo en localhost.

## Configuración

Todas las opciones operativas se cargan desde el `.env` de esta carpeta o desde
variables del proceso, que tienen precedencia. No se buscan claves en otros módulos.
No sobrescribir el `.env` generado con `.env.example`: la plantilla no tiene claves.

| Variable | Función |
|---|---|
| `API_KEY` / `APPROVAL_KEY` | enviar/leer tareas y aprobar publicaciones, por separado |
| `REDIS_URL`, `REDIS_PREFIX` | conexión y aislamiento de jobs/checkpoints |
| `API_PORT` | puerto del runner nativo |
| `MODEL_PROVIDER`, `OLLAMA_MODEL`, `OLLAMA_BASE_URL` | backend y modelo generativo |
| `OPENAI_API_KEY`, `OPENAI_MODEL` | alternativa implementada; no probada con saldo |
| `EMBEDDING_MODEL`, `EMBEDDING_REVISION`, `EMBEDDING_DIMENSION` | contrato del encoder |
| `EMBEDDING_CACHE_DIR`, `EMBEDDING_OFFLINE` | caché local; modo offline tras descargar pesos |
| `CHUNK_TOKENS`, `RAG_TOP_K`, `RRF_K`, `RAG_MIN_COSINE` | fragmentación y recuperación |
| `PHOENIX_ENDPOINT`, `PHOENIX_PROJECT_NAME` | colector y proyecto de trazas |
| `WORKER_CONCURRENCY`, `JOB_TIMEOUT_SECONDS`, `LEASE_SECONDS`, `MAX_ATTEMPTS` | ejecución y recuperación |

Los identificadores de modelos y sus revisiones tienen valores predeterminados
en configuración y se pueden cambiar por entorno. No hay IDs de índices remotos
embebidos en la lógica. Esta entrega usa almacenamiento vectorial local; no exige
Pinecone ni su API key. Cambiar encoder, revisión o chunking reconstruye el índice.

## Grafo y flujo

```mermaid
flowchart TD
    U[Usuario o proceso] -->|POST /tasks| API[FastAPI · 202 + job_id]
    API --> Q[(Redis Streams + jobs + conversaciones)]
    Q --> W[Worker async separado]
    W --> S[Supervisor LLM]
    S -->|investigar o refinar| R[Investigador]
    R --> H[RAG: E5 + BM25 + RRF]
    H --> R
    R --> S
    S -->|analizar| A[Analista + herramienta de cálculo]
    A --> S
    S -->|suficiente| V[Validación de aportes y revisiones]
    V -->|corregir| S
    V -->|válido| F[Síntesis con citas y tabla calculada]
    S -->|sin evidencia o límite| X[FAILED]
    F --> C{Operación crítica}
    C -->|analyze| D[DONE]
    C -->|publish_report| I[interrupt · WAITING_APPROVAL]
    I -->|POST /tasks/id/approve| API
    W -->|Command resume| P{Decisión externa}
    P -->|aprobar| E[Informe idempotente por job_id]
    P -->|rechazar| N[REJECTED sin archivo]
    E --> D
    W <-->|thread_id = conversation_id| CP[(Checkpoints Redis)]
    W -. nodos, herramientas, LLM, tokens .-> PH[Phoenix / OpenTelemetry]
```

El supervisor propone las rutas con un contrato Pydantic. Las precondiciones
evitan analizar antes de descubrir datos o sintetizar sin validación; no se
clasifica el texto del usuario con rutas manuales por palabras. Los aportes
registran autor, revisión, herramienta, parámetros y fuentes. Si el investigador
refina un aporte, el análisis de otra revisión se considera obsoleto.

Hay seis delegaciones como máximo y `recursion_limit=32`. Cada instancia del
modelo permite hasta dieciséis llamadas, controla aproximadamente el contexto
y limita la salida. Un timeout por trabajo y un límite de recuperaciones evitan
esperas infinitas. No se ofrece un presupuesto financiero global persistido.

## RAG y fuentes

`app/rag.py` indexa ocho documentos técnicos originales del módulo 4 y tres
fuentes sobre recuperación y evaluación. Usa E5 multilingüe real en CPU,
prefijos `query:` / `passage:`, vectores normalizados y dimensión verificada.
La [documentación de Sentence Transformers](https://www.sbert.net/examples/sentence_transformer/applications/computing-embeddings/README.html)
explica los prefijos asimétricos. El código rechaza entradas que exceden la
ventana del encoder; no las trunca silenciosamente.

Los chunks se dividen por separadores con una medida de tokens del encoder:
máximo 220 y solapamiento objetivo 30. E5 y BM25 generan rankings separados de
hasta veinte candidatos; RRF fusiona `0,5 / (60 + posición)` por ranking elegible.
Los scores de cosine y BM25 no se suman entre sí. Se deduplica por fuente y se
entregan hasta tres fuentes distintas con texto, referencia, ID de chunk,
scores y versión del corpus. SQLite conserva vectores y metadatos mediante
`aiosqlite`. El ranking exhaustivo es adecuado para este corpus pequeño.

El umbral semántico predeterminado `0,84` es una heurística local, no una
calibración universal. La prueba real incluye una consulta técnica, una consulta
sobre FastAPI y una cadena sin sentido sin resultados. No constituye un benchmark
de calidad general del nuevo recuperador. Las métricas del analista corresponden
al **experimento histórico del módulo 4**, no a una evaluación nueva de este RAG.

El manifiesto incluye contenido, modelo, revisión y fragmentación. Un lector
rechaza un índice cuyo contrato cambió después de prepararse. Los documentos
se leen y los cálculos/embeddings se ejecutan con `asyncio.to_thread`; las bases,
Redis y el LLM tienen interfaces asíncronas. No se usa `requests` dentro del flujo.

## API validada y memoria

| Método y ruta | Autenticación | Respuesta |
|---|---|---|
| `GET /health` | pública | salud de API/Redis |
| `POST /tasks` | `X-API-Key` | `202`, job persistido y encolado |
| `GET /tasks/{job_id}` | `X-API-Key` | estado, respuesta, uso y trace ID |
| `GET /conversations/{conversation_id}` | `X-API-Key` | historial persistido de jobs |
| `POST /tasks/{job_id}/approve` | `X-Approval-Key` | decisión y reanudación encolada |

Desde esta carpeta, con el venv activo:

```python
import httpx
from app.config import load_settings

settings = load_settings()
headers = {"X-API-Key": settings.api_key.get_secret_value()}
with httpx.Client(base_url="http://127.0.0.1:8078", trust_env=False) as client:
    response = client.post("/tasks", headers=headers, json={
        "question": "Investigá RRF y compará hybrid contra semantic con las métricas del módulo 4.",
        "operation": "analyze",
    })
    response.raise_for_status()
    job = response.json()
    print(job["job_id"], job["conversation_id"])
    # Consultar /tasks/{job_id} hasta DONE; luego enviar otra pregunta
    # con el mismo conversation_id para conservar el contexto.
```

La entrada y salida HTTP, las decisiones/planes LLM, los argumentos de las
herramientas y sus resultados se validan con Pydantic. La aprobación requiere un
booleano estricto. Los resultados del cálculo se validan antes de guardarse en
el estado; la tabla se construye con Python y las citas se restringen a fuentes
recuperadas. Esto controla estructura y procedencia; no demuestra la veracidad
de cada afirmación libre del modelo pequeño. Hace falta evaluación semántica
adicional para usar sus recomendaciones fuera del ejercicio.

Estados: `PENDING → RUNNING → DONE/FAILED`. Publicar agrega `WAITING_APPROVAL`
y una segunda entrada a la cola después de aprobar o rechazar. La API informa
`401` por credenciales inválidas, `404` por ID inexistente, `422` por entradas
inválidas, `409` por conflictos y `503` si Redis no está disponible.

La primera solicitud crea `conversation_id`; las siguientes pueden enviarlo.
Cada conversación admite un solo job activo y hasta cincuenta turnos. El grafo
usa ese ID como `thread_id`. En un turno nuevo se reinician los aportes y
contadores, conservando mensajes recientes y un contexto acotado de la respuesta
anterior. No se recicla un análisis viejo como si contestara la nueva pregunta.
La API y un worker nuevos recuperan el estado desde Redis, no desde sus procesos.

`RedisCheckpointSaver` es un adaptador async propio de `BaseCheckpointSaver`
para Redis estándar (hashes/sorted sets), con snapshots, escrituras pendientes,
historia y namespaces. No necesita módulos RedisJSON/RediSearch. Se invoca el
grafo con `durability="sync"`: el próximo paso espera la escritura del checkpoint
mediante I/O asíncrona. Ver [persistencia de LangGraph](https://docs.langchain.com/oss/python/langgraph/persistence).

## Aprobación humana

Enviar `"operation": "publish_report"` activa la política de acción crítica:
escribir un archivo tiene efectos secundarios. Después de sintetizar, el grafo
usa `interrupt()` y persiste `WAITING_APPROVAL`, antes de crear el informe.
Revisar `answer` y enviar a `/tasks/{job_id}/approve`, con la clave de aprobación:

```json
{"approved": true, "approver": "nombre-del-revisor"}
```

`true` reanuda mediante `Command(resume=...)` y escribe `reports/{job_id}.md`;
`false` termina `REJECTED`, sin archivo. Repetir o competir por la misma aprobación
no genera dos reanudaciones. El cliente común no puede aprobar.

```powershell
python scripts/hitl_demo.py
python scripts/hitl_demo.py --reject
```

Son clientes externos de demostración con decisiones explícitas automatizadas;
no representan una revisión humana real. Con Docker el informe está en el volumen
del worker y no en el filesystem del cliente, por lo que la comprobación local
de existencia de estos scripts corresponde al recorrido nativo.

## Observabilidad y evidencia

Phoenix recibe spans de ejecución, supervisor, especialistas, validación,
síntesis, RAG y cálculo. Las llamadas LLM incluyen modelo y tokens reales de
entrada/salida; los spans raíz relacionan pregunta, job, lote y conversación.
La salida del RAG incluye documentos y scores. No se registran claves ni
razonamiento privado; son decisiones públicas y resultados observables.

Para repetir la carga:

```powershell
python scripts/load_test.py
python scripts/export_evidence.py
python scripts/verify_rag.py
```

El primer comando envía cinco POST concurrentes y hace polling; el segundo
exporta desde Phoenix sólo las trazas de esos cinco IDs, sin mezclar pruebas
anteriores. Para verlas: proyecto `coder-intelligence-final`, Spans, filtro
`parent_id is None`. Abrir una ejecución para revisar toda la delegación.

Corrida real `load-20261218T182422`, del 18/12/2026 UTC:

| Medición | Resultado |
|---|---:|
| Solicitudes concurrentes / HTTP aceptados | 5 / 5 con `202` |
| Trabajos terminados | 5 `DONE` |
| Llamadas reales a Qwen local | 30 |
| Tokens entrada / salida | 22.885 / 2.794 |
| P95 de ejecución global, recomputado desde spans | 23,98 s |
| P95 de respuesta al encolar | 277,76 ms |
| Costo de API de inferencia por job | USD 0 |

Phoenix tiene una tarifa personalizada `^qwen2\.5:3b$` con entrada/salida USD 0,
porque Ollama corre localmente. La plataforma calcula el costo a partir de los
tokens; no se inventa una factura de OpenAI. Electricidad y hardware no están
incluidos. El supervisor concentra 15.020 tokens agregados del lote; síntesis,
7.049. Los cinco POST son concurrentes y la inferencia se procesa en cola con
un worker para cuidar la memoria de la GPU local.

En una instalación nueva, antes de la carga crear esa tarifa en Phoenix →
Settings → Models: nombre descriptivo, regex `^qwen2\.5:3b$`, proveedor vacío,
entrada y salida a USD 0 por millón de tokens. Sin configurar la tarifa, el costo
puede aparecer como desconocido. Si se cambia de modelo, actualizar la tarifa.

El p95 anterior se calcula sobre las cinco ejecuciones completas, excluyendo la
espera en cola. El gráfico de Phoenix muestra percentiles **por intervalo**:
su valor por minuto no necesariamente coincide con el percentil global del JSON.
Cinco muestras sirven como demostración funcional, no como capacidad/SLO de producción.

| Evidencia | Contenido |
|---|---|
| [01 · cinco pruebas](screenshots/01_cinco_pruebas_phoenix.jpg) | tabla real de latencias, tokens y costos |
| [02 · grafo](screenshots/02_grafo_supervisor_especialistas.jpg) | supervisor, investigadores, analista y síntesis |
| [03 · RAG](screenshots/03_rag_hibrido_fuentes.jpg) | salida recuperada dentro de la traza |
| [04 · métricas](screenshots/04_metricas_por_intervalo.jpg) | gráficos de Phoenix en el intervalo de la corrida |
| [evidence/](evidence/) | respuestas, spans, métricas, recuperación, HITL y memoria |

Para verificar memoria tras reiniciar:

```powershell
python scripts/memory_demo.py --prepare
# Cerrar runner con Ctrl+C o crear .cache/stop; volver a ejecutar run.ps1.
python scripts/memory_demo.py
```

Las dos fases consultan el mismo historial y luego envían una pregunta contextual
al mismo `conversation_id`. No borrar el volumen Redis o la carpeta AOF entre fases.

`python scripts/verify_startup.py`, con el runner cerrado y los puertos de prueba
libres, verifica también el arranque de Redis, Phoenix, API y worker en puertos
aislados. La evidencia de arranque queda en `artifacts/startup_real.json`.
Se ejecutó con los cuatro servicios inicialmente ausentes en esos puertos: API y
Phoenix respondieron `200`, Redis respondió PONG y el worker terminó de preparar
el encoder y se registró como consumidor. El arranque tardó 48,59 segundos con
dependencias y pesos ya descargados.

## Validación, estructura y alcance

```powershell
python scripts/run_tests.py
$env:RUN_REDIS_TESTS = '1'
python scripts/run_tests.py
python -m ruff check app tests scripts
python -m ruff format --check app tests scripts
```

Doce tests con Redis real habilitado; once y un omitido sin servidor. Los tests
unitarios usan `TinyEmbedder` y `ScriptedModel`, identificados como dobles. La
carga, las capturas, la prueba de recuperación y las demos API usan E5 y Ollama
reales. Cada prueba de Redis usa un prefijo con UUID y limpia sólo sus claves.
`requirements-lock.txt` registra el entorno Windows verificado, incluido
desarrollo. Para otro sistema operativo usar los requisitos directos; el lock
no promete reproducir exactamente todos los paquetes de plataforma.

Se verificó además un clon público sin credenciales del commit `b20216a`, en un
venv nuevo: 195 dependencias compatibles, doce tests aprobados en 13,05 segundos,
Ruff y formato correctos, árbol Git limpio. El detalle está en
[verification.json](evidence/verification.json). La instalación del clon usó uv
con `--index-strategy unsafe-best-match` para resolver entre PyPI y el índice
CPU oficial de PyTorch; los comandos de instalación anteriores usan pip.

```text
app/
  main.py, schemas.py, config.py  # API y contratos
  worker.py, store.py            # ejecución y cola durable
  graph.py, checkpoints.py       # LangGraph y estado Redis
  rag.py                        # embeddings, índice, BM25 y RRF
  hitl.py, observability.py      # aprobación y trazabilidad
  orchestrator/                 # estado, modelos, herramientas y agents/
data/knowledge/                 # corpus original publicable
scripts/, tests/                # arranque, demos y verificación
screenshots/, evidence/         # evidencia real seleccionada
run.ps1, run.sh, docker-compose.yml
```

Redis Streams usa consumer groups, leases, heartbeat y recuperación de pendientes
con `XAUTOCLAIM`. Una excepción termina el job en `FAILED`; el cliente no queda
esperando indefinidamente. La entrega es **al menos una vez** y la publicación
local es idempotente por `job_id`, sin promesa de exactamente una ejecución.

Este es el despliegue **local** solicitado. No requiere CI/CD ni nube. No incluye
HA, multitenencia, cuotas, rate limiting ni retención automática. Redis y Phoenix
se mantienen en localhost; para otra exposición hay que configurar su operación
y autenticación. El índice vectorial exhaustivo necesita otro diseño para un
corpus grande. No hay un servicio cloud desplegado ni ejecución con OpenAI paga.

Los archivos `.env`, `.venv`, modelos, bases, logs e informes locales están
ignorados en Git. Revisar las evidencias antes de publicar preguntas privadas.
Las fuentes y preguntas incluidas son material del curso sin credenciales.

| Consigna final | Implementación verificable |
|---|---|
| Integración M6/M7 + RAG | `app/` independiente, sin imports desde otros módulos |
| Async LLM y bases | `ainvoke`, `redis.asyncio`, `aiosqlite`, CPU a threads |
| Checkpointer durable | Redis + `conversation_id`, reinicio de API/worker |
| Validación Pydantic | API, planes, argumentos, fuentes, métricas y resultados |
| ≥5 ejecuciones visibles | cinco jobs reales y capturas Phoenix |
| README y diagrama | este archivo y Mermaid del grafo |
| Arranque local único | `pwsh -File run.ps1` / `sh run.sh` |
