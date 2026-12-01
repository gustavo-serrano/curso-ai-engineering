"""Unitarias locales; integración real optativa mediante variables RAG_*.

RAG_INTEGRATION=1: embeddings reales, Chroma temporal y recuperación semántica.
RAG_E2E=1: además, requiere Ollama con pesos locales y prueba generación real.
"""

import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from config import BASE_DIR, Settings
from ingest import (
    IndexErrorLocal, LocalEmbeddings, client_for, ingest, load_documents,
    open_vectorstore, split_documents,
)
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.messages import AIMessage
from langchain_core.output_parsers import PydanticOutputParser
from langchain_core.runnables import RunnableLambda
from pydantic import ValidationError
from rag import (
    ReferenceErrorLocal, RAGTechnicalError, build_chain, format_docs,
    get_rag_response, prompt_token_count, validate_references,
)
from schemas import RAGResponse


class TestEmbeddings(Embeddings):
    """SOLO fixture unitaria: vectores deterministas, sin significado semántico.

    Permite verificar persistencia sin descargar modelos. No se usa en ingest.py
    productivo ni se cuenta como evidencia de recuperación semántica real.
    """
    identity = {"model": "fixture-unitaria", "normalize": True}

    def token_count(self, text):
        return len(text.split())

    def check_capacity(self, text, **kwargs):
        if self.token_count(text) > 500:
            raise ValueError("Chunk demasiado largo para la fixture.")

    def embed_documents(self, texts):
        return [[1.0, float(len(text) % 7 + 1), float(len(text) % 11 + 1)] for text in texts]

    def embed_query(self, text):
        return [1.0, 2.0, 3.0]


def response_data(**cambios):
    return {
        "respuesta": "Una respuesta técnica de prueba.",
        "referencias": ["backups.txt#chunk-1"], "informacion_encontrada": True,
    } | cambios


def fixture_doc():
    return Document(page_content="Texto técnico ficticio para pruebas unitarias.", metadata={
        "source": "backups.txt", "chunk_number": 1, "chunk_id": "backups.txt#chunk-1", "tokens": 8,
    })


class SchemaTests(unittest.TestCase):
    def test_modelo_valido(self):
        self.assertIsInstance(RAGResponse(**response_data()), RAGResponse)

    def test_abstencion(self):
        self.assertEqual(RAGResponse(respuesta="No lo sé", referencias=[], informacion_encontrada=False).respuesta, "No lo sé")

    def test_restricciones(self):
        for cambios in (
            {"respuesta": " "}, {"referencias": []}, {"extra": "rechazado"},
            {"referencias": ["a", "a"]}, {"referencias": [" "]},
            {"informacion_encontrada": "true"}, {"informacion_encontrada": False},
            {"respuesta": "No lo sé"},
        ):
            with self.subTest(cambios=cambios), self.assertRaises(ValidationError):
                RAGResponse(**response_data(**cambios))

    def test_abstencion_incoherente(self):
        with self.assertRaises(ValidationError):
            RAGResponse(respuesta="No lo sé", referencias=["a"], informacion_encontrada=False)

    def test_parser_pydantic_obligatorio(self):
        parser = PydanticOutputParser(pydantic_object=RAGResponse)
        self.assertIsInstance(parser.invoke(json.dumps(response_data())), RAGResponse)

    def test_referencias_inexistentes(self):
        with self.assertRaises(ReferenceErrorLocal):
            validate_references({"resultado": RAGResponse(**response_data(referencias=["inventada"])),
                                 "documentos": [fixture_doc()]})

    def test_format_docs_conserva_id_y_contenido(self):
        contenido = format_docs([fixture_doc()])
        self.assertIn("[backups.txt#chunk-1]", contenido)
        self.assertIn("Texto técnico", contenido)


