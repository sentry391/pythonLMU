# PythonLMU 2.1.0-beta.8 — candidato experimental para pruebas reales en Windows

Candidato experimental distribuido como código fuente. Mantener la Beta 7 publicada y sus datos por separado; no sustituirla hasta comprobar la Beta 8. Auto Session es la estrategia normal y el aprendizaje adaptativo continúa exclusivamente en observación.

## Validación visual prioritaria (beta.8)

- Actualizar la fuente navegador de OBS y verificar la revisión del diseño en la página de configuración.
- Probar a media pantalla y a 1280×720, 1920×1080 y 2560×1440. Comprobar nombres largos, tiempo íntegro, descripción, noticia secundaria, una o varias líneas y ausencia de recortes.
- Comprobar el crecimiento inmediato y la reducción tras cinco segundos de menor altura necesaria. Revisar posición superior e inferior, transparencia y altura máxima.
- Verificar que la noticia de mejora personal omite la repetición del nombre, categoría y tiempo cuando ya están en cabecera, pero la voz conserva los datos y la precisión original.
- El predictor de estrategia multijugador sigue pendiente de validación. No utilizar esta candidata para afirmar que el combustible remoto es fiable. Mantener Beta 7 como referencia y cerrar una versión antes de abrir otra.

## Instalación segura

1. Extraer el ZIP en una carpeta nueva. Conservar la versión anterior y sus ajustes. Antes del primer arranque real, copiar `config/settings.json` de la versión anterior a `config/settings.json` de la candidata si se desea importar sus preferencias. No sobrescribir un perfil personal ya existente.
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
- El botón Vaciar cola elimina las repeticiones pendientes sin abortar la actual ni borrar el historial. La Beta 7 añade un margen de confirmación de entrada de dos segundos, con reintentos limitados y diagnósticos de cancelación.
- Conservar la Beta 6 para volver atrás si fuera necesario. Cerrar una versión antes de abrir otra; ambas pueden utilizar el mismo perfil personal.

## Prueba inicial

- Para una primera comprobación sin aprendizaje, desactivar manualmente la recopilación si estaba solicitada y seleccionar Auto Session si se conservó un modo manual. Verificar el botón único del director, el estado individual de pilotos y cámaras, piloto fijado manualmente, clasificación y overlays. Los controles individuales están en Configuración avanzada.
- Confirmar que no se enfocan coches parados en boxes o garaje; comprobar que no se repiten incidentes ya tratados.
- Abrir **Recopilación y aprendizaje experimental**. Activar **Recopilar datos de sesión**, después **Aprendizaje adaptativo (observación)**.
- Mantener la emisión normal. La red necesita secuencias de aproximadamente 30 segundos y resultados posteriores; las primeras muestras requieren tiempo y coches elegibles.
- Revisar CPU del proceso adaptativo (porcentaje de un núcleo lógico), eventos perdidos y estado. Si se detiene por sobrecarga, dejarlo desactivado y conservar los informes.
- Opcional: **Evaluar autorización híbrida (sin control)**. No es necesario que se desbloquee; los umbrales son deliberadamente conservadores.
- Probar una interrupción por replay, cambio de sesión y cierre normal. Verificar que se recupera el directo y que se guardan informes. Si LMU vuelve al menú, pulsar OBSERVAR manualmente; PythonLMU no simula clics. Comprobar que se reanudan las decisiones al recuperar datos válidos. La disponibilidad de datos no demuestra por sí sola el modo OBSERVAR.
- Si VE o Tyre siguen sin datos, anotar sesión, categoría y coche. No asumir que cero o ausencia equivale a un valor válido.

## Prueba del narrador integrado y voz local (Beta 7)

1. Cerrar cualquier narrador independiente. Abrir PythonLMU y comprobar el narrador en Overlays.
2. Mantener la fuente OBS http://127.0.0.1:8765/overlay. En Configuracion de voz (experimental), seleccionar Solo texto y probar una voz instalada.
3. Activar Texto y voz. Verificar el sonido del dispositivo de audio de Windows en OBS y que el comentario se corresponda con la noticia publicada. La fuente de navegador no transporta el audio del sintetizador.
4. Seleccionar Solo voz. El texto se conserva hasta que se confirme una reproducción satisfactoria; ante un error de voz debe reaparecer. Cambiar varias veces de modo, sin audio solapado.
5. Durante una repetición, comprobar que el comentario anterior no continúe narrando datos del directo. Volver a solicitar una repetición manual y verificar que no se invierte el modo durante la entrada.
6. Pulsar Abrir registros del narrador y conservar narrator_diagnostics.json y los archivos narrator_diagnostics_history_*.jsonl y narrator_voice_history_*.jsonl.

La detección nativa de contactos permanece experimental, desactivada por defecto. No activar un nuevo modelo para probar voz o repeticiones.

## Prioridades heredadas de beta.4

- Auto Session: comprobar que al cambiar de piloto la cámara responde al interés deportivo y no introduce cortes innecesarios. No se exige cambiar de cámara en cada enfoque.
- Tras una repetición, comprobar que el directo recupera un coche en pista cuando existen candidatos disponibles, incluso si el protagonista entra en boxes.
- El observador integrado guarda automáticamente `logs/camera_observed_*.jsonl`. No hace falta ejecutar el BAT de captura externo ni consultar manualmente la API.
- Comparar fluidez y rendimiento de LMU/OBS con la versión anterior. Si hay degradación, conservar el registro y volver a Beta 6. El observador solo consulta; todavía no controla variantes de cámara.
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
