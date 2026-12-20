# NarradorLMU integrado (0.18 experimental)

El motor completo de NarradorLMU, incluido el banner HTML, forma parte de
PythonLMU en src/narrador_lmu. No hay que descargar, instalar ni copiar
un segundo programa. No añade dependencias de ejecución.

1. Cierra el NarradorLMU independiente si está abierto (puerto local 8765).
2. Inicia PythonLMU con start.bat.
3. En la pestaña **Overlay**, pulsa **Activar narrador** si está desactivado.
4. Si ya tienes la fuente de navegador en OBS, conserva su dirección. Para
   añadirla en el mismo equipo, pulsa **Copiar URL de OBS** y pega la
   dirección en la fuente de navegador. Si falla la copia, escribe
   `http://127.0.0.1:8765/overlay`. Puedes copiarla con el narrador apagado.
5. Con el narrador activo, pulsa **Abrir configuración del narrador** para
   ajustar el cartel en `http://127.0.0.1:8765/`.

El lanzador start_narrator.bat es opcional: inicia PythonLMU con el narrador
activado. El modo integrado consume el proveedor local de datos en memoria;
no realiza otra consulta a LMU ni al servidor de overlays para obtener datos.
La fuente de OBS es un servidor local independiente dentro del mismo proceso.

La configuración interna se guarda en %LOCALAPPDATA%\PythonLMU\narrator.json.
Los ajustes del narrador independiente no se migran automáticamente.
El modo autónomo de consola todavía no incluye este controlador.

## Voz local experimental

En **Overlay**, abre **Configuración de voz (experimental)**. Selecciona Solo texto, Solo voz o Texto y voz. Por defecto se usa System.Speech de Windows, sin servicios de nube ni paquetes nuevos. También puedes instalar Piper por separado. En Solo texto puedes seleccionar una voz instalada y pulsar Escuchar voz de prueba. Ajusta volumen y velocidad antes de activar la voz en directo. Si no hay una voz española compatible instalada, selecciona una voz disponible o conserva Solo texto. En Solo voz, el banner vuelve a mostrarse si la reproducción no está confirmada o falla. Comprueba en OBS la captura del dispositivo de audio de Windows; la voz no se transmite como audio de la fuente de navegador.

### Voz neuronal opcional con Piper (Windows x64)

