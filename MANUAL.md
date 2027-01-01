# RISAN LMU Director: manual

RISAN LMU Director es la versión Risan Apps de **pythonLMU 2.1.0 beta 10**, un programa de retransmisión automática para Le Mans Ultimate. **Créditos:** todo el programa de base (director, cámaras, repeticiones y narrador) es obra de **sentry391**, autor de pythonLMU, y de las comunidades Ñ4D2, Geriatric Ñ, Kalendas e IBER. Versión Risan Apps de **Oscar Risan**, con su permiso. Puedes leer su manifiesto en *Ayuda > Manifiesto del proyecto*. El manual del autor original se conserva en `MANUAL_original_pythonLMU.md`, aunque algunas partes de ese manual ya no se corresponden con el programa.

---

## 1. Instalación

1. Descomprime el ZIP: clic derecho > **Extraer todo**.
2. Haz doble clic en **`INSTALAR_RISAN.bat`**. Si Windows pregunta, pulsa **Ejecutar** (o "Más información" > "Ejecutar de todas formas").
3. Espera. No pregunta nada y lo hace todo solo:
   - Copia el programa a su carpeta (`%LOCALAPPDATA%\Risan Apps\RISAN LMU Director`), así que da igual dónde descomprimieras el ZIP. Después puedes borrar la descarga.
   - Si no tienes Python 3.12, lo descarga de python.org y lo instala solo para tu usuario, sin permisos de administrador.
   - Instala lo que necesita el programa y la voz natural del narrador (español e inglés).
   - Crea el icono **RISAN LMU Director** en el escritorio y en el menú Inicio (carpeta *Risan Apps*).
   - Al terminar, abre el programa.
4. Desde entonces, abre Le Mans Ultimate y usa el icono del escritorio. El programa se conecta solo al juego.

**Para actualizar:** descomprime la versión nueva y vuelve a hacer doble clic en `INSTALAR_RISAN.bat`. Tu campeonato, los resúmenes y la clave del Stream Deck se conservan.

**Para desinstalar:** menú Inicio > Risan Apps > *Desinstalar RISAN LMU Director*.

Si el programa no arranca, sale un aviso y se abre el informe (`logs/startup_imgui.log`). Si falla la instalación, se abre `instalacion.log`. Mándale el que sea a Claude.

---

## 2. La ventana principal

Arriba está el menú: **Archivo**, **Modo**, **Ver** y **Ayuda**. Abajo hay una barra de estado con:

- **RISAN APPS**
- **[REST] [WS] [SHM]**: las conexiones con el juego. Verde significa conectado y rojo, sin conexión.
- **EN DIRECTO** o **REPETICIÓN**
- La cámara activa y el piloto que sale en pantalla.

Los paneles se pueden mover, juntar en pestañas o separar. El programa recuerda dónde los dejas.

| Panel | Para qué sirve |
|---|---|
| **En vivo** | Circuito, sesión, tiempo restante, bandera, clima y el coche en pantalla. Los botones **Prev / Next** cambian de piloto. |
| **Candidatos** | Los 5 pilotos más interesantes según el director. Haz clic en uno para enfocarlo. |
| **Clasificación** | Pestañas por clase. Clic en el nombre: enfocar ese coche. Botón de la columna **T**: marcar favorito (`*` amarillo; el director lo prefiere). Botón **A**: anclar el coche. |
| **Registro** | Últimos mensajes del programa. |
| **Autopilotos** | **Activar/Detener director automático** (elige piloto y cámara). En *Configuración avanzada* tienes el piloto y la cámara por separado, el modo de realización, los intervalos, las clases y los favoritos. |
| **Cámaras** | **Auto** y cámaras fijas (Capó, Parachoques, Persecución, Seguimiento lateral). Con el director activado, elegir una cámara fija o un coche a mano es un vistazo puntual: el director sigue eligiendo coches y cámaras a su ritmo. Con el director parado, la cámara elegida se queda hasta que pulses **Auto**. Para mantener un coche en pantalla, usa **A** (fijar coche). |
| **Overlay** | Opacidad y posición del overlay de estado. **NarradorLMU**: activar o desactivar y *Configuración de voz*. |
| **Feedback** | GOOD / BAD para enseñar al aprendizaje, *Next best* y *Reset ML*. |
| **Replay** | Repeticiones automáticas de accidentes por gravedad, ajustes de duración y retroceso, cola de repeticiones y repetición manual (*Trigger Replay*, *Repeat*, *Abort*). |
| **Incidentes** | Lista de trompos, golpes y salidas de pista, con un botón **REPLAY** en cada fila. |
| **Risan** | Modo mi coche, resumen, final de carrera (podio), campeonato, escenas de OBS y Twitch (ver más abajo). |
| **Stream Deck** | Direcciones para copiar en cada botón del Stream Deck. |

