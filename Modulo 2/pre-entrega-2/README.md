# Pre-entrega 2 - Pipeline de procesamiento validado

**Coderhouse · AI Engineering · Módulo 2**

## Objetivo

Procesar un párrafo técnico mediante LangChain y LCEL, obtener entidades estructuradas y devolver un objeto `EntidadesTecnicas` validado con Pydantic v2. Practicar ejecución asíncrona, Structured Outputs, reintentos selectivos y logging sin exponer información sensible.

Los ejercicios anteriores permanecen intactos. Se reutiliza el entorno virtual de `Modulo 2`, sin instalar ni actualizar paquetes: las versiones existentes son compatibles.

## Archivos

```text
Modulo 2/
├── .venv/                     # Entorno existente compartido con este módulo
├── main.py                    # Ejercicio anterior, sin cambios
└── pre-entrega-2/
    ├── schemas.py             # Enum, contrato y normalización
    ├── chain.py               # Configuración, prompt, modelo, simulación y pipeline
    ├── main.py                # Demostración asíncrona
    ├── test_pipeline.py       # unittest, sin servicios externos
    ├── requirements.txt       # Dependencias directas con versiones verificadas
    ├── .env                   # Local, vacío de credenciales e ignorado por Git
    ├── .env.example           # Plantilla publicable
    ├── .gitignore
    └── README.md
```

`__pycache__/` puede generarse al ejecutar Python y está excluido de Git.

## Dependencias verificadas

Python **3.12.3** en Windows, con:

| Dependencia directa | Versión |
|---|---|
| langchain | 1.5.2 |
| langchain-core | 1.8.5 |
| langchain-openai | 1.8.5 |
| pydantic | 2.14.4 |
| python-dotenv | 1.2.4 |

El SDK `openai` 3.61.0 y LangSmith 0.16.3 son dependencias transitivas ya instaladas. Se usan las excepciones del SDK y el contexto de desactivación de trazas de LangSmith. Las pruebas también usan `httpx`, transitivo de LangChain, para construir excepciones HTTP ficticias en memoria. No se agregan dependencias de testing: `unittest`, `asyncio`, `logging`, `json`, `dataclasses` y `pathlib` pertenecen a Python.

Se fijan las dependencias directas para reproducir esta versión del ejercicio; `requirements.txt` no es un lock completo de todas las dependencias transitivas.

## Instalación y ejecución en Windows

Abrir PowerShell:

```powershell
cd 'C:\Users\guzti\OneDrive\Imágenes\Escritorio\curso de AI enginering\Modulo 2\pre-entrega-2'
..\.venv\Scripts\python.exe --version
..\.venv\Scripts\python.exe -m pip check
..\.venv\Scripts\python.exe main.py
..\.venv\Scripts\python.exe -m unittest -v
```

El entorno existente ya tiene las dependencias. Si se reconstruye el proyecto en otra computadora, crear primero el entorno desde `Modulo 2` con `python -m venv .venv`, regresar a `pre-entrega-2` e instalar:

```powershell
..\.venv\Scripts\python.exe -m pip install -r requirements.txt
..\.venv\Scripts\python.exe -m pip check
```

La activación es opcional:

```powershell
..\.venv\Scripts\Activate.ps1
python main.py
python -m unittest -v
```

Si PowerShell bloquea `Activate.ps1`, usar directamente el intérprete como en el primer bloque. No es necesario modificar políticas del sistema. En VS Code, seleccionar el intérprete `Modulo 2\.venv\Scripts\python.exe`.

También se puede ejecutar desde la raíz del curso:

```powershell
& '.\Modulo 2\.venv\Scripts\python.exe' '.\Modulo 2\pre-entrega-2\main.py'
```

## Variables de entorno

El `.env` local ya fue creado sin credenciales, con el mismo contenido de `.env.example`:

```dotenv
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4o-mini
MODO_SIMULADO=true
MAX_INTENTOS=3
TIMEOUT_SEGUNDOS=30
LOG_LEVEL=INFO
```

| Variable | Responsabilidad |
|---|---|
| `OPENAI_API_KEY` | Solo necesaria en modo real. Mantener vacía en la simulación. |
| `OPENAI_MODEL` | Modelo real; debe admitir el método `json_schema`. |
| `MODO_SIMULADO` | Solo acepta `true` o `false`. Mantener `true` para trabajar sin costos. |
| `MAX_INTENTOS` | Intentos totales, no cantidad de reintentos. Entero ≥ 2. |
| `TIMEOUT_SEGUNDOS` | Tiempo positivo y finito por intento; también configura el timeout del cliente. |
| `LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING`, `ERROR` o `CRITICAL`. Usar `INFO` para ver intentos. |

