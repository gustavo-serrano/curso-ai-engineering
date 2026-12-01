"""Ejemplos REALES: requiere ingesta y Ollama local. No fabrica respuestas."""

import argparse
import asyncio
import json

from config import load_settings, setup_logging
from ingest import open_vectorstore
from rag import RAGTechnicalError, check_ollama, close_model, create_model, get_rag_response

PREGUNTAS = (
    "¿Cada cuánto tiempo se realizan las copias de seguridad?",
    "¿Cuál es el salario del gerente de tecnología?",
    "¿Durante cuánto tiempo se mantienen los respaldos históricos?",
)


async def main():
    argumentos = argparse.ArgumentParser(description="Sistema RAG local con referencias verificadas.")
    argumentos.add_argument("--question", help="Pregunta personalizada en lugar de las tres demostraciones.")
    argumentos.add_argument("--show-context", action="store_true", help="Mostrar fragmentos recuperados.")
    opciones = argumentos.parse_args()
    settings = load_settings()
    setup_logging(settings)
    await check_ollama(settings)
    vectorstore = await asyncio.to_thread(open_vectorstore, settings)
    retriever = vectorstore.as_retriever(search_kwargs={"k": settings.top_k})
    model = create_model(settings)

    # Mostrar contexto envuelve el mismo retriever: no realiza una segunda búsqueda.
    if opciones.show_context:
        from langchain_core.runnables import RunnableLambda
        from rag import format_docs

        original = retriever

        async def recuperar_y_mostrar(pregunta):
            documentos = await original.ainvoke(pregunta)
            print("\nContexto recuperado:\n" + format_docs(documentos))
            return documentos

        retriever = RunnableLambda(recuperar_y_mostrar)

    try:
        for pregunta in ([opciones.question] if opciones.question is not None else PREGUNTAS):
            print(f"\nPregunta: {pregunta}")
            metricas = {}
            resultado = await get_rag_response(pregunta, settings=settings, retriever=retriever, model=model, metrics=metricas)
            print(resultado.model_dump_json(indent=2))
            print("Métricas: " + json.dumps(metricas, ensure_ascii=False, indent=2))
    finally:
        await close_model(model)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except RAGTechnicalError as error:
        print(f"Error técnico: {error}")
        raise SystemExit(1) from None
