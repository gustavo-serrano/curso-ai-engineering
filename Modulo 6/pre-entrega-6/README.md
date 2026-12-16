# Pre-entrega 6: orquestador multi-agente especializado

Coderhouse · AI Engineering · Python 3.12 · LangGraph · Ollama local.

Un Supervisor coordina dos especialistas: un Investigador de recuperación RAG y un Analista
cuantitativo. La síntesis final integra sus aportes después de una validación. Los tres roles
utilizan prompts distintos sobre un mismo modelo; no hace falta descargar tres modelos.

**Estado:** ejecución real con Ollama verificada, notebook con salidas guardadas y **26 pruebas
locales aprobadas**. La integración opcional con OpenAI está implementada y no fue probada contra
su servicio. La evidencia de esta entrega utiliza el LLM local, sin una API key paga.

Pregunta de demostración:

> Investigá la diferencia entre búsqueda semántica e híbrida RRF. Usá el dataset de evaluación
> del módulo 4 para comparar hybrid contra semantic en Precision@5, Recall@5 y latencia.
> Recomendá si conviene adoptar el híbrido y explicá las limitaciones.

La investigación aporta conceptos y referencias; el análisis recalcula cifras desde un dataset.
Son dos especialidades distintas y complementarias. El sistema está acotado al corpus de esta
práctica de recuperación RAG; no se presenta como un buscador general de Internet.

## Topología jerárquica

```mermaid
flowchart TD
    START([Solicitud]) --> supervisor[Supervisor: router LLM]
    supervisor -->|investigar o refinar fuentes| researcher[Investigador]
    researcher --> buscar[Tool: buscar_fuentes]
    buscar --> supervisor
    supervisor -->|calcular o refinar análisis| analyst[Analista]
    analyst --> comparar[Tool: comparar_metricas]
    comparar --> supervisor
    supervisor -->|evidencia suficiente| validation[Validation: rúbrica estructural]
    validation -->|faltan datos o revisión vigente| supervisor
    validation -->|aprobado| synthesize[Síntesis final con citas]
    synthesize --> END([END])
    supervisor -->|fuera de alcance o límite| stop[Respuesta incompleta]
    stop --> END
```

El grafo ejecutable está en `graph.py`. Las herramientas se ejecutan dentro de sus especialistas;
el diagrama de arriba las expande para mostrar su función. La traza y el notebook incluyen además
el Mermaid generado por `graph.get_graph().draw_mermaid()` con los nodos ejecutables exactos.

Elegimos esta topología para que haya un responsable explícito de delegar, evaluar suficiencia
y pedir revisiones. El Supervisor produce un contrato Pydantic `Decision` con `next_agent`, una
instrucción y un motivo público breve. Las aristas condicionales usan un retorno `Literal`.
La aplicación valida el nombre del nodo; no hay clasificación por palabras clave del usuario.
El esquema de decisión también restringe rutas según sus precondiciones: el Analista necesita
un dataset descubierto y la síntesis necesita aportes vigentes. El modelo elige entre las rutas
habilitadas; puede volver a investigar, corregir un análisis pendiente o informar falta de datos.
No se vuelve a habilitar un cálculo ya completo sin una falla o una revisión que lo invalide.

La rúbrica del Supervisor exige fuente técnica, dataset identificado, métricas calculadas y
revisión vigente. La explicación y recomendación pertenecen a la fase de síntesis: no se exige
que existan antes de llegar a ella. El nodo `Validation` comprueba los requisitos estructurales
incluso si el Supervisor intenta finalizar antes de tiempo.

## Estado compartido y conflictos

`OrchestratorState` hereda de `MessagesState`. Incluye objetivo, ruta siguiente, decisiones,
contribuciones, instrucciones, validaciones y estado final.

- `contributions` usa un reducer de anexado: cada aporte conserva agente, revisión, herramienta,
  argumentos, fuentes, resultados y posibles errores. No sobrescribe los aportes de otro rol.
- El Analista registra `based_on_revision`. Si el Investigador cambia las fuentes, la validación
  rechaza el análisis anterior hasta recalcularlo con la revisión vigente.
- El Analista sólo puede abrir un dataset descubierto por el Investigador. No recibe rutas de
  archivo arbitrarias ni tiene una herramienta que ejecute Python o SQL libre del usuario.
- Los cálculos provienen de código y filas originales. El LLM no decide los números de la tabla.
- La síntesis sólo admite citas de fuentes recuperadas y debe incluir evidencia técnica y datos.

El flujo es secuencial y asíncrono: los nodos se esperan mediante `await`. No se confunde
asincronía con ejecución paralela de especialistas. Cada especialista recibe la subtarea y los
datos necesarios, sin todo el historial. El Supervisor recibe los últimos aportes relevantes.

