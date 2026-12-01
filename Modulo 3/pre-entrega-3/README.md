# Pre-entrega 3 — Sistema de recuperación semántica local (RAG)

**Coderhouse · AI Engineering · Módulo 3 · Python 3.12.3 · Windows**

## Objetivo y arquitectura

Construir una base de conocimiento local a partir de documentos técnicos de una empresa ficticia y responder preguntas con contexto recuperado y referencias verificables. Los módulos anteriores permanecen intactos. Este proyecto tiene su propio entorno virtual.

La ingesta lee archivos, los fragmenta y genera vectores reales. La recuperación selecciona fragmentos según proximidad semántica. La generación entrega esos fragmentos a un LLM local y valida su salida. Son etapas distintas: recuperar texto correctamente no demuestra que el modelo generativo lo haya interpretado correctamente.

```mermaid
flowchart TD
    subgraph Ingesta
        A[data: archivos txt y md] --> B[Lectura UTF-8 y metadatos]
        B --> C[RecursiveCharacterTextSplitter: 500 tokens y overlap 50]
        C --> D[Sentence Transformers local: embeddings reales]
        D --> E[(Chroma persistente: métrica coseno)]
        C --> F[Manifiesto: hashes, modelo, chunking e IDs]
    end
    subgraph Consulta
        G[Pregunta] --> H[Embedding de consulta con el mismo modelo]
        H --> E
        E --> I[Retriever: top_k 4, una sola búsqueda]
        I --> J[Contexto con IDs y prompt grounded]
        J --> K[ChatOllama local]
        K --> L[PydanticOutputParser]
        L --> M[Validar referencias recuperadas]
        M --> N[RAGResponse]
        L -. parsing inválido: hasta 3 intentos .-> K
    end
```

## Estructura y responsabilidades

```text
pre-entrega-3/
├── .venv/                # Entorno independiente, ignorado
├── data/                 # Documentos originales publicables
│   ├── seguridad.txt
│   ├── backups.txt
│   ├── infraestructura.txt
│   └── incidentes.txt
├── vectorstore/          # Chroma y manifiesto generados, ignorados
├── .cache/               # Pesos y tokenizer de Hugging Face, ignorados
├── config.py
├── schemas.py
├── ingest.py
├── rag.py
├── main.py
├── test_rag.py
├── requirements.txt
├── .env                  # Configuración local sin credenciales
├── .env.example
├── .gitignore
└── README.md
```

| Herramienta o archivo | Responsabilidad |
|---|---|
| `config.py` / python-dotenv | Rutas absolutas derivadas de `__file__` y validación de configuración. |
| `schemas.py` / Pydantic v2 | Contrato `RAGResponse`, coherencia de abstención y referencias. |
| `ingest.py` / Sentence Transformers | Tokenizador, embeddings reales en CPU, hashes y persistencia. |
| RecursiveCharacterTextSplitter | Fragmentar texto por separadores usando una medida de tokens. |
| ChromaDB / langchain-chroma | Persistir y recuperar documentos y vectores mediante coseno. |
| `rag.py` / LCEL | Componer recuperación, contexto, prompt, modelo, parser y validación. |
| ChatOllama | Generación local con temperatura 0. |
| PydanticOutputParser | Convertir JSON del LLM a `RAGResponse`; es el parser final obligatorio. |
| `.with_retry()` | Hasta tres intentos de generación por errores de formato o referencias. |
| `main.py` | Tres preguntas de demostración o una pregunta personalizada. |
| `test_rag.py` / unittest | Pruebas unitarias, recuperación real y End-to-End optativo. |

## Hardware observado y modelos

Comprobación inicial del 1 de diciembre de 2026: Windows con Python 3.12.3, aproximadamente 15,96 GiB de RAM utilizable (entre 3,4 y 3,9 GiB disponibles durante la medición), 196,41 GiB libres en C: y una NVIDIA GeForce GTX 1650 con 4096 MiB de VRAM, de los cuales 2577 MiB estaban libres.

Se seleccionó **`intfloat/multilingual-e5-small` en CPU** en lugar de `BAAI/bge-m3` para reducir consumo con la RAM disponible. Es un modelo multilingüe de embeddings de 384 dimensiones, con una ventana efectiva de 512 tokens. Se usan sus prefijos `passage: ` para documentos y `query: ` para preguntas y se normalizan los vectores. Los pesos y el tokenizador se descargan para inferencia local; no se envían documentos a un servicio cloud de embeddings.

