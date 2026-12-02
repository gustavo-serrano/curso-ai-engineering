# Pre-entrega 4: recuperación híbrida escalable

Implementación independiente para Python 3.12.3 en Windows. Usa Pinecone Serverless para recuperación semántica, BM25 local y `EnsembleRetriever` con Reciprocal Rank Fusion (RRF). No llama a OpenAI ni Anthropic. Qwen 2.5 3B mediante Ollama es opcional: la recuperación y evaluación no dependen de él.

## Arquitectura

```mermaid
flowchart LR
    A[8 Markdown originales] --> B[Tokenizer E5 y RecursiveCharacterTextSplitter]
    B --> C[Corpus versionado y manifiesto local]
    B --> D[E5 local CPU: passage y normalización]
    D --> E[Pinecone Serverless AWS us-east-1]
    Q[Pregunta] --> F[E5 query normalizado]
    F --> E
    Q --> G[BM25Retriever en memoria]
    C --> G
    E --> H[EnsembleRetriever RRF 0.5 y 0.5]
    G --> H
    H --> I[Deduplicación chunk_id y top 5]
    I --> J[Evaluación contra Golden Set]
    I --> K[Qwen local opcional con citas]
```

Los dos recuperadores reciben hasta 20 candidatos cada uno. RRF calcula `sum(peso / (60 + posición))`, con posiciones desde 1. Los scores de cosine y BM25 no se suman directamente. Se deduplica mediante `chunk_id` y se conservan cinco resultados. Una consulta vacía produce cero resultados. La búsqueda vectorial puede devolver vecinos poco relevantes para preguntas fuera del corpus: no hay umbral de relevancia calibrado.

## Archivos

| Archivo | Responsabilidad |
|---|---|
| `config.py`, `.env.example`, `.gitignore` | Configuración validada y exclusiones |
| `setup_index.py` | Crear si falta, esperar, validar y mostrar estadísticas |
| `embeddings.py` | Modelo E5 real y controles de dimensión, norma y tokens |
| `corpus.py` | Chunking, IDs, metadata y manifiesto |
| `ingest.py` | Lotes, reintentos, upsert y verificación remota |
| `retriever.py` | BM25, adaptador semántico y EnsembleRetriever |
| `rag.py` | API RAGSystem, CLI y generación opcional |
| `evaluate.py` | Precision@5, Recall@5, latencia y promedios |
| `golden_definition.json` | Preguntas y criterios de relevancia fijados antes de recuperar |
| `prepare_golden.py`, `golden_set.json` | Materialización de etiquetas en IDs reales |
| `data/*.md` | Ocho textos técnicos originales con referencias |
| `tests/`, `pytest.ini` | Pruebas offline e integración explícita |
| `requirements.txt`, `requirements-lock.txt` | Dependencias directas y snapshot completo verificado |
| `cli.py` | Manejo de fallos sin imprimir respuestas HTTP |
| `VERIFICATION.md` | Informe de ejecución y pendientes reales |
| `verify_local.py`, `results/` | Verificación de embeddings reales e informes auditables sin secretos |

## Instalación

Desde la raíz del repositorio, en PowerShell:

```powershell
cd 'Modulo 4/pre-entrega-4'
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
Copy-Item .env.example .env  # solo si .env todavía no existe
```

Para replicar todo el entorno verificado, instalar `requirements-lock.txt` en lugar de `requirements.txt`. PyTorch usa ruedas CPU; no requiere CUDA ni ocupa la GPU de 4 GB que puede usar Ollama. La primera carga del modelo descarga pesos públicos desde Hugging Face; no llama a una API de inferencia. Modelos, cachés y entornos están excluidos de Git.

En el equipo de verificación el Python al que apuntaba el entorno anterior no estaba disponible. Se preparó un Python embebido 3.12.3 oficial en `.runtime/`, ignorado por Git. Ese entorno local permite reproducir los comandos sustituyendo `.\.venv\Scripts\python.exe` por `.\.runtime\python.exe`. Se recomienda el entorno virtual convencional para desarrollo en VS Code.

