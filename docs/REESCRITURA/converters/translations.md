# Soporte de traducciones (`translations.py`)

## Propósito
Sistema simple de traducción ES/EN para la interfaz. Define la clase `Translator`
con dos idiomas (`ES`, `EN`) y un diccionario clave→texto por idioma, y el método
`tr(key)` que devuelve la traducción (o la propia clave si no existe).

## Rol en el sistema
- Es una utilidad autónoma; **no se usa** desde `main.py`, `main_autonomous.py` ni
  ningún otro módulo del sistema según el código actual.
- Se ejecutaría bajo demanda (instanciación y llamadas a `tr()`).
- Dependencias: ninguna (Python estándar).

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `Translator` | Traductor clave→texto con idioma activo y tablas de traducción. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `Translator.__init__` | Guarda el idioma y construye las tablas de traducción. | `language="ES"` | — |
| `Translator._init_translations` | Rellena `self.translations` con los dict `EN` y `ES`. | — | — |
| `Translator.tr` | Traduce una clave al idioma activo. | `key` | `str` |

## Funciones esenciales (explicación detallada)

### `Translator.tr(key)`
- **Qué hace**: devuelve el texto traducido de `key` en el idioma activo.
- **Algoritmo/pasos**: `self.translations.get(self.language, self.translations[self.EN]).get(key, key)`.
  Si el idioma no existe, cae a `EN`; si la clave no existe, devuelve la propia
  clave (passthrough).
- **Por qué es imprescindible**: es el único punto de resolución de texto.

## Tabla de traducciones (claves comunes)
| Clave (EN) | EN | ES |
|---|---|---|
| `Driver Autopilot` | Driver Autopilot | Piloto Autopiloto |
| `Camera Autopilot` | Camera Autopilot | Cámara Autopiloto |
| `Mode` | Mode | Modo |
| `Random Mode` | Random Mode | Modo Aleatorio |
| `ML Mode` | ML Mode | Modo ML |
| `Reset ML` | Reset ML | Reiniciar ML |
| `LSTM Mode` | LSTM Mode | Modo LSTM |
| `Stats` | Stats | Estadísticas |
| `Lock Focus` | Lock Focus | Bloquear Foco |
| `Good Choice` / `Bad Choice` | ... | Buena Elección / Mala Elección |
| `Camera` | Camera | Cámara |
| `LMU Overlays` | LMU Overlays | Overlays LMU |
| `Open LMU Control Panel` | ... | Abrir Panel LMU |
| `Open LMU Overlay Display` | ... | Abrir Display Overlays |
| `Race Flags` / `FCY` / `Safety Car` | ... | Banderas / FCY / Auto Seguridad |
| `Auto Replay` | ... | Reproducción Auto |
| `Alert Accident Auto-Focus` | ... | Alerta Accidente Auto-Foco |
| `Test Replay` / `Offset` | ... | Probar Reproducción / Offset |
| `Custom Overlays` | ... | Overlays Personalizados |
| `Banner Overlay` / `Standings Overlay` | ... | Banner Overlay / Standings Overlay |
| `Focused Car Overlay` | ... | Coche Foco Overlay |
| `Learning Stats` / `Incidents` / `Clear` | ... | Estadísticas Aprendizaje / Incidentes / Limpiar |
| `Top Candidates` | ... | Top Candidatos |
| `Hypercar` / `LMP2` / `LMP3` / `GT3` / `GTE` | (iguales) | (iguales) |

## Constantes / config relevante
- Constantes de clase: `Translator.ES = "ES"`, `Translator.EN = "EN"`.
- Idioma por defecto del constructor: `"ES"`.
- Las claves están en inglés; el diccionario `ES` traduce el texto de la UI.

## Notas para la reescritura
- Sin dependencias externas: trivial de portar (un `Map<String, Map<String,
  String>>` o archivo JSON por idioma en cualquier lenguaje).
- Las claves son las que se usan como identificadores (keys) de la UI; en una
  reescritura conviene extraerlas a un fichero `.po`/`.json` para i18n estándar.

## Advertencias / puntos de riesgo
- Los textos reales de la UI (`main.py`) están **hardcodeados** en español e
  inglés (p. ej. "Driver Autopilot: ON", "¿Estás seguro...") y NO pasan por
  `Translator` en el código actual — este módulo es infraestructura preparada
  pero sin consumo.
- `tr` es case-sensitive: `"Stats"` ≠ `"stats"`.

→ Volver al [índice](README.md)