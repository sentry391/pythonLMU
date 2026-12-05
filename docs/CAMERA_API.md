# Selección de cámara en LMU

El esquema Swagger local distingue dos órdenes:

- PUT /rest/watch/focus/{slotid}: seleccionar un piloto.
- PUT /rest/watch/focus/{cameraType}/{trackSideGroup}/{shouldAdvance}:
  seleccionar el tipo y grupo de cámara y solicitar avance cuando proceda.

La interfaz histórica change_camera conserva sus argumentos por compatibilidad,
pero el segundo argumento representa el grupo y no el piloto. La repetición
selecciona el piloto por separado y usa el grupo 1, como el director normal.
Se conserva el comportamiento existente de shouldAdvance; no se presupone que
active una rotación continua ni se introducen nuevos grupos.

Para verificar las variantes reales en LMU, se puede comparar la respuesta GET
/rest/replay/CameraController/getCameraInfo antes y después de seleccionar
sucesivamente la misma cámara desde el juego. El esquema confirma el endpoint,
pero no especifica la respuesta ni los grupos válidos por circuito. No se
automatiza OBSERVAR ni se simulan clics.


## Contexto deportivo (Auto Session)

La candidatura conserva una señal deportiva (cobertura, lucha, intento de
adelantamiento o mejora de tiempo/posición). No pretende explicar todas las
contribuciones al score. Tras aceptar el enfoque, el trabajador de cámaras
recibe una solicitud vinculada al slot y a la generación de sesión. Elige el
tipo de cámara una vez al inicio del plano, conservando el ángulo si coincide;
las protecciones normales siguen vigentes para los cambios dentro del plano.
No se añaden grupos ni se fuerza el avance de una cámara del mismo tipo.
La selección REST de piloto y de cámara sigue siendo secuencial, no atómica.
