# Changelog

## Registro unificado de la retransmisión

- En la aplicación, un único archivo JSONL por ejecución reúne incidentes, repeticiones, foco, rendimiento, narrador, voz y meteorología. El panel muestra su nombre y permite abrir la carpeta `logs` del programa.

## Pruebas de ritmo y continuidad del narrador

- Se evita repetir consejos de neumáticos tras una repetición breve. El narrador vuelve a comprobar las condiciones y espera a que el coche permanezca en pantalla.
- Se incorporan los primeros cambios observados entre gomas de seco y lluvia, comparaciones de dos vueltas, evolución de la humedad, segundo parcial y posibles acercamientos en carrera.
- El mapa reutiliza el trazado entre actualizaciones y sigue renovando las posiciones de los coches. Se excluyen las repeticiones del aprendizaje del trazado.

## Integración en pruebas de Risan y estrategia meteorológica

- Una sola voz para cada parada y cada cambio de lluvia. Se conserva el foco del piloto y se descartan transiciones durante repeticiones.
- Previsión por sesión, neumáticos y autonomía estimada en la misma intervención.
- Fuente opcional de meteorología en OBS y alertas breves de lluvia sin inventar datos de humedad.


## Risan Apps · beta 11 (1 de enero de 2027)

Integradas las mejoras nuevas de sentry391 en la versión Risan Apps:

- Voz con su motor Piper (DaveFX y SHARVARD masculina/femenina), que se ejecuta aparte y usa la voz de Windows como respaldo. El instalador la prepara sola y reutiliza las voces ya descargadas; los nombres guardados «Neural · …» se convierten solos.
- Salida de voz por «Audio de aplicación» o por «Navegador OBS». El botón de overlays crea también la fuente «Risan - Voz del narrador», que funciona con OBS en otro PC.
- Cortes de cámara y comentario más espaciado, avisos de colisión unificados (también en inglés) y narración en español de entrenamientos, clasificación y carrera.
- Meteorología de LMU (lluvia, humedad, temperaturas y overlay `/weather`), paradas del Top 3 en cámara y opción «Piper en español (automático)». Si la lluvia la anuncian las dos partes, solo sale un titular; sus frases nuevas también se traducen al inglés.
- Se mantienen el idioma del narrador, el modo piloto, la red local y la marca Risan Apps.

## Unificación con la versión Risan Apps (RISAN LMU Director)

- Instalación con doble clic (`INSTALAR_RISAN.bat`): instala Python si hace falta, sin preguntas, con accesos directos y desinstalador. Sin modo DEMO para el usuario (el modo `--mock` interno se mantiene para las pruebas).
- Interfaz y overlays con la marca Risan Apps, modo sencillo y créditos (pythonLMU de sentry391 · versión Risan Apps de Oscar Risan).
- Voz neural en castellano (Piper) y narrador en inglés opcional; noticias de lluvia y boxes.
- Control remoto para Stream Deck y móvil, con iconos; mejor piloto por clase (también GTE e Innovative Car).
- OBS: escenas automáticas, overlays con un botón, red local para el OBS de otro PC y recarga automática de los overlays.
- 12 overlays nuevos, resumen, podio y campeonato; «el chat elige» (solo suscriptores) y predicciones de Twitch.
- Modo piloto para los relevos: ninguna orden a LMU, overlays ocultos y narrador callado.
- Aviso de versión nueva en GitHub.

## 2.1.0-beta.10 — multiclass battles and narrator focus