**Modos de realización:** Auto Session (recomendado, se adapta a la sesión), Balanced, Leader Only, Max Action, Whole Grid y Custom (con pesos a tu gusto).

---

## 3. Modo sencillo

Actívalo en **Modo > Modo sencillo** o con el botón del Stream Deck. Ocupa toda la ventana con botones grandes:

- **Director automático**
- **Piloto:** anterior, mejor piloto ahora, siguiente y **Mi coche**.
- **Cámara:** con el director activado, cada cámara es un vistazo puntual y el director sigue solo. Con el director parado, la cámara elegida se queda (se ve en rojo) hasta que pulses **Automática**.
- **Repeticiones:** último incidente, últimos 15 s, últimos 30 s y volver al directo.
- **Narrador**

**Modo completo** (arriba a la derecha) vuelve a los paneles. El programa recuerda el modo en el que lo dejaste.

---

## 4. Modo mi coche

Panel **Risan > Modo mi coche** (o el botón del modo sencillo o del Stream Deck).

El director da prioridad a **tu coche** y a los rivales de tu clase que vayan a menos de **2,5 s** delante o detrás, siempre que estén en tu misma vuelta. No impide que enseñe otras luchas cuando son mucho más interesantes. Tu coche se detecta solo cuando estás en pista.

---

## 5. Final de carrera: podio, resumen y campeonato

Cuando termina la carrera (la sesión acaba, o pasan 3 minutos desde que el líder cruzó la meta), el programa hace estas cosas, una sola vez por carrera:

1. Muestra el overlay de **podio** y, si la has elegido, cambia OBS a la **escena del podio**.
2. Guarda el **resumen** de la carrera.
3. Si el campeonato está activado, **suma la carrera** al campeonato.
4. Si había una **predicción de Twitch** abierta, la resuelve con el ganador.

Para enseñar u ocultar el podio en cualquier momento, usa el botón **Mostrar podio** del panel Risan o la acción `podio` del Stream Deck o del móvil.

### Campeonato

En el panel **Risan > Campeonato**:

- **Sumar cada carrera al campeonato:** actívalo para que cada carrera que termine se sume sola.
- **Nombre:** escríbelo y pulsa Enter (sale en el overlay).
- **Sumar esta carrera ahora:** suma a mano la clasificación actual.
- **Quitar la última:** deshace la última carrera sumada.
- **Empezar de cero:** pide pulsar dos veces, para no borrarlo sin querer.

**Puntos:** 25-18-15-12-10-8-6-4-2-1 por clase, más 1 punto por la vuelta rápida si ese piloto puntúa. El campeonato se guarda en `config/campeonato.json`.

### Resumen de carrera

Al terminar cada carrera, el programa guarda un resumen en `reports/resumenes/`. También puedes crearlo cuando quieras desde **Archivo > Generar resumen de carrera** o desde el panel Risan.

El resumen incluye:

