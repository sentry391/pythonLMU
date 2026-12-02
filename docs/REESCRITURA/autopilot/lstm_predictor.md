# LSTMPredictor (`autopilot/lstm_predictor.py`)

## Propósito
Predice estados futuros de carrera (posición, adelantamientos, incidentes, ritmo, tendencia de batalla, pit) por coche a partir de secuencias de telemetría, usando un modelo LSTM definido en **PyTorch**. Mantiene historia secuencial por coche y cachea predicciones con locks de hilo.

## Rol en el sistema
- Es consumido por `LSTMIntegrator` (para combinar predicciones con el sistema de decisión híbrido) y por el autopilot para enriquecer decisiones de cámara.
- Se ejecuta de forma **incremental**: cada frame del autopilot llama `update_car_state`; la predicción se genera automáticamente cuando el histórico alcanza `sequence_length`. Inferencia síncrona en el hilo del llamador, protegida por `threading.Lock`.
- Depende de: **PyTorch** (`torch`, `torch.nn`, `torch.optim`, `DataLoader`, `TensorDataset`) — opcional; si no está disponible, `TORCH_AVAILABLE=False` y las predicciones se desactivan. Usa `numpy`, `loguru`, `threading`, `collections.deque`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `LSTMPrediction` | Dataclass con el resultado de predicción y `to_dict()` para serializar. |
| `LSTMModel` (solo si `TORCH_AVAILABLE`) | Red LSTM multi-cabeza (6 salidas). |
| `LSTMPredictor` | Orquesta históricos por coche, extrae features, infiere, cachea y guarda/carga del modelo. |

## Inventario completo de funciones

| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `LSTMPrediction` | Dataclass de salida | Campos con defaults (ver firma abajo) | — |
| `LSTMPrediction.to_dict` | Serialización JSON-friendly | — | `Dict[str, Any]` |
| `LSTMModel.__init__` | Arquitectura LSTM | `input_size=32, hidden_size=64, num_layers=2, output_size=12, dropout=0.2, bidirectional=True` | — |
| `LSTMModel.forward` | Paso forward multi-cabeza | `x, hidden=None` | `(position, overtake, incident, pace, battle_trend, pit, hidden)` |
| `LSTMPredictor.__init__` | Configura y crea el modelo | `model=None, sequence_length=30, prediction_horizon=10, device="cuda" if disponible else "cpu"` | — |
| `LSTMPredictor.update_car_state` | Ingresa un frame de un coche y predice si procede | `car, all_cars: List, session_info, battle_intensity: float` | `None` |
| `LSTMPredictor._extract_features` | Normaliza features del coche a vector de 32 | `car, all_cars, session_info, battle_intensity` | `np.ndarray` (float32, 32) |
| `LSTMPredictor._predict_car` | Inferencia para un slot | `slot_id: int` | `Optional[LSTMPrediction]` |
| `LSTMPredictor._calculate_confidence` | Confianza de la predicción | `incident_probs, overtake_prob, pit_prob` | `float` |
| `LSTMPredictor.get_prediction` | Última predicción de un slot (con lock) | `slot_id: int` | `Optional[LSTMPrediction]` |
| `LSTMPredictor.get_all_predictions` | Copia del dict de predicciones | — | `Dict[int, LSTMPrediction]` |
| `LSTMPredictor.get_top_overtake_candidates` | Candidatos a overtake (prob > 0.6) | `limit: int = 3` | `List[Tuple[int, float]]` |
| `LSTMPredictor.get_high_incident_risk` | Riesgos de incidente (prob > umbral) | `threshold: float = 0.7` | `List[Tuple[int, float, str]]` |
| `LSTMPredictor.save_model` | Guarda pesos + metadatos | `filepath: str` | `None` |
| `LSTMPredictor.load_model` | Carga checkpoint | `filepath: str` | `bool` |
| `LSTMPredictor.get_stats` | Estadísticas de uso | — | `Dict[str, Any]` |

### Campos de `LSTMPrediction` (firma)
`timestamp`, `slot_id`, `predicted_position_5s`, `predicted_position_10s`, `predicted_position_30s`, `overtake_probability`, `overtake_in_seconds`, `incident_probability`, `incident_type`, `predicted_next_lap_time`, `pace_trend` (`"improving"/"stable"/"degrading"`), `battle_intensity_trend`, `pit_probability_next_lap`, `confidence`.

## Funciones esenciales (explicación detallada)