`dotenv_values()` usa la ruta de `.env` junto a `chain.py`, independientemente del directorio de ejecución. No busca otros archivos `.env`, no interpola variables y no modifica `os.environ`. Los valores locales tienen prioridad sobre los heredados de la terminal. Las pruebas inyectan una `Configuracion` explícita para no depender de credenciales locales.

## Contrato Pydantic

`NivelCriticidad` contiene exclusivamente `baja`, `media` y `alta`. `EntidadesTecnicas` exige:

- `tecnologias`: lista no vacía de strings no vacíos.
- `nivel_de_criticidad`: miembro del Enum.
- `resumen_tecnico`: string no vacío.

`ConfigDict(extra="forbid")` rechaza campos adicionales. Los validadores de Pydantic v2 eliminan espacios sobrantes y compactan espacios internos de nombres y resumen. El nivel de criticidad admite espacios exteriores, pero debe conservar uno de los valores válidos. No hay límites arbitrarios de longitud ni de cantidad de tecnologías.

Las reglas de contenido viven en validadores locales: el JSON Schema enviado al proveedor usa tipos simples, propiedades requeridas, Enum y `additionalProperties: false`. Si no se identifican tecnologías, se solicita una lista vacía y se produce un error de validación, en lugar de inventar una tecnología para satisfacer el contrato.

## Arquitectura y Structured Outputs

```text
process_text(text)
  → configuración y cadena propias de esta llamada
  → registrar intento
  → ChatPromptTemplate (System + Human)
  → modelo estructurado (real o Runnable simulado)
  → RunnableLambda(validación de raw, parsed, parsing_error)
  → objeto EntidadesTecnicas
```

El bloque completo de cada intento está dentro de `.with_retry()`. El flujo usa `await chain.ainvoke()` con un diccionario que contiene `texto` e `instrucciones_formato`. No se construye el prompt completo mediante interpolación manual. `process_text()` no crea un event loop ni utiliza esperas bloqueantes; `asyncio.run()` aparece únicamente en el punto de entrada de `main.py`.

En la rama real se construye:

```python
structured_model = model.with_structured_output(
    EntidadesTecnicas,
    include_raw=True,
    method="json_schema",
    strict=True,
)
chain = prompt | structured_model
```

Se eligió el método nativo `json_schema` para el modelo predeterminado `gpt-4o-mini`. No es necesario recurrir a function calling: las restricciones de contenido que podrían dificultar la compatibilidad del esquema se verifican localmente con Pydantic. Las descripciones orientan al modelo, pero la validación local sigue siendo obligatoria.

El modelo real se configura con `max_retries=0`, timeout y `temperature=0`. Para familias de razonamiento `o1`, `o3`, `o4` y `gpt-5` se omite la temperatura por compatibilidad. Cambiar el modelo requiere verificar sus capacidades; no se negocia automáticamente otro método ni se hace fallback silencioso. El pipeline envuelve el Runnable estructurado para capturar errores del SDK que ocurran antes de obtener `raw`.

Con `include_raw=True`, el sobre contiene `raw` (mensaje original), `parsed` (resultado Pydantic o `None`) y `parsing_error` (excepción o `None`). La etapa adicional `RunnableLambda`:

1. Exige un `AIMessage` original y revisa sus metadatos antes de aceptar `parsed`.
2. Rechaza truncamiento `finish_reason="length"`, estado `incomplete` y `incomplete_details` disponibles en los metadatos.
3. Detecta rechazo explícito, filtro de contenido y bloques de rechazo; no los reintenta.
4. Inspecciona errores de parsing, exige un objeto `EntidadesTecnicas` y revalida su contenido.
5. Devuelve exclusivamente el objeto Pydantic validado.

## Reintentos y errores

Se usa realmente `Runnable.with_retry()`, con `retry_if_exception_type=(ErrorRespuestaRecuperable,)`, máximo configurable y backoff exponencial con jitter. Tres intentos totales significan una ejecución inicial y hasta dos reintentos. Los contadores y simuladores se crean por llamada a `process_text()`, por lo que no se comparte estado mutable entre procesamientos concurrentes.