class ConfigTests(unittest.TestCase):
    def test_restricciones_de_configuracion(self):
        for cambios in ({"top_k": 2}, {"top_k": 6}, {"chunk_size": 499}, {"chunk_overlap": 49},
                        {"llm_provider": "openai"}, {"ollama_base_url": "https://example.com"},
                        {"ollama_model": "modelo:cloud"}, {"collection_name": "../ajena"},
                        {"ollama_num_ctx": 512, "ollama_num_predict": 480}):
            with self.subTest(cambios=cambios), self.assertRaises(ValidationError):
                Settings(**cambios)


class IngestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        raiz = Path(self.tmp.name)
        self.data = raiz / "data"
        self.data.mkdir()
        (self.data / "uno.txt").write_text(("texto técnico de prueba para almacenamiento. " * 160), encoding="utf-8")
        (self.data / "dos.md").write_text(("procedimiento de validación de infraestructura. " * 160), encoding="utf-8")
        (self.data / "ignorar.csv").write_text("no cargar", encoding="utf-8")
        self.settings = Settings(data_dir=self.data, persist_dir=raiz / "vectores", embedding_model="fixture-unitaria")
        self.embeddings = TestEmbeddings()

    def test_carga_txt_md_y_metadatos(self):
        documentos = load_documents(self.data)
        self.assertEqual({d.metadata["source"] for d in documentos}, {"uno.txt", "dos.md"})

    def test_sin_documentos_y_documento_vacio(self):
        with tempfile.TemporaryDirectory() as vacio:
            with self.assertRaises(ValueError):
                load_documents(Path(vacio))
        (self.data / "vacio.txt").write_text(" ", encoding="utf-8")
        with self.assertRaises(ValueError):
            load_documents(self.data)

    def test_chunking_y_preservacion_de_metadatos(self):
        chunks = split_documents(load_documents(self.data), self.settings, self.embeddings)
        self.assertGreater(len(chunks), 2)
        self.assertTrue(all(0 < c.metadata["tokens"] <= 500 for c in chunks))
        self.assertTrue(all("source" in c.metadata and "chunk_number" in c.metadata for c in chunks))
        self.assertEqual(len({c.metadata["chunk_id"] for c in chunks}), len(chunks))

    def test_persistencia_reapertura_y_ausencia_de_duplicados(self):
        primero = ingest(self.settings, embeddings=self.embeddings)
        segundo = ingest(self.settings, embeddings=self.embeddings)
        self.assertEqual(primero, segundo)
        store = open_vectorstore(self.settings, self.embeddings)
        self.assertEqual(len(store.get()["ids"]), primero["chunk_count"])
        self.assertTrue((self.settings.persist_dir / "chroma.sqlite3").exists())

    def test_cambio_documentos_requiere_rebuild(self):
        primero = ingest(self.settings, embeddings=self.embeddings)
        with (self.data / "uno.txt").open("a", encoding="utf-8") as archivo:
            archivo.write("\nCambio técnico nuevo.")
        with self.assertRaises(IndexErrorLocal):
            ingest(self.settings, embeddings=self.embeddings)
        segundo = ingest(self.settings, rebuild=True, embeddings=self.embeddings)
        self.assertNotEqual(primero["files"], segundo["files"])
        self.assertEqual(len(open_vectorstore(self.settings, self.embeddings).get()["ids"]), segundo["chunk_count"])

    def test_cambio_modelo_y_chunking(self):
        ingest(self.settings, embeddings=self.embeddings)
        otro = TestEmbeddings()
        otro.identity = {"model": "modelo-distinto"}
        with self.assertRaises(IndexErrorLocal):
            open_vectorstore(self.settings, otro)
        with self.assertRaises(IndexErrorLocal):
            open_vectorstore(self.settings.model_copy(update={"chunk_size": 501}), self.embeddings)

    def test_coleccion_ajena_no_se_borra(self):
        client = client_for(self.settings)
        client.create_collection(self.settings.collection_name, embedding_function=None, metadata={"owner": "otro-ejercicio"})
        with self.assertRaises(IndexErrorLocal):
            ingest(self.settings, rebuild=True, embeddings=self.embeddings)
        self.assertEqual(client.get_collection(self.settings.collection_name).metadata["owner"], "otro-ejercicio")

    def test_indice_ausente_es_error_tecnico(self):
        with self.assertRaises(IndexErrorLocal):
            open_vectorstore(self.settings, self.embeddings)


