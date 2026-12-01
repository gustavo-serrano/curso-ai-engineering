"""Pruebas locales: contrato, respuestas, reintentos y aislamiento asíncrono."""

import asyncio
import json
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from langchain_core.exceptions import ModelRefusalError, OutputParserException
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from openai import (
    AuthenticationError, BadRequestError, ContentFilterFinishReasonError,
    LengthFinishReasonError, RateLimitError,
)
from pydantic import ValidationError

from chain import (
    TEXTO_EJEMPLO,
    Configuracion,
    ErrorExtraccion,
    ErrorRechazoModelo,
    ErrorRespuestaRecuperable,
    cargar_configuracion,
    construir_chain,
    crear_modelo_real,
    crear_prompt,
    process_text,
    validar_respuesta,
)
from schemas import EntidadesTecnicas, NivelCriticidad


def datos_validos():
    # Una estructura nueva por llamada: las pruebas no comparten datos mutables.
    return {
        "tecnologias": ["FastAPI", "PostgreSQL", "Redis"],
        "nivel_de_criticidad": "alta",
        "resumen_tecnico": "Errores críticos impiden acceder al servicio.",
    }


def sobre_valido():
    return {
        "raw": AIMessage(content="{}", response_metadata={"finish_reason": "stop"}),
        "parsed": EntidadesTecnicas(**datos_validos()),
        "parsing_error": None,
    }


class SchemaTests(unittest.TestCase):
    def test_objeto_valido_y_normalizacion(self):
        datos = datos_validos()
        datos.update(tecnologias=["  FastAPI  ", " SQL   Server "],
                     resumen_tecnico="  Servicio   en\nfuncionamiento. ",
                     nivel_de_criticidad=" alta ")
        resultado = EntidadesTecnicas(**datos)
        self.assertEqual(resultado.tecnologias, ["FastAPI", "SQL Server"])
        self.assertEqual(resultado.resumen_tecnico, "Servicio en funcionamiento.")
        self.assertIs(resultado.nivel_de_criticidad, NivelCriticidad.alta)

    def test_lista_vacia(self):
        self.verificar_invalido(tecnologias=[])

    def test_nombre_vacio(self):
        for valor in ("", " \t\n"):
            with self.subTest(valor=valor):
                self.verificar_invalido(tecnologias=[valor])

    def test_criticidad_invalida(self):
        self.verificar_invalido(nivel_de_criticidad="urgente")

    def test_resumen_vacio(self):
        self.verificar_invalido(resumen_tecnico=" \n ")

    def test_campo_adicional(self):
        self.verificar_invalido(campo_desconocido=True)

    def test_tipos_incorrectos(self):
        self.verificar_invalido(tecnologias=[123])
        self.verificar_invalido(resumen_tecnico=123)

    def verificar_invalido(self, **cambios):
        with self.assertRaises(ValidationError):
            EntidadesTecnicas(**(datos_validos() | cambios))

    def test_enum_exclusivo(self):
        self.assertEqual({nivel.value for nivel in NivelCriticidad}, {"baja", "media", "alta"})


