# PythonLMU 2.1.0-beta.2 — prueba en Windows

Versión experimental de código fuente, no ejecutable independiente. El director híbrido NO controla LMU. El objetivo es verificar que el director convencional funciona igual con el aprendizaje desactivado o en observación.

## Instalación segura

1. Extraer el ZIP en una carpeta nueva. Conservar la versión anterior y sus ajustes.
2. Instalar Python 3.12 de 64 bits si falta. Ejecutar `install.bat` (perfil completo para probar LSTM).
3. Ejecutar `start.bat --check` y luego `start_mock.bat` para comprobar el arranque.
4. Abrir LMU, entrar en una sesión y ejecutar `start.bat`. No usar DEMO para recoger datos.

## Prueba inicial

- Con la recopilación desactivada, verificar Driver Autopilot, Camera Autopilot, piloto fijado manualmente, clasificación y overlays.
- Confirmar que no se enfocan coches parados en boxes o garaje; comprobar que no se repiten incidentes ya tratados.
- Activar **Recopilar datos de sesión**, después **Aprendizaje adaptativo (observación)**.
- Mantener la emisión normal. La red necesita secuencias de aproximadamente 30 segundos y resultados posteriores; las primeras muestras requieren tiempo y coches elegibles.
- Revisar CPU del proceso adaptativo (porcentaje de un núcleo lógico), eventos perdidos y estado. Si se detiene por sobrecarga, dejarlo desactivado y conservar los informes.
- Opcional: **Evaluar autorización híbrida (sin control)**. No es necesario que se desbloquee; los umbrales son deliberadamente conservadores.
- Probar una interrupción por replay, cambio de sesión y cierre normal. Verificar que se recupera el directo y que se guardan informes.
- Si Fuel, Batería o Tyre siguen sin datos, anotar sesión, categoría y coche. No asumir que cero o ausencia equivale a un valor válido.

## Diagnóstico al terminar

Cerrar normalmente PythonLMU. Desde la carpeta del programa, ejecutar:

```bat
.venv\Scripts\python.exe scripts\analyze_adaptive_reports.py > reports\summary.json
```

Si no existe la carpeta reports, crearla primero. Conservar `reports/adaptive/`, `reports/editorial/`, `reports/summary.json` y, ante fallos, el log relevante de `logs/`. Revisar los logs antes de compartirlos (pueden contener nombres de pilotos). Los informes agregados no incluyen nombres ni telemetría cruda.

Los datos de entrenamiento se guardan aparte en `data/lstm_training/`. No se distribuyen modelos entrenados. La LSTM adaptativa se reinicia por sesión o nuevo segmento; no reutiliza automáticamente pesos históricos. Los informes editoriales y adaptativos tienen identificadores distintos: sus comparaciones son descriptivas por modo.

## Criterios de aceptación

- Arranque, cierre y cambio de sesión sin bloqueo.
- Director convencional y protección de incidentes sin regresiones perceptibles.
- Sin cambios de foco atribuibles al proceso adaptativo.
- Recopilación e informes válidos cuando existan datos suficientes.
- Sin degradación perceptible del juego/OBS. Anotar CPU total, memoria y FPS con y sin aprendizaje si es posible.

La versión ligera (`install.bat --lite` en carpeta limpia) permite probar el director convencional, pero no el aprendizaje PyTorch. El modo autónomo de consola conserva su funcionamiento previo; las nuevas opciones experimentales están en ImGui. Las pruebas automatizadas no sustituyen la validación real.
