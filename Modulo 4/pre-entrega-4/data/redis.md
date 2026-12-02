# Redis: caché, expiración y memoria

Material didáctico original. Referencias: https://redis.io/docs/latest/develop/use/keyspace/ y https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/

## Cache-aside y expiración

En cache-aside la aplicación consulta primero Redis y, ante un miss, obtiene el dato del sistema de origen y lo coloca en caché. El TTL limita cuánto tiempo puede sobrevivir un valor sin una actualización explícita. La fuente de verdad sigue siendo la base principal; perder la caché no debería eliminar la única copia de información importante. La invalidación debe considerar qué lecturas dependen de cada escritura. Eliminar una clave después de actualizar la base reduce inconsistencias, pero existen carreras que requieren una política explícita de tolerancia a datos antiguos.

SET clave valor EX segundos almacena un valor y su vencimiento en una sola operación. Separar SET y EXPIRE deja una ventana en la que un fallo puede crear una clave permanente. Para evitar cache stampede, agregar jitter al TTL distribuye las expiraciones y una estrategia single-flight permite que una sola solicitud regenere un valor. Los demás clientes pueden esperar o recibir un valor anterior si el producto tolera stale data. Un lock distribuido necesita expiración y una identificación del propietario para liberar únicamente su propio lock. Los fallos de red y pausas largas complican sus garantías.

## Evicción y límites

maxmemory configura un límite de memoria para los datos según las reglas del servidor. La política allkeys-lru permite desalojar claves de todo el conjunto siguiendo una aproximación de uso reciente. volatile-lru considera claves que tienen expiración y puede ser inadecuada si muchas no tienen TTL. noeviction rechaza escrituras cuando se alcanza el límite en lugar de desalojar datos. La elección depende de si Redis se utiliza como caché reconstruible o como almacenamiento que no admite pérdida arbitraria. El consumo del proceso también incluye estructuras y buffers que deben contemplarse al dimensionar el host.

El tamaño de las claves y los valores afecta memoria y latencia. Un objeto enorme puede bloquear trabajo durante su procesamiento o transferencia. Dividir datos y usar operaciones adecuadas puede mejorar el comportamiento, pero aumenta complejidad. KEYS recorre todo el espacio y no es apropiado para inspecciones habituales de producción con muchas claves; SCAN permite iterar con un cursor, con sus propias consideraciones sobre duplicados y cambios durante el recorrido. Es necesario medir hit rate, evicciones, latencia y errores; un hit rate alto no garantiza que las respuestas sean recientes.

## Persistencia y seguridad

RDB crea instantáneas y AOF registra operaciones según la configuración de persistencia. Cada opción tiene diferencias de durabilidad, tamaño y costo de recuperación. Habilitar persistencia no elimina la necesidad de copias externas ni de pruebas de restauración. Una falla puede ocurrir entre sincronizaciones y producir pérdida de escrituras recientes según la política elegida. Si Redis es solo una caché, quizá resulte más simple reconstruirlo desde el origen; si almacena estados de sesión o colas, hay que definir explícitamente las garantías requeridas.

El servicio no debe quedar abierto a Internet sin controles. ACL permite restringir comandos y claves por usuario; TLS protege el tráfico cuando está configurado y soportado en el despliegue. La contraseña no debe incluirse en URLs publicadas ni logs. Una aplicación debe usar un pool con límites y tiempos de espera. Ante caída de Redis, un fallback masivo a la base puede saturar el origen: conviene limitar concurrencia y aplicar circuit breakers. Las pruebas deben simular una caché vacía, expiraciones simultáneas y fallos parciales de conectividad.
