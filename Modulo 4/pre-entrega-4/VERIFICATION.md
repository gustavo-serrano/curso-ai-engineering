# Informe de implementación y verificación

Fecha: 2 de diciembre de 2026, America/Buenos_Aires. Proyecto completo en `Modulo 4/pre-entrega-4/`. No hay cambios en entregas anteriores, PDF, llamadas a OpenAI ni Anthropic. La verificación inicial se realizó sin commits ni push; la publicación en GitHub corresponde a una etapa posterior autorizada por el usuario.

## Implementación y archivos creados

Se crearon `config.py`, `embeddings.py`, `corpus.py`, `setup_index.py`, `ingest.py`, `retriever.py`, `rag.py`, `evaluate.py`, `prepare_golden.py`, `verify_local.py` y `cli.py`; `.env.example`, `.gitignore`, `.env` local ignorado; `requirements.txt`, `requirements-lock.txt`, `pytest.ini`; `tests/conftest.py`, `tests/test_offline.py`, `tests/test_integration.py`; `golden_definition.json`, `golden_set.json`; `README.md`, este informe y evidencias en `results/`.

El dataset tiene ocho documentos originales: `asyncio.md`, `fastapi.md`, `docker.md`, `postgresql.md`, `redis.md`, `seguridad.md`, `backups.md` y `pinecone.md`. Todos declaran su carácter didáctico e incluyen referencias; no se presentan como documentación oficial.

La arquitectura usa E5 local normalizado, Pinecone Serverless dense con SDK nativo, BM25Retriever local de LangChain y EnsembleRetriever con RRF ponderado 0,5/0,5, c=60. Recupera 20 candidatos por método, deduplica por chunk_id y selecciona hasta cinco. El manifiesto fija archivos, revisión del modelo, parámetros de chunking, namespace e IDs; Pinecone filtra la versión y se valida su metadata contra el corpus local.

## Dependencias efectivamente instaladas

| Dependencia | Versión |
|---|---|
| Python | 3.12.3 |
| torch | 2.15.0+cpu |
| langchain-core | 1.8.5 |
| langchain-classic | 1.1.0 |
| langchain-community | 0.4.2 |
| langchain-text-splitters | 1.2.0 |
| langchain-ollama | 1.2.0 |
| pinecone | 7.3.0 |
| sentence-transformers | 6.3.0 |
| transformers | 5.25.1 |
| pydantic | 2.14.4 |
| python-dotenv | 1.2.4 |
| rank-bm25 | 0.2.2 |
| pytest | 9.2.0 |

Las versiones directas están fijadas en requirements.txt y las transitivas en requirements-lock.txt, con el índice de ruedas CPU de PyTorch. `pip check` informó `No broken requirements found.` Los imports se ejecutaron realmente durante las pruebas. `langchain` y `langchain-pinecone` no son dependencias de esta implementación: se eligió expresamente el SDK nativo permitido por la consigna. No se utilizan sus clases de embeddings remotos.

## Corpus y embeddings reales

Modelo: `intfloat/multilingual-e5-small`, revisión `614241f622f53c4eeff9890bdc4f31cfecc418b3`. Se ejecutó en CPU, con pesos y tokenizador reales. Se comprobaron los 21 embeddings de documentos y un embedding de consulta: dimensión **384**, norma unitaria, valores finitos. Capacidad efectiva: **512 tokens** contando prefijo y especiales.

| Documento | Chunks |
|---|---:|
| asyncio.md | 3 |
| backups.md | 2 |
| docker.md | 2 |
| fastapi.md | 2 |
| pinecone.md | 3 |
| postgresql.md | 3 |
| redis.md | 3 |
| seguridad.md | 3 |
| **Total** | **21** |

Tamaño real: entre **120 y 448 tokens** de texto, máximo configurado 450, overlap objetivo 50. Todas las entradas completas con `passage: ` pasaron el control de capacidad sin truncamiento. La verificación del modelo se ejecutó con `HF_HUB_OFFLINE=1` y `TRANSFORMERS_OFFLINE=1`, utilizando una copia en el módulo 4 de los pesos públicos ya disponibles en la caché anterior. No se escribió en esa caché anterior.

Versión del corpus y del Golden Set: `930479d2dd403a738fb04d811bd2e41ff512e4d2b3cf3e72a16140c1693ba447`. La evidencia completa está en [results/local_verification.json](results/local_verification.json).

## Estado real de Pinecone