class RespuestaTests(unittest.TestCase):
    def test_devuelve_modelo_validado(self):
        self.assertIsInstance(validar_respuesta(sobre_valido()), EntidadesTecnicas)

    def test_truncamiento_se_revisa_antes_del_parsed_valido(self):
        for metadatos in (
            {"finish_reason": "length"},
            {"status": "incomplete"},
            {"incomplete_details": {"reason": "max_output_tokens"}},
        ):
            with self.subTest(metadatos=metadatos):
                sobre = sobre_valido()
                sobre["raw"] = AIMessage(content="{}", response_metadata=metadatos)
                with self.assertRaises(ErrorRespuestaRecuperable):
                    validar_respuesta(sobre)

    def test_incompleto_en_additional_kwargs(self):
        sobre = sobre_valido()
        sobre["raw"] = AIMessage(content="{}", additional_kwargs={"status": "incomplete"})
        with self.assertRaises(ErrorRespuestaRecuperable):
            validar_respuesta(sobre)

    def test_parsed_ausente_o_sin_modelo(self):
        for valor in (None, datos_validos()):
            sobre = sobre_valido()
            sobre["parsed"] = valor
            with self.subTest(valor=type(valor).__name__), self.assertRaises(ErrorRespuestaRecuperable):
                validar_respuesta(sobre)

    def test_no_acepta_model_construct_invalido(self):
        sobre = sobre_valido()
        sobre["parsed"] = EntidadesTecnicas.model_construct(**(datos_validos() | {"tecnologias": []}))
        with self.assertRaises(ErrorRespuestaRecuperable):
            validar_respuesta(sobre)

    def test_falta_raw(self):
        with self.assertRaises(ErrorRespuestaRecuperable):
            validar_respuesta({"parsed": EntidadesTecnicas(**datos_validos())})

    def test_rechazo_no_recuperable(self):
        for raw in (
            AIMessage(content="", additional_kwargs={"refusal": "Rechazado"}),
            AIMessage(content="", response_metadata={"finish_reason": "content_filter"}),
            AIMessage(content=[{"type": "refusal", "refusal": "Rechazado"}]),
        ):
            sobre = sobre_valido()
            sobre["raw"] = raw
            with self.assertRaises(ErrorRechazoModelo):
                validar_respuesta(sobre)

    def test_rechazo_en_parsing_error(self):
        sobre = sobre_valido()
        sobre["parsing_error"] = ModelRefusalError("Rechazado")
        with self.assertRaises(ErrorRechazoModelo):
            validar_respuesta(sobre)

    def test_error_permanente_en_parsing_no_se_oculta(self):
        sobre = sobre_valido()
        sobre["parsing_error"] = PermissionError("Error permanente")
        with self.assertRaises(PermissionError):
            validar_respuesta(sobre)


class ConfiguracionTests(unittest.TestCase):
    def test_configuracion_invalida(self):
        for cambios in (
            {"max_intentos": 1}, {"max_intentos": True},
            {"timeout_segundos": 0}, {"timeout_segundos": float("inf")},
            {"log_level": "INVENTADO"}, {"modo_simulado": "true"},
            {"modelo": " "}, {"modo_simulado": False},
        ):
            with self.subTest(cambios=cambios), self.assertRaises(ValueError):
                Configuracion(**cambios)

    def test_env_de_esta_preentrega_sin_credenciales_heredadas(self):
        plantilla = {"OPENAI_API_KEY": "", "MODO_SIMULADO": "true"}
        with patch("chain.dotenv_values", return_value=plantilla) as leer:
            with patch.dict("os.environ", {"OPENAI_API_KEY": "valor-ficticio"}):
                config = cargar_configuracion()
        self.assertEqual(config.api_key, "")
        self.assertTrue(config.modo_simulado)
        self.assertEqual(leer.call_args.args[0], Path(__file__).with_name(".env"))

    def test_prompt_roles_y_variables(self):
        prompt = crear_prompt()
        self.assertEqual(set(prompt.input_variables), {"texto", "instrucciones_formato"})
        mensajes = prompt.invoke({"texto": "Dato de prueba", "instrucciones_formato": "JSON"}).to_messages()
        self.assertEqual([mensaje.type for mensaje in mensajes], ["system", "human"])
        self.assertEqual(mensajes[1].content, "Dato de prueba")

    def test_configuracion_real_sin_invocar_api(self):
        config = Configuracion(modo_simulado=False, api_key="valor-ficticio")
        with patch("chain.ChatOpenAI") as cliente:
            crear_modelo_real(config)
        self.assertEqual(cliente.call_args.kwargs["temperature"], 0)
        self.assertEqual(cliente.call_args.kwargs["max_retries"], 0)
        self.assertEqual(cliente.call_args.kwargs["timeout"], 30)
        cliente.return_value.with_structured_output.assert_called_once_with(
            EntidadesTecnicas, include_raw=True, method="json_schema", strict=True
        )
        with patch("chain.ChatOpenAI") as cliente:
            crear_modelo_real(replace(config, modelo="o3-mini"))
        self.assertNotIn("temperature", cliente.call_args.kwargs)

    def test_clave_no_aparece_en_repr(self):
        self.assertNotIn("valor-ficticio", repr(Configuracion(api_key="valor-ficticio")))


class PipelineTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.config = Configuracion()

    async def probar_escenario(self, escenario, intentos):
        with self.assertLogs("chain", level="INFO") as logs:
            resultado = await process_text(
                TEXTO_EJEMPLO, config=self.config, escenario=escenario, backoff=False
            )
        self.assertIsInstance(resultado, EntidadesTecnicas)
        self.assertEqual(resultado.tecnologias, ["FastAPI", "PostgreSQL", "Redis"])
        lineas_intentos = [linea for linea in logs.output if ":Intento " in linea]
        self.assertEqual(len(lineas_intentos), intentos)
        self.assertEqual(sum("Reintento programado" in linea for linea in logs.output), intentos - 1)
        return logs.output

    async def test_ejecucion_asincrona_y_tipo_final(self):
        await self.probar_escenario("valido", 1)

    async def test_invalido_se_recupera(self):
        logs = await self.probar_escenario("invalido_luego_valido", 2)
        self.assertTrue(any("parsing o validación" in linea for linea in logs))

    async def test_json_malformado_se_recupera(self):
        await self.probar_escenario("json_luego_valido", 2)

    async def test_truncamiento_se_recupera(self):
        logs = await self.probar_escenario("truncado_luego_valido", 2)
        self.assertTrue(any("truncada" in linea for linea in logs))

    async def test_agota_intentos_y_no_devuelve_fallback(self):
        for maximo in (2, 3, 4):
            with self.subTest(maximo=maximo), self.assertLogs("chain", level="INFO") as logs:
                with self.assertRaises(ErrorExtraccion):
                    await process_text(TEXTO_EJEMPLO, config=replace(self.config, max_intentos=maximo),
                                       escenario="siempre_invalido", backoff=False)
            self.assertEqual(sum(":Intento " in linea for linea in logs.output), maximo)
            self.assertTrue(any("Intentos agotados" in linea for linea in logs.output))

    async def test_texto_vacio_se_rechaza_antes_de_crear_cadena(self):
        with patch("chain.construir_chain") as construir:
            for texto in ("", " \t\n", None):
                with self.subTest(texto=texto), self.assertRaises(ValueError):
                    await process_text(texto, config=self.config)
            construir.assert_not_called()

    async def test_texto_sin_tecnologias_falla_sin_inventar(self):
        with self.assertLogs("chain", level="INFO"):
            with self.assertRaises(ErrorExtraccion):
                await process_text("Algo no funciona.", config=self.config, backoff=False)

    async def test_escenario_desconocido_es_configuracion_invalida(self):
        with self.assertRaises(ValueError):
            await process_text(TEXTO_EJEMPLO, config=self.config, escenario="desconocido", backoff=False)

    async def test_simulacion_no_crea_cliente_real(self):
        with patch("chain.ChatOpenAI", side_effect=AssertionError("No debe crear cliente")):
            await self.probar_escenario("valido", 1)

    async def test_concurrencia_no_comparte_contadores(self):
        with self.assertLogs("chain", level="INFO") as logs:
            resultados = await asyncio.gather(*(
                process_text(TEXTO_EJEMPLO, config=self.config,
                             escenario="invalido_luego_valido", backoff=False)
                for _ in range(3)
            ))
        self.assertTrue(all(isinstance(r, EntidadesTecnicas) for r in resultados))
        self.assertEqual(sum("Intento 1/3" in linea for linea in logs.output), 3)
        self.assertEqual(sum("Intento 2/3" in linea for linea in logs.output), 3)

    async def ejecutar_inyectado(self, errores):
        llamadas = []

        async def responder(prompt):
            llamadas.append(prompt)
            if len(llamadas) <= len(errores):
                raise errores[len(llamadas) - 1]
            return sobre_valido()

        chain = construir_chain(self.config, backoff=False, modelo_estructurado=RunnableLambda(responder))
        entrada = {"texto": TEXTO_EJEMPLO, "instrucciones_formato": "JSON"}
        return chain, entrada, llamadas

    async def test_truncamiento_sdk_antes_de_raw_se_recupera(self):
        error = LengthFinishReasonError(completion=SimpleNamespace(usage=None))
        chain, entrada, llamadas = await self.ejecutar_inyectado([error])
        with self.assertLogs("chain", level="INFO"):
            self.assertIsInstance(await chain.ainvoke(entrada), EntidadesTecnicas)
        self.assertEqual(len(llamadas), 2)

    async def test_errores_directos_de_parsing_se_recuperan(self):
        try:
            EntidadesTecnicas(**(datos_validos() | {"tecnologias": []}))
        except ValidationError as error:
            error_pydantic = error
        for error in (OutputParserException("Error controlado"),
                      json.JSONDecodeError("Error controlado", "{", 0), error_pydantic):
            with self.subTest(error=type(error).__name__):
                chain, entrada, llamadas = await self.ejecutar_inyectado([error])
                with self.assertLogs("chain", level="INFO"):
                    self.assertIsInstance(await chain.ainvoke(entrada), EntidadesTecnicas)
                self.assertEqual(len(llamadas), 2)

    async def test_permanentes_y_rechazos_no_se_reintentan(self):
        for error in (PermissionError("Permanente"), ModelRefusalError("Rechazado"),
                      ContentFilterFinishReasonError()):
            chain, entrada, llamadas = await self.ejecutar_inyectado([error])
            with self.subTest(error=type(error).__name__), self.assertLogs("chain", level="INFO"):
                with self.assertRaises((PermissionError, ErrorRechazoModelo)):
                    await chain.ainvoke(entrada)
            self.assertEqual(len(llamadas), 1)

    async def test_autenticacion_cuota_y_configuracion_no_se_reintentan(self):
        # Excepciones reales del SDK, construidas localmente sin enviar solicitudes.
        for clase, codigo in ((AuthenticationError, 401), (RateLimitError, 429), (BadRequestError, 400)):
            respuesta = httpx.Response(codigo, request=httpx.Request("POST", "https://example.invalid"))
            error = clase("Error controlado", response=respuesta, body={"code": "insufficient_quota"})
            chain, entrada, llamadas = await self.ejecutar_inyectado([error])
            with self.subTest(clase=clase.__name__), self.assertLogs("chain", level="INFO"):
                with self.assertRaises(clase):
                    await chain.ainvoke(entrada)
            self.assertEqual(len(llamadas), 1)

    async def test_timeout_del_intento_se_recupera(self):
        chain, entrada, llamadas = await self.ejecutar_inyectado([TimeoutError()])
        with self.assertLogs("chain", level="INFO"):
            self.assertIsInstance(await chain.ainvoke(entrada), EntidadesTecnicas)
        self.assertEqual(len(llamadas), 2)

    async def test_logs_no_incluyen_texto_ni_claves(self):
        texto_sensible = "texto-privado-que-no-debe-aparecer"
        with self.assertLogs("chain", level="INFO") as logs:
            with self.assertRaises(ErrorExtraccion):
                await process_text(texto_sensible, config=replace(self.config, api_key="clave-ficticia"),
                                   escenario="siempre_invalido", backoff=False)
        self.assertNotIn(texto_sensible, "\n".join(logs.output))
        self.assertNotIn("clave-ficticia", "\n".join(logs.output))


if __name__ == "__main__":
    unittest.main()
