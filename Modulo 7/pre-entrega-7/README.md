# Pre-entrega 7 · API de producción y monitoreo activo

API FastAPI asíncrona para el orquestador del módulo 6. Recibe una investigación,
devuelve `202` con un `job_id` y deja la ejecución a un worker independiente.
Redis conserva trabajos, cola y checkpoints. Phoenix recibe trazas reales de los
nodos y llamadas al modelo. Publicar un informe requiere aprobación externa.

**Demo ejecutada:** Python 3.12.16, Ollama `qwen2.5:3b`, Redis real y Phoenix 23.0.0.
Cinco peticiones concurrentes aceptadas y cinco trabajos `DONE`; siete pruebas
aprobadas, incluyendo persistencia con Redis entre dos conexiones y workers nuevos.
Las capturas y los JSON de [evidence/](evidence/) pertenecen a esa ejecución real.

## Arquitectura

```mermaid
flowchart TD
    U[Cliente] -->|POST /tasks · 202 job_id| API[FastAPI async]
    API --> R[(Redis: jobs + Stream)]
    R --> W[Worker separado]
    W --> S[Supervisor LLM]
    S -->|investigar| I[Investigador + búsqueda SQLite FTS5]
    I --> S
    S -->|calcular| A[Analista + métricas del módulo 4]
    A --> S
    S -->|suficiente| V[Validación determinista]
    V -->|refinar| S
    V -->|válido| F[Síntesis LLM]
    S -->|límite alcanzado| X[FAILED]
    F --> H{¿Publicar informe?}
    H -->|no| D[DONE]
    H -->|sí: interrupt| P[WAITING_APPROVAL]
    P -->|POST /tasks/id/approve| API
    API -->|decisión + nueva entrada en Stream| R
    W -->|Command resume| H2{Decisión humana}
    H2 -->|aprobar| E[Escribir reports/job_id.md]
    H2 -->|rechazar| N[REJECTED · sin archivo]
    E --> D
    W <-->|thread_id = job_id| CP[(Checkpoints Redis)]
    W -. OpenTelemetry / OpenInference .-> PH[Phoenix]
```

El supervisor selecciona dinámicamente investigador, analista, validación o parada
con salida estructurada. Los especialistas reciben el contexto necesario para su
rol. La validación comprueba fuentes, métricas y revisiones antes de sintetizar.
El esquema conserva contribuciones y decisiones con reducers; un análisis basado
en una revisión vieja debe refinarse. Se mantiene la topología del módulo 6 en
`app/orchestrator/`, sin depender de importar carpetas de otras entregas.

## Archivos principales

```text
app/
  main.py             # endpoints y credenciales separadas
  schemas.py          # solicitudes y estados de trabajos
  store.py            # Redis Streams + transacciones de jobs/aprobaciones
  worker.py           # consumidor, recuperación y estados terminales
  graph.py            # StateGraph, supervisor y nodo HITL
  checkpoints.py      # RedisCheckpointSaver asíncrono
  hitl.py             # interrupt / publicación autorizada
  observability.py    # spans de nodos y llamadas LLM hacia Phoenix
  orchestrator/       # especialistas, estado, herramientas y modelo del M6
data/                 # fuentes y resultados históricos del módulo 4
scripts/              # arranque, carga, demo HITL, exportación y pruebas
tests/                # API, worker y Redis real
screenshots/          # capturas originales del dashboard
evidence/             # cinco respuestas, 80 spans, métricas y pruebas HITL
```

Hay tres almacenamientos con funciones diferentes: **Redis** guarda jobs, cola y
checkpoints; **SQLite FTS5** contiene las fuentes técnicas de investigación; la
SQLite interna de **Phoenix** almacena telemetría. El analista calcula sobre el
JSON histórico de evaluación del módulo 4. El prototipo investiga este dominio;
no hace una búsqueda general en Internet ni consulta pedidos de clientes.

`RedisCheckpointSaver` implementa `BaseCheckpointSaver` mediante hashes y sorted
sets de Redis estándar. Es un adaptador propio, equivalente para este prototipo
al checkpointer solicitado; no requiere RedisJSON/RediSearch. Conserva snapshots,
escrituras pendientes, historia y namespaces. La prueba real pausa el grafo y lo
reanuda desde otra conexión y otro worker, sin volver a consultar el LLM.