La clave fue configurada manualmente por el usuario en `.env`. Se conectó al proyecto indicado, se ejecutó el setup y se observó un índice listo, inicialmente sin vectores. Configuración validada: índice `curso-rag-modulo4`, Serverless AWS `us-east-1`, dimensión 384, métrica cosine y vectores dense. Namespace: `documentacion-tecnica`.

Se ingirieron 21 registros en un lote y se comprobó su visibilidad y metadata mediante fetch. Se repitió la ingesta completa con la misma versión y los mismos IDs. Las estadísticas finales mostraron **21 vectores en total y 21 en el namespace**, sin duplicados. No se eliminó ni recreó ningún índice ni registro. [Estadísticas reales](results/index_stats.json).

No se modificó el plan ni la facturación ni se habilitaron servicios de inferencia de Pinecone. Se utilizó la configuración AWS us-east-1 solicitada para Starter; el SDK no certifica el nombre del plan de facturación, que debe comprobarse en la consola del proyecto. No se solicitó un upgrade ni se contrató un servicio pago.

## Evaluación real

Las preguntas y sus anclas de evidencia se escribieron antes de las búsquedas. Los IDs relevantes se materializaron a partir del corpus real, se inspeccionó su contenido y se fijó el Golden Set antes de ejecutar la evaluación. Las etiquetas y los pesos no se ajustaron posteriormente. Unidad: chunk único. Cantidad de relevantes por pregunta: 2, 1, 3, 1 y 3.

Cada celda muestra `Precision@5 / Recall@5`:

| Pregunta | Pinecone semántico | BM25 | Híbrido RRF |
|---|---:|---:|---:|
| q1: lectura síncrona y concurrencia | 0,20 / 0,50 | 0,20 / 0,50 | 0,20 / 0,50 |
| q2: SET EX, TTL y cache stampede | 0,20 / 1,00 | 0,20 / 1,00 | 0,20 / 1,00 |
| q3: pg_dump, pg_restore y PITR | 0,60 / 1,00 | 0,40 / 0,667 | 0,40 / 0,667 |
| q4: paráfrasis de RPO y RTO | 0,20 / 1,00 | 0,20 / 1,00 | 0,20 / 1,00 |
| q5: namespace, versión y reintentos | 0,40 / 0,667 | 0,40 / 0,667 | 0,60 / 1,00 |
| **Promedio macro** | **0,32 / 0,8333** | **0,28 / 0,7667** | **0,32 / 0,8333** |

| Método | Latencia media observada |
|---|---:|
| Semántico | 242,31 ms |
| BM25 | 2,90 ms |
| Híbrido | 238,15 ms |

El híbrido empató con la búsqueda semántica en promedio: recuperó un relevante adicional en q5 y perdió uno en q3. BM25 fue más rápido porque se ejecutó en RAM sin llamadas remotas. La pequeña diferencia de latencia entre semántico e híbrido depende de red, cachés y orden fijo; no demuestra que RRF sea intrínsecamente más rápido. No se realizaron repeticiones estadísticas ni pruebas de carga.

El denominador de Precision siempre es cinco. Como hay entre uno y tres chunks etiquetados por pregunta, el máximo promedio posible para este Golden Set es 0,40, incluso recuperando todos los relevantes. Son juicios acotados a evidencia explícita, no un catálogo exhaustivo de toda evidencia parcial. Cinco consultas no bastan para generalizar calidad. No se inflaron etiquetas para obtener cifras mayores. Los IDs y latencias de las quince consultas están en [results/evaluation.json](results/evaluation.json).

También se ejecutó BM25 real sin Pinecone mediante `--bm25-only`, con los mismos promedios de calidad. Esa evaluación local se mantiene separada de la evaluación remota y no se presenta como una simulación semántica.

## Pruebas y generación

Las pruebas offline usan mocks explícitos para cliente, embeddings y generador. Cubren configuración, dimensiones, normalización, prefijos, rechazo de truncamiento, chunks, metadata, IDs, batching, reintentos limitados, errores permanentes, publicación parcial, timeout, namespace, deduplicación, fórmula RRF, métodos públicos de RAGSystem, resultados vacíos y parciales, Precision/Recall y redacción de secretos. Los controles generativos prueban citas válidas, desconocidas, ausentes, abstención y truncamiento.