### `LSTMModel` (arquitectura)
- **Entrada** (`input_size=32`): secuencia de 32 features normalizadas.
- **Capa LSTM**: `nn.LSTM(input_size=32, hidden_size=64, num_layers=2, batch_first=True, dropout=0.2 si num_layers>1, bidirectional=True)`. Tamaño de salida del LSTM: `hidden_size * 2 = 128`.
- **Cabezas de salida** (todas `nn.Linear(128, ...)`): `position_head`(1), `overtake_head`(1, sigmoide), `incident_head`(5, softmax), `pace_head`(1), `battle_trend_head`(1, tanh), `pit_head`(1, sigmoide). `output_size=12` se acepta pero **no se usa** para crear capas.
- **forward**: `lstm_out, hidden = lstm(x)`; toma `lstm_out[:, -1, :]` (último paso temporal), aplica `nn.Dropout(0.2)`, y propaga por las cabezas. Devuelve tupla ordenada: `(position, overtake, incident, pace, battle_trend, pit, hidden)`.

### `LSTMPredictor.__init__`
- `sequence_length=30` (ventana de frames), `prediction_horizon=10` (no se usa en la implementación actual), `device = "cuda"` si `torch.cuda.is_available()` si no `"cpu"`.
- `is_available = TORCH_AVAILABLE`. Si disponible crea `LSTMModel()` (o usa el `model` inyectado), `.to(device)` y `.eval()`.
- Estado: `_car_history: Dict[int, deque(maxlen=sequence_length*2)]`, `_predictions` cache, `_prediction_lock = threading.Lock()`, listas `_training_sequences`/`_training_targets` (declaradas pero **sin uso** en este archivo), y contadores de inferencia.

### `LSTMPredictor._extract_features(...)` → 32 features normalizadas
1. `position` (crudo).
2. `time_behind_leader` → `min(tbl, 999)/100`.
3. `time_behind_next` → `min(tbn, 10)/10`.
4. `last_lap_time` → `min(llt, 999)/200`; 5. `best_lap_time` → igual; 6. `lap_distance/10000`.
7. `speed` → `min(speed, 350)/350`; 8. `fuel_fraction` (crudo); 9. `battery_percent/100`.
10–11. `tire_wear_front`, `tire_wear_rear` (crudos, `getattr` con default 0).
12. `1.0 if pitting else 0.0`; 13. `1.0 if is_on_track else 1.0` (**bug**: siempre 1.0); 14. `clamp(position_change, -5, 5)/5`.
15. `battle_intensity` (crudo, 0–1); 16. `gap_trend` (crudo).
17. `min(track_temp, 80)/80` si `session_info` tiene `track_temp`, si no `0.5`; 18. `raining` (0/1); 19. `1.0 if is_fcy else 0.0`. Sin `session_info` → `[0.5, 0.0, 0.0]`.
20. `lap_distance/10000` (repetida); 21. sector: `S3→1.0`, `S2→0.66`, `S1→0.33`, otro → `0.0`.
22. `pace_delta = (last_lap - best_lap)/best_lap` si `best_lap > 0`, clamp a [-0.1, 0.1]; 23. `consistency` (default 0.5); 24. `volatility` (default 0.0).
25. Posición en clase: `position_in_class / max(total_in_class, 1)`; 26. `total_in_class / len(all_cars)`.
27. `min(stint_laps, 50)/50`; 28. `min(pit_stop_count, 10)/10`.
29. `min(penalties, 10)/10`; 30. `min(cuts, 20)/20`; 31. `1.0 if has_incident else 0.0`; 32. `0.0` (padding dummy).
- Devuelve `np.array(features[:32], dtype=np.float32)`. El parámetro `prediction_horizon` no participa.

### `LSTMPredictor.update_car_state(car, all_cars, session_info, battle_intensity)`
- Si `not is_available` retorna. Mantiene un `deque(maxlen=60)` por `slot_id`, añade el vector de features, y si `len >= sequence_length` (30) ejecuta `_predict_car(slot_id)` y guarda en `_predictions` bajo `_prediction_lock`.

### `LSTMPredictor._predict_car(slot_id)`
- Toma las últimas 30 frames → `np.array` reshape `(1, 30, 32)` → `torch.FloatTensor(...).to(device)`.
- `with torch.no_grad(): position, overtake, incident, pace, battle_trend, pit, _ = self.model(sequence_tensor)`.
- Conversiones: `pred_position = int(position.item() * len(self._car_history))` (multiplica por nº de coches con histórico); `overtake_prob = overtake.item()`; `incident_probs = incident.cpu().numpy()[0]`; `pred_pace = pace.item() * 200`; `battle_trend = battle_trend.item()`; `pit_prob = pit.item()`.
- `incident_types = ["accident", "spin", "off_track", "contact", "penalty"]`; tipo = `argmax` si `max(probs) > 0.5`, si no `""`.
- `confidence = _calculate_confidence(...)`.
- `pace_trend`: `pred_pace < 0` → `"improving"`; `> 0.5` → `"degrading"`; si no `"stable"`.
- Salidas derivadas: `predicted_position_5s = max(1, pred_position)`, `10s = max(1, pred_position - 1)`, `30s = max(1, pred_position - 2)`; `overtake_in_seconds = 3.0` si `overtake_prob > 0.7` si no `0`.
- Métricas: incrementa `_inference_count` y actualiza `_avg_inference_time_ms` (media móvil).
- En excepción loguea y devuelve `None`.

