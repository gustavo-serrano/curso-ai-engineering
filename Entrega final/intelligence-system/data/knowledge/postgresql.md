# PostgreSQL: transacciones, índices y recuperación

Material didáctico original. Referencias: https://www.postgresql.org/docs/current/transaction-iso.html y https://www.postgresql.org/docs/current/backup.html

## Transacciones y aislamiento

Una transacción agrupa cambios que se confirman con COMMIT o se revierten con ROLLBACK. PostgreSQL usa MVCC para permitir lecturas concurrentes con escrituras. Read Committed crea una instantánea para cada sentencia, por lo que dos consultas dentro de la misma transacción pueden observar estados confirmados diferentes. Repeatable Read conserva una instantánea más estable, pero las aplicaciones todavía deben manejar conflictos. Serializable busca un resultado equivalente a una ejecución serial y puede abortar transacciones que necesitan reintentarse completas. El reintento tiene que incluir toda la unidad de negocio, no únicamente la última sentencia.

Mantener transacciones abiertas durante llamadas lentas a servicios externos prolonga bloqueos y retiene versiones antiguas de filas. Es preferible preparar los datos fuera de la transacción y limitar la sección que debe ser atómica. Si una escritura externa debe coordinarse con una actualización de base, el patrón outbox permite registrar un evento en la misma transacción y procesarlo después de manera idempotente. No crea atomicidad mágica con servicios externos: se necesita controlar duplicados y estados parciales. Un pool de conexiones limita conexiones abiertas, pero cada préstamo debe liberarse incluso al fallar.

## Índices y consultas

Un índice B-tree suele ayudar a filtros de igualdad y rangos sobre columnas selectivas. No significa que cualquier consulta mejore al agregar índices: las escrituras deben mantener cada estructura adicional y el almacenamiento crece. Los índices compuestos dependen del orden de sus columnas y del patrón de acceso. EXPLAIN muestra el plan estimado y EXPLAIN ANALYZE ejecuta la consulta para medir el comportamiento real. Ejecutar ANALYZE sobre una sentencia que modifica datos puede tener efectos reales; conviene usar un entorno de prueba o una transacción controlada según corresponda.

Las consultas parametrizadas separan el código SQL de los valores enviados por el usuario. Concatenar cadenas permite que un valor altere la sintaxis. Los nombres de tablas o columnas dinámicas necesitan listas permitidas y composición segura del driver; un placeholder de valores no reemplaza un identificador. La cuenta de la aplicación debe recibir permisos mínimos. Los registros de consultas pueden contener datos sensibles y requieren acceso restringido. Una lentitud nueva debe investigarse con planes, estadísticas, bloqueos y métricas, evitando crear índices a ciegas.

## Copias lógicas y WAL

pg_dump produce una copia lógica consistente de una base y pg_restore restaura formatos de archivo compatibles. Para el formato custom se usa pg_dump -Fc y luego pg_restore sobre una base de destino. El respaldo de roles y otros objetos globales requiere atención adicional, por ejemplo mediante pg_dumpall --globals-only. Una copia lógica no ofrece por sí sola recuperación a cada instante entre dos ejecuciones. La frecuencia del dump determina cuánto trabajo reciente podría perderse si no existe otro mecanismo de recuperación.

La recuperación PITR combina una copia base con una secuencia completa de archivos WAL archivados hasta el punto deseado. La copia base y la retención de WAL deben coordinarse: eliminar un segmento necesario rompe la cadena. Replicación no reemplaza un respaldo porque también puede propagar borrados o corrupción lógica. La restauración debe realizarse en un entorno aislado y comprobar integridad, permisos y consultas de negocio. Medir el tiempo desde la declaración del incidente hasta que el servicio vuelve a ser utilizable permite contrastar el RTO real con el objetivo acordado.
