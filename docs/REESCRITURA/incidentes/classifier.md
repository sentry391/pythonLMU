# IncidentClassifier (`incidents/classifier.py`)

## Propósito
Reductores de toda la evidencia cruda que producen los detectores (impact,
off-track, spin, damage, mechanical, wheel loss, stopped) a un único concepto
público: `ACCIDENT` con severidad LIGHT/MODERATE/SEVERE/CRITICAL. Usa una
ventana de impacto reciente y un *cooldown* de episodio para no re-emitir un
incidente en curso cada frame. Es un *port* de `broadcast/IncidentClassifier.h/cpp`.

## Rol en el sistema
- Lo consume `IncidentDetector.analyze()` con la lista `raw` de incidentes de un
  frame y recibe un `GameState` (para acceder a info actual de drivers y tiempo).
- Consume `IncidentScoreEngine.evaluate()` para puntuar y dar severidad y
  prioridad de replay al incidente consolidado.
- Se ejecuta una vez por frame, bajo demanda, en el mismo hilo.
- Depende de: `config`, `models`, `score_engine`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `EmitStamp` | Dataclass auxiliar del cooldown de episodio (`time`, `rank`). |
| `IncidentClassifier` | Consolida evidencias por driver y emite ACCIDENT. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `_has_detached_state(d)` | La sesión: el vehículo tiene piezas desprendidas (flag o alguna rueda). | `d: DriverInfo` | `bool` |
| `_dent_max_of(d)` | Máximo de la lista `dent_severity` (8 secciones). | `d: DriverInfo` | `int` |
| `_modifier_name(t)` | Nombre legible del tipo de incidente para la descripción. | `t: IncidentType` | `str` |
| `_primary_rank(t)` | Prioridad de clasificación (menor = más relevante) del tipo primario. | `t: IncidentType` | `int` |
| `IncidentClassifier.__init__()` | Crear `_last_emit` (dict driver->EmitStamp) y el `_score_engine`. | | — |
| `IncidentClassifier.reset()` | Limpiar `_last_emit` completo. | | `None` |
| `IncidentClassifier.reset_driver(driver_id)` | Limpiar el cooldown de un driver. | `driver_id: int` | `None` |
| `IncidentClassifier.process(raw, state)` | Consolida los incidentes detectados en ACCIDENTs. | `raw: List[Incident], state: GameState` | `List[Incident]` |

## Funciones esenciales (explicación detallada)

### `IncidentClassifier.process(raw, state)`
- **Qué hace**: agrupa por driver, fusiona evidencias, decide si hay ACCIDENT y
  lo puntúa.
