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