- El podio de cada clase.
- La vuelta rápida de cada clase.
- Los momentos clave: cambios de líder e incidentes fuertes.
- Un recuento de cambios de líder, paradas e incidentes.

Está pensado para pegarlo en la descripción de YouTube. Los tiempos de los momentos clave son **tiempo de carrera**, no del vídeo, así que si el directo empezó antes que la carrera tendrás que ajustarlos.

---

## 6. Escenas de OBS

1. En OBS, ve a **Herramientas > Ajustes del servidor WebSocket**, marca *Habilitar servidor* y copia la contraseña.
2. En el panel **Risan > Escenas de OBS**, abre *Conexión con OBS* y pon la IP (`127.0.0.1` si OBS está en el mismo PC), el puerto (4455) y la contraseña. Marca **Conectar con OBS**. Si otras apps tuyas ya cambian las escenas, desmarca **Cambiar de escena solo**.
   - **Si OBS está en el PC de streaming:** pon la IP de ese PC y marca **OBS, Stream Deck o móvil en otro equipo de casa**. Cuando Windows pregunte por el cortafuegos, acepta en **red privada**.
3. Pulsa **Actualizar lista de escenas** y elige la **escena del directo**, la **escena de repetición** y, si quieres, la **escena del podio** (se pone sola al terminar la carrera).
4. Comprueba que funciona con **Probar repetición** y **Probar directo**.

Cuando empieza una repetición, OBS cambia a la escena de repetición, y cuando termina vuelve al directo.

### Todos los overlays con un botón

Pulsa **Añadir todos los overlays a OBS** (panel Risan > Escenas de OBS). El programa:

- Crea en OBS la escena **Risan Apps - Overlays** con todos los overlays ya colocados y del tamaño de tu lienzo.
- La mete dentro de tus escenas de directo, repetición y podio.
- Deja visibles los que se esconden solos cuando no hacen falta. Mapa, energía, diferencia, campeonato, meteorología y narrador quedan ocultos: enciéndelos con el ojo de OBS si los quieres.
- Pone él mismo la dirección correcta, también si OBS está en otro PC.

Puedes pulsarlo otra vez cuando quieras: actualiza las direcciones sin duplicar nada y sin mover lo que hayas recolocado tú. La contraseña se guarda en el perfil de usuario del programa, en este PC.

---

## 7. Overlays para OBS

Lo más fácil es el botón **Añadir todos los overlays a OBS** (sección 6). Si prefieres hacerlo a mano, añádelos como **Fuente de navegador**. Con el programa abierto tienes la lista en `http://127.0.0.1:8081/`.

| Overlay | Dirección | Notas |
|---|---|---|
| Clasificación | `/standings.html` | Cambia a **REPETICIÓN** durante las repeticiones. |
| Coche enfocado | `/focused.html` | |
| Banner inferior | `/banner.html` | Último incidente o líder. |
| **Duelo** | `/duelo.html` | Aparece solo si hay lucha a menos de 3 s. Con `?max=5` cambias ese límite. |
| **Vuelta rápida** | `/vuelta_rapida.html` | Aviso morado de 8 s cuando cae la mejor vuelta de una clase. |
| **Boxes** | `/boxes.html` | Coches en el pit lane y el tiempo que llevan, y quién sale de boxes. |
| **Mapa del circuito** | `/mapa.html` | Los coches en directo; el enfocado lleva borde dorado y el tuyo, rojo. El trazado se dibuja solo durante la primera vuelta (hasta entonces sale un esquema). Si sale girado o al revés: `?giro=90` o `?espejo=1`. |
| **Energía** | `/energia.html?clase=Hypercar` | Energía virtual (VE) de cada coche. Arriba sale quien tendrá que parar antes, con las vueltas que le quedan al ritmo de consumo de las últimas vueltas. |
| **Diferencia** | `/diferencia.html` | Gráfica de los últimos 4 minutos de la lucha del coche enfocado: si recorta, se aleja o está estable, en segundos por vuelta. |
| **Lluvia** | `/lluvia.html` | Aviso de 15 s cuando empieza a llover, cambia la intensidad o deja de llover. `?siempre=1` lo deja fijo. |
| **Parrilla** | `/parrilla.html` | Orden de salida por clases, solo antes de la salida (reconocimiento, formación, salida). |
| **Podio** | `/podio.html` | Los 3 primeros de cada clase y la vuelta rápida, al terminar la carrera. |
| **Campeonato** | `/campeonato.html` | Clasificación general. Con `?clase=Hypercar` muestra una sola clase y con `?max=10` limita las filas. |
| **El chat elige** | `/votacion.html` | Votación del chat en directo y coche elegido. |
| Meteorología y estrategia | `http://127.0.0.1:8765/weather` | Franja de 720 × 100 con previsión y neumáticos. Activa el narrador y muestra **Risan - Meteorologia** en OBS. |
| Narrador | `http://127.0.0.1:8765/overlay` | Texto del narrador. En el OBS del PC de streaming usa la IP del PC del juego (`http://IP:8765/overlay`) con la casilla *otro equipo de casa* marcada. |

