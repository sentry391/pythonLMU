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

En **Overlay**, abre **Configuración de voz (experimental)**. Selecciona Solo texto, Solo voz o Texto y voz. Por defecto se usa System.Speech de Windows, sin servicios de nube ni paquetes nuevos. También puedes instalar Piper por separado. En Solo texto puedes seleccionar una voz instalada y pulsar Escuchar voz de prueba. Ajusta volumen y velocidad antes de activar la voz en directo. Si no hay una voz española compatible instalada, selecciona una voz disponible o conserva Solo texto. En Solo voz, el banner vuelve a mostrarse si la reproducción no está confirmada o falla. La reproducción local es la salida inicial. El cartel de OBS en `/overlay` sigue siendo exclusivamente visual.

### Captura directa de PythonLMU en OBS

1. En **Overlay > Configuración de voz (experimental)**, selecciona **Solo texto** para hacer la prueba. En **Salida**, elige **Audio de aplicación**. Si usabas el navegador, el programa conserva esa elección hasta que la cambies.
2. En OBS añade una fuente de **Captura de audio de aplicación** y selecciona la ventana **LMU Broadcasting**. Puede aparecer junto a `python.exe` o `pythonw.exe`. Comprueba el título de la ventana si tienes varias aplicaciones Python abiertas.
3. Pulsa **Escuchar voz de prueba**. Comprueba el medidor de la fuente y haz una grabación breve. Si oyes la voz dos veces, revisa si el audio del escritorio también la está capturando.
4. Activa **Texto y voz** o **Solo voz** para el directo. Conserva el cartel de `/overlay`. Puedes dejar inactiva la fuente de audio de `/audio`.

Tanto Piper como Windows generan la frase en memoria. PythonLMU la reproduce en su propio proceso por el dispositivo predeterminado de Windows. La voz de prueba y el respaldo de Windows utilizan la misma salida que el directo. La reproducción local funciona con OBS cerrado. Si la captura de la aplicación falla, puedes elegir **Navegador OBS**.

### Salida por navegador en OBS

1. Activa el narrador en **Overlay**. En **Configuración de voz (experimental)** selecciona **Solo texto**, elige **Navegador OBS** en **Salida** y pulsa **Copiar URL de audio**.
2. En la escena de OBS añade una fuente de **Navegador** llamada **Voz del narrador**. Pega `http://127.0.0.1:8765/audio` y marca **Controlar audio vía OBS**. Es una página transparente. Mantén la fuente activa y conserva la URL del cartel en su fuente habitual.
3. Comprueba que PythonLMU indica **Fuente de audio conectada**. Selecciona la voz, pulsa **Escuchar voz de prueba** y observa el medidor de la fuente en OBS. La confirmación del navegador indica que ha terminado de reproducir la frase. Comprueba también el volumen, el silencio y las pistas de emisión y grabación en OBS.
4. Selecciona **Texto y voz** o **Solo voz** para el directo. Si también quieres oír al narrador, abre **Propiedades de Audio avanzadas** en OBS. En **Monitorización de audio** selecciona **Monitorización activada** (en algunas versiones, **Monitorización y salida**). La opción **Solo monitorización (salida silenciada)** deja la voz fuera de la emisión. Evita capturar el dispositivo de monitorización otra vez por el audio de escritorio. Deselige **Navegador OBS** en **Salida** para recuperar la reproducción local.

La salida se guarda en el perfil y funciona con Piper y las voces de Windows, incluido el respaldo. Al enviar a OBS, PythonLMU suprime su propia reproducción local. Usa **Añadir existente** para compartir una sola fuente entre escenas. Evita abrir la URL de audio en otro navegador, ya que el primer receptor activo conserva la conexión. Si iniciaste OBS antes que el narrador, actualiza la fuente de audio en OBS después de activar el narrador.

La fuente recibe solo la locución actual por el servidor local de PythonLMU. Si se desconecta, se descarta la frase pendiente y el modo **Solo voz** vuelve a mostrar texto al detectar la pérdida. Los diagnósticos de voz incluyen `output` y `obs_connected`. La conexión no indica si OBS ha incluido la voz en la pista de emisión. Verifica una grabación breve antes del directo.