class AsyncRAGTests(unittest.IsolatedAsyncioTestCase):
    async def call_fixture(self, salidas, *, documentos=None):
        busquedas, llamadas = [], []

        async def recuperar(pregunta):
            busquedas.append(pregunta)
            return [fixture_doc()] if documentos is None else documentos

        async def generar(prompt):
            llamadas.append(prompt)
            salida = salidas[min(len(llamadas) - 1, len(salidas) - 1)]
            if isinstance(salida, Exception):
                raise salida
            if isinstance(salida, AIMessage):
                return salida
            return AIMessage(content=salida)

        resultado = await get_rag_response(
            "Pregunta unitaria", settings=Settings(), retriever=RunnableLambda(recuperar),
            model=RunnableLambda(generar), backoff=False,
        )
        return resultado, busquedas, llamadas

    async def test_ejecucion_y_busqueda_unica(self):
        resultado, busquedas, llamadas = await self.call_fixture([json.dumps(response_data())])
        self.assertIsInstance(resultado, RAGResponse)
        self.assertEqual((len(busquedas), len(llamadas)), (1, 1))

    async def test_pregunta_vacia(self):
        with self.assertRaises(ValueError):
            await get_rag_response(" \n ")

    async def test_retry_json_invalido_sin_repetir_busqueda(self):
        resultado, busquedas, llamadas = await self.call_fixture(["esto no es JSON", json.dumps(response_data())])
        self.assertTrue(resultado.informacion_encontrada)
        self.assertEqual((len(busquedas), len(llamadas)), (1, 2))

    async def test_retry_referencia_inventada(self):
        _, busquedas, llamadas = await self.call_fixture([
            json.dumps(response_data(referencias=["inventada"])), json.dumps(response_data())
        ])
        self.assertEqual((len(busquedas), len(llamadas)), (1, 2))

    async def test_abstencion_del_modelo(self):
        resultado, _, _ = await self.call_fixture([json.dumps({
            "respuesta": "No lo sé", "referencias": [], "informacion_encontrada": False,
        })])
        self.assertFalse(resultado.informacion_encontrada)

    async def test_sin_documentos_no_invoca_modelo(self):
        resultado, busquedas, llamadas = await self.call_fixture(["no debe usarse"], documentos=[])
        self.assertEqual(resultado.respuesta, "No lo sé")
        self.assertEqual((len(busquedas), len(llamadas)), (1, 0))

    async def test_sin_documentos_no_requiere_ollama_disponible(self):
        async def recuperar(_):
            return []
        with patch("rag.check_ollama", new_callable=AsyncMock) as comprobar:
            resultado = await get_rag_response(
                "Pregunta unitaria", settings=Settings(), retriever=RunnableLambda(recuperar)
            )
            comprobar.assert_not_awaited()
        self.assertEqual(resultado.respuesta, "No lo sé")

    async def test_fallo_proveedor_no_es_abstencion(self):
        with self.assertRaises(RAGTechnicalError):
            await self.call_fixture([ConnectionError("Fallo local controlado")])

    async def test_agotamiento_no_es_abstencion(self):
        with self.assertLogs("rag", level="INFO") as logs:
            with self.assertRaises(RAGTechnicalError):
                await self.call_fixture(["JSON inválido"])
        self.assertEqual(sum("Intento de generación" in linea for linea in logs.output), 3)

    async def test_truncamiento_no_se_acepta_aunque_json_sea_valido(self):
        resultado, busquedas, llamadas = await self.call_fixture([
            AIMessage(content=json.dumps(response_data()), response_metadata={"done_reason": "length"}),
            json.dumps(response_data()),
        ])
        self.assertTrue(resultado.informacion_encontrada)
        self.assertEqual((len(busquedas), len(llamadas)), (1, 2))