- Refresh adjacent rivals within each class, retain a duel through a position swap and release it when another class rival intervenes. Count consecutive intense laps once per pair. Allow up to three seconds for staggered finish-line crossings without reporting a battle on different laps.
- Share gap validation across battle tracking, overtake prediction, coverage reports and narration. Prefer a valid direct interval to an overall predecessor, otherwise require compatible leader times. Include slot zero in overtake trends.
- Prefer a comparable battle involving the single focused car. Preserve closing priority, reading time, category rotation and higher-priority news. The narrator does not command camera changes.
- Announce sustained battles and closing gaps once per pair, with a quiet interval and a lower priority than incidents or position changes. Keep both names and the class in speech without account suffixes or constantly changing gaps.
- Carry confirmed race baselines, observed leader change counts and pit visits across verified replays of up to two minutes. Reconfirm live order and restart continuous measurements after returning.
- Refresh car coordinates and player flags in both in-place caches. The OBS timing tower now uses confirmed broadcast status, handles disconnection and uses a single gap-leader class. Update the Spanish manual to match the ImGui controls.
- Recognize game phase 8 as finished. Keep both autopilots running during manual camera and driver previews when the director is enabled. Retain manual camera hold outside automatic direction. Use HYPER for both Hypercar variants and highlight the overall leader only.
- Windows source candidate for live testing. Keep the published Beta 9 as a fallback.

## 2.1.0-beta.9 — experimental candidate for live Windows testing

- Shorter, varied Spanish narration for timed events; keep original personal-best lap and improvement precision and verified category-record margins. Omit numeric account suffixes in speech only.
- Let a confirmed matching incident announcement finish when its replay begins; cancel obsolete speech on unrelated transitions. Preserve recent confirmed-event deduplication through replays within the same known live session, not across a new session.
- Compact redundant first-lap and class-record banner text only when the header presents the same facts, restoring the full story if the header remains clipped. Prefer changed secondary timed facts while retaining existing pit-transition priorities.
- Add a voice-runtime ID and raw incident time to local diagnostics, without changing the existing recording locations.
- No new runtime dependencies or changes to simulator camera/replay control. Real Windows speech audio, OBS layout and live LMU behavior are still pending validation. The multiplayer strategy predictor remains experimental.
- Source ZIP only (Python 3.12 for Windows); preserve the published Beta 7 and back up the shared user profile before testing.

## 2.1.0-beta.8 — experimental candidate for live Windows testing

- Normalize terminal LMU driver states in narrator news and pit tracking.
- Shorten secondary pit-news display only when at least two unseen transitions are queued.
- Adapt live banner header wrapping, maximum height and delayed contraction to available space. Compact exact personal-best visual phrases while retaining the complete spoken story.
- Browser/OBS visual validation is pending. Replay algorithm unchanged; multiplayer fuel/VE strategy validation remains pending. Earlier experimental narrator fuel display changes are included, not a validated strategy predictor.
- Preserve the published Beta 7 package. No new runtime dependencies.

## 2.1.0-beta.7 — candidate for live Windows testing

- Integrated optional offline Windows narration with text, voice and combined modes, priority scheduling, cancellation, and visible text fallback on speech errors. Actual audio and OBS routing require live validation.
- Confirm replay entry before seeking; bounded confirmation grace and diagnostic reasons for failed startup. Remove unavailable replay targets and invalidate session history.
- Enrich sporting stories and timed-session editorial memory; retain bounded rolling editorial and voice JSONL diagnostics.
- Preserve contact evidence through brief connected live telemetry read misses; invalidate reused slots and stale histories. Native contact evidence remains experimental, with no automatic replay authority.
- Validate timed LSTM labels; add read-only dataset audit, verified-session partitioning, and bounded per-label weighting for optional adaptive observation. No new deployed model or authority over camera selection.
- Windows Python 3.12 source ZIP; no new third-party dependencies. Keep Beta 6 and previous recordings. Live audio, replay recovery and actual CPU/FPS impact are not yet validated.

## 2.1.0-beta.6 — public beta baseline, usable and in active development

- Maintainer reports the current version is functional and suitable for use. Windows CI and source packaging succeeded on `9c94e34`. Continue collecting live feedback; this remains a prerelease, not a final stable version. NarradorLMU 0.15 is the optional companion distribution.

