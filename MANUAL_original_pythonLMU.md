# LMU Broadcasting · Manual de usuario

**PythonLMU 2.1.0-beta.10 · Windows · Diciembre de 2026**

Para una retransmisión con clasificación, cámaras automáticas y narrador, abre el panel con `start.bat`. Las etiquetas en negrita coinciden con las que verás en el programa, incluidas las que aparecen en inglés.

## Primera retransmisión

1. Cierra la versión anterior. Descomprime el ZIP en una carpeta nueva y conserva una copia del perfil de usuario. Dos versiones abiertas a la vez pueden escribir en el mismo perfil.
2. Instala Python 3.12 de 64 bits. Ejecuta `install.bat` en la carpeta nueva. Para una instalación ligera sin PyTorch ni LSTM, usa `install.bat --lite` en una carpeta limpia.
3. En Le Mans Ultimate, entra en la sesión y pulsa **OBSERVAR**. Ejecuta `start.bat` y pulsa **Continuar al programa** en la bienvenida.
4. Comprueba en **Clasificacion** que aparecen los coches. Abre **Autopilotos**. Si estás en un modo manual, pulsa **Usar Auto Session**. Pulsa **Activar director automático** si está detenido. Comprueba los indicadores de pilotos y cámaras.
5. En **Overlay**, comprueba que NarradorLMU figura como **Activo**. Configura las fuentes de OBS y haz una prueba de voz antes de emitir.

Para ensayar la interfaz con datos simulados, usa `start_mock.bat`. En DEMO el narrador integrado no arranca. El modo de consola de `start_autonomous.bat` tiene su [propia guía](README_AUTONOMOUS.md) y tampoco incluye el panel del narrador.

## Clasificación y selección de pilotos

Las pestañas **All Classes**, **Hypercar**, **LMP2**, **LMP3**, **LMGT3** y **GTE** filtran la tabla. **LMP2** incluye LMP2_ELMS. Para volver a ver a todos los participantes, selecciona **All Classes**.

| Columna | Lectura o acción |
| --- | --- |
| **Pos**, **Cls**, **#** | Puesto, categoría y dorsal. |
| **T** | Pulsa la celda para marcar o desmarcar un favorito. El asterisco identifica al favorito. |
| **A** | Pulsa para anclar un coche. Vuelve a pulsar para soltarlo. |
| **Driver**, **Car** | Pulsa el nombre del piloto para enfocarlo. La marca `[PIT]` señala que está en boxes. |
| **Best**, **Last** | Mejor vuelta y última vuelta. |
| **Gap**, **Int** | Diferencia con el líder y con el anterior. En sesiones cronometradas se comparan las mejores vueltas válidas dentro de la categoría. |
| **Laps**, **Pts**, **Spd** | Vueltas, número de paradas en boxes y velocidad. |
| **Tyre** | Pulsa el compuesto para abrir o cerrar el detalle de neumáticos. |
| **VE** | Porcentaje de energía virtual. El guion indica que falta ese dato. |

En **Candidatos** puedes elegir otro piloto. Con el director automático activo, al pulsar un nombre, avanzar o retroceder de piloto o usar **Next best**, verás el coche elegido. La selección automática de pilotos y cámaras continúa con su ritmo habitual. Para mantener un coche en pantalla, usa **A**.

En **En vivo**, la bandera **CHECKERED** aparece en las fases 8 y 11 de LMU o al alcanzar el 100 % de la sesión, aunque no coincidan ambas señales.

## Dirección y cámaras

**Activar director automático** solicita la selección automática de pilotos y cámaras. Si solo está activo uno de los dos controles, activa el que falta. **Detener director automático** detiene ambos. Durante una repetición, espera a que vuelva el directo para cambiar el director.

En **Autopilotos → Configuración avanzada** puedes controlar por separado **Driver Autopilot** y **Camera Autopilot**, ajustar los intervalos y elegir el **Modo de realización**.

| Modo | Cuándo usarlo |
| --- | --- |
| **Auto Session** | Adapta la selección a entrenamientos, clasificación o carrera. Consulta la estrategia activa en el panel. |
| **Balanced** | Equilibrio entre actividad y estabilidad del enfoque. |
| **Leader Only** | Seguimiento del líder. |
| **Max Action** | Mayor prioridad a la acción en pista. |
| **Whole Grid** | Cobertura de la parrilla completa. |
| **Custom** | Ajustes propios en **Pesos personalizados**. |

En **Camaras**, pulsa **Capó**, **Parachoques**, **Persecución** o **Seguimiento lateral**. Con el director automático activo, el cambio de vista es puntual. **Auto** sigue marcado y ambos automatismos siguen activos. Con el director desactivado, la selección manual se mantiene hasta que marques **Auto** o actives el director. Si el piloto de cámara ya estaba apagado, actívalo en **Configuración avanzada**. Si LMU rechaza el cambio, se conserva la selección anterior. **Panel de Control** y **Vista Overlays** abren las páginas de LMU.

En **Feedback**, **GOOD** y **BAD** registran tu valoración. **Next best** pide el siguiente candidato y **Reset ML** reinicia el aprendizaje. En **Auto Session**, la selección de pilotos prescinde de **ML Learning**, **Random focus** y **LSTM**. Puedes mantener desactivadas las opciones de **Recopilación y aprendizaje experimental** durante la emisión. **Aprendizaje adaptativo (observación)** evalúa las decisiones sin controlar la realización.

## Repeticiones e incidentes