class ContextBudgetTests(unittest.IsolatedAsyncioTestCase):
    class TokenizerFixture:
        def apply_chat_template(self, mensajes, **opciones):
            # Contador controlado SOLO para probar la política de presupuesto.
            if opciones.get("return_dict") is not False:
                raise AssertionError("Debe solicitar IDs explícitos, no BatchEncoding.")
            tokens = 100 + 200 * sum(m["content"].count("MARCADOR") for m in mensajes)
            return list(range(tokens))

    async def test_retira_chunks_completos_y_conserva_busqueda_unica(self):
        documentos = [Document(page_content="MARCADOR", metadata={"chunk_id": f"backups.txt#chunk-{n}"})
                      for n in range(1, 5)]
        busquedas = []

        async def recuperar(pregunta):
            busquedas.append(pregunta)
            return documentos

        async def generar(_):
            return AIMessage(content=json.dumps(response_data()), response_metadata={
                "prompt_eval_count": 700, "eval_count": 20, "done_reason": "stop",
            })

        metricas = {}
        chain = build_chain(
            RunnableLambda(recuperar), RunnableLambda(generar), backoff=False,
            settings=Settings(ollama_num_ctx=1024, ollama_num_predict=128),
            tokenizer=self.TokenizerFixture(), metrics=metricas,
        )
        resultado = await chain.ainvoke("Pregunta unitaria")
        self.assertIsInstance(resultado, RAGResponse)
        self.assertEqual(len(busquedas), 1)
        self.assertEqual(len(metricas["retrieved_references"]), 4)
        self.assertEqual(len(metricas["used_references"]), 3)
        self.assertEqual(metricas["prompt_tokens"], 700)
        self.assertNotIn("backups.txt#chunk-4", metricas["used_references"])

    async def test_prompt_que_no_cabe_falla_antes_de_generar(self):
        async def recuperar(_):
            return [Document(page_content="MARCADOR " * 5, metadata={"chunk_id": "uno#chunk-1"})]
        generar = AsyncMock(side_effect=AssertionError("No debe invocarse el modelo"))
        chain = build_chain(
            RunnableLambda(recuperar), RunnableLambda(generar), backoff=False,
            settings=Settings(ollama_num_ctx=1024, ollama_num_predict=128), tokenizer=self.TokenizerFixture(),
        )
        with self.assertRaises(RAGTechnicalError):
            await chain.ainvoke("Pregunta unitaria")
        generar.assert_not_awaited()

    def test_cuenta_ids_y_no_claves_de_batch_encoding(self):
        from rag import create_prompt
        prompt = create_prompt().invoke({"pregunta": "prueba", "contexto": "MARCADOR", "instrucciones_formato": "JSON"})
        self.assertEqual(prompt_token_count(prompt, self.TokenizerFixture()), 300)