1. Ejecuta `scripts\install_piper.bat` en la copia de PythonLMU que quieras probar. Necesita Python 3.12 x64 e Internet durante la instalación. Prepara un entorno separado en `%LOCALAPPDATA%\PythonLMU\piper\venv`, instala [Piper 1.9.2](https://pypi.org/project/piper-tts/1.9.2/) y descarga la voz [es_ES-davefx-medium](https://huggingface.co/rhasspy/piper-voices/tree/main/es/es_ES/davefx/medium). Los paquetes y el modelo se obtienen directamente de sus proveedores. El instalador comprueba dos frases sin reproducir sonido.
2. En **Overlay > Configuración de voz (experimental)**, elige **Solo texto**, pulsa **Detectar voces instaladas**, selecciona **Piper: es_ES-davefx-medium** y pulsa **Escuchar voz de prueba**. Si oyes la locución, prueba **Texto y voz** en DEMO. Comprueba el audio de escritorio en OBS.
3. Para volver a Windows, selecciona **Windows en español (automático)** u otra voz instalada. Para quitar Piper, cambia primero de voz, cierra PythonLMU y elimina únicamente la carpeta `%LOCALAPPDATA%\PythonLMU\piper`. Esta instalación es compartida por las copias del programa del mismo usuario.

Si usas Python de Microsoft Store, Windows puede guardar el entorno en la carpeta privada del paquete. El instalador utiliza el Python de la aplicación cuando está disponible y muestra la ruta real de Piper. Si una instalación anterior se interrumpió al crear el entorno, cierra PythonLMU y vuelve a ejecutar el instalador actualizado. Reutiliza el entorno sin borrarlo. No hace falta mover carpetas ni cambiar de distribución de Python.

El modelo se ejecuta en CPU y se reutiliza entre locuciones en directo. La voz de prueba usa su propio proceso y muestra el error si falla. En directo, si Piper falla antes de autorizar la reproducción de una frase todavía vigente, el narrador intenta usar una voz española de Windows. Después de autorizar el audio, evita repetir la frase. Al cancelar, interrumpir o cambiar la voz, el proceso se cierra. La siguiente locución puede tardar más mientras se vuelve a cargar el modelo.

**Diagnóstico.** El botón **Abrir registros del narrador** abre `%LOCALAPPDATA%\PythonLMU\logs`. El instalador escribe `piper_install.json` con la fase alcanzada, el resultado y si la ruta se redirigió. También imprime su ubicación real en la consola. Si falla antes de iniciar Python, no se genera este informe. El archivo `piper_check.json` contiene el resultado de la comprobación de síntesis del instalador, los tiempos de carga y síntesis y la duración del audio en milisegundos. Puedes compartirlo sin incluir los nombres de los pilotos. No mide la reproducción ni el rendimiento durante una carrera. Si la instalación falla antes de la comprobación, el archivo puede faltar o corresponder a una ejecución anterior.

En directo, consulta `last_finished` en `narrator_voice_history_*.jsonl`. Para Piper se registra el motor utilizado, el modelo, si se cargó en esa petición (`cold_start`), la síntesis (`synthesis_ms`), el tiempo hasta tener el audio listo (`ready_ms`) y su duración (`audio_ms`) cuando estén disponibles. `fallback` indica por qué se intentó el respaldo. Estos historiales sí pueden contener nombres y frases.

Usa Abrir registros del narrador para localizar el JSON y los historiales rotativos, incluso cuando Windows redirige el perfil de Python. Los registros pueden incluir nombres de pilotos.

Si el puerto 8765 está ocupado o no se puede iniciar el servicio, el panel
muestra el error. Cierra el servicio que ocupa el puerto y pulsa Restablecer
narrador antes de volver a activarlo. No arranques simultáneamente ambas variantes.

En la beta 10, al elegir una nueva lucha de carrera, el narrador favorece al piloto enfocado
si participa en un duelo de tendencia y prioridad deportiva comparables y la diferencia no supera en más de
0,30 s a la de la alternativa. La preferencia se aplica tanto al perseguidor como al
piloto que defiende la posición. Se respetan la rotación, el tiempo de lectura y
la prioridad de los incidentes y cambios de posición. El narrador no mueve la cámara.

## Luchas y regreso al directo

Con la voz activada, el narrador espera al menos tres lecturas de la pareja en carrera y seis segundos de seguimiento. Un acercamiento debe mostrar una reducción sostenida de la distancia. La frase identifica a los dos pilotos y su categoría. Los tiempos visuales se actualizan de forma independiente.

Entre avisos de lucha se dejan al menos 15 segundos. Una pareja ya anunciada debe llevar dos minutos sin aparecer como lucha confirmada en el cartel principal para poder anunciarse de nuevo. Los accidentes y los cambios de posición tienen prioridad.

Una repetición confirmada puede conservar hasta dos minutos los puestos iniciales observados, el número de cambios de líder confirmados y las visitas a boxes registradas. El sistema admite esperas de hasta 12 segundos en la transición. Al volver, comprueba la identidad de la sesión, la categoría, el coche y el piloto. Si cambia la composición de una categoría, se descarta su referencia de posiciones. Las visitas se conservan por piloto y coche.

El progreso compara posiciones observadas. No implica que se haya visto un adelantamiento. Se vuelven a medir el ritmo, el tiempo en cabeza y las diferencias. Los movimientos de entrada y salida de boxes requieren observaciones nuevas.

La Beta 10 es candidata experimental a pruebas reales. Conserva la Beta 9 publicada para volver atrás y no ejecutes ambas simultáneamente. La voz y el aspecto de OBS deben comprobarse en una retransmisión real.