En **Replay**, **Auto Replay** controla las repeticiones automáticas. Al desactivarlo se vacía la cola. **Autofocus accidentes** controla el enfoque de accidentes. Las casillas **LEVE**, **MEDIO**, **FUERTE** y **MUY FUERTE** permiten elegir severidades. La disponibilidad de vídeo y la validez del piloto condicionan cada repetición.

- **Repetición manual**. En **Manual Replay**, elige cuánto retroceder en **Go back (s)**, entre 1 y 60 segundos. **Driver ID (optional)** usa el identificador del piloto, que puede diferir del dorsal. Pulsa **Trigger Replay**.
- **Incidente concreto**. En **Incidentes**, localiza el suceso y usa **REPLAY** cuando esté disponible. **Clear incidents** limpia la lista.
- **Repetir o interrumpir**. **Repeat** aparece cuando hay una repetición manual disponible. **Abort** solicita terminar la repetición actual. **Vaciar cola** descarta los eventos pendientes y deja continuar el que se está reproduciendo.

En **Settings**, **Cooldown (s)** ajusta la pausa entre repeticiones y **Delay (s)** la espera previa. **Duration (s)** y **Offset (s)** fijan la duración y la antelación. Con **Adaptive automatic replay timing**, el programa adapta los tiempos automáticos y conserva los valores fijos para el uso manual. **Max Queue** limita la cola y **Max Replay Depth (min)** limita la antigüedad de los eventos.

## OBS y NarradorLMU

En OBS, añade una fuente de **Navegador** por cada elemento que quieras emitir. Estas direcciones corresponden a OBS y PythonLMU en el mismo equipo, con los puertos predeterminados.

| Elemento | Dirección |
| --- | --- |
| Clasificación | `http://127.0.0.1:8081/standings.html` |
| Cartel del narrador | `http://127.0.0.1:8765/overlay` |
| Configuración del narrador, para abrir en el navegador | `http://127.0.0.1:8765/` |

La clasificación muestra **HYPER** para Hypercar y Hypercar ELMS. El intervalo del líder general aparece en dorado y en negrita.

La clasificación consulta el estado de la emisión cada segundo. **LIVE** indica directo confirmado y **REPLAY** identifica una repetición confirmada, incluida una iniciada desde el simulador. **EN ESPERA** aparece en las transiciones o cuando faltan datos recientes. **SIN CONEXIÓN** indica que falla una de las consultas al servidor del overlay. **DEMO** identifica los datos simulados. La etiqueta describe la emisión y la tabla muestra los últimos datos recibidos.

1. Abre **Overlay** y pulsa **Activar narrador** si hace falta. **Copiar URL de OBS** copia la dirección del cartel. Con el narrador activo, pulsa **Abrir configuración del narrador** para ajustar su presentación.
2. Abre **Configuración de voz (experimental)**. Selecciona **Solo texto** y pulsa **Detectar voces instaladas**. Elige la voz, ajusta volumen y velocidad y pulsa **Escuchar voz de prueba**. Puedes interrumpirla con **Detener prueba**.
3. Elige **Texto y voz**, **Solo texto** o **Solo voz**. Para emitir la voz, comprueba el dispositivo de audio de Windows en el mezclador de OBS. La fuente de navegador del cartel no transporta esa voz.
4. Para revisar una emisión, pulsa **Abrir registros del narrador**. Guarda el JSON y los dos historiales JSONL junto con la hora del suceso. Pueden incluir nombres de pilotos.

En carrera, el narrador espera a confirmar una lucha o un acercamiento antes de anunciarlo. Tras una repetición verificada de hasta dos minutos en la misma sesión, puede conservar posiciones de referencia y paradas ya confirmadas. Vuelve a medir el ritmo al regresar al directo. Consulta la [guía del narrador](docs/EMBEDDED_NARRATOR.md) para más detalles.

## Menús y solución de problemas

En **Archivo** encontrarás **Abrir panel de control LMU**, **Abrir Overlay Display** y **Salir**. En **Ayuda** puedes volver a leer **Manifiesto del proyecto** o consultar **Acerca de LMU Broadcasting**. Usa los controles del panel para gestionar el director y las fuentes de OBS para mostrar u ocultar los elementos de la emisión.

| Síntoma | Qué comprobar |
| --- | --- |
| La ventana no arranca | Ejecuta `start.bat --check` y revisa `logs/startup_imgui.log`. |
| El director espera datos | Pulsa **OBSERVAR** en LMU. Comprueba que la clasificación se actualiza. La conexión predeterminada es `http://localhost:6397`. Si la has cambiado, revisa la variable `LMU_API_URL`. |
| OBS conserva la presentación anterior | Actualiza la caché de la fuente de navegador y verifica que apunta al puerto y la ruta correctos. |
| El narrador indica un error de puerto | Cierra cualquier narrador independiente que ocupe el puerto 8765. Pulsa **Restablecer narrador** y después **Activar narrador**. |
| No se oye la voz | Prueba una voz instalada en **Solo texto**, vuelve a **Texto y voz** y revisa la captura de audio en OBS. |
| No encuentras los datos del narrador | Usa **Abrir registros del narrador**. El perfil habitual está en `%LOCALAPPDATA%\PythonLMU` y Windows puede redirigirlo. |

Para salir, usa **Archivo → Salir**. Consulta el [plan de pruebas de la beta](BETA_TEST.md) si vas a comparar una sesión con la versión anterior.
