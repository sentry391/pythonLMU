# PythonLMU 2.1.0-beta.6 — persistencia, repeticiones y prueba conjunta en Windows

Beta pública funcional en desarrollo activo, distribuida como código fuente, no como ejecutable independiente. El responsable del proyecto confirma que es apta para uso; las pruebas prolongadas y la recepción de incidencias continúan. Auto Session es la estrategia normal; el aprendizaje adaptativo continúa exclusivamente en observación. El objetivo es verificar la realización, la recuperación entre sesiones y la estabilidad durante retransmisiones largas. No sustituir la beta.5 mientras esté recopilando datos. Mantener sus registros y datos de entrenamiento por separado.

## Instalación segura

1. Extraer el ZIP en una carpeta nueva. Conservar la versión anterior y sus ajustes. Antes del primer arranque real, copiar `config/settings.json` de beta.5 a `config/settings.json` de beta.6 si se desea importar sus preferencias. No sobrescribir un perfil personal ya existente.
2. Instalar Python 3.12 de 64 bits si falta. Ejecutar `install.bat` (perfil completo para probar LSTM).
3. Ejecutar `start.bat --check` y luego `start_mock.bat` para comprobar el arranque.
4. Abrir LMU, entrar en una sesión y ejecutar `start.bat`. No usar DEMO para recoger datos.

## Persistencia y repeticiones inválidas (beta.6)

- En Windows, el perfil real se guarda en `%LOCALAPPDATA%\PythonLMU\settings.json`; DEMO usa `settings-demo.json` y una distribución de ventanas independiente. La primera ejecución real importa solo el archivo local de la instalación actual, sin modificarlo. Si ya existe el perfil personal, este tiene prioridad.
- Activar recopilación, aprendizaje adaptativo y director; ajustar Go back, filtros de incidentes y categoría. Cerrar normalmente y reiniciar. Comprobar preferencias y estados efectivos por separado: los procesos esperan datos válidos y directo confirmado. Pulsar OBSERVAR manualmente cuando corresponda.
- Desactivar cada opción y repetir el reinicio. Comprobar que no se reactiva una preferencia cancelada. El aprendizaje adaptativo depende de la recopilación; detener esta última desactiva ambos. Si el trabajador adaptativo falla, no se reintenta automáticamente en bucle: la preferencia permanece y se puede desactivar/reactivar manualmente.
- La autorización híbrida, los pilotos fijados, la cámara manual y los favoritos por slot no se restauran. No se restauran pesos aprendidos por el proceso adaptativo.
- Verificar que DEMO no altera los ajustes del modo real. Cerrar una versión antes de abrir otra: el perfil personal no está diseñado para escrituras concurrentes.
- Si aparece un incidente de piloto no identificado o desconectado, debe quedar en el historial pero no iniciar una repetición automática ni una repetición solicitada desde ese incidente. El registro de replay indicará el motivo del descarte. Se comprueba identidad y generación de la sesión a partir de datos recientes, no se garantiza que LMU conserve el vídeo.
- El botón Vaciar cola elimina las repeticiones pendientes sin abortar la actual ni borrar el historial. No se han modificado los tiempos ni la recuperación del directo.
- Conservar la beta.5 para volver atrás si fuera necesario. Esa versión continúa utilizando su archivo local de configuración. No transferir automáticamente el perfil nuevo al antiguo.

## Prueba inicial

- Para una primera comprobación sin aprendizaje, desactivar manualmente la recopilación si estaba solicitada y seleccionar Auto Session si se conservó un modo manual. Verificar el botón único del director, el estado individual de pilotos y cámaras, piloto fijado manualmente, clasificación y overlays. Los controles individuales están en Configuración avanzada.
- Confirmar que no se enfocan coches parados en boxes o garaje; comprobar que no se repiten incidentes ya tratados.
- Abrir **Recopilación y aprendizaje experimental**. Activar **Recopilar datos de sesión**, después **Aprendizaje adaptativo (observación)**.
- Mantener la emisión normal. La red necesita secuencias de aproximadamente 30 segundos y resultados posteriores; las primeras muestras requieren tiempo y coches elegibles.
- Revisar CPU del proceso adaptativo (porcentaje de un núcleo lógico), eventos perdidos y estado. Si se detiene por sobrecarga, dejarlo desactivado y conservar los informes.
- Opcional: **Evaluar autorización híbrida (sin control)**. No es necesario que se desbloquee; los umbrales son deliberadamente conservadores.
- Probar una interrupción por replay, cambio de sesión y cierre normal. Verificar que se recupera el directo y que se guardan informes. Si LMU vuelve al menú, pulsar OBSERVAR manualmente; PythonLMU no simula clics. Comprobar que se reanudan las decisiones al recuperar datos válidos. La disponibilidad de datos no demuestra por sí sola el modo OBSERVAR.
- Si VE o Tyre siguen sin datos, anotar sesión, categoría y coche. No asumir que cero o ausencia equivale a un valor válido.