- Store application settings in a version-independent local user profile, with a separate DEMO profile and window layout. Import the current installation's legacy settings on first use, leaving the original untouched. Preserve manual replay offset and visual filters; never restore favourite slots across launches. Retry failed scheduled saves with backoff.

- Remember recording, adaptive observation and director switches as user requests, separate from runtime state. Restore after live readiness, without automatic retry loops on worker failure. Preserve choices on shutdown and replay.

- Reject unavailable or unrecorded replay targets before suspending the director, preserve incident identity, and expose an independent queue-clear button. No changes to replay recovery or the frozen beta.5 package.

## 2.1.0-beta.5 — candidate for integrated live Windows testing

- Expose confirmed cached replay status and the recorded incident subject to NarradorLMU. No inference of participants from current slot assignments and no additional simulator queries.

- Add a loopback-only read-only `/api/narrator/v1` sporting snapshot for optional NarradorLMU integration in the live ImGui backend. Reuse paired REST data, preserve VE availability, and suppress snapshots when readiness or cached live status is unavailable. No additional LMU requests or control commands.

- Remove the redundant Fuel column from the ImGui standings. VE remains explicitly labeled; unavailable VE displays a dash, not a substituted fuel percentage.
- Preserve the VE availability flag through standing/car conversions and legacy in-place updates. Do not equate reported zero with missing data.
- Keep physical fuel telemetry and existing strategy warnings unchanged pending validation of energy-per-lap estimates and category support.
- Private candidate for joint testing with NarradorLMU 0.7. The beta.4 distribution remains unchanged. Real LMU/OBS integration and replay transitions still require validation.

## 2.1.0-beta.4 — candidate for live Windows testing

- Auto Session passes sporting-interest context from the selected driver to the camera worker, allowing an immediate initial camera decision while retaining same-type views and in-shot protections.
- Replay recovery invalidates the previously cached focus and camera state, preserving manual pinning and disabled autopilots.
- Read-only camera observer in GUI and autonomous mode, with an independent HTTP connection, bounded polling and automatic backoff. Logs actual camera names/groups reported by LMU, separate from director commands. No polling in DEMO.
- Offline camera observation analyzer distinguishes sampled name/group transitions, errors and same-state spans. It does not confirm video or exact shot durations.
- Includes the optional standalone camera API capture launcher; avoid running it simultaneously with the integrated observer during normal testing.
- No new third-party dependencies, no new camera group assumptions, no predictive control activation. Camera quality, live return and performance require live LMU validation.
- Windows source ZIP, not a standalone executable. Preserve beta.3, its reports and training data separately.

## 2.1.0-beta.3 — candidate for live Windows testing

- Auto Session selects editorial profiles by session and race phase; manual modes remain available in advanced settings.
- Automatic driver and camera decisions do not use the legacy ML/LSTM or random-focus overrides in Auto Session. Experimental adaptive learning remains observational.
- Combined director control, collapsible advanced settings and diagnostics, simplified standings without redundant BATT column.
- Bounded long-shot ranking bias and class coverage adjustments; sporting holds remain in place.
- Fresh paired REST data gate, three consecutive valid updates before recovery, session-scoped focus and sporting history resets, polling backoff and warning suppression.
- Replay camera group separated from driver slot; telemetry export creates its destination directory.
- No automatic OBSERVAR, no new dependencies, no historical predictor deployment. Live LMU transitions, actual camera variants, editorial quality and endurance performance require manual verification.
- Windows source ZIP, not a standalone executable; retain beta.2 and previous data separately.

## 2.1.0-beta.2 — candidate for live Windows testing

- Includes the adaptive, editorial and hybrid shadow diagnostics described below.
- New learning runs get fresh recording segment IDs; known session-mode transitions and backwards live game clocks cannot reuse old sequences.
- Shadow comparisons expire as the game clock advances, including when outcomes are missing.
- Expanded lightweight regression tests, scripts syntax checks and Spanish live-test guide (BETA_TEST.md).
- No new third-party dependencies, no hybrid camera actuation. Windows source distribution, not an EXE. Live LMU/OBS and resource usage are not yet validated.

