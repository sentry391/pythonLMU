# Servicio de configuración (`services/settings_service.py`)

## Propósito
Gestiona la configuración persistente de la aplicación en un único fichero JSON
(`config/settings.json`). Aplica valores por defecto, permite leer/escribir claves
genéricas y da propiedades tipadas para las URLs y el puerto del servidor de
overlays. También guarda la configuración de columnas de la tabla de standings.

## Rol en el sistema
- Lo consume la UI (ajustes) y cualquier módulo que necesite leer la URL de API,
  URL de WebSocket o puerto.
- Lo crea `ServiceInitializer` y lo expone en el dict de servicios.
- Se ejecuta bajo demanda (síncrono, sin hilo propio) cuando la UI llama a
  `load`/`save`/`get`/`set`.
- Dependencias: `json`, `os`, `dataclasses`, `loguru`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `ColumnConfig` (dataclass) | Columna de la tabla de standings: `header`, `width`, `display_index`. |
| `SettingsService` | Persistencia y acceso a la configuración. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `SettingsService.__init__(config_path="config/settings.json")` | Copia `DEFAULT_SETTINGS` y vacía `_standings_columns`. | `str` | — |
| `SettingsService.load()` | Carga el JSON del archivo y hace `update()` sobre los defaults. | — | — |
| `SettingsService.save()` | Crea el directorio si falta y escribe el JSON con `indent=2`. | — | — |
| `SettingsService.get(key, default=None)` | Valor genérico by clave. | `str, Any` | `Any` |
| `SettingsService.set(key, value)` | Escribe un valor genérico (sin guardar en disco). | `str, Any` | — |
| `SettingsService.lmu_api_url` (property) | URL de la API LMU. | — | `str` (default `"http://localhost:8080"`) |
| `SettingsService.lmu_ws_url` (property) | URL del WebSocket. | — | `str` (default `"ws://localhost:8080/ws"`) |
| `SettingsService.overlay_server_port` (property) | Puerto del servidor de overlays. | — | `int` (default `8081`) |
| `SettingsService.get_standings_columns()` | Configuración de columnas en memoria. | — | `List[ColumnConfig]` |
| `SettingsService.save_standings_columns(columns)` | Serializa columnas a dicts, las mete en `_settings["standings_columns"]` y hace `save()`. | `List[ColumnConfig]` | — |
| `SettingsService.get_class_filters()` | Filtros de clase de coche. | — | `Dict[str, bool]` |
| `SettingsService.set_class_filter(car_class, enabled)` | Marca filtro (clave en minúsculas) sin guardar. | `str, bool` | — |

## Funciones esenciales (explicación detallada)

### `load()`
- **Qué hace**: carga configuración persistida sobre los defaults.
- **Algoritmo/pasos**:
  1. Si existe `self._config_path`: abre en modo lectura, `json.load(f)`,
     `self._settings.update(loaded)` (los valores del fichero GANAN a los defaults,
     los no presentes se mantienen). Loguea info.
  2. Si no existe: log info "No config file, using defaults".
  3. Cualquier excepción → warning (la app sigue con defaults).
- **Por qué es imprescindible**: sin ella la app olvida toda la configuración.
- **Efectos secundarios**: nada fuera del objeto.

### `save()`
- **Qué hace**: persiste el estado actual.
- **Algoritmo/pasos**: `os.makedirs(os.path.dirname(path), exist_ok=True)`,
  escribe con `json.dump(self._settings, f, indent=2)`. Error → `logger.error`.
- **Por qué es imprescindible**: persistencia de configuración.

### `save_standings_columns(columns)`
- **Qué hace**: guarda columnas en memoria y en disco.
- **Algoritmo/pasos**: `_standings_columns = columns`;
  `_settings["standings_columns"] = [{"header": c.header, "width": c.width,
  "displayIndex": c.display_index} ...]`; después `self.save()`.
  Nota: la clave del JSON es `displayIndex` (camelCase), mientras el campo de la
  dataclass es `display_index`.
- **Por qué es imprescindible**: la tabla de standings necesita su layout.

### Propiedades tipadas (`lmu_api_url`, `lmu_ws_url`, `overlay_server_port`)
- Cada una hace `_settings.get("clave", "<default>")`. IMPORTANTE: los defaults de
  las propiedades NO coinciden con `DEFAULT_SETTINGS` (`lmu_api_url` default de
  property es `"http://localhost:8080"`; `lmu_ws_url` default `"ws://localhost:8080/ws"`;
  en `DEFAULT_SETTINGS` son `:6397` y `ws://localhost:6398` respectivamente). No
  afecta en la práctica porque el dict ya contiene los defaults, pero es un valor
  mágico inconsistente.

## Constantes / config relevante — `DEFAULT_SETTINGS`
```json
{
  "lmu_api_url": "http://localhost:6397",
  "lmu_ws_url": "ws://localhost:6398",
  "overlay_server_port": 8081,
  "autopilot_interval": 10,
  "autopilot_random_mode_interval": [8, 15],
  "class_filters": {"hypercar": true, "lmp2": true, "lmp3": true, "gt3": true, "gte": true},
  "banner_settings": {"title_size": 48, "message_size": 32, "duration": 10}
}
```
- Claves adicionales usadas por otros métodos: `standings_columns`,
  `class_filters` (sobrescritos por `set_class_filter`, clave en minúsculas).

## Notas para la reescritura
- Formato: JSON plano (fácil de duplicar en cualquier lenguaje).
- `_settings` NO es persistente en `set()`/`set_class_filter()`: solo
  `save()`/`save_standings_columns()` escriben el fichero. `set()` olvida el
  cambio si no va seguido de `save()`.
- `DEFAULT_SETTINGS.copy()` es una copia SUPERFICIAL: los sub-dicts
  (`class_filters`, `banner_settings`) se comparten con el default. Mutar
  `_settings["class_filters"]["gt3"]` muta también `DEFAULT_SETTINGS`.
- En otros lenguajes: `System.Text.Json`/`Jackson`/`serde` para el JSON; un simple
  file de configuración.

## Advertencias / puntos de riesgo
- **Copia superficial**: `DEFAULT_SETTINGS.copy()` comparte los diccionarios
  anidados; los cambios en los sub-dictos contaminan los defaults globales.
- Defaults inconsistentes entre `DEFAULT_SETTINGS` y las properties
  (`lmu_api_url` property default `:8080`, dict default `:6397`).
- `set()` y `set_class_filter()` NO guardan en disco: hay que llamar `save()`
  manualmente (posible fuente de cambios perdidos).
- `set_class_filter()` usa `car_class.lower()` como clave: el filtro de la UI debe
  pasar la clase en minúsculas o se creará una clave duplicada.

→ Volver al [índice](README.md)