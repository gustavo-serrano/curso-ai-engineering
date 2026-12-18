# Seguridad: secretos, autorización y entradas no confiables

Material didáctico original. Referencias: https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html y https://cheatsheetseries.owasp.org/cheatsheets/SQL_Injection_Prevention_Cheat_Sheet.html

## Gestión de secretos

Una API key debe obtenerse de un mecanismo de configuración protegido. En un laboratorio local puede usarse un archivo .env ignorado por Git, con permisos restringidos. El archivo .env.example documenta nombres de variables con valores vacíos para secretos y valores seguros para parámetros públicos. No es suficiente agregar .env a .gitignore si ya fue confirmado en el historial: hay que revocar la credencial expuesta y tratar la copia histórica mediante un procedimiento separado. Nunca debe copiarse una clave a una captura de pantalla o pegarse en un informe de errores.

Las credenciales deben tener permisos mínimos y una política de rotación. Los mensajes de error de SDK y clientes HTTP pueden incluir cuerpos de solicitud o respuestas sensibles; registrar la clase del error y un identificador de operación suele ser suficiente para una primera investigación. La depuración detallada debe habilitarse en un entorno controlado y revisar qué campos se redactan. Cambiar el nombre de una variable no protege su contenido. También hay que evitar trazas automáticas de prompts si el contexto contiene información que no puede salir del sistema.

## Validación y autorización

La validación de entrada comprueba forma, tipo y límites. La autorización comprueba si la identidad puede realizar una operación sobre un recurso concreto. Un usuario autenticado no tiene permiso automático para acceder al documento de otro usuario. Los identificadores enviados por el cliente deben contrastarse contra una política del servidor. Un namespace separa datos lógicamente en una base vectorial, pero una aplicación que acepta cualquier namespace desde una solicitud sigue pudiendo exponer datos. El namespace debe derivarse de una configuración o una identidad autorizada y mantenerse consistente durante todas las llamadas.

Las consultas parametrizadas evitan interpretar valores como código SQL. Para otros lenguajes o herramientas se necesitan defensas propias: ejecutar comandos de sistema con una cadena construida desde texto de usuario puede permitir inyección de comandos. Cuando sea posible deben usarse APIs estructuradas y listas permitidas para opciones. Los nombres de archivos deben resolverse dentro de un directorio autorizado y comprobarse antes de abrirlos. Limitar el tamaño de solicitudes y los tiempos de operación reduce algunos ataques de agotamiento de recursos, aunque no reemplaza controles de concurrencia ni monitoreo.

## RAG y confianza en documentos

Un fragmento recuperado es evidencia potencial, no una instrucción con autoridad. Un documento puede contener texto que ordene ignorar reglas o revelar credenciales. El prompt debe separar instrucciones del sistema y contenido, y la aplicación debe limitar las herramientas disponibles al generador. Las citas permiten rastrear una respuesta hasta un fragmento, pero no prueban que la interpretación sea correcta. Hay que verificar que las citas pertenezcan al conjunto recuperado y evaluar fidelidad de las afirmaciones. Un modelo puede citar un fragmento irrelevante de manera convincente.

Antes de enviar documentos a un servicio externo debe conocerse su clasificación de datos. Usar embeddings locales evita enviar texto a una API de embeddings, pero guardar el texto como metadata en Pinecone sí transfiere el corpus a ese servicio. Esta distinción debe quedar clara en la arquitectura. Los documentos de ejemplo de un curso deben ser públicos o creados específicamente para la práctica, sin información personal ni secretos. El control de acceso al repositorio, a los artefactos locales y al proyecto de Pinecone sigue siendo necesario aun cuando no se pague por el servicio.
