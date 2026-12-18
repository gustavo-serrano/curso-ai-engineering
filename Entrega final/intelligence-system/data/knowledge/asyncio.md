# Python asyncio: concurrencia cooperativa

Material didáctico original. No es documentación oficial. Referencia: https://docs.python.org/3.12/library/asyncio-task.html

## Event loop y operaciones bloqueantes

El event loop ejecuta tareas cooperativas en un hilo. Una coroutine cede el control cuando espera una operación asíncrona que todavía no está lista. Declarar una función con async def no convierte automáticamente su trabajo en no bloqueante. Si una coroutine invoca time.sleep, una biblioteca HTTP síncrona o una lectura lenta de disco, puede detener el avance de todas las solicitudes atendidas por ese loop. asyncio.sleep permite esperar un intervalo sin retener el hilo. Para red conviene utilizar clientes que implementen operaciones asíncronas y reutilizar sus conexiones dentro de su ciclo de vida.

asyncio.to_thread permite trasladar una función bloqueante de entrada y salida a un hilo sin bloquear el event loop. Se espera el resultado con await asyncio.to_thread(funcion, argumento). Esta herramienta resulta apropiada para adaptar una biblioteca de archivos que solo expone una interfaz síncrona. No garantiza acelerar cálculo intensivo en Python debido al GIL; para trabajo de CPU conviene evaluar procesos independientes. También hay que limitar cuántas tareas se envían: miles de operaciones concurrentes pueden agotar conexiones, descriptores o memoria aunque ninguna bloquee el loop.

## Concurrencia estructurada y cancelación

asyncio.TaskGroup administra un grupo de tareas dentro de un contexto async with. Al salir espera su finalización. Cuando una tarea falla con una excepción distinta de cancelación, cancela las demás y reúne los errores. Esto ayuda a evitar tareas huérfanas que sobreviven a una solicitud. asyncio.gather tiene una semántica diferente y su comportamiento depende de return_exceptions; no deben intercambiarse ambas herramientas sin revisar cómo se propagan los errores. Una aplicación debe definir qué fallos invalidan todo el trabajo y cuáles permiten una respuesta parcial.

La cancelación es una señal cooperativa. La limpieza de archivos o conexiones debe vivir en finally o en gestores de contexto. No hay que consumir asyncio.CancelledError sin una razón explícita, porque las herramientas de concurrencia estructurada dependen de esa señal. Un timeout de la solicitud no implica que una operación remota haya sido deshecha. Para escrituras externas conviene usar claves de idempotencia y consultar el estado antes de reintentar. Cancelar un await de to_thread tampoco detiene necesariamente la función que ya está ejecutándose en el hilo.

## Límites y observabilidad

asyncio.Semaphore limita el número de operaciones simultáneas que atraviesan una sección. Una cola acotada agrega presión hacia el productor y evita acumular trabajos ilimitados. El tamaño debe responder a la capacidad de la dependencia: una base que acepta pocas conexiones no mejora cuando se le envían cientos de tareas. Registrar latencia, número de tareas en vuelo y errores por dependencia permite encontrar el cuello de botella. Medir únicamente el tiempo total oculta esperas en colas y saturación del pool.

Los reintentos deben tener límite, backoff y jitter. Reintentar una petición de lectura tras un timeout suele ser menos riesgoso que repetir una transacción de escritura. La política necesita clasificar errores transitorios y definitivos; una credencial inválida no se corrige esperando. Las pruebas deben comprobar cancelación, límites de concurrencia y limpieza al fallar una dependencia, además del camino exitoso. El modo de depuración de asyncio ayuda a detectar callbacks lentos y coroutines que nunca se esperaron.