Todas las direcciones empiezan por `http://127.0.0.1:8081` salvo la del narrador. Los overlays de duelo, vuelta rápida y boxes se ocultan solos durante las repeticiones. El tiempo en boxes cuenta desde que el coche entra al pit lane hasta que sale.

Si actualizas el programa, en OBS haz clic derecho sobre cada fuente y pulsa **Actualizar caché**.

---

## 8. Narrador y voz

La voz da prioridad a los incidentes y a los cambios de posición. Las entradas y salidas de boxes de los tres primeros de cada clase se anuncian al mantener la cámara sobre el protagonista. El panel secundario y el overlay de boxes permiten seguir al resto.

El narrador distingue la lluvia observada de la probabilidad prevista para cada tramo de sesión. Puede avisar cuando faltan 15 y 5 minutos para una referencia con al menos un 50 % de probabilidad. El tiempo es aproximado. Si LMU no facilita una previsión válida, solo se usan las condiciones observadas.

En carrera, si la autonomía estimada del coche en pantalla coincide con ese tramo, el narrador puede mencionar ambas cosas en la misma frase. Así se puede valorar un cambio a neumáticos de lluvia aprovechando la parada. Solo habla de parada obligatoria cuando LMU la confirma. Los comentarios de estrategia meteorológica están disponibles en español.

**Idioma:** en *Configuración de voz > Idioma*, elige **English** para que el narrador escriba y hable en inglés. Para la voz en inglés, deja la voz en "Automática" (usa la voz neural inglesa si está instalada) o elige una voz inglesa de la lista.


En el panel **Overlay > NarradorLMU > Configuración de voz**:

- **Modo:** Solo texto, Solo voz o Texto y voz.
- **Voz:** "Automática" usa la voz neural si está instalada. Las voces locales de Piper se identifican con el prefijo **Piper**. También puedes elegir una voz de Windows.
- Para capturar el sonido en el mismo PC, selecciona **Audio de aplicación**. Para enviarlo a otro PC, selecciona **Navegador OBS** y utiliza la fuente **Risan - Voz del narrador**. Evita capturar las dos salidas a la vez.
- Ajustes de volumen y velocidad, y una voz de prueba (con el modo en *Solo texto*).

Para instalar la voz neural más tarde, ejecuta `instalar_voz_neural.bat`. Si la voz neural falla, el narrador usa la voz de Windows.

---

## 9. Stream Deck

1. En el panel **Stream Deck**, pulsa **Copiar** en la acción que quieras.
2. En el software del Stream Deck, arrastra **Sistema > Sitio web** a un botón, pega la dirección y marca **GET request in background** (petición GET en segundo plano).
3. Para el icono, usa la imagen de la carpeta `stream_deck_iconos` que tenga el mismo nombre que la acción.