## 2.1.0-beta.1 — experimental

- Windows Python 3.12 automated tests, lightweight environment and web overlay syntax checks.
- Atomic settings writes, nested defaults, fixed-width LMU shared-memory ABI fields.
- Replay queue deduplication, stale incident rejection and confirmed return to live before resuming automation.
- Sporting scoring by class, corrected rear gaps, deterministic untrained ML fallback and protected sporting shots.
- Camera replay protection, cumulative class coverage and interruptible worker waits.
- Optional lightweight installation without PyTorch, PyQt6, matplotlib or seaborn.
- Endpoint-specific serialized overlay caches, concurrent HTTP handling and non-overlapping browser polling.
- Reuse of background REST session data in ImGui.

### Autonomous broadcast incident/replay consolidation

- Shared replay state machine for ImGui and autonomous entry points.
- Session-clock validation, pit/garage exclusion, fresh damage evidence and cross-frame accident aggregation.
- Severity-based automatic replay expiry, adaptive timing and protection of sporting shots.
- Confirmed replay preparation and live restoration; retry pending autopilot recovery.
- External replay status gate and stable camera policy with focus correction on reported mismatch.
- Event-driven JSONL diagnostics in logs, with bounded rotation per process.

### Experimental adaptive LSTM (shadow only)

- Optional isolated CPU learner with causal per-target metrics and no camera control.
- Local anonymous JSON reports in `reports/adaptive/`, checkpointed every 30 seconds and finalized on session change or normal stop; abrupt termination can lose the latest checkpoint.
- Conservative CPU guard stops only the learner after five seconds of sustained usage at or above 80% of one logical core. This is not a machine-wide CPU measurement or a hard real-time limit. Manual restart is possible.
- Reports do not contain raw telemetry or model weights and are excluded from Git. Actual load and prediction skill still require live validation.

- Offline historical analyzer: `python scripts/analyze_adaptive_reports.py` (standard library only). Weighted per-target error, duplicate session snapshot handling, CPU summaries and explicit partial-report counts. Use `--include-partial` for diagnostic sensitivity analysis. No automatic model deployment or causal claim about learning improvement across sessions.

- Shadow comparison of the conventional top-five score ranking and a bounded 20% adaptive blend, using only synchronized post-warmup forecasts. Paired outcomes measure position gain or personal-best events, not actual director decisions or broadcast quality. No focus or camera commands are issued.

- Read-only editorial diagnostics: sampled driver-focus duration, short focus changes, tracked camera-state changes, class coverage and same-class race-gap/closing trends. No camera commands; no confirmed OBS frame or actual editorial quality measurement. Session counters are saved locally in reports/editorial/ by a bounded asynchronous writer. Historical analysis reports editorial and adaptive summaries separately by mode, including changed-only paired outcomes when available; the IDs are not joined.

- Fail-closed supervised-trial readiness diagnostic (opt-in per run, no actuation): same-session fresh worker state, CPU below 60% of one logical core, no queue drops, at least 200 scored primary predictions with 5% relative error reduction, at least 30 changed/resolved pairs and 80% changed-pair resolution with positive mean utility and more wins than losses. Live gate checks replay/flags, pinned cars, incident, competing ML/LSTM, sporting-shot protection and 10 seconds minimum observed focus. Thresholds are provisional, not proof of quality. The existing 20% shadow influence is unchanged; actual authority remains disabled.

### Validation limits

This is a test version, not a production release. Live LMU endurance sessions, OBS rendering, trained-model behavior and resource consumption require manual validation. The lightweight profile omits LSTM inference/training, legacy Qt hosts and graphical learning reports. No trained models, logs or third-party fonts are shipped. Source ZIP requires Python 3.12 and dependency installation; it is not a standalone executable.