## Prueba conjunta con NarradorLMU 0.15

NarradorLMU es opcional, se distribuye por separado y no controla LMU. El puente de lectura está disponible en la interfaz ImGui real (no DEMO ni modo autónomo de consola).

1. Iniciar LMU en una sesión válida y PythonLMU con `start.bat`. Esperar a que reciba datos recientes y confirme el directo.
2. Cerrar cualquier instancia previa del narrador. En la carpeta de NarradorLMU 0.15 ejecutar `start_bridge.bat`, no `start_live.bat`. El puerto predeterminado del puente es 8081. Si se ha personalizado, usar `python narrador.py --bridge --bridge-port PUERTO` con el valor configurado en PythonLMU.
3. Conservar la fuente de navegador OBS `http://127.0.0.1:8765/overlay` y los ajustes de NarradorLMU. El puerto 8765 es el del narrador; 8081 es el de PythonLMU. El puente no consulta LMU directamente.
4. Comprobar nombres de pilotos, posiciones de categoría y VE. La noticia puede tratar de un coche distinto del enfocado por la cámara.
5. Durante una repetición confirmada, el banner indica REPETICIÓN; si se conoce el protagonista registrado, muestra su nombre. Durante las transiciones puede aparecer ESPERANDO DATOS. Al regresar al directo se reconstruyen los historiales deportivos. El muestreo local de NarradorLMU puede omitir repeticiones muy breves. No se afirma que el vídeo esté confirmado ni se atribuyen otros participantes a partir de slots actuales.
6. Cerrar NarradorLMU y comprobar que el realizador continúa. Reiniciarlo en modo puente. No ejecutar dos narradores simultáneamente.
7. Si se usa solo NarradorLMU, cerrar el modo puente y ejecutar `start_live.bat`. Este modo aún no reconoce repeticiones por sí mismo.

Si aparecen interrupciones, anotar si desaparece la clasificación, VE o la noticia; y si coinciden con repeticiones o cambios de sesión. El puente es exclusivamente local, de solo lectura y sin nuevos plugins. No se requiere activar aprendizaje para esta prueba.

## Prioridades heredadas de beta.4

- Auto Session: comprobar que al cambiar de piloto la cámara responde al interés deportivo y no introduce cortes innecesarios. No se exige cambiar de cámara en cada enfoque.
- Tras una repetición, comprobar que el directo recupera un coche en pista cuando existen candidatos disponibles, incluso si el protagonista entra en boxes.
- El observador integrado guarda automáticamente `logs/camera_observed_*.jsonl`. No hace falta ejecutar el BAT de captura externo ni consultar manualmente la API.
- Comparar fluidez y rendimiento de LMU/OBS con la versión anterior. Si hay degradación, conservar el registro y volver a beta.5. El observador solo consulta; todavía no controla variantes de cámara.
- No es necesario activar aprendizaje para probar estas correcciones. Los registros de cámaras son independientes de la recopilación de entrenamiento.

## Diagnóstico al terminar

Cerrar normalmente PythonLMU. Desde la carpeta del programa, ejecutar:

```bat
.venv\Scripts\python.exe scripts\analyze_adaptive_reports.py > reports\summary.json
```

Si no existe la carpeta reports, crearla primero. Conservar `reports/adaptive/`, `reports/editorial/`, `reports/summary.json` y, ante fallos, el log relevante de `logs/`. Revisar los logs antes de compartirlos (pueden contener nombres de pilotos). Los informes agregados no incluyen nombres ni telemetría cruda.

Para analizar cámaras (crear reports si no existe):

```bat
.venv\Scripts\python.exe scripts\analyze_camera_observations.py > reports\camera_summary.json
```

Conservar también los nuevos `logs/camera_observed_*.jsonl` y los logs de realización/replay de esa prueba. Los cambios observados son muestras de la API, no confirmación del vídeo ni duración exacta de planos.

Los datos de entrenamiento se guardan aparte en `data/lstm_training/`. No se distribuyen modelos entrenados. La LSTM adaptativa se reinicia por sesión o nuevo segmento; no reutiliza automáticamente pesos históricos. Los informes editoriales y adaptativos tienen identificadores distintos: sus comparaciones son descriptivas por modo.

## Criterios de aceptación

- Arranque, cierre y cambio de sesión sin bloqueo.
- Director convencional y protección de incidentes sin regresiones perceptibles.
- Sin cambios de foco atribuibles al proceso adaptativo.
- Recopilación e informes válidos cuando existan datos suficientes.
- Sin degradación perceptible del juego/OBS. Anotar CPU total, memoria y FPS con y sin aprendizaje si es posible.

La versión ligera (`install.bat --lite` en carpeta limpia) permite probar el director convencional, pero no el aprendizaje PyTorch. El modo autónomo de consola conserva su funcionamiento previo; las nuevas opciones experimentales están en ImGui. Las pruebas automatizadas no sustituyen la validación real.