| Acción | Qué hace |
|---|---|
| modo-piloto | **Modo piloto** ON/OFF: para tus relevos en una resistencia (ver abajo) |
| director | Director automático ON/OFF |
| siguiente / anterior / mejor-piloto | Cambiar de piloto. *mejor-piloto* es el más interesante ahora mismo entre todas las clases |
| mejor-de-clase | El más interesante de la clase del coche que está en pantalla |
| mejor-hypercar / mejor-lmp2 / mejor-lmp3 / mejor-gt3 / mejor-gte / mejor-innovative | El más interesante de esa clase (*innovative* = Innovative Car) |
| camara-auto / camara-capo / camara-parachoques / camara-persecucion / camara-lateral | Cámaras |
| repetir-incidente / repeticion-15s / repeticion-30s / repetir-otra-vez / volver-directo | Repeticiones |
| narrador | Narrador ON/OFF |
| mi-coche | Modo mi coche ON/OFF |
| resumen | Generar el resumen de carrera |
| obs-directo / obs-repeticion | Poner a mano la escena de OBS |
| podio | Mostrar u ocultar el podio (y escena del podio en OBS) |
| chat-elige | El chat elige ON/OFF |
| prediccion | Lanzar ahora la predicción de Twitch |
| modo-sencillo | Modo sencillo ON/OFF |

**Stream Deck en otro PC (el de streaming):** en el panel Stream Deck, marca **OBS, Stream Deck o móvil en otro equipo de casa**. Windows puede preguntar por el cortafuegos: acepta solo en **red privada**. Después, en las direcciones, cambia `127.0.0.1` por la IP que pone debajo de la casilla.

**Modo piloto (cuando te toca conducir):** al pulsarlo, el programa no manda **nada** a LMU: ni cámaras, ni cambio de coche, ni repeticiones. Además se ocultan todos los overlays con un fundido y el narrador se calla y desaparece. Si había una repetición en marcha, vuelve al directo. Al pulsarlo otra vez, todo vuelve como estaba (director, repeticiones automáticas, el chat elige, overlays y narrador). Si el programa se cierra o se reinicia mientras conduces, sigue en modo piloto hasta que lo desactives.

**La clave:** cada dirección lleva `?k=` y una clave que está en `config/stream_deck_clave.txt`. Sirve para que nadie más pueda mandar órdenes al programa. Si la borras, se crea una nueva y tienes que volver a copiar las direcciones.

---

## 10. Twitch

### El chat elige coche

1. En el panel **Risan > Twitch**, escribe tu canal (`oscarrisan`) y pulsa Enter. El chat se lee como invitado, sin iniciar sesión.
2. Marca **El chat elige coche**. Con **Solo suscriptores** marcado (viene así por defecto) solo cuentan los votos de tus suscriptores; los tuyos también cuentan.
3. Los espectadores escriben `!sigue 50` (o `!follow 50`) con el dorsal del coche.

Cómo funciona la votación:

- El primer voto abre una votación de **40 s**. Cada persona tiene un voto, y si vuelve a votar cuenta el último.
- El coche ganador se queda **anclado 60 s** en pantalla. Después, el director vuelve a elegir solo. Si mientras tanto has anclado tú otro coche, no se toca tu ancla.
- Hay **30 s** de pausa antes de la siguiente votación.
- Las votaciones se ven en el overlay `/votacion.html`.

### Predicciones automáticas

Requisitos: ser **afiliado o partner** de Twitch y crear una vez una aplicación propia, gratuita.

1. Entra en <https://dev.twitch.tv/console/apps>, inicia sesión y pulsa **Register Your Application**.
2. Rellena **Name** (por ejemplo, *Risan LMU*), **OAuth Redirect URLs** = `http://localhost`, **Category** = *Other* y **Client Type** = **Public**. Pulsa *Create*.
3. Copia el **Client ID**. En el panel **Risan > Twitch > Predicciones automáticas**, pégalo en *Client ID* y pulsa Enter.
4. Pulsa **Iniciar sesión en Twitch**. Saldrá un código: pulsa **Abrir twitch.tv para aprobar** y acepta. No escribes tu contraseña en el programa.
5. Marca **Crear una predicción al empezar cada carrera** y elige la clase.

