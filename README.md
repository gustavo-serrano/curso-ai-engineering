# curso-ai-engineering
Ejercicios y proyectos del curso AI Engineering de Coderhouse. Python, LLMs y arquitecturas de inteligencia artificial.

**[Entrega final · The Intelligence System](Entrega%20final/intelligence-system/README.md)**:
RAG híbrido con embeddings reales, supervisor multiagente, API asíncrona,
conversaciones y checkpoints Redis, aprobación humana y trazas Phoenix.

## Entregas

| Módulo | Proyecto |
|---|---|
| 1 | [Cliente unificado asíncrono de LLMs](Modulo%201/pre-entrega-1/README.md) |
| 2 | [Pipeline de procesamiento validado con LCEL](Modulo%202/pre-entrega-2/README.md) |
| 3 | [Sistema RAG local](Modulo%203/pre-entrega-3/README.md) |
| 4 | [Recuperación híbrida con Pinecone y BM25](Modulo%204/pre-entrega-4/README.md) |
| **5** | **[Agente de razonamiento cíclico con memoria persistente](Modulo%205/pre-entrega-5/README.md)** |
| **6** | **[Orquestador multi-agente de investigación y análisis](Modulo%206/pre-entrega-6/README.md)** |
| **7** | **[API asíncrona, Redis, observabilidad y aprobación humana](Modulo%207/pre-entrega-7/README.md)** |
| **Final** | **[The Intelligence System](Entrega%20final/intelligence-system/README.md)** |

El módulo 5 incluye un StateGraph asíncrono, herramientas propias, memoria SQLite por `thread_id`,
22 pruebas locales aprobadas y trazas de ejecución simuladas identificadas como tales.
La integración con OpenAI está implementada; la ejecución con una API key con saldo y la traza
de decisiones de un LLM real quedan pendientes. Consultar el README del módulo para reproducirlo.

El módulo 6 utiliza un Supervisor y dos especialistas con LangGraph. Incluye 26 pruebas aprobadas,
una [traza real con Ollama](Modulo%206/pre-entrega-6/examples/demo_ollama_real.json) y un
[notebook de demostración ejecutado](Modulo%206/pre-entrega-6/demo.ipynb). Funciona con el modelo
local `qwen2.5:3b`, sin necesitar una API key paga.

El módulo 7 expone ese orquestador mediante FastAPI y un worker con Redis Streams.
Incluye checkpoints Redis, aprobación humana antes de publicar informes, siete pruebas
y una corrida real de cinco solicitudes concurrentes con trazas y capturas de Phoenix:
p95 de ejecución de 43,18 s y costo de API de USD 0 con Ollama local.