@unittest.skipUnless(os.getenv("RAG_INTEGRATION") == "1", "Optativa: RAG_INTEGRATION=1 usa embeddings reales")
class RealRetrievalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.settings = Settings(persist_dir=Path(cls.tmp.name) / "vectores")
        cls.embeddings = LocalEmbeddings(cls.settings.embedding_model)
        cls.manifest = ingest(cls.settings, embeddings=cls.embeddings)
        cls.store = open_vectorstore(cls.settings, cls.embeddings)

    @classmethod
    def tearDownClass(cls):
        cls.store = None
        cls.embeddings = None
        cls.tmp.cleanup()

    def test_documentos_mayores_a_mil_tokens(self):
        self.assertTrue(all(tokens > 1000 for tokens in self.manifest["document_tokens"].values()))
        self.assertTrue(all(0 < tokens <= 500 for tokens in self.manifest["chunk_tokens"]))

    def test_capacidad_prefijos_y_tokens_especiales(self):
        for chunk in split_documents(load_documents(self.settings.data_dir), self.settings, self.embeddings):
            self.embeddings.check_capacity(chunk.page_content)
        with self.assertRaises(ValueError):
            self.embeddings.embed_query("palabra " * 1000)

    def test_recuperacion_semantica_real_y_top_k(self):
        for pregunta, evidencia in (
            ("¿Cada cuánto tiempo se realizan las copias de seguridad?", "24 horas"),
            ("¿Durante cuánto tiempo se mantienen los respaldos históricos?", "30 días"),
        ):
            with self.subTest(pregunta=pregunta):
                docs = self.store.similarity_search(pregunta, k=4)
                self.assertEqual(len(docs), 4)
                self.assertTrue(any(d.metadata["source"] == "backups.txt" and evidencia in d.page_content for d in docs))

    def test_reutilizacion_con_modelo_real(self):
        self.assertEqual(ingest(self.settings, embeddings=self.embeddings), self.manifest)


@unittest.skipUnless(os.getenv("RAG_E2E") == "1", "Optativa: RAG_E2E=1 requiere Ollama local y colección indexada")
class RealEndToEndTests(unittest.IsolatedAsyncioTestCase):
    async def test_tres_preguntas_con_llm_local_real(self):
        from rag import check_ollama, close_model, create_model
        settings = Settings()
        await check_ollama(settings)
        store = await asyncio.to_thread(open_vectorstore, settings)
        # Reusar el índice existente, sin crear documentos ni reindexar.
        ids_antes = set(store.get()["ids"])
        self.assertTrue(ids_antes)
        retriever = store.as_retriever(search_kwargs={"k": 4})
        model = create_model(settings)
        self.addAsyncCleanup(close_model, model)
        resultados_observados = []
        for pregunta, esperado in (
            ("¿Cada cuánto tiempo se realizan las copias de seguridad?", "24"),
            ("¿Durante cuánto tiempo se mantienen los respaldos históricos?", "30"),
            ("¿Cuál es el salario del gerente de tecnología?", None),
        ):
            metricas = {}
            resultado = await get_rag_response(
                pregunta, settings=settings, retriever=retriever, model=model, metrics=metricas,
            )
            self.assertIsInstance(resultado, RAGResponse)
            self.assertTrue(set(resultado.referencias).issubset(metricas["used_references"]))
            self.assertGreater(metricas["prompt_tokens"], 100)
            self.assertLessEqual(metricas["prompt_tokens"] + settings.ollama_num_predict + 64, settings.ollama_num_ctx)
            for intento in metricas["generation_attempts"]:
                self.assertLessEqual(intento["prompt_eval_count"] + intento["eval_count"], settings.ollama_num_ctx)
                self.assertLessEqual(abs(intento["prompt_eval_count"] - metricas["prompt_tokens"]), 64)
                self.assertEqual(intento["done_reason"], "stop")
            resultados_observados.append({"pregunta": pregunta, "resultado": resultado.model_dump(), "metricas": metricas})
            if esperado:
                self.assertTrue(resultado.informacion_encontrada)
                self.assertIn(esperado, resultado.respuesta)
                self.assertTrue(any(ref.startswith("backups.txt#") for ref in resultado.referencias))
            else:
                self.assertEqual(resultado.model_dump(), {
                    "respuesta": "No lo sé", "referencias": [], "informacion_encontrada": False,
                })
        self.assertEqual(set(store.get()["ids"]), ids_antes)
        # Evidencia local de esta prueba real, ignorada por Git. No son fixtures.
        (BASE_DIR / "vectorstore" / "e2e-results.json").write_text(
            json.dumps(resultados_observados, ensure_ascii=False, indent=2), encoding="utf-8",
        )


if __name__ == "__main__":
    unittest.main()
