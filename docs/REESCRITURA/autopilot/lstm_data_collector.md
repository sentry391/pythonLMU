# LSTMDataCollector (`autopilot/lstm_data_collector.py`)

## Propósito
Recolecta datos de entrenamiento para el modelo LSTM: bufferiza frames de telemetría por coche y, cuando ocurre un "outcome" relevante (adelantamiento, incidente, cambio de ritmo…), guarda la secuencia completa como muestra de entrenamiento. Persiste lotes en JSON.

## Rol en el sistema
- Es consumido por el pipeline de recolección de datos del autopilot: cada frame se registra con `record_frame` y los eventos de resultado con `record_outcome`.
- Se ejecuta en el ciclo de actualización de datos del autopilot (no hilo propio).
- Sin dependencias externas más allá de la stdlib (`json`, `os`, `time`, `collections.deque`, `datetime`) y `loguru` para logging.
- Complementa a `LSTMPredictor`: este recolecta los datos que luego se usarán para entrenar el modelo (el predictor no entrena con estos datos directamente).

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `LSTMDataCollector` | Bufferiza frames, registra outcomes y guarda lotes JSON de secuencias. |

## Inventario completo de funciones

| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `LSTMDataCollector.__init__` | Prepara buffers y carpeta de guardado | `save_dir: str = "data/lstm_training", sequence_length: int = 30, batch_size: int = 50` | — |
| `LSTMDataCollector.record_frame` | Registra un frame de telemetría por coche | `slot_id: int, features: Dict[str, Any], session_info: Dict = None` | `None` |
| `LSTMDataCollector.record_outcome` | Registra un outcome y dispara guardado si hay historia | `slot_id: int, outcome: Dict[str, Any]` | `None` |
| `LSTMDataCollector.save_batch` | Guarda el lote acumulado a JSON | — | `None` |
| `LSTMDataCollector.total_samples` (propiedad) | Nº total de muestras registradas | — | `int` |
| `LSTMDataCollector.clear` | Vacía buffers y lote pendiente | — | `None` |

## Funciones esenciales (explicación detallada)

### `LSTMDataCollector.__init__(save_dir="data/lstm_training", sequence_length=30, batch_size=50)`
- Crea `save_dir` con `os.makedirs(save_dir, exist_ok=True)`. Estado: `_buffers: Dict[int, deque]`, `_samples_count = 0`, `_current_batch: List[Dict] = []`. Loguea inicialización.

### `LSTMDataCollector.record_frame(slot_id, features, session_info=None)`
- **Qué hace**: guarda un frame de telemetría en el buffer del coche.
- **Algoritmo**: si no existe, crea `deque(maxlen=sequence_length + 10 = 40)` para el slot. Si `features` no tiene `'timestamp'`, añade `time.time()`. Añade `{'features': features, 'session': session_info}`.
- **Por qué es imprescindible**: sin frames no hay secuencias que recortar cuando llegue un outcome.
- **Efectos secundarios**: muta `_buffers`; añade el timestamp si falta (modifica el dict de entrada).

### `LSTMDataCollector.record_outcome(slot_id, outcome)`
- **Qué hace**: registra un resultado asociado a la secuencia actual del coche y dispara guardado.
- **Algoritmo/pasos**:
  1. Si el slot no tiene buffer → retorna.
  2. `buffer = list(self._buffers[slot_id])`; si `len(buffer) < sequence_length` (30) → retorna (no hay historia suficiente).
  3. `sequence_data = buffer[-self.sequence_length:]` (últimas 30 frames).
  4. Construye muestra: `{'slot_id': slot_id, 'sequence': sequence_data, 'outcome': outcome, 'recorded_at': datetime.now().isoformat()}`.
  5. Añade a `_current_batch`, incrementa `_samples_count`; loguea `outcome.get('event', 'unknown')` a nivel debug.
  6. Si `len(_current_batch) >= batch_size` (50) → `save_batch()`.
- **Por qué es imprescindible**: convierte telemetría en bruto en ejemplos etiquetados (secuencia + outcome).
- **Efectos secundarios**: puede escribir archivos JSON (vía `save_batch`); muta contadores.

### `LSTMDataCollector.save_batch()`
- **Qué hace**: persiste `_current_batch` en `save_dir/training_batch_YYYYMMDD_HHMMSS.json`.
- **Algoritmo**: si `_current_batch` vacío retorna. Nombre: `training_batch_{timestamp}.json` con `datetime.now().strftime('%Y%m%d_%H%M%S')`. `json.dump(self._current_batch, f, indent=2)`. Si guarda con éxito, vacía `_current_batch`; si falla, loguea error y **no** vacía (los datos se conservan para reintento).
- **Por qué es imprescindible**: evita acumular memoria sin límite.

### `total_samples` / `clear()`
- `total_samples` devuelve `_samples_count`. `clear()` vacía `_buffers` y `_current_batch` y loguea.

## Constantes / config relevante
| Valor | Default | Uso |
|---|---|---|
| `save_dir` | `"data/lstm_training"` | Carpeta destino de los lotes JSON |
| `sequence_length` | `30` | Frames por secuencia (coincide con `LSTMPredictor.sequence_length`) |
| `batch_size` | `50` | Muestras por archivo antes de guardar |
| Tamaño del deque | `sequence_length + 10 = 40` | `deque(maxlen=...)` por coche |
| Formato de nombre | `training_batch_%Y%m%d_%H%M%S.json` | Archivos de lote |
| Clave de timestamp | `'timestamp'` (epoch float) | Añadido si falta |
| Clave de evento en outcome | `'event'` | Solo para logging debug |

## Notas para la reescritura
- Sin dependencias de terceros (solo stdlib + loguru). Muy portable.
- El formato de cada muestra: `{slot_id, sequence: [{features: {...}, session: {...}} × 30], outcome: {...}, recorded_at: ISO8601}`. Estructura directamente reproducible en cualquier lenguaje.
- El `deque(maxlen=40)` descarta automáticamente frames antiguos; portar como cola circular o anillo.
- `record_frame` no guarda nada hasta que llega un `record_outcome`; es un diseño de buffering diferido.

## Advertencias / puntos de riesgo
- Si nunca llega `record_outcome`, las secuencias se pierden al reiniciar (solo viven en RAM).
- `_current_batch` crece hasta `batch_size`; un fallo de escritura continuado acumula memoria sin guardar (aunque conserva datos).
- No hay límite en el número de coches en `_buffers`; coches que desaparecen dejan buffers huérfanos hasta `clear()`.
- El `features` se modifica in-place si le falta `'timestamp'` (efecto colateral sobre el dict del llamador).
- La serialización asume que `features`, `session_info` y `outcome` son JSON-serializables (dicts, floats, str, bool/int).

→ Volver al [índice](README.md)