La prueba de integración optativa usa Pinecone y E5 reales, verifica los tres métodos de recuperación, IDs únicos, versión y dimensión. Su éxito no se infiere de los mocks. **Suite final: 41 aprobadas, 0 fallidas, 0 omitidas, en 21,94 segundos**, con `RUN_PINECONE_TESTS=1`. Son **40 pruebas offline y 1 de integración real**. La ejecución offline independiente dio 40 aprobadas y 1 deseleccionada en 1,71 segundos. Solo se observó la advertencia de deprecación de langchain-community. `pip check` no encontró conflictos.

Ollama respondió en localhost y listó `qwen2.5:3b`. La primera generación libre no incluyó citas y fue rechazada. Se corrigió mediante un esquema JSON que limita las citas a los IDs recuperados. La segunda ejecución real explicó correctamente RPO y RTO, citó `backups:001:df09c2b2b0f5ba5d` y devolvió `backups.md` como fuente. [Salida real guardada](results/generation.json). Una respuesta aprobada no demuestra fidelidad generativa general ni resistencia completa a prompt injection.

## Errores encontrados y soluciones

- El entorno virtual anterior apuntaba a un Python que ya no existía. Se descargó Python 3.12.3 oficial en `.runtime/` dentro del módulo 4, se instalaron dependencias allí y se mantuvo todo excluido de Git. No se alteró el entorno anterior.
- La red del sandbox bloqueó inicialmente la descarga. Se usó la autorización de red para descargar e instalar, y luego para las llamadas reales a Pinecone; no se sustituyeron por mocks.
- El cálculo automático de start_index del splitter asume un overlap en caracteres, mientras que este proyecto mide tokens. Se calcula la posición buscando cada fragmento en el texto original y se valida su existencia.
- Se usaron los imports actuales comprobados en lugar de imports antiguos de `langchain.retrievers`. La versión instalada emite una advertencia de deprecación de `langchain-community`; se conserva BM25Retriever porque la consigna lo requiere. La advertencia no es un fallo de pruebas.
- Hugging Face avisa que usa el commit de caché en modo offline. La carga real y los embeddings terminaron correctamente; el aviso no indica una llamada de inferencia externa.
- Qwen omitió citas en salida libre. El sistema detectó el problema y se cambió a respuesta estructurada con enum de citas y validación de salida.

## Seguridad, límites y pendientes

`.env`, `.runtime/`, `.cache/`, entornos, modelos y artifacts locales están ignorados. Se comprobó con `git check-ignore`. La búsqueda de la clave real dentro de los archivos candidatos para Git informó cero coincidencias, sin imprimir su valor. Los logs observados contienen estados, cantidades y clases de error, sin credenciales. La función CLI también redacta secretos en mensajes de validación y no imprime cuerpos de excepciones HTTP.

Quedan como trabajo futuro: ampliar y auditar el Golden Set, pruebas de carga y concurrencia, limpieza operativa de versiones obsoletas, bloqueo de ingestas concurrentes, un motor léxico persistente para corpus mayores y una evaluación extensa de fidelidad generativa. BM25 requiere el corpus completo por proceso y la validación inicial por fetch crece linealmente. Los vectores históricos consumen cuota hasta su limpieza manual. No hay reranking adicional ni umbral de abstención semántica calibrado.

## Reproducción en este equipo

```powershell
cd 'Modulo 4/pre-entrega-4'
# El runtime local ya está preparado. Para una instalación nueva, seguir README.
.\.runtime\python.exe -m pip check
.\.runtime\python.exe setup_index.py
.\.runtime\python.exe ingest.py
.\.runtime\python.exe verify_local.py
.\.runtime\python.exe rag.py 'asyncio.to_thread' --mode bm25
.\.runtime\python.exe rag.py '¿Qué necesito para PITR?' --mode hybrid
.\.runtime\python.exe evaluate.py
.\.runtime\python.exe -m pytest -q -m 'not integration'
$env:RUN_PINECONE_TESTS='1'
.\.runtime\python.exe -m pytest -q
Remove-Item Env:RUN_PINECONE_TESTS
.\.runtime\python.exe rag.py '¿Qué diferencia hay entre RPO y RTO?' --generate
```

Con pesos ya descargados pueden establecerse `HF_HUB_OFFLINE=1` y `TRANSFORMERS_OFFLINE=1` para impedir consultas a Hugging Face; esto no bloquea Pinecone ni Ollama. Para un entorno convencional usar `.\.venv\Scripts\python.exe` en lugar de `.\.runtime\python.exe`. No ejecutar `prepare_golden.py` sobre el Golden Set existente: se conserva tal como fue etiquetado antes de la evaluación.