Los imports se comprobaron con las versiones instaladas: `Document`, `Embeddings` y `BaseRetriever` provienen de `langchain_core`; `BM25Retriever`, de `langchain_community.retrievers`; `EnsembleRetriever`, de `langchain_classic.retrievers`; el splitter, de `langchain_text_splitters`. No se necesita el paquete paraguas `langchain`. Se eligió el SDK nativo `pinecone` (API vectorial dense), permitido por la consigna, para controlar namespace, metadata, filtros y verificación fetch. `langchain-pinecone` ofrece `PineconeVectorStore`, pero no se instala ni se utiliza: no se mezclan ambas capas y no se habilitan sus embeddings remotos.

## Configuración segura

Editar únicamente el `.env` de esta carpeta y completar `PINECONE_API_KEY`. La plantilla contiene el resto de los valores solicitados. `OPENAI_API_KEY` puede permanecer vacía y no se lee ni utiliza. Las variables de entorno del proceso tienen precedencia sobre `.env`. La carga no busca archivos `.env` de otros módulos. No pegar claves en terminal, informes o commits. El programa no imprime la configuración ni cuerpos de error del SDK. Errores de validación de Pydantic se resumen sin valores de entrada.

Crear manualmente un proyecto **Starter gratuito** en Pinecone y usar su clave. El SDK no cambia la facturación ni contrata planes; tampoco puede inferir que cualquier clave pertenezca al plan gratuito. Comprobar el plan en la consola antes de ejecutar. El texto original se almacena en metadata de Pinecone y por tanto sale del equipo; los documentos incluidos son material de práctica sin secretos.

## Creación, preparación e ingesta

```powershell
.\.venv\Scripts\python.exe setup_index.py
.\.venv\Scripts\python.exe ingest.py
```

El índice es `curso-rag-modulo4`, Serverless AWS `us-east-1`, dimensión 384 y métrica cosine. El namespace es `documentacion-tecnica`. Si existe una incompatibilidad se detiene la ejecución: no hay eliminación ni recreación automática. La espera de disponibilidad tiene timeout de 180 segundos. `setup_index.py` muestra estadísticas del índice y sus namespaces; un namespace aparece al cargar registros.

Para preparar chunks sin clave y evaluar únicamente BM25:

```powershell
.\.venv\Scripts\python.exe ingest.py --prepare-only
.\.venv\Scripts\python.exe evaluate.py --bm25-only
```

Se usa `RecursiveCharacterTextSplitter` con 450 tokens como máximo y overlap objetivo de 50, medidos con el tokenizer E5 real. La división respeta separadores y el solapamiento efectivo puede ser menor; no se promete repetir exactamente 50 tokens en todos los límites. Se verifica además la entrada completa con `passage: ` y tokens especiales contra la capacidad efectiva del modelo de 512 tokens. Las consultas usan `query: ` y también se rechazan antes de truncar si exceden la ventana. Los embeddings se normalizan y se comprueban longitud 384, norma unitaria y valores finitos antes de cada upsert.

E5 local de 384 dimensiones evita costos por tokens de embeddings, soporta español y reduce almacenamiento y transferencia respecto a vectores más grandes. Los 450 tokens dejan margen bajo los 512 del modelo para prefijos y especiales; los 50 de overlap ayudan a conservar información de frontera. Estas decisiones no garantizan precisión óptima para otro corpus y se deben evaluar al cambiar el dominio.

La metadata contiene `document_id`, `chunk_id`, `source` relativo, `page=1`, `category`, `tags`, `section`, `text` original, posición, tokens y versión. Para Markdown, página 1 es una convención, no una página física. `section` indica el último encabezado anterior al inicio del chunk; un chunk puede abarcar más de una sección. El ID lógico contiene fuente, ordinal y hash del texto. El ID remoto antepone el hash del contrato completo: archivos, chunks, parámetros, índice, namespace y revisión del modelo.

El tamaño inicial de lote es 100, con un límite conservador de payload de 1,9 MB; si lo supera, se pide reducir `BATCH_SIZE`. El encoder usa microbatches de 8 para controlar RAM. Los errores transitorios se reintentan hasta cuatro intentos con backoff y jitter; errores de datos o autenticación fallan de inmediato. Se valida por fetch que todos los chunks esperados y su metadata sean visibles, con timeout de 120 segundos. Solo entonces se publica el corpus local mediante reemplazo atómico. Las estadísticas pueden tardar en reflejar los cambios por consistencia eventual.

