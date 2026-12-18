# Docker: construcción y operación de contenedores

Material didáctico original. Referencias: https://docs.docker.com/build/building/multi-stage/ y https://docs.docker.com/engine/storage/volumes/

## Imágenes reproducibles

Una imagen contiene capas de sistema de archivos y una configuración de ejecución. Un contenedor agrega una capa escribible y procesos aislados, pero no equivale a una máquina virtual completa. Para construir una aplicación Python conviene separar instalación de dependencias y copia del código. Copiar primero el archivo de dependencias permite reutilizar caché cuando cambian únicamente los fuentes. Un archivo .dockerignore excluye entornos virtuales, credenciales, cachés y datos que no forman parte del producto. Si una clave se copió en una capa, borrarla en otra capa no elimina su exposición del historial de la imagen.

Una construcción multi-stage permite compilar ruedas o binarios en una etapa y copiar únicamente los artefactos de ejecución a la etapa final. Esto reduce herramientas innecesarias y superficie de ataque. La versión de la imagen base y las dependencias deben fijarse y actualizarse mediante un procedimiento controlado. Fijar versiones mejora la reproducibilidad, pero también obliga a revisar parches de seguridad. La construcción debe fallar si faltan archivos esenciales; descargar código arbitrario durante el arranque dificulta conocer qué versión está funcionando.

## Persistencia y redes

Los volúmenes de Docker almacenan datos fuera de la capa escribible del contenedor. Si se reemplaza un contenedor de PostgreSQL sin persistir su directorio de datos, se pueden perder los cambios. Un volumen no es una copia de seguridad: un borrado lógico dentro de la base modifica también los datos persistidos. Para respaldar hay que usar un procedimiento consistente con la aplicación y probar la restauración. Los bind mounts vinculan rutas del host y requieren atención a permisos y diferencias de rutas entre Windows y Linux.

Dentro de una red de Compose los servicios suelen resolverse por su nombre. localhost dentro de un contenedor se refiere al propio contenedor; no al servicio de base ni al host. Publicar un puerto permite acceso desde fuera de la red del contenedor y debe hacerse solo cuando sea necesario. Las credenciales no deben incorporarse al Dockerfile. Los mecanismos de secretos y la configuración de ejecución permiten entregarlas sin publicarlas en el repositorio. Variables de entorno también pueden ser visibles para quien administra el host, por lo que no sustituyen controles de acceso.

## Salud y recursos

HEALTHCHECK describe cómo comprobar la salud de un contenedor, pero no garantiza por sí solo que una dependencia esté lista para aceptar trabajo al arrancar otro servicio. La aplicación debe tolerar reintentos limitados durante el inicio y fallar con mensajes claros cuando una dependencia permanece inaccesible. Un proceso que responde a un puerto puede seguir sin acceso a su almacenamiento. Readiness debe reflejar la capacidad real de atender solicitudes y liveness evitar reinicios innecesarios cuando una dependencia externa está temporalmente caída.

Los límites de memoria y CPU evitan que una carga monopolice el host. Un proceso puede morir por falta de memoria aunque el sistema todavía tenga memoria libre para otros servicios con límites diferentes. Los logs deben escribirse en canales administrados por la plataforma y evitar secretos. Al apagar, el proceso principal debe recibir y manejar señales para dejar de aceptar trabajo, finalizar operaciones y cerrar recursos. Usar la forma exec de CMD ayuda a entregar señales al proceso adecuado. Siempre hay que probar reinicios y recuperación de datos con el mismo diseño usado en despliegue.
