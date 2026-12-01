# Refactorización a LCEL Asíncrono

Ejercicio práctico de **Coderhouse · AI Engineering · Módulo 2**, unidad de Arquitectura de Cadenas con LCEL y Runnables.

## Objetivo

Migrar de la coordinación imperativa de llamadas mediante SDKs a un flujo declarativo con LangChain. El programa compone un prompt, un modelo de chat y un parser, y ejecuta la cadena de forma asíncrona. El módulo 1 permanece intacto y la futura carpeta `pre-entrega-2` todavía no se implementa.

## Tecnologías y dependencias

Python 3.12.3, `asyncio`, LangChain, `langchain-openai` y `python-dotenv`. `pathlib` pertenece a la biblioteca estándar. Las dependencias transitivas, incluido `langchain-core`, se instalan automáticamente; no se usa directamente el SDK de OpenAI para ejecutar el flujo.

`requirements.txt` conserva las tres dependencias solicitadas sin fijar versiones; una instalación futura puede resolver versiones distintas.

## Estructura

```text
curso de AI enginering/
├── .git/
├── .gitignore
├── README.md
├── Modulo 1/              # Archivos existentes, sin modificaciones
└── Modulo 2/
    ├── .venv/            # Entorno independiente, excluido de Git
    ├── .gitignore
    ├── .env              # Configuración local, excluida de Git
    ├── .env.example      # Plantilla sin credenciales
    ├── requirements.txt
    ├── main.py
    └── README.md
```

Python puede generar `__pycache__/`, también excluido de Git.

## Instalación en Windows (PowerShell)

```powershell
cd 'C:\Users\guzti\OneDrive\Imágenes\Escritorio\curso de AI enginering\Modulo 2'
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
```

El entorno y las dependencias ya fueron creados durante la implementación. No hace falta repetir la instalación para ejecutar el ejercicio.

En esta computadora, `python` no estaba disponible en el PATH y `py` no detectaba instalaciones. Para crear el entorno se utilizó el intérprete instalado de Python 3.12.3:

```powershell
& 'C:\Users\guzti\AppData\Local\Programs\Python\Python312\python.exe' -m venv .venv
```

Para activarlo:

```powershell
.\.venv\Scripts\Activate.ps1
python main.py
```

Si PowerShell impide activar scripts, podés ejecutar el intérprete del entorno directamente sin cambiar políticas del sistema:

```powershell
.\.venv\Scripts\python.exe main.py
```

En VS Code, seleccioná `Modulo 2\.venv\Scripts\python.exe` mediante **Python: Select Interpreter**.

## Configuración

El archivo `.env` local ya contiene esta plantilla, sin credenciales:

```dotenv
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4o-mini
MODO_SIMULADO=true
```

Si necesitás recrearlo, copiá `.env.example` a `.env` solamente cuando este último no exista. El programa carga explícitamente el archivo situado junto a `main.py`: no busca configuraciones en otros módulos. Sus valores tienen prioridad sobre los heredados de la terminal (`override=True`).

| Variable | Responsabilidad |
|---|---|
| `OPENAI_API_KEY` | Credencial para el modo real; dejar vacía en la simulación. |
| `OPENAI_MODEL` | Modelo utilizado por `ChatOpenAI`; valor predeterminado `gpt-4o-mini`. |
| `MODO_SIMULADO` | `true` usa la respuesta local; `false` habilita el cliente real. Mantener `true` para estas pruebas. |

## Pipeline y conceptos

```python
chain = prompt | model | parser
respuesta = await chain.ainvoke({"pregunta": pregunta})
```

El operador `|` compone los tres Runnables en una secuencia: cada componente recibe la salida del anterior. El prompt reemplaza `{pregunta}` y genera los mensajes; el modelo devuelve un mensaje de chat; el parser extrae su texto. La coordinación del flujo se expresa exclusivamente con LCEL.

| Concepto | Responsabilidad en este ejercicio |
|---|---|
| `ChatPromptTemplate.from_messages()` | Construir los mensajes y reemplazar la variable dinámica. |
| Rol `system` | Indicar que el modelo debe responder como profesor de IA. |
| Rol `human` | Contener la pregunta del usuario. |
| `pregunta` | Variable dinámica enviada mediante un diccionario. |
| `FakeListChatModel` | Devolver una respuesta local predefinida para probar gratis. |
| `ChatOpenAI` | Abstraer el cliente real, con modelo configurable y `temperature=0.3`. |
| `StrOutputParser()` | Convertir la respuesta a un `str`. |
| Runnable | Componente que implementa una interfaz común de ejecución. |
| LCEL y `\|` | Declarar el orden del pipeline. |
| `await chain.ainvoke()` | Esperar el resultado mediante la interfaz asíncrona. |
| `asyncio.run(main())` | Crear y administrar el event loop en el punto de entrada. |

No se agregan esperas, llamadas HTTP síncronas ni otras operaciones bloqueantes innecesarias al flujo. La carga de configuración y la impresión son operaciones locales del ejemplo.

## Modo simulado y modo real

En modo simulado no se instancia `ChatOpenAI`. `FakeListChatModel` devuelve siempre el texto predefinido, aunque cambies la pregunta; no genera respuestas inteligentes ni necesita saldo o API Key.