## Levantar el entorno local (Windows, recorrido verificado)

Requisitos: Python 3.12, PowerShell 7 y [Ollama](https://ollama.com/download).
Ejecutar desde esta carpeta, después de clonar el repositorio:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python scripts/init_env.py
ollama pull qwen2.5:3b
```

Mantener Ollama en ejecución (`ollama serve` si no está iniciado). El script
`init_env.py` genera dos credenciales aleatorias en `.env`, sin imprimirlas.
No copiar `.env.example` encima del `.env` generado: sus claves están vacías.
`API_KEY` habilita enviar/consultar tareas; `APPROVAL_KEY` habilita aprobarlas.
Son credenciales locales de esta aplicación; Ollama no necesita una API key paga.

Para Redis local se incluye un [port comunitario de Windows](https://github.com/redis-windows/redis-windows/releases/tag/8.12.2)
descargado en `.cache` y verificado por SHA-256. No instala un servicio del sistema.

```powershell
pwsh -File scripts/setup_redis_windows.ps1
pwsh -File scripts/start_local.ps1
```

Este arranque usa Redis `127.0.0.1:6387` con AOF, Phoenix
[127.0.0.1:6006](http://127.0.0.1:6006) y la API
[127.0.0.1:8077/docs](http://127.0.0.1:8077/docs). Esperar a que
[GET /health](http://127.0.0.1:8077/health) responda `{"status":"ok","redis":"ok"}`.
Los procesos se inician ocultos y sus logs quedan en `.cache/`.
En otra terminal con el entorno activado, iniciar el worker:

```powershell
python -m app.worker
```

La API no importa ni ejecuta el modelo dentro del endpoint. Si no hay worker, los
trabajos permanecen `PENDING`; el cliente puede seguir consultando el estado.

## Alternativa Docker Compose

```powershell
python scripts/init_env.py
ollama pull qwen2.5:3b
docker compose up --build
```

Compose define Redis oficial con AOF, Phoenix, API y worker con volúmenes. Ollama
corre en el host y el worker accede por `host.docker.internal:11434`; verificar
que la configuración de red de Ollama permita ese acceso desde Docker.
Phoenix está sin login en esta demo, con su puerto publicado sólo en localhost.
Esta alternativa está incluida, pero **no fue ejecutada** en la máquina de la demo,
que no tiene Docker. La evidencia corresponde al recorrido nativo anterior.

## Endpoints y uso

| Método y ruta | Resultado | Credencial |
|---|---|---|
| `GET /health` | disponibilidad de API y Redis | ninguna |
| `POST /tasks` | `202`, job persistido y encolado | `X-API-Key` |
| `GET /tasks/{job_id}` | estado, respuesta, error, uso de tokens y trace ID | `X-API-Key` |
| `POST /tasks/{job_id}/approve` | `202`, decisión y reanudación encolada | `X-Approval-Key` |

Ejemplo de cliente, ejecutado desde esta carpeta con el entorno activo:

```python
import httpx
from app.config import load_settings

settings = load_settings()
headers = {"X-API-Key": settings.api_key.get_secret_value()}
with httpx.Client(base_url="http://127.0.0.1:8077", trust_env=False) as client:
    reply = client.post("/tasks", headers=headers, json={
        "question": "Investigá RRF y compará hybrid contra semantic con las métricas del módulo 4.",
        "operation": "analyze",
    })
    reply.raise_for_status()
    job_id = reply.json()["job_id"]
    print(job_id)  # guardar para consultar más tarde; la inferencia sigue en el worker
    print(client.get(f"/tasks/{job_id}", headers=headers).json()["status"])
```

Estados: `PENDING → RUNNING → DONE` o `FAILED`. Publicar añade
`WAITING_APPROVAL → PENDING → RUNNING → DONE/REJECTED`. Un error en background
se captura y persiste como `FAILED`, con el nombre de la excepción sin secretos.
Credenciales inválidas: `401`; ID inexistente: `404`; entrada inválida: `422`;
aprobación fuera de estado o repetida: `409`; Redis inaccesible: `503`.

## Aprobación humana (HITL)

Enviar la misma pregunta con `"operation": "publish_report"`. La clasificación
es una política explícita: escribir un informe tiene efectos secundarios y se
considera crítico, aunque el contenido de la pregunta no diga «crítico».
El nodo usa [`interrupt()`](https://docs.langchain.com/oss/python/langgraph/interrupts)
antes de escribir. Consultar el job hasta `WAITING_APPROVAL`, revisar `answer`
y decidir mediante el endpoint protegido:

```json
{"approved": true, "approver": "nombre-del-revisor"}
```

Con `false`, el estado final es `REJECTED` y no hay archivo. Con `true`, el worker
reanuda usando `Command(resume=...)` y escribe `reports/{job_id}.md`.
La credencial de cliente no permite aprobar; la decisión se registra en Redis.
Dos aprobaciones simultáneas generan una sola entrada de reanudación.

También hay un cliente de demostración externo que automatiza ambos escenarios:

```powershell
python scripts/hitl_demo.py
python scripts/hitl_demo.py --reject
```

Estos scripts envían decisiones explícitas desde fuera del grafo para probar el
protocolo; no representan una revisión humana efectivamente realizada. Los JSON
incluyen la pausa y el resultado posterior. Con Docker, el informe está en el
volumen `reports`, no en la carpeta del cliente que ejecuta la demo.

## Observabilidad y cinco peticiones concurrentes

El worker instrumenta cada nodo y llamada real con OpenTelemetry/OpenInference,
incluidos intentos fallidos. Phoenix recibe modelo, tokens de entrada/salida,
latencia, salida estructurada, `job_id`, `batch_id` y `session.id`. Se registran
resultados y decisiones públicas; no razonamiento privado ni credenciales.

Antes de la carga, abrir Phoenix → Settings → Models y añadir el modelo local:

| Campo | Valor usado en la demo |
|---|---|
| Nombre | `Ollama local qwen2.5:3b - API USD 0` |
| Expresión regular | `^qwen2\.5:3b$` |
| Proveedor | vacío |
| Entrada y salida / 1M tokens | USD `0` en ambas |

Phoenix calcula el costo usando los tokens reales y esa tarifa. **USD 0 es el
costo de API del modelo local**, no el costo de electricidad o hardware. No se
simula facturación de OpenAI. La configuración de precios se muestra en
[01_modelo_local_tarifa.jpg](screenshots/01_modelo_local_tarifa.jpg).
Ver la [guía de costos de Phoenix](https://arize.com/docs/phoenix/tracing/how-to-tracing/cost-tracking).

```powershell
python scripts/load_test.py
python scripts/export_evidence.py
```

El primer script envía exactamente cinco `POST` mediante `asyncio.gather`, luego
consulta sus estados hasta terminar y guarda `artifacts/load_run.json`. El segundo
exporta desde Phoenix sólo los trace IDs de ese lote; no mezcla otras corridas.
No calcula costos: esa evidencia proviene del dashboard. Revisar los JSON antes
de publicarlos si se usan preguntas con datos privados.

En Phoenix seleccionar `coder-modulo7`, el intervalo de la corrida y spans raíz
(`parent_id is None`). En Spans habilitar las columnas de tokens/costo acumulados;
en Metrics pasar el cursor por el punto de P95 para capturar el valor.
Usar un proyecto vacío para una nueva demo, o acotar el intervalo para excluir
las ejecuciones HITL posteriores.

### Resultados reales de la corrida entregada

Lote `load-20261218T172342`, 18/12/2026 UTC. Un worker de inferencia protege la
memoria del modelo local: las cinco solicitudes HTTP son concurrentes y las
ejecuciones se procesan en cola. Los cinco HTTP devolvieron `202`; los cinco jobs,
`DONE`. Hay 80 spans y 30 llamadas reales al LLM.

| Métrica | Valor | Evidencia |
|---|---:|---|
| Costo de API por ejecución | USD 0, las cinco | [02 · tabla de costos](screenshots/02_cinco_tareas_costos.jpg) |
| P95 de ejecución del grafo | **43,18 s** | [03 · tooltip P95](screenshots/03_latencia_p95.jpg) |
| P95 de respuesta al encolar | 97,42 ms | [load_run.json](evidence/load_run.json) |
| Tokens de entrada / salida | 23.860 / 3.220 | [80 spans exportados](evidence/phoenix_load_spans.json) |

El p95 del dashboard mide ejecución del grafo; no incluye espera en cola. El
tiempo desde enviar la tarea hasta `DONE` incluye esa espera y puede ser mayor.
Cinco muestras demuestran el funcionamiento, no estiman capacidad de producción.
El primer grafo tardó 48,74 s y los otros cuatro entre 20,61 y 20,93 s.

| Rol LLM, agregado del lote | Llamadas | Tokens entrada + salida | Tiempo acumulado |
|---|---:|---:|---:|
| Supervisor | 15 | **15.015** | **78,43 s** |
| Síntesis | 5 | 8.615 | 44,81 s |
| Analista | 5 | 2.380 | 4,58 s |
| Investigador | 5 | 1.070 | 3,67 s |

El supervisor concentra más tokens y tiempo total porque interviene tres veces
por tarea. La primera llamada al supervisor tarda 20,6 s en la corrida fría
([04 · traza](screenshots/04_traza_supervisor_inicial.jpg)). La síntesis de esa
misma tarea tarda 14,9 s y usa 1.763 tokens
([05 · detalle](screenshots/05_traza_sintesis_tokens.jpg)). Las siguientes
ejecuciones son más rápidas. Para reducir consumo conviene revisar el contexto
reenviado al supervisor; los especialistas ya reciben contexto acotado.

`evidence/metrics.json` permite recomputar el p95 desde los timestamps exportados
(43,1778462 s), sin sustituir la captura real del dashboard. Los dos JSON `hitl_*`
prueban pausa/aprobación y pausa/rechazo mediante la API real y el modelo local.

## Pruebas y límites del prototipo

```powershell
python scripts/run_tests.py
# Con Redis real en 127.0.0.1:6387:
$env:RUN_REDIS_TESTS = '1'
python scripts/run_tests.py
python -m ruff check app tests scripts
python -m ruff format --check app tests scripts
```

Seis pruebas sin servicios; siete al habilitar Redis. Los tests usan un modelo
guionado identificado en `tests/fakes.py`; la prueba de carga y sus capturas usan
Ollama real. El wrapper desactiva plugins externos de pytest para no cargar el
servidor Phoenix durante el descubrimiento de tests. Cada test de integración
usa un prefijo Redis con UUID y limpia sólo ese prefijo.

Para verificar un clon limpio: `git clone` del repo público, entrar a
`Modulo 7/pre-entrega-7`, crear un venv nuevo, instalar `requirements-dev.txt`
y ejecutar `python scripts/run_tests.py`. `requirements-lock.txt` registra las
170 versiones del entorno Windows completo, incluido desarrollo; no se promete
ese lock como solución idéntica para todos los sistemas operativos.

Se verificó además un clon público sin credenciales del commit `9b923f1`, con un
venv nuevo y 170 paquetes instalados desde caché: siete tests aprobados en 15,45 s,
Ruff y formato correctos, árbol Git limpio. Detalle en
[verification.json](evidence/verification.json).

Redis Streams permite recuperar mensajes pendientes con `XAUTOCLAIM`; heartbeat,
lease y límite de intentos reducen duplicados y recuperaciones infinitas. La
entrega es **al menos una vez**. La escritura final es idempotente por `job_id`;
no se garantiza exactamente una ejecución frente a fallas de red o pausas largas.
Hay timeout por trabajo, `recursion_limit=32`, hasta seis delegaciones, dieciséis
llamadas por instancia del modelo y controles aproximados del contexto. Una
recuperación crea otra instancia: el límite de llamadas no es un presupuesto
financiero global persistido.

Es un prototipo local con persistencia y observabilidad, no un despliegue cloud.
No incluye multitenencia, rate limiting, retención automática ni HA de Redis.
Para usarlo fuera de localhost se requiere configurar autenticación, transporte
y operación del entorno. `.env`, bases, informes y logs locales están ignorados
por Git; sólo se publican evidencias seleccionadas y datos del curso.

OpenAI está implementado como backend alternativo (`MODEL_PROVIDER=openai` y
`OPENAI_API_KEY` en `.env`); no se ejecutó con saldo en esta entrega. Si se cambia
el modelo, verificar su tarifa en Phoenix antes de repetir la carga y generar
nuevas capturas. Las capturas entregadas corresponden únicamente a Ollama.