Al empezar cada carrera (bandera verde) se crea **"¿Quién gana en Hypercar?"** con los 4 primeros de la clase y "Otro piloto". Los votos se cierran a los 5 minutos. Al terminar la carrera se resuelve sola con el ganador; si nadie lo acertó, se cancela y se devuelven los puntos. También puedes lanzarla a mano con **Lanzar predicción ahora**.

---

## 11. Mando en el móvil

1. En el panel **Stream Deck**, marca **OBS, Stream Deck o móvil en otro equipo de casa**.
2. Pulsa **Copiar** en *Mando en el móvil* y mándate esa dirección al móvil. Es del tipo `http://192.168.x.x:8081/mando.html?k=CLAVE`.
3. Ábrela con el móvil conectado a la **misma wifi** que el PC. Puedes añadirla a la pantalla de inicio.

Tiene los mismos botones que el Stream Deck, ordenados por grupos, y arriba muestra si estás en directo o en repetición.

---

## 12. Opciones de arranque

Normalmente basta con los iconos del escritorio. Estos comandos son para casos especiales:

| Comando | Qué hace |
|---|---|
| `start.bat` | Arranque normal |
| `start.bat --control-lan` | Igual que la casilla *otro equipo de casa* (ya no hace falta) |
| `start.bat --check` | Comprueba la instalación sin abrir la ventana |
| `start_autonomous.bat` | Modo autónomo del autor original, sin ventana |

---

## 13. Problemas frecuentes

| Problema | Qué hacer |
|---|---|
| No hay datos en la clasificación | Comprueba que LMU está en una sesión y que [REST] está en verde. Si estás en el menú, pulsa OBSERVAR. |
| El director no arranca | Mira el panel Autopilotos: espera datos válidos de LMU. Durante una repetición no se puede cambiar. |
| OBS: "sin conexión" | Comprueba que el servidor WebSocket de OBS está habilitado, y revisa el puerto y la contraseña. |
| El botón del Stream Deck no hace nada | Comprueba que está marcada la opción *GET en segundo plano* y que la clave es la actual. Si falla de vez en cuando, usa el plugin gratuito *API Ninja* (BarRaider). |
| No aparece la voz Neural | Ejecuta `instalar_voz_neural.bat` y pulsa *Detectar voces instaladas*. |
| El overlay no cambia tras actualizar | En OBS, clic derecho sobre la fuente y **Actualizar caché**. |
| El mapa sale como un círculo | Es el esquema provisional. El trazado real se dibuja solo durante la primera vuelta con coches en pista. |
| El chat no vota | Comprueba que pone "conectado a #tu_canal" y que está marcado *El chat elige coche*. Usa el dorsal que se ve en la clasificación. |
| Twitch: "sin conexión" o "sesión caducada" | Revisa internet y pulsa *Iniciar sesión en Twitch* otra vez. Si no usas el programa en 30 días, la sesión caduca. |
| El móvil o el PC de streaming no cargan nada | Marca la casilla *otro equipo de casa*, y comprueba que los dos equipos están en la misma red. Acepta el cortafuegos de Windows en red privada. |

## Aviso de versión nueva

Al abrir el programa, mira en GitHub si sentry391 ha publicado una versión nueva de pythonLMU. Si la hay, lo verás en la barra de arriba y en el panel **Risan**, con el último cambio y un botón para verlo en GitHub. No descarga ni instala nada: pásale la versión nueva a Claude para adaptarla con todo lo de Risan Apps. También puedes comprobarlo en **Ayuda > Buscar versión nueva de pythonLMU**.