### `LSTMPredictor._calculate_confidence(...)`
```
decisiveness = ( |overtake-0.5|*2 + |pit-0.5|*2 + |max_incident-0.5|*2 ) / 3
return min(0.95, max(0.3, decisiveness))
```
Confianza en `[0.3, 0.95]`.

### `LSTMPredictor.save_model / load_model`
- `save_model(filepath)`: crea directorio padre (o `"."`) y `torch.save({'model_state_dict': ..., 'sequence_length': 30, 'feature_names': FEATURE_NAMES}, filepath)`.
- `load_model(filepath)`: comprueba existencia, `torch.load(filepath, map_location=self.device, weights_only=True)`, `load_state_dict`, `.to(device)`, `.eval()`. Devuelve `True`/`False`; loguea errores.

## Constantes / config relevante
| Constante | Valor | Uso |
|---|---|---|
| `TORCH_AVAILABLE` | `True/False` según import | Habilita/deshabilita todo el pipeline |
| `FEATURE_NAMES` | Lista de 32 nombres (ver abajo) | Metadatos del checkpoint |
| `sequence_length` | `30` | Ventana de frames para inferencia |
| `prediction_horizon` | `10` | **Declarado pero sin uso** |
| `_max_history` | `sequence_length * 2 = 60` | Tamaño de cada deque |
| Red LSTM | `input_size=32, hidden_size=64, layers=2, dropout=0.2, bidirectional=True` | Arquitectura |
| `incident_head` | 5 clases: `accident, spin, off_track, contact, penalty` | Clasificación de incidente |
| Umbrales | `overtake_prob > 0.7` (inminente), `> 0.6` (candidato), incidente `max > 0.5` (tipo) | Derivaciones |
| `pred_pace * 200` | Escala de tiempo de vuelta | Desnormalización de ritmo |
| `_calculate_confidence` | `min(0.95, max(0.3, decisiveness))` | Tope de confianza |

### `FEATURE_NAMES` (orden exacto)
`position, time_behind_leader, time_behind_next, last_lap_time, best_lap_time, lap_distance, speed, fuel_fraction, battery_percent, tire_wear_front, tire_wear_rear, is_pitting, is_on_track, position_change, battle_intensity, gap_trend, track_temp, raining, is_fcy, lap_progress, sectors_completed, pace_delta, consistency, volatility, class_position, total_cars_in_class, stint_laps, pit_stop_count, penalties, cuts, has_incident, dummy`.

## Notas para la reescritura
- **PyTorch gordo**: `nn.LSTM` con `batch_first=True`, `nn.Linear`, `nn.Dropout`, `torch.sigmoid`, `torch.softmax`, `torch.tanh`, `torch.no_grad`, `torch.save/load` con dict. Equivalente en Rust/C++: burn/tch-rs; en C#: TorchSharp; el LSTM bidireccional de 2 capas debe replicarse o aproximarse.
- El diseño es **multi-head**: un LSTM compartido + 6 cabezas lineales; la salida etiquetada con orden fijo en `forward`. Mantener ese orden al portar.
- `load_model` usa `weights_only=True` (seguridad frente a pickle arbitrario); en otros lenguajes serializar pesos explícitamente.
- `_training_sequences`/`_training_targets` existen pero no reciben datos aquí; el entrenamiento real vive fuera (véase `lstm_data_collector.md`).
- `_car_history` es dict de `deque` — portar como colas circulares de tamaño fijo.
- Device: `"cuda"` condicional; en el puerto decidir detección de acelerador.

## Advertencias / puntos de riesgo
- **Bug real**: feature 13 (`is_on_track`) → `1.0 if hasattr and car.is_on_track else 1.0` — siempre vale 1.0; el branch `else` "0.0" es inalcanzable.
- `pred_position` se multiplica por `len(self._car_history)` (número de coches con histórico), no por una referencia de parrilla fija; si algún coche no tiene histórico, la escala varía.
- `prediction_horizon` se acepta en constructor pero nunca se usa — no asumir que configura los horizontes 5s/10s/30s (esos se derivan por resta fija: `pos`, `pos-1`, `pos-2`).
- El pacing `pred_pace < 0 → improving`, `> 0.5 → degrading` son umbrales mágicos.
- Inferencia síncrona: un tab en el hilo principal puede congelar la UI del autopilot; el lock protege lectura/escritura de `_predictions` pero no paraleliza.

→ Volver al [índice](README.md)