- **Algoritmo/pasos**:
  1. Si `raw` está vacío devuelve `[]`.
  2. Construye `drivers = {d.id: d for d in state.drivers}`.
  3. Ordena `raw` por `driver_id` y recorre en bloques por driver (`i..j`).
  4. Para cada bloque agrega flags de evidencia: `has_impact` (IMPACT o ACCIDENT),
     `is_car_contact` (impacto con `involved_drivers`), `has_raw_accident`,
     `impact_mag`, `impact_time`, `spin_mag`, `impact_pos`, y flags
     `has_off_track`, `has_mechanical`, `has_spin`, `has_damage`, `has_stopped`,
     `has_wheel_lock`. Además escoge `src` (primer evento que sirve de fuente) y
     `src_type` (ACCIDENT tiene prioridad como fuente).
  5. Calcula corroboraciones del driver actual:
     - `detached_state = _has_detached_state(d)`.
     - `strong_damage = (damage_accumulated_impact >= ACCIDENT_CORROBORATION_DAMAGE (0.15)) or (dent_max >= DAMAGE_DENT_SEVERE (2))`.
     - `real_body_damage = (dent_max >= DAMAGE_DENT_SEVERE) or detached_state`.
     - `stopped_state = has_stopped or (d.speed < STOPPED_SPEED (8.0) and not d.is_pitting and d.status == RUNNING)`.
  6. Decisión de `primary`:
     - Si `has_impact`: elegible si `has_raw_accident`, `is_car_contact`,
       `impact_mag >= IMPACT_LIGHT_MAX (0.3)` o
       (`impact_mag >= IMPACT_MIN_MAGNITUDE (0.15)` y (strong_damage | detached_state | stopped_state)).
       Si elegible → `primary = ACCIDENT, mag = impact_mag`. Si no,
       `ignore_reason = "LIGHT_IMPACT_WITHOUT_ADDITIONAL_EVIDENCE"`.
     - Si `has_spin` y `spin_mag >= SPIN_PRIMARY_MIN_MAGNITUDE (0.7)` y
       `real_body_damage` → `primary = ACCIDENT, mag = spin_mag`.
  7. Si `primary` no se decidió:
     - Asigna `ignore_reason` por prioridad: OFFTRACK_WITHOUT_IMPACT,
       MECHANICAL_WITHOUT_IMPACT, SPIN_WITHOUT_IMPACT, STOPPED_WITHOUT_IMPACT,
       NO_PRIMARY_EVENT.
     - `i = j; continue` (no emite nada para este driver).
  8. Cooldown de episodio: `rank = _primary_rank(primary)` (ACCIDENT=1, OFF_TRACK=2,
     MECHANICAL=3, SPIN=4). Si `_last_emit[id_]` existe y
     `(state.game_time - stamp.time) < EPISODE_MIN_INTERVAL (6.0)` y
     `rank >= stamp.rank` → `i = j; continue`.
  9. Construye `inc`:
     - `type = primary`, `driver_id = id_`, `active = True`.
     - `game_time = impact_time` si > 0; si no `src.game_time` o `state.game_time`.
     - `magnitude = mag`.
     - `world_pos`: `impact_pos` si tiene longitud; si no `d.world_pos`; si no `src.world_pos`.
  10. Rellena `modifiers` (nunca reemplazan al primario) según flags: IMPACT,
      OFF_TRACK, MECHANICAL, SPIN, DAMAGE (+ DAMAGE si detached_state y no estaba),
      STOPPED, WHEEL_LOCK.
  11. Descripción: `"Accident"`; si `src.description` y no contiene "Accident",
      añade ` ({src.description})`; luego ` + Mod1 Mod2 ...` con `_modifier_name`.
  12. Puntúa: `res = self._score_engine.evaluate(inc, d, state)`; copia `score`,
      `severity`, `replay_priority`.
  13. Guarda `_last_emit[id_] = EmitStamp(state.game_time, rank)`; añade a `out`; `i = j`.
  14. Devuelve `out`.
- **Por qué es imprescindible**: sin consolidación cada detector emitiría tipos
  separados; el sistema estaría lleno de alertas falsas/duplicadas.
- **Efectos secundarios**: muta `_last_emit`; asigna `score`, `severity` y
  `replay_priority` a los incidentes de salida.

## Constantes / config relevante
- `EPISODE_MIN_INTERVAL = 6.0` (segundos entre episodios del mismo driver con rank >=).
- `ACCIDENT_CORROBORATION_DAMAGE = 0.15`.
- `IMPACT_MIN_MAGNITUDE = 0.15`, `IMPACT_LIGHT_MAX = 0.3`.
- `SPIN_PRIMARY_MIN_MAGNITUDE = 0.7`.
- `STOPPED_SPEED = 8.0`, `DAMAGE_DENT_SEVERE = 2`.
- Rankings (`_primary_rank`): ACCIDENT=1, OFF_TRACK=2, MECHANICAL=3, SPIN=4
  (constantes `PRIMARY_PRIORITY_*`).

## Notas para la reescritura
- Solo stdlib (`dataclasses`, `typing`) y paquete `incidents`.
- La lógica de bloques por driver es O(n); en otros lenguajes se puede agrupar
  con un `groupBy`.
- El diseño "primario + modifiers" es clave: la severidad final sale del
  `score_engine`, no de los tipos detectados.

## Advertencias / puntos de riesgo
- El cooldown usa doble condición tiempo+rank: un ACCIDENT nuevo con menor rank
  puede emitirse dentro de los 6 s si tenga rank menor (0.0 tratado como menor).
- `src` para ACCIDENT crudo tiene prioridad de elección sobre los demás tipos.
- La descripción concatenada depende de `_modifier_name`; los tipos sin entrada en
  el dict devuelven `""`.
- El flag `has_raw_accident` garantiza que el clasificador casi siempre emita
  cuando `SuddenStopDetector` ya emitió ACCIDENT.

→ Volver al [índice](README.md)