Repetir la ingesta de la misma versión sobrescribe los mismos IDs. Al modificar un documento se crea una versión nueva. Las consultas filtran `corpus_version`, comprueban metadata y usan exclusivamente el corpus local correspondiente. Las versiones obsoletas permanecen almacenadas y consumen cuota; su eliminación es manual, después de verificar la nueva versión y preservar cualquier lector activo. El proyecto no borra registros ni índices. Si falla una ingesta parcial, reejecutarla completa los mismos IDs; no se publica esa versión incompleta. No ejecutar dos ingestas concurrentes desde esta carpeta: el manifiesto local tiene un único escritor y no incluye bloqueo distribuido.

## Consultas

```powershell
.\.venv\Scripts\python.exe rag.py '¿Cómo evitar bloquear el event loop?' --mode semantic
.\.venv\Scripts\python.exe rag.py 'asyncio.to_thread' --mode bm25
.\.venv\Scripts\python.exe rag.py '¿Qué diferencia hay entre RPO y RTO?' --mode hybrid
.\.venv\Scripts\python.exe rag.py '¿Qué necesito para PITR en PostgreSQL?' --generate
```

`RAGSystem` ofrece `semantic_search`, `bm25_search` y `hybrid_search`. Devuelven documentos LangChain con texto y metadata; hay hasta cinco resultados únicos. Puede instanciarse con `lexical_only=True` para BM25 local sin Pinecone. El modo híbrido nunca se sustituye silenciosamente por BM25 ante errores remotos.

Para generación, Ollama debe tener `qwen2.5:3b` instalado y escuchando en `http://localhost:11434`. Solo `--generate` importa y consulta Ollama. El tokenizer público de Qwen se descarga para medir el presupuesto del prompt: contexto de 8192, reserva de 600 tokens y margen de 128. Se recortan chunks completos si hace falta. Se utiliza salida estructurada JSON con campos `answer`, `citations` e `information_found`; las citas permitidas se restringen a IDs recuperados mediante un enum del esquema. Se rechazan fuentes desconocidas, afirmaciones sin citas y respuestas truncadas. La salida incluye el documento fuente para cada ID citado. El prompt pide abstención si falta evidencia; estas defensas no garantizan que cada afirmación esté sustentada. La respuesta local RPO/RTO fue verificada, pero la calidad generativa no forma parte de Precision/Recall.

## Golden Set y evaluación

Cinco preguntas cubren semántica, términos exactos, funciones, paráfrasis y múltiples fragmentos. `golden_definition.json` define fuentes y evidencia antes de consultar rankings. `prepare_golden.py` materializa esas evidencias en IDs del corpus sin ejecutar recuperación. El archivo `golden_set.json` incluye versión, documentos esperados y chunks relevantes. La evaluación rechaza versiones diferentes, etiquetas vacías, IDs desconocidos o fuentes incongruentes. No se regenera el Golden Set durante una evaluación ni se ajusta según resultados.

El Golden Set suministrado ya está materializado. Si se modifica el corpus, se debe revisar humanamente la relevancia y crear una nueva versión de etiquetas **antes** de evaluar. El preparador se niega a sobrescribir un Golden Set existente. Las anclas son una regla reproducible de etiquetado acotada al material del curso, no una afirmación de exhaustividad universal: otros chunks podrían contener evidencia parcial y los juicios requieren auditoría humana.

```powershell
.\.venv\Scripts\python.exe evaluate.py
```

Muestra por pregunta y método IDs, Precision@5, Recall@5 y latencia en milisegundos, luego promedios macro. Se evalúan chunks únicos. `Precision@5 = |recuperados ∩ relevantes| / 5`, incluso con menos de cinco resultados. `Recall@5 = |recuperados ∩ relevantes| / |relevantes conocidos|`. La lista se limita a cinco y los duplicados no cuentan dos veces. Una lista vacía con relevantes conocidos obtiene cero en ambas métricas. El informe queda en `artifacts/evaluation.json`; `--bm25-only` usa un archivo separado y no simula resultados remotos.

La latencia incluye la consulta y sus posibles reintentos, con modelo, corpus y recuperadores ya cargados. Excluye inicialización, descarga del modelo, comprobación inicial por fetch y generación. El orden de medición es fijo y el modo híbrido repite las búsquedas: no es un benchmark de carga y puede beneficiarse de cachés. Cinco preguntas permiten comprobar el pipeline, pero no estimar con precisión su rendimiento general.

## Pruebas

