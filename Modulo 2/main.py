import asyncio
import os
from pathlib import Path

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.language_models.fake_chat_models import FakeListChatModel


# 1. Cargar únicamente el .env de este módulo, incluso desde otra carpeta.
# Sus valores tienen prioridad sobre variables heredadas de la terminal.
load_dotenv(dotenv_path=Path(__file__).with_name(".env"), override=True)


# 2. Configurar el modelo. El modo simulado no necesita una API Key.
modo_simulado = os.getenv("MODO_SIMULADO", "true").strip().lower() == "true"

if modo_simulado:
    model = FakeListChatModel(
        responses=[
            "LangChain es un framework que facilita "
            "el desarrollo de aplicaciones con modelos de lenguaje."
        ]
    )
else:
    model = ChatOpenAI(
        model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        temperature=0.3,
    )


# 3. Definir el prompt con roles System y Human y una variable dinámica.
prompt = ChatPromptTemplate.from_messages([
    (
        "system",
        "Sos un profesor experto en inteligencia artificial. "
        "Respondé de forma clara, breve y sencilla.",
    ),
    ("human", "{pregunta}"),
])


# 4. Convertir la respuesta del modelo a texto plano.
parser = StrOutputParser()


# 5. Componer los Runnables de forma declarativa mediante LCEL.
chain = prompt | model | parser


# 6. Ejecutar la cadena de manera asíncrona con un diccionario de entrada.
async def main():
    pregunta = "¿Qué es LangChain?"

    print("=== REFACTORIZACIÓN A LCEL ASÍNCRONO ===")
    print(f"Modo simulado: {modo_simulado}")
    print(f"Pregunta: {pregunta}")

    try:
        respuesta = await chain.ainvoke({"pregunta": pregunta})
        # Algunas versiones devuelven TextAccessor (subclase de str).
        # Normalizar a str garantiza el tipo exacto solicitado por el ejercicio.
        respuesta = str(respuesta)

        print(f"\nRespuesta: {respuesta}")
        print(f"\nTipo de dato: {type(respuesta).__name__}")

    except Exception as error:
        # Mostrar solamente el tipo evita exponer datos sensibles del error.
        print(f"Error durante la ejecución: {type(error).__name__}")
        raise SystemExit(1) from None


# 7. Iniciar el event loop al ejecutar este archivo directamente.
if __name__ == "__main__":
    asyncio.run(main())