| Situación | Tratamiento |
|---|---|
| JSON mal formado, error de parser o validación Pydantic | Excepción recuperable y nuevo intento. |
| `parsed` ausente o tipo incorrecto | Excepción recuperable. |
| Truncamiento en `raw` | Excepción recuperable aunque `parsed` parezca válido. |
| `LengthFinishReasonError` del SDK, antes de `raw` | Se convierte en excepción recuperable. |
| Timeout por intento | Se convierte en excepción recuperable. |
| Rechazo del modelo o filtro de contenido | `ErrorRechazoModelo`, sin reintentos. |
| Credenciales ausentes o configuración inválida | Error antes de invocar el modelo. |
| Autenticación, cuota, solicitud inválida u otro error permanente | Se propaga sin reintentar; no se imprime su mensaje externo. |
| Intentos recuperables agotados | `ErrorExtraccion`, sin datos inventados ni fallback. |

`with_retry()` reejecuta el Runnable ante una excepción; **no incorpora automáticamente el mensaje de error a un nuevo prompt**. Esta pre-entrega no implementa feedback entre intentos. Repetir un esquema incompatible o una entrada sin tecnologías no garantiza recuperarse. El límite de tiempo se aplica a cada intento; el tiempo total puede incluir varios intentos y las esperas de backoff.

Los logs muestran inicio, modo, número de intento, clase de fallo recuperable, reintento programado, éxito y agotamiento. No muestran textos completos, respuestas crudas, claves ni detalles de excepciones externas. Para las pruebas se usa `backoff=False`: mantiene los reintentos reales de LangChain y elimina solamente las esperas.

## Simulación determinista sin costos

La simulación usa `RunnableLambda`, `AIMessage`, parsing JSON real y validación Pydantic real. Reproduce el sobre de Structured Outputs y atraviesa la misma validación, control de timeout y estrategia de reintentos del modo real.

| Escenario inyectable en `process_text(..., escenario=...)` | Resultado |
|---|---|
| `valido` | Válido en el primer intento. |
| `invalido_luego_valido` | Lista vacía en el primero, recuperación en el segundo. |
| `truncado_luego_valido` | `finish_reason="length"` en el primero, recuperación en el segundo. |
| `siempre_invalido` | Lista vacía en todos los intentos; error final. |
| `json_luego_valido` | JSON mal formado en el primero, recuperación en el segundo. |
| `sin_tecnologias` | Lista vacía; demuestra el error esperado del ejemplo ambiguo. |

La fixture de éxito corresponde exclusivamente al texto `TEXTO_EJEMPLO` de `chain.py`. Para otros textos, el simulador deja la lista vacía y termina en error: no es un extractor general ni atribuye el JSON fijo a textos arbitrarios. Incluso una descripción legítima con otras tecnologías requerirá una fixture propia o, posteriormente, el modo real. `escenario` solo selecciona datos en modo simulado.

**Los escenarios prueban el pipeline local; no prueban la capacidad de extracción de un LLM real ni la integración con la API de OpenAI. No se realizaron consultas reales contra OpenAI por falta de crédito.**

## Ejemplo y resultado de main.py

Entrada:

> La API desarrollada con FastAPI presenta errores críticos de conexión con PostgreSQL. Redis continúa funcionando, pero los usuarios no pueden acceder al sistema.

Salida simulada:

```json
{
  "tecnologias": ["FastAPI", "PostgreSQL", "Redis"],
  "nivel_de_criticidad": "alta",
  "resumen_tecnico": "Errores críticos de conexión entre FastAPI y PostgreSQL impiden el acceso de los usuarios; Redis sigue funcionando."
}
```

Se imprime `Tipo de dato: EntidadesTecnicas`, usando `resultado.model_dump_json(indent=2)`. Luego se muestran una recuperación y un caso ambiguo sin información técnica suficiente. Este último produce un error esperado y controlado; no hace fallar el mini-script.

Evidencia observada de recuperación:

```text
INFO chain: Intento 1/3
WARNING chain: Fallo recuperable en intento 1: Error de parsing o validación.
INFO chain: Reintento programado: 2/3
INFO chain: Intento 2/3
INFO chain: Procesamiento exitoso: objeto EntidadesTecnicas validado.
```

El caso ambiguo registra tres intentos, dos reintentos y `Intentos agotados: 3`, seguido de `Error esperado: No se pudo extraer un resultado válido tras 3 intentos.`

## Resultados locales y limitaciones

Verificaciones del 30 de noviembre de 2026:

- `pip check`: `No broken requirements found.`; no fue necesario instalar o actualizar dependencias.
- `main.py`: modo simulado, JSON y tipo esperados, recuperación en dos intentos y error ambiguo controlado; código de salida 0.
- Pruebas: **38 tests aprobados**, incluyendo contrato, cinco escenarios, cantidades reales de intentos, validación final, errores previos a `raw`, timeout, errores permanentes y concurrencia.
- Repetición con conexiones externas bloqueadas: **38 tests aprobados**. Se permitió únicamente loopback (`127.0.0.1`/`::1`), necesario para el funcionamiento interno de `asyncio` en Windows.
- Se construyó localmente la rama real de `with_structured_output()` con un valor de clave ficticio, sin llamar `invoke` ni `ainvoke` sobre ese modelo. Esto comprueba la compatibilidad local de las APIs, no la aceptación del esquema por OpenAI.

Las pruebas de número de intentos comprueban 1 en éxito inmediato, 2 en recuperación y exactamente 2, 3 o 4 según el máximo configurado al agotar intentos. Los rechazos y errores de autenticación, cuota y configuración del SDK se prueban localmente y realizan un solo intento.

Durante la primera ejecución de tests apareció un warning de serialización al revalidar un objeto intencionalmente inválido creado con `model_construct()`. Se agregó `warnings=False` al volcado previo a la revalidación para evitar que un warning exponga datos. La validación no se omite: el objeto inválido sigue siendo rechazado. La ejecución final no emitió ese warning.

Quedan pendientes autenticación real, aceptación remota del esquema, extracción de textos arbitrarios, clasificación de criticidad y comportamiento del proveedor bajo carga. Pydantic valida estructura y contenido básico; no demuestra veracidad factual. Las instrucciones de aislamiento del texto reducen el riesgo de prompt injection, pero no garantizan que un modelo real siempre las siga.

## Herramientas y responsabilidades

| Herramienta o componente | Responsabilidad |
|---|---|
| Pydantic v2 | Contrato, Enum, normalización y validación final. |
| `ChatOpenAI` | Cliente real con configuración explícita y sin retries internos. |
| Structured Outputs | Solicitar al proveedor una respuesta conforme al JSON Schema. |
| `ChatPromptTemplate` | Gestionar roles y las dos variables dinámicas. |
| LCEL y operador pipe | Componer etapas declarativamente. |
| `RunnableLambda` | Simulación, inspección de respuesta y adaptación de errores. |
| `.with_retry()` | Repetir el intento completo ante fallos recuperables. |
| `asyncio` | Ejecución asíncrona y límite temporal por intento. |
| `logging` | Evidencia de ejecución sin registrar datos sensibles. |
| `python-dotenv` | Leer exclusivamente la configuración de esta pre-entrega. |
| `unittest` / `IsolatedAsyncioTestCase` | Pruebas locales con event loops aislados. |

Los criterios académicos se implementan en `schemas.py`, `chain.py` y `main.py`: contrato Pydantic, cliente real, roles y variables, composición LCEL, uso de `with_structured_output()` y `with_retry()`, función asíncrona, validación, detección de incompletitud y logging. Los tests verifican la composición local y el comportamiento simulado; la rama remota permanece sin ejecutar.

## Seguridad y Git

No se leyeron ni copiaron credenciales existentes. El `.env` creado aquí tiene la clave vacía. Mantener `MODO_SIMULADO=true`; activar el modo real requiere una clave propia y crédito y puede generar costos.

Las trazas externas de LangSmith se desactivan dentro de `process_text()` mediante un contexto local, incluso si la terminal heredó una configuración de trazado. Nunca incluir claves en código, documentación o commits. `.env.example` es la plantilla compartible.

El `.gitignore` excluye `.env`, `.venv/`, `__pycache__/`, `*.pyc`, `.pytest_cache/` y `*.log`. Git detecta los ocho archivos publicables nuevos y omite el `.env` local y archivos temporales. El entorno reutilizado también permanece ignorado por Git. No se ejecutaron `git init`, `git add`, `git commit` ni `git push`; la publicación será manual.

## Referencias oficiales

- [LangChain: ChatOpenAI.with_structured_output](https://reference.langchain.com/python/langchain-openai/chat_models/base/ChatOpenAI/with_structured_output)
- [OpenAI: Structured Outputs, rechazos y respuestas incompletas](https://developers.openai.com/api/docs/guides/structured-outputs)