La validación de estructura y procedencia no garantiza por sí sola que cada frase generada sea
correcta. La recomendación y su respaldo requieren revisión humana. En esta entrega el estado
compartido vive durante la solicitud; no se agrega un checkpointer persistente entre solicitudes.

## Herramientas y datos

| Rol | Herramienta | Acceso |
|---|---|---|
| Investigador | `buscar_fuentes(query)` | SQLite FTS5 local: conceptos, referencias y dataset disponible |
| Analista | `comparar_metricas(dataset_id, candidate, baseline)` | Dataset autorizado: promedios y diferencias |
| Supervisor | Ninguna herramienta de datos | Decide delegaciones con contratos estructurados |

La consigna permite funciones propias que consulten una base de datos. Se eligió SQLite FTS5
para una demo reproducible sin Tavily ni nuevas credenciales. Es búsqueda léxica local: no se
simula una conexión a Pinecone ni se afirma que esta herramienta sea una búsqueda vectorial.

`data/sources.json` contiene tres textos didácticos originales y referencias al trabajo anterior.
Al iniciar, se construye `storage/knowledge.sqlite`. Se ejecutan consultas parametrizadas y las
operaciones de lectura son asíncronas. No se realizan búsquedas web durante la demo.

`data/evaluation_modulo4.json` es una copia exacta del informe versionado de la pre-entrega 4.
SHA-256: `161edcf4bad080fea87be9b15b08d9c4087d68c93936a8d9466ad0e8a1f4cb44`.
El módulo 6 no modifica ni necesita ejecutar los módulos anteriores. No vuelve a consultar
Pinecone: analiza las mediciones históricas de aquel experimento.

La herramienta valida filas duplicadas, valores no finitos y que los tres métodos tengan las
mismas preguntas. Recalcula los promedios desde las quince filas; ignora el bloque `averages`
precalculado. La comparación candidate menos baseline conserva el signo de las diferencias.

Resultados esperados de esa copia:

| Método | Precision@5 | Recall@5 | Latencia media (ms) |
|---|---:|---:|---:|
| semantic | 0,3200 | 0,8333 | 242,31 |
| bm25 | 0,2800 | 0,7667 | 2,90 |
| hybrid | 0,3200 | 0,8333 | 238,15 |

El híbrido empata en calidad media con el semántico en estas cinco preguntas. Las diferencias
de latencia de una ejecución no prueban superioridad estadística ni permiten generalizar.
Las métricas históricas de recuperación son distintas del consumo del LLM que orquesta esta demo.

## Instalación y configuración

En PowerShell, desde la raíz del repositorio:

```powershell
cd 'Modulo 6/pre-entrega-6'
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item .env.example .env  # solamente si .env todavía no existe
```

`requirements.txt` alcanza para la CLI. `requirements-dev.txt` agrega pruebas, tipado y soporte
del notebook. `requirements-lock.txt` fija toda la resolución verificada. No hace falta activar
el entorno si se utiliza el intérprete de los ejemplos.

En el equipo de desarrollo se reutilizó el intérprete Python 3.12.16 local del módulo 5 únicamente
como base para crear una `.venv` independiente en el módulo 6. No se cambiaron sus dependencias.
Para otra computadora, usar una instalación convencional de Python 3.12 y el comando anterior.

Backend predeterminado: **Ollama con `qwen2.5:3b`**, ya disponible en este equipo. En una
computadora nueva, instalar Ollama y descargar el modelo antes de ejecutar:

```powershell
ollama pull qwen2.5:3b
```

Mantener Ollama activo. El `.env.example` contiene:

```dotenv
MODEL_PROVIDER=ollama
OLLAMA_MODEL=qwen2.5:3b
OLLAMA_BASE_URL=http://localhost:11434
OPENAI_API_KEY=
OPENAI_MODEL=gpt-5.4-mini
MAX_DELEGATIONS=6
RECURSION_LIMIT=24
MAX_INPUT_TOKENS=5500
MAX_MODEL_CALLS=16
```

El backend local no consume una API paga, pero utiliza CPU/GPU y memoria del equipo. La URL de
Ollama se restringe a localhost. No hay cambio automático a otro proveedor cuando falla.
También está implementado OpenAI: configurar `MODEL_PROVIDER=openai` y una clave con saldo en
el `.env` de este módulo. Esa variante envía los contextos de los roles a OpenAI y puede generar
costos. La configuración no lee `.env` de módulos anteriores; el entorno del proceso tiene prioridad.

## Ejecutar y ver la delegación

