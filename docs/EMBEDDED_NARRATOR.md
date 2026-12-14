# NarradorLMU integrado (0.18 experimental)

El motor completo de NarradorLMU, incluido el banner HTML, forma parte de
PythonLMU en src/narrador_lmu. No hay que descargar, instalar ni copiar
un segundo programa. No añade dependencias de ejecución.

1. Cierra el NarradorLMU independiente si está abierto (puerto local 8765).
2. Inicia PythonLMU con start.bat.
3. En el panel Overlays, pulsa Activar narrador. Puedes desactivarlo y volver
   a activarlo durante la sesión sin reiniciar PythonLMU.
4. En OBS conserva http://127.0.0.1:8765/overlay.
5. Ajustes del banner: http://127.0.0.1:8765/.

El lanzador start_narrator.bat es opcional: inicia PythonLMU con el narrador
activado. El modo integrado consume el proveedor local de datos en memoria;
no realiza otra consulta a LMU ni al servidor de overlays para obtener datos.
La fuente de OBS es un servidor local independiente dentro del mismo proceso.

La configuración interna se guarda en %LOCALAPPDATA%\PythonLMU\narrator.json.
Los ajustes del narrador independiente no se migran automáticamente.
El modo autónomo todavía no incluye este controlador. La narración por voz
no forma parte de esta versión del narrador visual.

Si el puerto 8765 está ocupado o no se puede iniciar el servicio, el panel
muestra el error. Cierra el servicio que ocupa el puerto y pulsa Restablecer
narrador antes de volver a activarlo. No arranques simultáneamente ambas variantes.

No se publica una nueva release hasta validar el conjunto en LMU y OBS.