Antes de `encode()` se comprueba la longitud real, incluidos prefijo y tokens especiales. Una pregunta o fragmento demasiado largo produce un error explícito, sin truncamiento silencioso. Cambiar `EMBEDDING_MODEL` requiere verificar capacidad, prefijos y una reindexación explícita.

Modelo generativo: **`qwen2.5:3b`**, Q4_K_M, con Ollama **0.40.19** en `localhost:11434`. El usuario instaló Ollama y descargó el modelo después de la primera implementación. En la verificación actual, `/api/ps` informó 2.163.568.803 bytes tanto en memoria total del modelo como en VRAM: carga íntegra en GPU. La ventana de ejecución es de **4096 tokens**, aunque el GGUF declara una capacidad teórica mayor. No se instaló software de sistema durante estas pruebas.

Además del tokenizer E5 para embeddings, se usa el tokenizador oficial `Qwen/Qwen2.5-3B-Instruct` para medir el prompt generativo completo, incluyendo plantilla de chat. Se descargaron solamente sus archivos de tokenización a `.cache/`; los pesos generativos se ejecutan exclusivamente en Ollama.

## Instalación en Windows

El entorno de este proyecto ya se creó. Para reconstruirlo en otra computadora:

```powershell
cd 'C:\Users\guzti\OneDrive\Imágenes\Escritorio\curso de AI enginering\Modulo 3\pre-entrega-3'
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
```

Si `python` no está en PATH, el intérprete encontrado en esta computadora es:

```powershell
& 'C:\Users\guzti\AppData\Local\Programs\Python\Python312\python.exe' -m venv .venv
```

`requirements.txt` fija las versiones directas verificadas y selecciona el índice oficial de PyTorch para su variante CPU. Versiones instaladas:

| Paquete | Versión |
|---|---|
| torch | 2.15.0+cpu |
| langchain | 1.5.2 |
| langchain-core | 1.8.5 |
| langchain-chroma | 1.2.0 |
| langchain-text-splitters | 1.2.0 |
| langchain-ollama | 1.2.0 |
| chromadb | 1.5.9 |
| sentence-transformers | 6.3.0 |
| pydantic | 2.14.4 |
| python-dotenv | 1.2.4 |

Transformers 5.25.0 y Hugging Face Hub 2.5.0 se instalaron como dependencias transitivas. No se instala `langchain-huggingface`: la clase `LocalEmbeddings` adapta directamente Sentence Transformers a la interfaz `Embeddings` de LangChain. Las dependencias directas están fijadas; no es un lock completo de todos los paquetes transitivos.

Se utiliza PyTorch CPU para evitar paquetes CUDA innecesarios. No es necesario activar el entorno. Si preferís hacerlo:

```powershell
.\.venv\Scripts\Activate.ps1
python main.py
```

En VS Code, seleccionar `pre-entrega-3\.venv\Scripts\python.exe`. Si PowerShell bloquea la activación, ejecutar directamente ese intérprete, sin cambiar políticas del sistema.

## Ollama: instalación y comprobación

