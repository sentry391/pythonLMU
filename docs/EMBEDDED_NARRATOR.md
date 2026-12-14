# NarradorLMU integrado (experimental)

El backend ImGui puede iniciar NarradorLMU 0.18 como servicio opcional.
El paquete completo debe estar en `src/narrador_lmu`, incluyendo banner.html.
Mientras no se incorpore al repositorio, copia esa carpeta desde el ZIP
NarradorLMU-0.18-integracion.zip. No sobrescribas otros archivos de PythonLMU.

1. Cierra el NarradorLMU independiente (puerto local 8765).
2. Ejecuta `start_narrator.bat`. El lanzador habilita
   PYTHONLMU_EMBEDDED_NARRATOR=1 antes de ejecutar start.bat.
3. En OBS conserva http://127.0.0.1:8765/overlay.
4. Para volver al modo anterior, cierra PythonLMU y ejecuta start.bat sin
   la variable de entorno PYTHONLMU_EMBEDDED_NARRATOR.

La configuración interna se guarda en %LOCALAPPDATA%\PythonLMU\narrator.json.
Los ajustes del narrador independiente no se migran automáticamente.
El modo autónomo todavía no incluye este controlador.
La integración no requiere nuevas dependencias de ejecución.
Si el puerto 8765 está ocupado o el módulo no puede iniciarse, consulta
logs/startup_imgui.log. Los autopilotos no deben detenerse por un fallo
de arranque del narrador. No arranques simultáneamente ambas variantes.

No se publica una nueva release hasta validar el conjunto en LMU y OBS.
