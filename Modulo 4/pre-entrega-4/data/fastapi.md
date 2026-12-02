# FastAPI: ciclo de vida y recursos compartidos

Material didáctico original. Referencias: https://fastapi.tiangolo.com/advanced/events/ y https://fastapi.tiangolo.com/async/

## Lifespan y dependencias

El parámetro lifespan de FastAPI recibe un gestor de contexto asíncrono. El código anterior al yield prepara recursos compartidos y el posterior libera esos recursos al apagar la aplicación. Un cliente HTTP o un pool de conexiones debería crearse una vez por proceso, en lugar de abrirse para cada solicitud. El bloque de limpieza debe ejecutarse incluso cuando una dependencia falla. El recurso puede exponerse mediante app.state y una dependencia que lo obtiene del objeto Request. Esto mantiene la construcción del cliente separada de las reglas de negocio y facilita sustituirlo durante las pruebas.

FastAPI Depends declara cómo resolver argumentos de una operación. Una dependencia con yield permite adquirir y liberar un recurso alrededor de su uso; hay que revisar su alcance y el momento de limpieza si se transmite una respuesta por streaming. No se debe guardar una sesión de transacción mutable global y compartirla entre solicitudes. Compartir un pool es apropiado; compartir una transacción abierta entre usuarios mezcla estados y puede generar bloqueos difíciles de diagnosticar. Cada solicitud debe tener límites claros para sus operaciones y para el tiempo de espera.

## Funciones síncronas y asíncronas

Una ruta async def puede esperar operaciones no bloqueantes y aprovechar el event loop. Invocar directamente una biblioteca síncrona lenta dentro de esa ruta bloquea el hilo del loop. Las rutas declaradas con def se ejecutan mediante el mecanismo de hilos de la infraestructura ASGI, pero eso no convierte cualquier función auxiliar invocada desde async def en automática ni ilimitadamente concurrente. La decisión depende de la interfaz de las bibliotecas y del tipo de trabajo. La serialización de respuestas muy grandes también puede consumir CPU y afectar a otras solicitudes.

Para una biblioteca bloqueante de entrada y salida puede utilizarse asyncio.to_thread desde una ruta asíncrona. El pool de hilos tiene capacidad finita: conviene limitar solicitudes concurrentes y definir timeouts del cliente remoto. Un trabajo pesado de CPU suele requerir un proceso o un servicio de trabajos. BackgroundTasks sirve para trabajo posterior a una respuesta dentro del proceso; no reemplaza una cola durable ni garantiza recuperación tras un reinicio. Si se necesita persistencia del trabajo hay que registrar su estado fuera del proceso antes de responder.

## Validación y salud operativa

Los modelos de entrada deben validar tipos, rangos y campos permitidos antes de iniciar consultas costosas. Una respuesta debe exponer solo los campos necesarios; devolver objetos internos sin un esquema puede filtrar datos. Los errores de validación pertenecen al contrato público, mientras que trazas, claves y cuerpos completos de servicios externos deben quedar fuera de las respuestas. La autenticación determina identidad y la autorización determina permisos sobre cada recurso. Ninguna de ellas puede delegarse en un campo enviado por el propio cliente.

Un endpoint de liveness indica que el proceso sigue vivo. Readiness indica si puede recibir tráfico con sus dependencias actuales. Si cada comprobación de salud realiza consultas pesadas, el sistema de monitoreo puede contribuir a la saturación. Conviene aplicar tiempos de espera pequeños y distinguir una caída temporal de una dependencia de un fallo permanente del proceso. En pruebas, TestClient debe usarse como gestor de contexto para ejecutar el lifespan. Las sustituciones de dependencias permiten verificar errores sin acceder a bases de producción.
