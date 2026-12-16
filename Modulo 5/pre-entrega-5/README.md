# Pre-entrega 5: agente cíclico con memoria persistente

Coderhouse · AI Engineering · Python 3.12 · LangGraph · OpenAI · SQLite.

Un asistente consulta una base de pedidos ficticios. El modelo decide qué herramientas usar,
observa sus resultados y puede hacer otra consulta o pedir aclaración. La conversación se guarda
en SQLite por `thread_id` y se recupera al volver a ejecutar el programa.

**Estado: implementación y verificación local completas. Falta ejecutar con una API key con saldo,
guardar y revisar las trazas reales.** Los JSON de `examples/` usan un
modelo guionado explícito: prueban el circuito y la persistencia, pero no acreditan autonomía
de un LLM. No se realizó ninguna llamada a OpenAI durante la preparación local.

## Requisitos de la consigna y decisiones

| Requisito | Implementación |
|---|---|
| StateGraph y MessagesState | `AgentState(MessagesState)` y `StateGraph(AgentState)` en `agent.py` |
| Modelo con herramientas vinculadas | `ChatOpenAI.bind_tools(..., tool_choice="auto")` |
| Herramienta propia | Tres funciones `async` con `@tool`, contratos tipados y docstrings |
| Ciclo de retorno | `model → tools → model`, condicional `tools_condition` |
| Memoria SQLite por hilo | `AsyncSqliteSaver` en archivo + `configurable.thread_id` |
| Varios pasos | Resumen de pedidos → detalle del último ID, en `demo.py` |
| Resiliencia | Errores como observaciones y resultados ambiguos que permiten aclaración |
| Límite de ciclos | `recursion_limit=10`, configurable entre 2 y 50 |
| Contexto acumulado | Recorte por turnos completos, conservando llamadas y respuestas juntas |
| Traza local | Acciones, argumentos, observaciones y respuesta final en JSON |
| Python asíncrono y tipado | Python 3.12, `asyncio`, `aiosqlite`, type hints y chequeo con mypy |

La clase de estado hereda de `MessagesState`; el grafo se instancia con ese esquema. El reducer
heredado es `add_messages`, que admite tanto anexar mensajes como eliminarlos por ID.
Los nodos devuelven actualizaciones parciales y no modifican directamente el estado recibido.

Se usa **AsyncSqliteSaver**, la variante asíncrona oficial de `SqliteSaver`, dentro del paquete
`langgraph-checkpoint-sqlite`. El saver síncrono no implementa las operaciones necesarias para
`ainvoke`/`astream`. Esta adaptación conserva SQLite y permite cumplir la ejecución asíncrona.

## Arquitectura

```mermaid
flowchart LR
    S[START: nuevo mensaje + thread_id] --> M[Modelo con bind_tools]
    M --> C{tools_condition}
    C -->|tool_calls| T[ToolNode: herramientas async]
    T -->|ToolMessage: resultado o error| M
    C -->|respuesta final| E[END]
    P[(AsyncSqliteSaver: checkpoints.sqlite)] -. checkpoint por paso .- M
    P -. checkpoint por paso .- T
    T --> D[(pedidos.sqlite: datos ficticios)]
```

No hay condiciones por palabras del prompt ni rutas de negocio programadas en el grafo.
`tools_condition` inspecciona las llamadas que generó el modelo. Los `if` de las herramientas
validan datos o manejan resultados; no deciden qué herramienta debe usar el agente.

## Archivos

| Archivo | Función |
|---|---|
| `agent.py` | Estado, modelo, grafo y ciclo de vida del checkpointer |
| `tools.py` | `buscar_cliente`, `buscar_pedidos`, `detalle_pedido` |
| `database.py` | Base didáctica local y consultas asíncronas de solo lectura |
| `config.py`, `.env.example` | Variables de entorno y rutas del módulo |
| `execution.py` | Invocación con límite y exportación de eventos observables |
| `main.py` | Consulta real por CLI |
| `demo.py` | Escenarios reales de varios pasos, memoria y recuperación |
| `verify_local.py`, `tests/` | Verificación sin API con un doble de modelo guionado |
| `examples/*.json` | Trazas locales simuladas, identificadas en el campo `mode` |
| `storage/` | Dos bases generadas; ignoradas por Git |
| `artifacts/` | Trazas de uso real; ignoradas para permitir revisión antes de publicar |

## Instalación en PowerShell

Desde la raíz del repositorio, con Python 3.12 disponible:

```powershell
cd 'Modulo 5/pre-entrega-5'
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item .env.example .env  # solamente si .env todavía no existe
```

Para ejecutar sin herramientas de desarrollo alcanza con `requirements.txt`. El archivo
`requirements-lock.txt` registra las versiones completas del entorno comprobado; se puede
instalar en lugar de `requirements-dev.txt` para reproducir esa resolución en Python 3.12.
No hace falta activar el entorno: los ejemplos usan su intérprete directamente.

En este equipo no había una instalación convencional de Python registrada. Se preparó Python
3.12.16 con uv dentro de `.python/` y un entorno independiente `.venv/`, sin añadir Python al
PATH ni al registro. `.bootstrap/`, `.python/`, `.cache/` y `.venv/` son locales y están ignorados.
El entorno actual ya está creado; no necesitás reinstalar para ejecutar las pruebas locales.

## Configuración de OpenAI

Completar `OPENAI_API_KEY` en **el `.env` de esta carpeta**. Nunca pegar claves en código,
mensajes ni ejemplos. Las variables del proceso tienen prioridad sobre el archivo local.
La configuración no carga `.env` de los módulos anteriores.

```dotenv
OPENAI_API_KEY=
OPENAI_MODEL=gpt-5.4-mini
RECURSION_LIMIT=10
MAX_CONTEXT_TOKENS=6000
```

El modelo predeterminado admite tool calling. Se usa `reasoning_effort="none"`, un máximo
de 700 tokens de salida por llamada, timeout de 45 segundos y un reintento de transporte.
Cambiar el modelo requiere comprobar compatibilidad con estos parámetros. El límite de pasos
no es un límite monetario; los reintentos HTTP son distintos de los ciclos del agente.
Las consultas reales envían mensajes y resultados de herramientas a OpenAI y consumen API.
La exportación de trazas es local; el ejecutor desactiva el trazado externo de LangSmith.

