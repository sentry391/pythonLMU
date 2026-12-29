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

En **Overlay**, abre **Configuración de voz (experimental)**. Selecciona Solo texto, Solo voz o Texto y voz. La voz usa System.Speech de Windows, sin servicios de nube ni paquetes nuevos. En Solo texto puedes seleccionar una voz instalada y pulsar Escuchar voz de prueba. Ajusta volumen y velocidad antes de activar la voz en directo. Si no hay una voz española compatible instalada, selecciona una voz disponible o conserva Solo texto. En Solo voz, el banner vuelve a mostrarse si la reproducción no está confirmada o falla. Comprueba en OBS la captura del dispositivo de audio de Windows; la voz no se transmite como audio de la fuente de navegador.

Usa Abrir registros del narrador para localizar el JSON y los historiales rotativos, incluso cuando Windows redirige el perfil de Python. Los registros pueden incluir nombres de pilotos.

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