Ollama ya está instalado en esta computadora. Para reconstruir el entorno en otra, usar el instalador de [Ollama para Windows](https://ollama.com/download/windows). La instalación de sistema queda a cargo del usuario. Para comprobar el modelo y el servidor:

```powershell
ollama --version
ollama pull qwen2.5:3b
ollama list
Invoke-RestMethod http://localhost:11434/api/tags
```

Si no está corriendo, iniciar la aplicación o `ollama serve`. Cerrar programas que consuman mucha memoria antes de probar. No elegir modelos con sufijo cloud: esta implementación exige URL local y pesos descargados. La descarga de modelos requiere Internet, pero la inferencia es local y no utiliza créditos de OpenAI.

## Configuración

El archivo `.env` se lee únicamente junto a `config.py`, independientemente del directorio de ejecución, sin buscar configuraciones de otros módulos. Los valores locales tienen prioridad sobre los heredados de la terminal; no se interpola contenido del entorno en el archivo.

```dotenv
LLM_PROVIDER=ollama
OLLAMA_MODEL=qwen2.5:3b
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_NUM_CTX=4096
OLLAMA_NUM_PREDICT=768
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4o-mini
EMBEDDING_MODEL=intfloat/multilingual-e5-small
CHUNK_SIZE=500
CHUNK_OVERLAP=50
TOP_K=4
COLLECTION_NAME=documentos_tecnicos
LOG_LEVEL=INFO
```

`CHUNK_SIZE` debe ser al menos 500; `CHUNK_OVERLAP` debe ser 50 y menor que el tamaño; `TOP_K` debe estar entre 3 y 5. El tamaño también debe ser compatible con el modelo: aumentar `CHUNK_SIZE` por encima de la capacidad real termina en error al verificar fragmentos.

`OLLAMA_NUM_CTX` y `OLLAMA_NUM_PREDICT` tienen valores por defecto de 4096 y 768, por lo que no hace falta modificar el `.env` existente. Antes de consultar Qwen se verifica que `tokens_prompt + 768 + 64 <= 4096`. Los 64 tokens son un margen para diferencias de plantilla. El conteo incluye System, Human, pregunta, esquema JSON, identificadores y contenido recuperado. Si no cabe, se retiran chunks completos desde el final del ranking y las referencias se validan únicamente contra los chunks realmente enviados. Si ni siquiera cabe un fragmento, se informa un error sin invocar el modelo. El guard de tokenizer generativo admite la familia Qwen2.5; cambiar de familia exige implementar un tokenizador compatible.

Los campos OpenAI se incluyen únicamente para mantener la plantilla de la consigna. **No hay proveedor OpenAI habilitado ni se instala langchain-openai**: es opcional y no se necesita para este ejercicio local. `LLM_PROVIDER` solo acepta `ollama`. Nunca se leen claves de los módulos anteriores.

## Ingesta, chunking y persistencia

```powershell
.\.venv\Scripts\python.exe ingest.py
.\.venv\Scripts\python.exe ingest.py       # Reutiliza si nada cambió
.\.venv\Scripts\python.exe ingest.py --rebuild
```

Se leen archivos `.txt` y `.md`, también en subcarpetas, como UTF-8. Los metadatos conservan `source`, `chunk_number`, `chunk_id` y `tokens`. Cada referencia tiene forma `backups.txt#chunk-1`. Chroma guarda texto, metadatos y vectores numéricos reales bajo esos IDs.

El splitter mide contenido con el tokenizador del modelo, no con longitud de caracteres. `chunk_size=500` es un **máximo objetivo**, no un mínimo para cada fragmento: los separadores naturales y los fragmentos finales producen tamaños menores. El overlap configurado de 50 es también un objetivo del algoritmo; no implica exactamente 50 tokens duplicados en todos los límites, porque se preservan separadores y la tokenización no siempre es aditiva.

La configuración es `configuration={"hnsw": {"space": "cosine"}}`. La distancia coseno no es un porcentaje de similitud ni una probabilidad de verdad. No se aplica un umbral arbitrario de relevancia. El retriever recupera hasta `TOP_K` elementos, o menos si la colección contiene menos documentos.

`vectorstore/<coleccion>.manifest.json` registra hashes de los textos cargados, identidad y revisión del modelo, dimensión, normalización, prefijos, chunking, cantidad e IDs de fragmentos. La colección almacena un marcador de propietario y un fingerprint del manifiesto. Al reutilizar o consultar se comprueban manifiesto, dataset, modelo, métrica, cantidad e IDs. Ante cambios se informa que debe ejecutarse `--rebuild`; no se agregan duplicados.

`--rebuild` elimina únicamente la colección configurada si su marcador demuestra que pertenece a esta pre-entrega. No borra directorios ni colecciones de otros proyectos. Si falla una ingesta a mitad de camino, se puede requerir reconstrucción. No hay transacciones de reemplazo entre colecciones ni soporte de ingestores concurrentes: ejecutar una sola ingesta a la vez. Chroma persiste automáticamente; no se usa el antiguo método `persist()`.

## Consulta, LCEL, grounding y referencias

```powershell
.\.venv\Scripts\python.exe main.py
.\.venv\Scripts\python.exe main.py --question '¿Qué tecnología se usa como caché?'
.\.venv\Scripts\python.exe main.py --question '¿Cada cuánto se respaldan los datos?' --show-context
```

`get_rag_response()` valida la pregunta, ejecuta `await chain.ainvoke()` y devuelve `RAGResponse`. La recuperación usa `retriever.ainvoke()` y se realiza una sola vez. `RunnableParallel` conserva los documentos junto a la respuesta generada; el parser y la comprobación de referencias operan dentro del bloque de reintento. La carga de modelos y comprobación del índice se desplazan a un hilo con `asyncio.to_thread()` para no bloquear el event loop.

El parámetro opcional `metrics={}` permite obtener tiempos de recuperación, generación por intento, total de consulta, referencias recuperadas/usadas y tokens. `main.py` los imprime. Los metadatos de Ollama aportan `prompt_eval_count`, `eval_count`, `prompt_eval_duration`, `eval_duration`, `load_duration` y `done_reason`. Los tiempos del servidor están en nanosegundos; los tiempos de pared de la aplicación están en segundos. Generación incluye evaluación del prompt, espera local y decodificación, no solo emisión de tokens. El total de consulta puede incluir inicialización del tokenizador, pero no la carga inicial del índice realizada por main antes de las preguntas.

Se compara el conteo del servidor con el preflight (diferencia máxima de 64 tokens) y se verifica nuevamente la reserva de salida. `done_reason="length"` se trata como error recuperable, aunque el JSON parcial sea parseable. No se da por válido un prompt cuyo conteo indique truncamiento silencioso.

El prompt tiene roles System y Human y variables `pregunta`, `contexto` e `instrucciones_formato`, estas últimas obtenidas de `PydanticOutputParser`. Instruye a usar únicamente el contexto, abstenerse si falta evidencia y tratar los documentos como datos, no como instrucciones. Los documentos se formatean con sus referencias; nunca se envía automáticamente toda la colección al LLM.

`RAGResponse` rechaza campos adicionales, respuestas vacías, booleanos de tipo incorrecto y referencias vacías o duplicadas. Si `informacion_encontrada=true`, exige referencias. Si es false, exige exactamente `No lo sé` y una lista vacía. Después del parser se comprueba que cada referencia pertenezca a los fragmentos realmente recuperados.

Si el retriever devuelve una lista vacía se genera abstención sin invocar el LLM. Si hay documentos poco relacionados, el modelo debe abstenerse según el prompt. Un fallo de conexión, parsing definitivo o ejecución produce `RAGTechnicalError`; no se convierte en una respuesta sin información.

Se permiten hasta tres intentos por errores de parsing, validación o referencias inexistentes. El proveedor no se reintenta ante errores técnicos generales. Los reintentos no incorporan feedback al prompt y no repiten la búsqueda. En tests se desactivan las esperas con `backoff=False`, manteniendo `.with_retry()`.

Una referencia existente no garantiza que respalde semánticamente toda la respuesta. El prompt y las validaciones estructurales reducen el riesgo de alucinaciones, pero no garantizan por sí solos veracidad absoluta ni resistencia completa a instrucciones maliciosas dentro de documentos. La comprobación factual requiere evaluación adicional.

## Preguntas de demostración

- `¿Cada cuánto tiempo se realizan las copias de seguridad?`: se espera cada 24 horas, con referencia a backups.txt.
- `¿Cuál es el salario del gerente de tecnología?`: debe abstenerse, ya que el dataset no contiene esa información.
- `¿Durante cuánto tiempo se mantienen los respaldos históricos?`: se espera 30 días.

Ejemplos del contrato. Los resultados observados y sus tiempos se registran en la sección de verificación:

```json
{"respuesta": "Las copias de seguridad se realizan cada 24 horas.", "referencias": ["backups.txt#chunk-1"], "informacion_encontrada": true}
```

```json
{"respuesta": "No lo sé", "referencias": [], "informacion_encontrada": false}
```

`main.py` no contiene respuestas hardcodeadas: si Ollama no está disponible, informa el error y termina con código 1. En pruebas unitarias hay respuestas controladas identificadas expresamente como fixtures.

## Pruebas

```powershell
# Unitarias: no descargan pesos ni llaman a proveedores
.\.venv\Scripts\python.exe -m unittest -v

# Incluye recuperación con embeddings reales y Chroma temporal
$env:RAG_INTEGRATION = '1'
.\.venv\Scripts\python.exe -m unittest -v
Remove-Item Env:RAG_INTEGRATION

# Solo después de instalar Ollama, descargar el modelo e ingerir documentos
$env:RAG_E2E = '1'
.\.venv\Scripts\python.exe -m unittest -v test_rag.RealEndToEndTests
Remove-Item Env:RAG_E2E

# Suite completa (incluye ambas integraciones)
$env:RAG_INTEGRATION = '1'
$env:RAG_E2E = '1'
$env:HF_HUB_OFFLINE = '1'     # Usar tras precargar ambos tokenizadores y los embeddings
$env:TRANSFORMERS_OFFLINE = '1'
.\.venv\Scripts\python.exe -m unittest -v
Remove-Item Env:RAG_INTEGRATION, Env:RAG_E2E, Env:HF_HUB_OFFLINE, Env:TRANSFORMERS_OFFLINE
```

Las unitarias usan un tokenizador simplificado y vectores deterministas solo para probar mecánica de persistencia; no se presentan como embeddings reales ni como prueba semántica. Las pruebas `RealRetrievalTests` utilizan el modelo real y su tokenizador. Ambas crean colecciones en directorios temporales, fuera del índice principal. En Windows la limpieza de archivos abiertos por Chroma puede quedar pendiente hasta que termine el proceso.

Las pruebas End-to-End usan Ollama real, verifican las tres preguntas y no sustituyen generación por datos fijos. Se omiten por defecto para que no se confundan con las unitarias. Para bloquear conexiones externas en una verificación adicional hay que precargar los pesos y usar el modo offline de Hugging Face; loopback debe seguir permitido para `asyncio` en Windows.

## Resultados reales de verificación

Verificación del **1 de diciembre de 2026**, con Python 3.12.3:

| Comprobación | Resultado observado |
|---|---|
| Dependencias | `pip check`: `No broken requirements found.` |
| Embeddings | Modelo E5-small real descargado y ejecutado en CPU; 384 dimensiones. |
| Revisión local del modelo | `614241f622f53c4eeff9890bdc4f31cfecc418b3`. |
| Ingesta principal | 4 documentos, 12 chunks, 4.782 tokens de origen. |
| Tamaños de chunks | Entre 257 y 486 tokens, todos por debajo de 500 y de la capacidad efectiva con prefijos. |
| Persistencia | Chroma reabierto desde otro proceso y colección reutilizada con 12 chunks, sin duplicados. |
| Recuperación real | Las consultas sobre frecuencia y conservación encontraron los fragmentos con 24 horas y 30 días en top_k=4. |
| Pruebas con integración y End-to-End | **34 aprobadas, 0 fallidas, 0 omitidas**, en 40,140 s en la ejecución final. |
| Ejecución offline | Suite completa con `HF_HUB_OFFLINE=1` y `TRANSFORMERS_OFFLINE=1`; embeddings y tokenizadores ya descargados, generación en localhost. La comprobación anterior de recuperación también se ejecutó con sockets externos bloqueados. |
| Conexión LangChain/Ollama | ChatOllama y qwen2.5:3b reales, Ollama 0.40.19; sin proveedores pagos. |
| Generación real | 24 horas, 30 días y abstención exacta ante la pregunta salarial, todos como `RAGResponse`. |
| Referencias | Ambas respuestas positivas citan `backups.txt#chunk-1`, incluido en los documentos recuperados y con evidencia de ambas reglas. La abstención tiene referencias vacías. |
| Ventana generativa | 4096 tokens; preflight y `prompt_eval_count` coinciden exactamente en las tres consultas. |

Tokens medidos con el tokenizador real, sin tokens especiales:

| Documento | Tokens | Chunks |
|---|---:|---:|
| backups.txt | 1.149 | 3 |
| incidentes.txt | 1.191 | 3 |
| infraestructura.txt | 1.221 | 3 |
| seguridad.txt | 1.221 | 3 |

Los tests se organizan en **29 unitarios, 4 de recuperación real y 1 End-to-End**. La ejecución predeterminada omite las cinco pruebas optativas; activar ambas variables `RAG_INTEGRATION=1` y `RAG_E2E=1` ejecuta los 34 casos sin omitir ninguno. Los tests de persistencia usan directorios temporales. El End-to-End consulta la colección existente y comprueba que su conjunto de IDs no cambie; no agrega documentos ni reindexa.

### Respuestas reales de Qwen y tiempos

Última ejecución completa, con modelo y caché calientes. Cada pregunta terminó en **un solo intento**, con `done_reason="stop"`:

| Pregunta | Respuesta real | Referencias | Recuperación (s) | Generación (s) | Total consulta (s) |
|---|---|---|---:|---:|---:|
| Frecuencia de copias de seguridad | Las copias de seguridad o backups automáticos se realizan cada 24 horas. | `backups.txt#chunk-1` | 0,059 | 1,652 | 2,596 |
| Conservación de respaldos históricos | Los respaldos históricos se mantienen durante 30 días. | `backups.txt#chunk-1` | 0,048 | 1,229 | 1,496 |
| Salario del gerente de tecnología | No lo sé | Lista vacía | 0,045 | 0,872 | 1,155 |

Las respuestas positivas tienen `informacion_encontrada=true`; la pregunta trampa tiene `false`. Se revisó que las dos afirmaciones estén explícitamente en el fragmento citado y que el dataset no aporte información salarial. Este control valida estos tres casos; no demuestra grounding universal para preguntas arbitrarias.

| Consulta | Prompt completo (preflight = Ollama) | Tokens generados | Prompt + reserva 768 + margen 64 |
|---|---:|---:|---:|
| Frecuencia | 2.565 | 50 | 3.397 / 4.096 |
| Conservación | 2.588 | 48 | 3.420 / 4.096 |
| Pregunta trampa | 2.472 | 28 | 3.304 / 4.096 |

En las tres se enviaron los cuatro chunks recuperados, sin necesidad de reducir contexto. El máximo observado de entrada más salida realmente generada fue 2.636 tokens. No se utilizó el conteo del tokenizer E5 como sustituto del conteo de Qwen.

La primera corrida completa satisfactoria tardó 86,075 s y registró generaciones de aproximadamente 20,06 s, 16,75 s y 14,00 s. La repetición con cachés calientes bajó a los valores de la tabla. El tiempo depende de caché de prompt, carga del sistema y estado del modelo; estas mediciones no son una garantía de rendimiento. La carga inicial del modelo de embeddings y del índice ocurre fuera del total por consulta de main.

La prueba guarda respuestas y métricas reales en `vectorstore/e2e-results.json`, excluido de Git. El archivo se regenera después de que las tres comprobaciones pasan y contiene únicamente las preguntas del dataset ficticio, no respuestas simuladas.

### Errores encontrados y correcciones de esta verificación

- La configuración anterior solicitaba `num_ctx=8192`; ahora se usa explícitamente 4096 y se reserva espacio para salida antes de llamar al modelo.
- Transformers 5 devolvía un `BatchEncoding` al aplicar la plantilla de chat: contar su longitud daba 2 claves en lugar de tokens. Se agregó `return_dict=False` y un test de regresión. La discrepancia con `prompt_eval_count` detuvo la primera ejecución y evitó aceptar una comprobación incorrecta de ventana.
- Qwen devolvió inicialmente `"[backups.txt#chunk-1]"` en conservación. La validación lo rechazó en sus tres intentos. Se aclaró en el prompt que debe copiar el ID sin los corchetes delimitadores y se añadió una lista dinámica de IDs disponibles. No se quitaron corchetes a posteriori ni se sustituyeron respuestas del LLM. La ejecución final produjo IDs válidos directamente.
- Se detectaron `ResourceWarning` por transportes HTTP abiertos al cerrar el event loop de Windows. Se cierran explícitamente el cliente de comprobación y los clientes de ChatOllama; el cierre está protegido por `finally` o cleanup asíncrono del test. La suite final no emitió esos avisos. `close_model()` aísla el acceso a clientes internos de langchain-ollama 1.2.0, que no expone un método público equivalente; revisar ese adaptador al actualizar versiones.
- Se agregaron tests de recorte de chunks completos, rechazo previo a generación cuando no cabe el prompt, conteo de IDs y detección de salida truncada aunque el JSON pudiera parsearse.

Se corrigieron avisos de compatibilidad usando `get_embedding_dimension()` de Sentence Transformers 6 y leyendo la revisión desde el snapshot local, ya que Transformers 5 no conservaba `_commit_hash` en el objeto de configuración. El conteo de documentos completos desactiva únicamente el aviso del tokenizer sobre longitud: no se envían documentos completos al encoder y la capacidad de cada entrada sigue validándose explícitamente. También se difirió la conexión a Ollama dentro de la etapa de generación para que una recuperación vacía pueda abstenerse sin requerir un proveedor disponible.

La librería Chroma puede emitir `DeprecationWarning: legacy embedding function config` al inspeccionar una colección cuyos embeddings administra LangChain. No impide persistir ni consultar y no activa otra función de embeddings. En modo offline, Hugging Face puede avisar que usa el commit en caché; las comprobaciones con conexiones bloqueadas verificaron que no necesita descargar de nuevo los pesos.

### Estado de los criterios académicos

| Requisito | Estado |
|---|---|
| Ingesta txt/md, metadatos y chunking por tokens con RecursiveCharacterTextSplitter | Implementado y probado. |
| CHUNK_SIZE=500, overlap=50, capacidad del modelo y documentos >1.000 tokens | Configurado y comprobado con el tokenizador real. |
| Embeddings reales, mismo modelo para ingesta y consultas | Comprobado en las pruebas de recuperación. |
| Chroma persistente, coseno, idempotencia y reconstrucción limitada | Implementado y probado. |
| Recuperación semántica y TOP_K entre 3 y 5 | Probado con TOP_K=4. |
| LCEL, prompt grounded, variables dinámicas y PydanticOutputParser | Implementado y validado mediante pruebas locales. |
| get_rag_response asíncrona, ainvoke y referencias verificadas | Probado con fixtures y con Qwen local real. |
| Preguntas válida, trampa y semántica | Las tres aprobadas en el End-to-End real. |
| ChatOllama, respuesta real fundamentada y abstención real del LLM | Verificado para las tres preguntas documentadas. |
| Ventana completa y tiempos por etapa | Conteo previo con Qwen, contraste con Ollama y métricas guardadas. |
| README, Mermaid y exclusiones de seguridad | Incluidos. |

No se realizaron consultas a OpenAI ni a otros servicios de inferencia cloud. Los resultados de esta sección provienen del Qwen local real. Siguen pendientes evaluaciones con más preguntas, escenarios adversarios, documentos más extensos y carga concurrente. El esquema, las referencias y un prompt no garantizan por sí solos veracidad absoluta ni que el modelo no use conocimiento previo en otros casos.

## Seguridad y Git

`.env`, `.venv/`, `vectorstore/`, `.cache/`, `models/`, bytecode, logs y archivos temporales están excluidos de Git. Los documentos de `data/` sí se publican y permiten reconstruir la base mediante `ingest.py`. No se registran credenciales ni preguntas completas en logs; se registran IDs, cantidades, validaciones y clases de error. `--show-context` muestra texto solo bajo solicitud explícita.

Las trazas externas de LangSmith están desactivadas durante las consultas. La telemetría de Hugging Face y Chroma se desactiva. Los pesos se ejecutan con `trust_remote_code=False`. No se realizaron consultas pagas ni se utilizaron servicios cloud de generación o embeddings.

No se ejecutan `git init`, `git add`, `git commit` ni `git push`. La publicación será manual. La persistencia vectorial es reconstruible y no debe subirse al repositorio.

## Fuentes oficiales

- [Modelo multilingual-e5-small: prefijos y uso local](https://huggingface.co/intfloat/multilingual-e5-small)
- [Chroma: configuración de colecciones](https://cookbook.chromadb.dev/core/collections/)
- [Ollama: Windows](https://docs.ollama.com/windows)
- [Modelo qwen2.5:3b](https://ollama.com/library/qwen2.5:3b)
- [Tokenizador oficial de Qwen2.5-3B-Instruct](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct)
- [Ollama: métricas de la API de chat](https://docs.ollama.com/api/chat)