```powershell
.\.venv\Scripts\python.exe main.py
# Una pregunta propia dentro del corpus:
.\.venv\Scripts\python.exe main.py 'Investigá RRF y compará hybrid con semantic usando las métricas del módulo 4.' --trace artifacts/consulta.json
```

La CLI muestra los nodos que van interviniendo y guarda `artifacts/last_run.json`. Un cierre
correcto tiene `status="complete"`; una parada controlada tiene `status="incomplete"` y código
de salida 2. Un fallo de modelo, contrato o límite de recursión termina con código 1, sin imprimir
claves o cuerpos de excepciones del proveedor. No se inventa una respuesta final ante un fallo.

**Demo de entrega: [demo.ipynb](demo.ipynb).** El notebook permite inspeccionar la traza guardada
o volver a ejecutar el flujo. Elegir el kernel de `.venv` en VS Code/Jupyter. Sus salidas muestran
delegaciones, contribuciones de cada especialista, validación, respuesta final y uso de tokens.

Las trazas públicas sólo contienen instrucciones de delegación, argumentos, resultados y
respuestas observables. No se solicita ni exporta razonamiento privado del modelo. El trazado
externo de LangSmith se desactiva durante la ejecución.

## Límites de ejecución y tokens

- Hasta 6 delegaciones a especialistas y `recursion_limit=24` en el grafo.
- Hasta 16 llamadas totales al modelo por solicitud, incluyendo Supervisor y síntesis.
- Presupuesto aproximado de 5.500 tokens de entrada por rol, incluido el esquema JSON de salida.
  Un contexto demasiado grande produce un error; no se elimina evidencia silenciosamente.
- Ollama: ventana de 8.192 tokens y hasta 800 tokens de salida por llamada.
- OpenAI: hasta 1.100 tokens de salida y un reintento de transporte por llamada.
- Timeout total de 90 segundos por invocación del modelo.

La traza registra el consumo informado por el backend en cada llamada y un total agregado. El
contador de entrada previo es aproximado; el uso informado puede ser diferente. No hay cálculo
monetario ni garantía de presupuesto de facturación. No se confunden tokens con pasos del grafo.

## Verificación

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m mypy
.\.venv\Scripts\python.exe -m ruff check .
```

Los tests usan un doble de modelo explícitamente guionado y SQLite/cálculos reales. Cubren
delegación, refinamiento, recorte de acceso por rol, síntesis prematura, análisis obsoleto,
dataset no autorizado, citas inexistentes, datos inválidos y límites. Estos tests no se presentan
como evidencia de decisiones autónomas de un LLM. La demo con Ollama se registra por separado.

Verificación observada el **16 de diciembre de 2026**, con Python **3.12.16** en Windows:

| Comprobación | Resultado |
|---|---|
| `pytest` | **26 aprobadas**, 0 fallidas, en 3,13 segundos |
| `mypy` estricto | Sin errores en los 13 archivos de aplicación |
| `ruff check` | Sin observaciones |
| Dependencias (`uv pip check`) | 89 paquetes compatibles |
| Ejecución con LLM real | `qwen2.5:3b` en Ollama, `status=complete` |
| Ruta observada | Supervisor → Investigador → Supervisor → Analista → Supervisor → Validation → Síntesis |
| Llamadas reales al modelo en esa ejecución | 6 |
| Tokens informados por Ollama | 4.771 de entrada y 618 de salida |
| Evidencia | [Traza real](examples/demo_ollama_real.json) y [notebook ejecutado](demo.ipynb) |

El notebook reproduce por defecto esa traza real guardada, sin volver a invocar el modelo.
Permite activar `RUN_LIVE=True` para una ejecución nueva. Los tokens indicados son los de la
ejecución capturada y no corresponden a la lectura posterior del notebook.

Los contratos JSON se validan con Pydantic. Una salida que incumple el contrato admite un solo
intento de corrección, con feedback de campos y reglas, dentro del presupuesto de llamadas.
La traza registra intentos fallidos y consumo informado, sin incluir contenido privado del modelo.

## Referencias oficiales

- [LangGraph: workflows y agentes](https://docs.langchain.com/oss/python/langgraph/workflows-agents).
- [StateGraph, estado y reducers](https://docs.langchain.com/oss/python/langgraph/graph-api).
- [Aristas condicionales y Literal](https://reference.langchain.com/python/langgraph/graph/state/StateGraph/add_conditional_edges).
- [ChatOllama y salidas estructuradas](https://docs.langchain.com/oss/python/integrations/chat/ollama).
- [ChatOpenAI](https://docs.langchain.com/oss/python/integrations/chat/openai).
