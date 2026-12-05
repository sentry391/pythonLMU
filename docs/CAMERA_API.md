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

## Captura de diagnostico sin supervision

Ejecutar `capture_camera_info.bat` junto a PythonLMU. Durante 30 minutos
consulta getCameraInfo cada segundo y escribe las respuestas sin interpretar
en logs/camera_info_*.jsonl, con hora UTC, latencia, codigo HTTP y fallos.
Ctrl+C detiene la captura. Puede funcionar junto a beta.3, sin modificarla.
No selecciona pilotos ni camaras; se pueden usar los controles de LMU o el
director existente. Para una prueba manual mas fina: `capture_camera_info.bat
--interval 0.5 --minutes 10`. No requiere paquetes adicionales.

## Observacion integrada de la camara

En modo real (GUI y autonomo), CameraObserver registra en
`logs/camera_observed_*.jsonl` el nombre y grupo devueltos por LMU, las horas
UTC de solicitud y respuesta, y el contexto local anterior y posterior
(generacion, disponibilidad, ultimo slot ordenado y camara del director).
Utiliza un hilo y conexion HTTP independientes, sin comandos. Espera al menos
3 segundos tras cada respuesta; retrocede hasta 30 segundos si falla. No se
activa en DEMO. No atribuye cambios de nombre/grupo a una orden concreta ni
confirma la imagen de OBS. El intervalo efectivo depende de la latencia,
por lo que no se detectan todos los cortes. Los informes editoriales existentes
conservan su semantica de camara solicitada; no mezclar ambas series.

### Analisis posterior

`python scripts/analyze_camera_observations.py` analiza los registros integrados
sin modificar nada. Cuenta muestras por nombre/grupo, cambios observados entre
muestras consecutivas separadas como maximo por 8 segundos, latencia y fallos.
La duracion acumulada de intervalos con mismo estado solo incluye contexto
local estable y directo confirmado por el gestor; no es una duracion exacta de
plano. Los registros anteriores sin secuencia/tiempo monotono conservan sus
conteos de muestras pero no se comparan temporalmente. No atribuye cambios a
ordenes. Los registros externos camera_info_* conservan su propio formato.