### Voz neuronal opcional con Piper (Windows x64)

1. Abre **Overlay > Configuración de voz (experimental)**, elige **Solo texto** y despliega **Descargar voces de Piper**. Marca uno o varios modelos y pulsa **Descargar selección**. La aplicación prepara [Piper 1.9.2](https://pypi.org/project/piper-tts/1.9.2/) en un entorno separado si hace falta. Se necesita Internet durante la instalación. El tamaño indicado corresponde a los modelos, sin contar el motor.
2. Espera a que termine la comprobación de síntesis. La lista **Voz** se actualiza sin reiniciar y conserva tu elección anterior. Selecciona una voz, pulsa **Escuchar voz de prueba** y prueba **Texto y voz** en DEMO. Comprueba el medidor de la salida elegida en OBS. **Detectar voces instaladas** también actualiza las voces de Windows y las que copies manualmente.
3. Para volver a Windows, selecciona **Windows en español (automático)** u otra voz instalada. Para quitar Piper, cambia primero de voz, cierra PythonLMU y elimina únicamente la carpeta `%LOCALAPPDATA%\PythonLMU\piper`. Esta instalación es compartida por las copias del programa del mismo usuario.

Los cinco [modelos de español de España](https://huggingface.co/rhasspy/piper-voices/tree/main/es/es_ES) ofrecen seis voces. Los archivos se descargan del proveedor bajo demanda y se guardan en `%LOCALAPPDATA%\PythonLMU\piper\voices`. Consulta la ficha de cada modelo y los créditos de los datos de entrenamiento.

| Número | Modelo | Descarga aproximada |
|---|---|---:|
| 1 | [DaveFX](https://huggingface.co/rhasspy/piper-voices/blob/main/es/es_ES/davefx/medium/MODEL_CARD) | 63 MB |
| 2 | [SHARVARD](https://huggingface.co/rhasspy/piper-voices/blob/main/es/es_ES/sharvard/medium/MODEL_CARD), masculina y femenina | 77 MB |
| 3 | [CarlFM](https://huggingface.co/rhasspy/piper-voices/blob/main/es/es_ES/carlfm/x_low/MODEL_CARD) | 28 MB |
| 4 | [MLS 10246](https://huggingface.co/rhasspy/piper-voices/blob/main/es/es_ES/mls_10246/low/MODEL_CARD) | 63 MB |
| 5 | [MLS 9972](https://huggingface.co/rhasspy/piper-voices/blob/main/es/es_ES/mls_9972/low/MODEL_CARD) | 63 MB |

SHARVARD utiliza el [conjunto de grabaciones de la Universidad de Edimburgo](https://datashare.ed.ac.uk/handle/10283/574), con licencia [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). Ambas voces comparten una descarga y se distinguen en la lista de reproducción y en la prueba de síntesis.

También puedes usar `scripts\install_piper.bat`. Escribe los números separados por comas, por ejemplo `1,2`, o pulsa `T` para todas. Intro conserva la opción inicial de DaveFX. Con `LMU_NO_PAUSE` definido, el instalador mantiene el comportamiento automático anterior. Para interrumpir una instalación desde el panel pulsa **Cancelar descarga**. Los modelos ya descargados se conservan.

Si usas Python de Microsoft Store, Windows puede guardar el entorno en la carpeta privada del paquete. El instalador utiliza el Python de la aplicación cuando está disponible y muestra la ruta real de Piper. Si una instalación anterior se interrumpió al crear el entorno, cierra PythonLMU y vuelve a ejecutar el instalador actualizado. Reutiliza el entorno sin borrarlo. No hace falta mover carpetas ni cambiar de distribución de Python.

El modelo se ejecuta en CPU y se reutiliza entre locuciones en directo. La voz de prueba usa su propio proceso y muestra el error si falla. En directo, si Piper falla antes de autorizar la reproducción de una frase todavía vigente, el narrador intenta usar una voz española de Windows. Después de autorizar el audio, evita repetir la frase. Al interrumpir una frase que ya está sonando, Piper conserva el modelo cargado. Si se cancela durante la síntesis o se cambia de voz, el proceso se cierra y la siguiente locución puede tardar más.

### Registro de la sesión

En **Overlay → NarradorLMU**, pulsa **Abrir carpeta de registros**. Comparte únicamente el archivo que indica el panel, con el formato `logs/PythonLMU_AAAAMMDD_HHMMSS_PID.jsonl`. La carpeta está en la raíz del programa o junto al ejecutable empaquetado. El nombre incluye la fecha y hora locales de inicio y el identificador de proceso.

Hay un archivo por ejecución. Cambiar de circuito, entrar en un replay o desactivar y volver a activar el narrador mantiene el mismo archivo. Reiniciar PythonLMU crea otro. Se puede copiar en marcha. Para incluir el final de la prueba, cierra el programa antes de enviarlo. Las ejecuciones largas pueden comprimirse en ZIP. Los archivos antiguos se conservan y se pueden retirar manualmente después de cerrar el programa.

Cada línea es un objeto JSON en UTF-8. `timestamp` es la hora Unix de escritura y `action` identifica el evento. Los incidentes, repeticiones, comprobaciones del foco, telemetría y estadísticas REST conservan sus acciones. El narrador integrado añade `narrator_story` con el plano y la meteorología disponible, y `narrator_voice` con el estado del audio y el último plano registrado. Este plano es una observación aproximada. Los textos y nombres de pilotos pueden figurar en el archivo. No contiene grabaciones de audio. Si el narrador está apagado, siguen registrándose los demás componentes.

Los registros de arranque, las herramientas opcionales y los archivos de aprendizaje siguen separados. El narrador autónomo mantiene su formato anterior.

**Instalación de Piper.** Los informes de instalación siguen en `%LOCALAPPDATA%\PythonLMU\logs` y la consola muestra la ruta real en caso de redirección. El instalador escribe `piper_install.json` con la selección, los modelos comprobados, la fase alcanzada, el resultado y si la ruta se redirigió. También imprime su ubicación real en la consola. Si falla antes de iniciar Python, no se genera este informe. El archivo `piper_check.json` contiene el resultado de la comprobación del último modelo probado, los tiempos de carga y síntesis y la duración del audio en milisegundos. Puedes compartirlo sin incluir los nombres de los pilotos. No mide la reproducción ni el rendimiento durante una carrera. Si la instalación falla antes de la comprobación, el archivo puede faltar o corresponder a una ejecución anterior.

En directo, consulta `last_finished` en las filas `narrator_voice` del registro de sesión. Para Piper se registra el motor utilizado, el modelo, si se cargó en esa petición (`cold_start`), la síntesis (`synthesis_ms`), el tiempo hasta tener el audio listo (`ready_ms`) y su duración (`audio_ms`) cuando estén disponibles. `fallback` indica por qué se intentó el respaldo.

Si el puerto 8765 está ocupado o no se puede iniciar el servicio, el panel
muestra el error. Cierra el servicio que ocupa el puerto y pulsa Restablecer
narrador antes de volver a activarlo. No arranques simultáneamente ambas variantes.

En directo, un cambio de cámara confirmado da paso al nuevo piloto aunque
el tiempo de lectura de la lucha anterior no se haya agotado. Las frases
ya iniciadas pueden terminar. El narrador no mueve la cámara.

## Luchas y regreso al directo

Con la voz activada, el narrador espera al menos tres lecturas de la pareja en carrera y seis segundos de seguimiento. Un acercamiento debe mostrar una reducción sostenida de la distancia. La frase identifica a los dos pilotos y su categoría. Los tiempos visuales se actualizan de forma independiente.

Entre avisos de lucha se dejan al menos 15 segundos. Una pareja ya anunciada debe llevar dos minutos sin aparecer como lucha confirmada en el cartel principal para poder anunciarse de nuevo. Los accidentes y los cambios de posición tienen prioridad.

Una repetición confirmada puede conservar hasta dos minutos los puestos iniciales observados, el número de cambios de líder confirmados y las visitas a boxes registradas. El sistema admite esperas de hasta 12 segundos en la transición. Al volver, comprueba la identidad de la sesión, la categoría, el coche y el piloto. Si cambia la composición de una categoría, se descarta su referencia de posiciones. Las visitas se conservan por piloto y coche.

El progreso compara posiciones observadas. No implica que se haya visto un adelantamiento. Se vuelven a medir el ritmo, el tiempo en cabeza y las diferencias. Los movimientos de entrada y salida de boxes requieren observaciones nuevas.

La Beta 10 es candidata experimental a pruebas reales. Conserva la Beta 9 publicada para volver atrás y no ejecutes ambas simultáneamente. La voz y el aspecto de OBS deben comprobarse en una retransmisión real.


### Cámara y pausas del narrador integrado

El panel principal sigue al coche que LMU identifica de forma inequívoca en
la clasificación. La última orden del director puede preceder a la imagen.
El narrador comprueba el foco en cada lectura de su fuente de datos. El panel
secundario puede mostrar otra noticia, identificada con «Además». Se mantienen
los avisos generales, las incidencias, los cambios de líder y los mejores
tiempos de categoría. Las noticias de otro piloto ajeno a la acción enfocada
llevan un aviso de cambio de contexto. Las repeticiones usan su propia fuente.

En carrera con bandera verde se permiten comentarios breves de ritmo, progreso,
relevos, liderato o diferencias de categoría tras al menos 45 segundos sin voz.
Se necesitan dos lecturas consecutivas con el mismo foco y tiempo en avance.
Los comentarios adicionales del mismo piloto se separan al menos dos minutos.
Entre dos comentarios adicionales de diferencia estable pasan al menos 150
segundos, aunque cambie la cámara. Las noticias deportivas tienen prioridad
y no se fuerza una frase periódica.
El historial del narrador guarda `focus`, `focus_slot` y `scope` para contrastar
la cámara comunicada por LMU con cada noticia.

## Tiempo y paradas por categoría

En **Overlay**, activa el narrador y pulsa **Copiar URL de meteorología** para añadir una fuente de navegador opcional en OBS. Usa `http://127.0.0.1:8765/weather` con un tamaño de **720 × 100** o **1440 × 200**. Es una franja transparente independiente del cartel y de la voz. Se oculta durante las repeticiones, al perder datos y cuando el narrador está apagado.

La franja muestra las lecturas disponibles de precipitación, temperaturas ambiente y del asfalto, humedad media de la trazada y viento. Las flechas señalan cambios recientes de temperatura y humedad. El porcentaje de humedad mide el estado de la trazada. Puede seguir alto cuando cesa la lluvia. El programa utiliza los datos de sesión ya recibidos de LMU. El historial de diagnóstico incorpora el campo `weather` cuando hay mediciones.

El narrador distingue entre ausencia de lluvia, llovizna, lluvia y lluvia fuerte. Para anunciar una transición, exige al menos diez segundos estables en cada nivel y descarta las interrupciones del seguimiento. En pausas puede comentar las diferencias de humedad a lo largo del circuito, cambios de al menos ocho puntos en la humedad o tres grados en el asfalto.

### Previsión de lluvia y estrategia

El narrador integrado consulta en segundo plano la previsión local de LMU en `/rest/sessions/weather` aproximadamente una vez por minuto en directo. No requiere otro complemento ni acceso a Internet. Si la consulta falla, siguen disponibles las mediciones de pista. El análisis y la voz funcionan aunque no añadas la franja a OBS.

Cuando aún no llueve y se conoce la duración, se muestra el próximo punto de previsión con probabilidad de lluvia de al menos el 50 %. LMU da referencias al inicio, al 25 %, 50 %, 75 % y final de la sesión. Los minutos indican el tiempo de sesión estimado hasta esa referencia. La lluvia puede empezar antes, después o no llegar. Sin previsión o sin reloj válido se omite la cuenta atrás.

El narrador busca una pausa cuando quedan 15 minutos o menos y puede actualizar el aviso en los últimos 5 minutos. Deja al menos 4 minutos entre previsiones. La franja destaca al coche enfocado si está en el grupo correspondiente. En otro caso rota por los afectados cada 6 segundos. El signo + indica cuántos más hay en ese grupo.

- **Con gomas de seco** identifica a quienes conviene vigilar si se cumple la previsión. No implica que deban cambiar todavía.
- **Lisos en mojado** requiere 15 segundos con humedad media de la trazada de al menos el 55 %, o del 30 % si la intensidad de lluvia alcanza el 30 %.
- **Gomas de lluvia en seco** requiere 45 segundos con humedad del 3 % o menos, sin lluvia apreciable y sin aviso próximo.
- **Parada obligatoria** solo aparece si LMU confirma `forcedPitStop` en lecturas sucesivas. El narrador no atribuye la causa a la meteorología.

Estos umbrales son criterios editoriales. El paso por boxes se plantea como una opción. Se descartan los coches en boxes, retirados, bajo amarilla o sin una identificación fiable. Para valorar los neumáticos se omiten compuestos desconocidos, intermedios o que discrepan entre ejes. Los diagnósticos incluyen la previsión y hasta tres ejemplos con el total de coches señalados.

Tras el primer minuto se da prioridad a las entradas y salidas de boxes de los tres primeros de cada categoría. La locución requiere confirmar al piloto en pantalla. El panel secundario puede informar de otra parada si hay espacio. Los incidentes conservan la prioridad.

La opción **Piper en español (automático)** busca DaveFX y después otra voz española instalada. Si ninguna está disponible, utiliza Windows. Al actualizar se mantienen las preferencias anteriores.

### Autonomía y previsión en carrera

En español, la previsión puede incluir la autonomía del coche enfocado si lleva gomas de seco. El narrador requiere al menos dos vueltas completas de consumo y tiempos recientes coherentes. Descarta los cálculos interrumpidos por una parada, una repetición, una neutralización o una pérdida de datos.

La comparación se limita a una autonomía de 2,5 a 6,5 vueltas y a una previsión a dos minutos o más. El tiempo de autonomía estimado debe cubrir el plazo de la previsión y excederlo como máximo en una vuelta. Si coincide, se plantea un posible cambio de gomas en la misma parada. El comentario forma parte del aviso habitual de lluvia. La franja muestra la estimación en vueltas junto al dorsal y al nombre.

### Continuidad, neumáticos y ritmo

Tras una repetición confirmada de hasta dos minutos, el narrador recuerda qué consejo de neumáticos ya dio si sigue en la misma sesión y reconoce a los coches afectados. Vuelve a verificar la humedad y los compuestos desde cero. El panel puede recuperar el aviso sin volver a leerlo. Una nueva sesión, un cambio real de condiciones o un grupo completamente distinto permiten otro aviso.

Las salidas de boxes pueden incluir el primer cambio observado en cada categoría a gomas de lluvia o de seco durante el seguimiento continuo. Hace falta ver los compuestos antes y después de la parada. Si dos coches cambian a la vez, se omite el orden.

En una pausa de al menos 24 segundos, el narrador en español puede comparar dos vueltas completas y consecutivas del piloto en pantalla con las de un rival de su categoría que use otro tipo de neumático. Exige que ambos hayan completado las mismas vueltas, con pasos por meta cercanos y una ventaja de al menos tres décimas en cada vuelta para el mismo piloto. Evita las vueltas de entrada y salida, las neutralizaciones y las lecturas incompletas. La comparación describe tiempos observados. El tráfico y el piloto también influyen en las diferencias.

En entrenamientos y clasificación, el segundo parcial se compara con el mismo dato de la vuelta anterior. En carrera, una ventaja de ritmo durante tres vueltas y una reducción confirmada de la distancia permiten estimar si un piloto podría acercarse a menos de un segundo. Las estimaciones dependen de que mantenga ese ritmo.