**El modo simulado permite validar la composición y ejecución de la cadena LCEL, pero no verifica la integración real con OpenAI.**

La rama real implementa `ChatOpenAI` con el modelo de `.env` y temperatura `0.3`. Para usarla posteriormente se requiere una clave propia, acceso al modelo y crédito disponible, además de cambiar `MODO_SIMULADO=false`. Las solicitudes reales pueden generar costos. No se realizaron pruebas reales contra la API de OpenAI; la disponibilidad del modelo, autenticación, cuotas y facturación quedan pendientes.

## Pruebas realizadas

Verificación local realizada el 30 de noviembre de 2026 con Python 3.12.3:

| Comprobación | Resultado |
|---|---|
| Dependencias instaladas | `langchain==1.5.2`, `langchain-openai==1.8.5`, `python-dotenv==1.2.4`; `langchain-core==1.8.5` como dependencia transitiva. |
| `python -m pip check` en `.venv` | `No broken requirements found.` |
| Ejecución de `main.py` | Correcta, modo simulado y código de salida 0. |
| Respuesta | Coincide con el texto esperado; tipo final exacto `str`. |
| Validación adicional | Ejecución con conexiones externas bloqueadas; roles `system`/`human` y sustitución de `pregunta` comprobados mediante aserciones. |
| Git | Cinco archivos nuevos publicables; `.env` y `.venv/` ignorados. Módulo 1 sin diferencias. |
| API real de OpenAI | No ejecutada; queda pendiente. |

Salida obtenida:

```text
=== REFACTORIZACIÓN A LCEL ASÍNCRONO ===
Modo simulado: True
Pregunta: ¿Qué es LangChain?

Respuesta: LangChain es un framework que facilita el desarrollo de aplicaciones con modelos de lenguaje.

Tipo de dato: str
```

Durante las pruebas se desactivaron las trazas mediante `LANGSMITH_TRACING=false` y `LANGCHAIN_TRACING_V2=false` en el proceso de prueba. No se usaron credenciales ni se efectuaron solicitudes reales a OpenAI. No actives servicios de trazado externos si querés mantener la ejecución completamente local.

La primera comprobación de bloqueo de red bloqueó también el socket local que `asyncio` necesita en Windows. Se corrigió el verificador para permitir únicamente loopback (`127.0.0.1`/`::1`); la verificación final pasó sin modificar el programa por ese motivo. Estas comprobaciones se ejecutaron como comandos temporales, sin agregar una infraestructura de tests al ejercicio.

### Criterios de aceptación

| N.º | Requisito | Evidencia |
|---|---|---|
| 1 | Abstracción LangChain | Modelo de chat integrado en una cadena de Runnables. |
| 2 | `ChatOpenAI` real | Implementado en la rama `else`; no probado contra la API. |
| 3 | Modelo y temperatura | `OPENAI_MODEL` y `temperature=0.3`. |
| 4 | Plantilla de mensajes | `ChatPromptTemplate.from_messages()`. |
| 5 | Roles | `system` y `human`, comprobados localmente. |
| 6 | Variable dinámica | `{pregunta}`, sustitución comprobada. |
| 7 | Flujo LCEL | `chain = prompt \| model \| parser`. |
| 8 | Ejecución asíncrona | `await chain.ainvoke()`. |
| 9 | Diccionario de entrada | `{"pregunta": pregunta}`. |
| 10 | Texto plano | `StrOutputParser()` y normalización final a `str` por compatibilidad. |
| 11 | Punto de entrada | `asyncio.run(main())`. |
| 12 | Sin bloqueos innecesarios | No hay esperas bloqueantes ni llamadas síncronas de red en el flujo. |

## Ajustes respecto del código base

- Carga explícita del `.env` del módulo mediante `Path(__file__)` y prioridad de la configuración local, para ejecutar también desde la raíz del curso.
- `.strip()` permite ignorar espacios accidentales al leer `MODO_SIMULADO`.
- Ante un error durante `ainvoke`, se muestra únicamente su tipo y se termina con código de salida 1, para que una ejecución fallida no parezca exitosa.
- Compatibilidad con `langchain-core==1.8.5`: el parser devuelve `TextAccessor`, que hereda de `str` (`isinstance(respuesta, str)` es verdadero). Se agregó `respuesta = str(respuesta)` después de `ainvoke` para obtener el tipo exacto y la salida solicitados, conservando `StrOutputParser()` y el pipeline LCEL original. No fue necesario cambiar imports, versiones ni agregar dependencias.

## Seguridad y Git

Nunca incluir API Keys en código, documentación, capturas ni commits. `.env.example` se comparte vacío; `.env` permanece local. No se buscaron, leyeron ni copiaron claves del módulo 1. `.venv/`, `__pycache__/`, `*.pyc` y `.env` están excluidos mediante el `.gitignore` local.

No se inicializa otro repositorio. No se ejecutan `git add`, `git commit` ni `git push`; la publicación en GitHub queda a cargo del estudiante.

## Referencias

- [RunnableSequence y composición con LCEL](https://reference.langchain.com/python/langchain-core/runnables/base/RunnableSequence)
- [FakeListChatModel](https://reference.langchain.com/python/langchain-core/language_models/fake_chat_models/FakeListChatModel)
