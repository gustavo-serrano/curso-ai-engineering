# Backups: objetivos y restauración verificable

Material didáctico original. Referencias: https://www.postgresql.org/docs/current/continuous-archiving.html y https://www.cisa.gov/stopransomware/ransomware-guide

## RPO y RTO

RPO mide la pérdida máxima de datos aceptable expresada como tiempo. RTO mide el tiempo objetivo para recuperar el servicio tras una interrupción. Si se realiza una copia diaria sin otro mecanismo, una falla justo antes de la siguiente copia puede perder casi un día de cambios. Esto no significa que restaurar tarde un día; el tiempo de recuperación es un objetivo independiente que depende del tamaño, la transferencia, la preparación del entorno y las verificaciones. Los objetivos deben acordarse con responsables del negocio antes de elegir herramientas o frecuencia de copia.

Un inventario de datos identifica bases, archivos, configuraciones, claves necesarias para descifrar y dependencias de restauración. Un backup cifrado sin la clave disponible durante un incidente puede ser inutilizable. La retención debe responder a objetivos y obligaciones reales, no a una cifra arbitraria elegida para todos los sistemas. Cada procedimiento debe describir quién puede restaurar y dónde se encuentran las instrucciones si el sistema principal no está disponible. Conservar una copia del procedimiento fuera de la infraestructura afectada evita depender del mismo servicio que se intenta recuperar.

## Copias y recuperación de PostgreSQL

Para recuperación PITR de PostgreSQL se necesita una copia base y la secuencia continua de WAL archivado. La frecuencia de copias base afecta el tiempo necesario para reproducir WAL, mientras que la continuidad del archivado determina qué puntos pueden alcanzarse. Un hueco en esa secuencia puede impedir llegar al instante deseado. El monitoreo debe comprobar que el archivado progresa y que el almacenamiento no se llena. Una herramienta que termina con código cero no demuestra que las copias cubran todos los archivos ni que puedan restaurarse con las versiones y permisos disponibles.

pg_dump -Fc crea un respaldo lógico en formato custom que se puede cargar con pg_restore. Es útil para trasladar una base y seleccionar objetos al restaurar, pero no sustituye una cadena de recuperación física hasta un instante arbitrario. Una réplica tampoco es un respaldo independiente: una eliminación accidental puede propagarse rápidamente. Las copias aisladas o inmutables reducen el riesgo de que credenciales comprometidas destruyan todas las versiones. El acceso para escribir respaldos debe separarse, cuando sea posible, del permiso para borrar históricos.

## Pruebas y evidencias

Una prueba de restauración debe ejecutarse en un entorno aislado para evitar sobrescribir producción o enviar notificaciones reales. Hay que validar integridad de archivos, arranque de servicios, permisos y consultas de negocio. Verificar un checksum detecta alteraciones de bytes, pero no demuestra consistencia lógica de una base. Los tiempos deben medirse desde el inicio del procedimiento hasta que el servicio puede usarse con sus dependencias. Registrar cada paso permite descubrir esperas manuales, descargas lentas y errores de configuración que no aparecen al medir solamente la copia de archivos.

El informe de una restauración debe incluir la fecha de la copia, el punto recuperado, el tiempo observado y las verificaciones realizadas. Si una validación falla, hay que conservar la evidencia y corregir el procedimiento antes de afirmar que se cumple el objetivo. La rotación debe evitar eliminar la última copia comprobada antes de validar una nueva. Los ejercicios periódicos entrenan a quienes operan el sistema y revelan instrucciones ambiguas. La automatización es útil, pero requiere alertas y revisiones porque una tarea programada puede continuar ejecutándose sin producir respaldos utilizables.