```powershell
.\.venv\Scripts\python.exe -m pytest -q
# Solo después de setup_index.py e ingest.py, contra Pinecone real:
$env:RUN_PINECONE_TESTS = '1'
.\.venv\Scripts\python.exe -m pytest -q -m integration
Remove-Item Env:RUN_PINECONE_TESTS
```

Las pruebas offline usan vectores y clientes artificiales explícitos y no descargan modelos. Cubren configuración, prefijos, truncamiento, dimensiones, norma, metadatos, IDs, batching, reintentos, fallos permanentes, publicación parcial, aislamiento, deduplicación, fórmula RRF y métricas con resultados vacíos y parciales. La prueba optativa real usa E5 y Pinecone y exige una ingesta existente. No se confunden sus resultados ni se reemplaza la integración por mocks cuando falta una clave.

## Costos, limitaciones y diferencias con módulo 3

Starter ofrece actualmente límites gratuitos de hasta 2 GB, 2 millones de unidades de escritura mensuales, 1 millón de lectura y restricciones de región AWS us-east-1. Consultar siempre la [página oficial de precios](https://www.pinecone.io/pricing/) y la consola antes de crecer: las cuotas y condiciones pueden cambiar. Este proyecto no habilita embeddings integrados, reranking remoto ni upgrades. Los fetch completos iniciales, las consultas, los reintentos y los históricos consumen cuota. No hay garantía de servicio ilimitado porque el corpus de ejemplo sea pequeño.

BM25 mantiene el corpus completo y estadísticas en RAM, vuelve a construirse al arrancar y se replica en cada proceso. Para grandes corpus se necesita un motor léxico persistente, actualización incremental y control de versiones distribuido. La validación remota completa por fetch es útil para esta práctica, pero también tiene costo lineal al iniciar; a escala conviene publicar un manifiesto remoto con un protocolo de activación y verificaciones por lotes en tareas separadas. No hay bloqueo entre escritores ni coordinación entre equipos. La creación de índices puede tener carreras entre procesos y requiere operación por un solo responsable.

Respecto a la entrega 3, se reemplaza Chroma local por Pinecone remoto, se incorporan BM25 y RRF, se usa top-5, se reduce el chunk de 500 a 450 tokens y se agregan corpus versionado, evaluación por IDs y separación explícita de integración. Se conservan embeddings locales, prefijos E5, normalización, seguridad de configuración y generación local opcional. No se modifica ningún archivo anterior.

Los resultados realmente observados, versiones concretas y estado de Pinecone se registran en [VERIFICATION.md](VERIFICATION.md). No se creó PDF. La publicación en GitHub corresponde a una etapa posterior autorizada por el usuario.

Verificación real del 2 de diciembre de 2026: **8 documentos, 21 chunks, embeddings normalizados de 384 dimensiones y 21 vectores en documentacion-tecnica**. Repetir la ingesta mantuvo 21 vectores. La suite final aprobó **41 pruebas**, incluidas 40 offline y una integración real con Pinecone; `pip check` sin conflictos. Qwen local respondió sobre RPO/RTO con una cita validada a `backups.md`.

| Método real | Precision@5 media | Recall@5 medio | Latencia media |
|---|---:|---:|---:|
| Pinecone semántico | 0,32 | 0,8333 | 242,31 ms |
| BM25 | 0,28 | 0,7667 | 2,90 ms |
| Híbrido RRF | 0,32 | 0,8333 | 238,15 ms |

El híbrido empató con el semántico en promedio. Las cinco preguntas, los juicios previos y los pesos permanecieron sin ajustes después de medir. Estos resultados corresponden únicamente a este corpus y Golden Set. [IDs, métricas y latencias por pregunta](results/evaluation.json).

## Referencias técnicas

- [E5: dimensión, prefijos y límite del modelo](https://huggingface.co/intfloat/multilingual-e5-small).
- [EnsembleRetriever y RRF en langchain-classic](https://reference.langchain.com/python/langchain-classic/retrievers/ensemble/EnsembleRetriever).
- [Pinecone: creación del índice vectorial](https://docs.pinecone.io/guides/indexes/create-a-vector-index).
- [Pinecone: upsert](https://docs.pinecone.io/guides/index-data/upsert-data).
- Cada documento de `data/` identifica sus referencias y declara que es contenido didáctico original.