## Pruebas locales, sin API ni saldo

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m mypy
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe verify_local.py
```

Las pruebas usan herramientas reales, consultas SQLite reales y un checkpointer en disco.
El **modelo es guionado** y se encuentra exclusivamente en `tests/`: entrega respuestas
preparadas y comprueba las observaciones recibidas. No es una alternativa al LLM en la CLI.
Los tests bloquean conexiones externas y comprueban memoria al abrir un segundo proceso Python,
aislamiento entre hilos, llamadas dependientes, errores, aclaración, límite de pasos y recorte.
`verify_local.py` regenera tres ejemplos con el campo `mode="simulado_modelo_guionado"`.

Verificación observada el **16 de diciembre de 2026**, con Python **3.12.16** en Windows:

| Comprobación | Resultado |
|---|---|
| `pytest` | **22 aprobadas**, 0 fallidas, en 12,29 segundos |
| `mypy` estricto | Sin errores en los 7 archivos de aplicación |
| `ruff check` | Sin observaciones |
| Compatibilidad de dependencias (`uv pip check`) | 57 paquetes compatibles |
| Memoria tras cerrar y reabrir SQLite | Comprobada con modelo guionado |
| Memoria entre dos procesos Python | Comprobada con modelo guionado |
| Contrato HTTP de ChatOpenAI | Comprobado con SDK real y transporte HTTP simulado |
| Ejemplos locales generados | 2 llamadas en consulta múltiple, 0 en seguimiento, 3 en recuperación |
| OpenAI remoto y decisiones autónomas del LLM | **Pendiente**, sin clave con saldo |
| Repositorio de entrega | Público: `gustavo-serrano/curso-ai-engineering` |

Los ejemplos guardados son ejecuciones reales de la infraestructura local con respuestas
guionadas del modelo. No se presentan como respuestas obtenidas de OpenAI. La prueba HTTP
simulada tampoco valida autenticación, disponibilidad, saldo ni selección semántica de herramientas.

## Uso real y memoria entre ejecuciones

Después de configurar una clave con saldo:

```powershell
.\.venv\Scripts\python.exe main.py '¿Cuántos pedidos tuvo el cliente 102 y cuál fue el total?' --thread-id cliente-102 --trace artifacts/consulta.json
.\.venv\Scripts\python.exe main.py '¿Y el último? Decime su estado y fecha.' --thread-id cliente-102 --trace artifacts/seguimiento.json
# Este hilo nuevo no tiene el contexto de cliente-102:
.\.venv\Scripts\python.exe main.py '¿Y el último?' --thread-id otro-hilo
```

El cliente 102 es Ana López. Tiene tres pedidos por un total de ARS $14.500. El último es
P-1003, del 14/12/2026, por ARS $4.000, con estado `enviado`. Son datos ficticios fijos.
`buscar_pedidos` devuelve el resumen y el último ID, pero no el estado: el modelo debe obtener
el estado mediante una segunda llamada a `detalle_pedido`. El cliente 105 existe sin pedidos;
un cliente inexistente se distingue de un cliente con cero pedidos.

Para observar ambigüedad: `¿Cuántos pedidos tiene Ana?` Hay dos candidatas, Ana López y
Ana Torres; el comportamiento esperado es preguntar cuál. Para observar recuperación:
`Consultá P-9999 del cliente 102; si no existe, buscá su último pedido real y decime su estado.`

## Generar la evidencia real de entrega

```powershell
.\.venv\Scripts\python.exe demo.py
```

La demo crea IDs nuevos, ejecuta una consulta que necesita al menos dos llamadas, cierra
SQLite, lo reabre para una pregunta de seguimiento y ejecuta el escenario del pedido inexistente.
Guarda `artifacts/multistep_real.json`, `memoria_real.json` y `recuperacion_real.json`.
Si la primera consulta no tiene al menos dos llamadas, termina con error. Revisar también
que las respuestas finales sean correctas: el conteo de llamadas no certifica calidad.

Las trazas describen el ciclo ReAct observable: mensaje del usuario, `tool_calls` del modelo,
`ToolMessage` con resultados o errores y respuesta final. No solicitan ni exportan razonamiento
privado, cabeceras, claves ni metadatos internos del proveedor.

Antes de entregar:

1. Ejecutar y revisar las tres trazas reales con una API key con saldo.
2. Copiar las trazas revisadas desde `artifacts/` a `examples/`, identificadas como reales.
3. Actualizar el estado de verificación de este README.
4. Comprobar que el módulo y las evidencias actualizadas sean accesibles en el repositorio público.
5. Entregar la URL del repositorio. No hace falta PDF ni otro documento aparte.

Repositorio del curso: [gustavo-serrano/curso-ai-engineering](https://github.com/gustavo-serrano/curso-ai-engineering).
La API pública de GitHub confirmó que el repositorio es público. El código de esta pre-entrega
está en `Modulo 5/pre-entrega-5`; las evidencias pendientes se indican arriba.

## Límites y alcance de la memoria

SQLite guarda el estado por hilo incluso después de cerrar el proceso. Esto es memoria
persistente de conversación, no memoria semántica compartida entre usuarios o distintos hilos.
Un `thread_id` identifica una conversación; en esta CLI local no es un mecanismo de autenticación.
No ejecutar dos consultas simultáneas sobre el mismo hilo. SQLite es apropiado para esta práctica
local; la persistencia por sí sola no demuestra escalabilidad de producción.

El contexto enviado al modelo tiene un presupuesto aproximado y descarta los turnos más antiguos
completos si es necesario. Puede olvidar referencias muy viejas. No separa tool calls de sus
observaciones ni corta el turno actual; un turno individual demasiado largo produce un error.
El presupuesto no incluye el esquema de herramientas ni la salida reservada. Los checkpoints
históricos permanecen en disco: recortar mensajes no borra el historial almacenado.

Si se alcanza `recursion_limit`, la CLI termina con código 2 y no publica una respuesta como
completa. Si un hilo quedó inconcluso, no acepta un mensaje nuevo sobre ese estado: usá otro
`thread_id` para una consulta nueva. El programa no implementa todavía una CLI de reanudación de
pasos interrumpidos. Otros fallos terminan con código 1 y un diagnóstico sin detalles sensibles.

## Referencias oficiales consultadas

- [LangGraph: grafo de un agente](https://docs.langchain.com/oss/python/langgraph/quickstart).
- [tools_condition](https://reference.langchain.com/python/langgraph.prebuilt/tool_node/tools_condition).
- [AsyncSqliteSaver y su ciclo de vida](https://reference.langchain.com/python/langgraph.checkpoint.sqlite/aio/AsyncSqliteSaver).
- [Memoria y administración de mensajes](https://docs.langchain.com/oss/python/langgraph/add-memory).
- [ChatOpenAI y vinculación de herramientas](https://docs.langchain.com/oss/python/integrations/chat/openai).
- [Modelo predeterminado: GPT-5.4 mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini).
