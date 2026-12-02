# Pinecone Serverless para recuperación vectorial

Material didáctico original. Referencias: https://docs.pinecone.io/guides/indexes/create-an-index y https://docs.pinecone.io/guides/index-data/upsert-data

## Índice y namespace

Un índice vectorial almacena vectores con identificadores y metadata. La dimensión de cada vector debe coincidir con la configuración del índice y la métrica debe ser apropiada para el modelo. En esta práctica multilingual-e5-small produce 384 dimensiones y se utiliza cosine. El cliente debe verificar dimensión y métrica antes de ingerir y fallar con un error claro cuando encuentra una incompatibilidad. Eliminar un índice existente para resolverla puede destruir datos ajenos, por eso no debe hacerse de forma automática. Un índice Serverless debe estar listo antes de aceptar operaciones de datos.

El namespace delimita un conjunto lógico dentro de un índice. Upsert, fetch y query deben usar exactamente el mismo namespace para evitar resultados vacíos o mezclas accidentales. Esta práctica utiliza documentacion-tecnica en AWS us-east-1. Los nombres no son una barrera de autorización por sí mismos: el control de acceso corresponde al proyecto y a la aplicación. El cliente debe fijar el namespace desde configuración validada y comprobarlo contra el manifiesto local, sin permitir que una pregunta lo cambie.

## Idempotencia y consistencia

Un upsert sobre el mismo ID reemplaza el registro correspondiente dentro del namespace. Los IDs deterministas permiten repetir una carga sin crear duplicados para la misma versión del corpus. Si un documento cambia y se generan IDs nuevos, los registros anteriores no desaparecen automáticamente. Una estrategia es filtrar todas las consultas por corpus_version y conservar los antiguos hasta que un operador los retire con una política explícita. La versión debe incluir archivos, chunking y modelo para distinguir cambios que alteran embeddings o fragmentos. Almacenar texto en metadata permite recuperar contexto sin abrir otra base.

Pinecone presenta consistencia eventual en las operaciones de datos. Que un upsert haya sido aceptado no implica que una consulta inmediata vea todos los registros. El pipeline debe esperar y verificar visibilidad con un timeout antes de publicar el manifiesto como listo. Los reintentos se aplican a fallos transitorios como límites de tasa o algunos errores del servidor; una dimensión incorrecta o una clave inválida necesita corrección y no una espera repetida. El backoff con jitter evita que muchos clientes reintenten exactamente al mismo tiempo.

## Recuperación híbrida y costos

La búsqueda semántica encuentra cercanía de significado usando embeddings y puede resolver paráfrasis que no comparten palabras. BM25 utiliza estadísticas léxicas y resulta útil para nombres de funciones, códigos de error y términos exactos. Reciprocal Rank Fusion combina posiciones en rankings sin asumir que los scores de BM25 y cosine tienen la misma escala. Con pesos iguales y constante sesenta, cada documento aporta la suma de 0.5 dividido por sesenta más su posición en cada lista. El sistema deduplica por chunk_id y selecciona cinco resultados después de reunir suficientes candidatos.

Los embeddings locales no consumen una API de inferencia paga. Pinecone sigue siendo un servicio externo con cuotas de almacenamiento, lectura y escritura que dependen del plan. Starter tiene restricciones de región y capacidad: hay que consultar la consola y la página de precios antes de aumentar cargas. Almacenar todas las versiones históricas aumenta almacenamiento y transferencias. BM25 en memoria necesita una copia local completa de los chunks y no escala de la misma manera que el índice remoto. Para corpus grandes o múltiples procesos conviene evaluar un motor léxico persistente y una estrategia de sincronización distribuida.
