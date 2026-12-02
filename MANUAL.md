# LMU Broadcasting - Manual de Usuario

## Índice

1. [Interfaz Principal](#1-interfaz-principal)
2. [Panel de Controles](#2-panel-de-controles)
3. [Panel de Clasificación](#3-panel-de-clasificación)
4. [Panel de Banderas](#4-panel-de-banderas)
5. [Panel de Replay](#5-panel-de-replay)
6. [Overlays Personalizados](#6-overlays-personalizados)
7. [Menú](#7-menú)
8. [Atajos de Teclado](#8-atajos-de-teclado)
9. [Solución de Problemas](#9-solución-de-problemas)

---

## 1. Interfaz Principal

### 1.1 Layout General

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│  LMU Broadcasting Control Panel                              ─── □ X │
├────────────────────────────────────────────────────────────────────────────────────────┤
│  Archivo  Ver  Herramientas  Ayuda                             [Menu] │
├────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                    │
│  ┌───────────────────────────────────────────────────────────────[Filtros]│
│  │ ☑ Hypercar  ☑ LMP2  ☑ LMP3  ☑ GT3  ☑ GTE                 │
│  └───────────────────────────────────────────────────────────────[── ───]│
│                                                                    │
│  ┌─────────────────────────────────────────────────────────────[Standings]│
│  │ Pos # Driver      Clase  Gap L  Gap N  Mejor  Última  Δ   V  Pit  Neum  km/h│
│  │  1  #33  V. Rossi  Hypercar  0.000  -0.821  1:42.1  1:43.2  -   298  No  85%  312│
│  │  2  #44  M. Serna Hypercar  0.821  -1.234  1:42.8  1:43.5  -   297  No  82%  308│
│  │ ...                                                           │
│  └─────────────────────────────────────────────────────────────[─────]│
│                                                                    │
│  ┌─────────────────────────────────────────────────────────────[Controles]│
│  │ Driver [ON]  Camera [ON]  Modo:Balanced  🎲  ML  ↺  LSTM  📊 🔒 │ │
│  └─────────────────────────────────────────────────────────────[─────────]│
│                                                                    │
│  ┌─────────────────────────────────────────────────────────────[Feedback]│
│  │ 👍 Buena elección   👎 Mala elección                       │ │
│  └─────────────────────────────────────────────────────────────[────────]│
│                                                                    │
│  [Panel Izquierdo]                                  [Panel Derecho] │
│  ┌──────────────────┐                              ┌──────────────────┐│
│  │ Camera          │                              │ LMU Overlays     │ │
│  │ [Cinematic]     │                              │ [Open Control]   │ │
│  │ [Helicopter]   │                              │ [Open Display]   │ │
│  │ [Track]       │                              │                 │ │
│  └──────────────────┘                              └──────────────────┘│
│                                                                    │
│  ┌──────────────────┐                              ┌──────────────────┐│
│  │ Race Flags      │                              │ Custom Overlays │ │
│  │ [FCY] [Safety]  │                              │ ☑ Banner       │ │
│  │                 │                              │ ☑ Standings    │ │
│  │ Auto Replay     │                              │ ☐ Focused     │ │
│  │ [Auto-Focus]   │                              │ ☐ Learning    │ │
│  │ [Test Replay]  │                              │                 │ │
│  │ Offset: [5]s   │                              │                 │ │
│  └──────────────────┘                              └──────────────────┘│
│                                                                    │
│  ┌─────────────────────────────────────────────────────────────[Incidentes]│
│  │ Incidentes              [Clear]                              │
│  │ • 00:15:23 - Spin #33 (Lap 3)                      │
│  │ • 00:22:45 - Crash #12 (Lap 5)                       │
│  └─────────────────────────────────────────────────────────────[─────────]│
└────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Panel de Controles

### 2.1 Botones Principales

| Botón | Nombre | Descripción | Estado Normal |
|------|--------|------------|--------------|
| `Driver` | Driver Autopilot | Activa/desactiva la selección automática de pilotos | OFF (rojo) / ON (verde) |
| `Camera` | Camera Autopilot | Activa/desactiva el control automático de cámara | OFF (rojo) / ON (verde) |

### 2.2 Modo de Autopilot

| Opción | Descripción |
|--------|------------|
| `Balanced` | Modo por defecto - equilibrio entre acción y estabilidad |
| `LeaderOnly` | Solo enfocar al líder de la carrera |
| `MaxAction` | Máximo contenido - enfocar batallas y adelantamientos |
| `WholeGrid` | Incluir todo el grid en las decisiones |

### 2.3 Botones de Modo

| Botón | Nombre | Función | Tooltip |
|------|--------|--------|--------|
| `🎲` | Random Mode | Selecciona pilotos aleatoriamente del top 5 | "Random Mode" |
| `ML` | Machine Learning | Activa el modelo de aprendizaje ML | "ML Mode" (solo si está disponible) |
| `↺` | Reset Learning | Reinicia los datos de aprendizaje | "Reset ML" |
| `LSTM` | LSTM Mode | Activa predicciones LSTM(requiere `LMU_USE_LSTM=true`) | "LSTM Mode" |
| `📊` | Statistics | Muestra estadísticas de aprendizaje | "Learning Stats" |
| `🔒` | Lock Focus | Bloquea el piloto actual para evitar cambios | "Lock focus" |

### 2.4 Botones de Feedback ML

| Botón | Color | Función |
|------|-------|--------|
| `👍 Buena elección` | Verde | Registra feedback positivo para el piloto enfocado |
| `👎 Mala elección` | Rojo | Registra feedback negativo para el piloto enfocado |

**Importante**: El feedback ayuda al sistema de ML a aprender de tus decisiones manuales.

---

## 3. Panel de Clasificación

### 3.1 Filtros de Clase

| Checkbox | Clase | Descripción |
|---------|-------|------------|
| `Hypercar` | Hypercar | Coches Hypercar |
| `LMP2` | LMP2 | Prototipos LMP2 |
| `LMP3` | LMP3 | Prototipos LMP3 |
| `GT3` | GT3 | Coches GT3 (Ferrari, Porsche, etc.) |
| `GTE` | GTE | Coches GTE/Amateur |

### 3.2 Tabla de Clasificación

| Columna | Descripción |
|---------|------------|
| `Pos` | Posición en carrera |
| `#` | Número del coche |
| `Driver` | Nombre del piloto |
| `Clase` | Clase del coche |
| `Gap L` | Diferencia respecto al líder |
| `Gap N` | Diferencia respecto al siguiente |
| `Mejor` | Mejor vuelta |
| `Última` | Última vuelta |
| `Δ` | Delta de vuelta (verde=positivo, rojo=negativo) |
| `V` | Velocidad actual (km/h) |
| `Pit` | Estado de boxes (Si/No) |
| `Neum` | Estado de neumáticos (%) |
| `km/h` | Velocidad |
| `Equipo` | Nombre del equipo |
| `Stops` | Número de paradas en boxes |

### 3.3 Acciones en la Tabla

- **Doble clic** en una fila: enfocar manualmente ese coche
- **Seleccionar fila**: ver detalles del coche

---

## 4. Panel de Banderas

### 4.1 Botones de Banderas

| Botón | Nombre | Descripción | Efecto |
|-------|--------|-------------|-------|
| `FCY` | Full Course Yellow | bandera amarilla en todo el circuito | Congela la selección automática y enfoca pilotos más seguros |
| `Safety Car` | Safety Car | Coche de seguridad en pista | Desactiva el autopilot y enfoca el safety car |

### 4.2 Comportamiento

- **FCY activo**: El sistema congela el enfoque y prioriza pilotos seguros
- **Safety Car activo**: El autopilot se pausa automáticamente

---

## 5. Panel de Auto Replay

### 5.1 Botones de Replay

| Botón | Nombre | Descripción |
|-------|--------|-------------|
| `[ALERT]` | Accident Auto-Focus | Reproduce automáticamente cuando detecta un accidente |
| `Test Replay` | Test Replay | Ejecuta un replay de prueba |

### 5.2 Configuración de Replay

| Control | Nombre | Descripción | Rango |
|---------|--------|-------------|-------|
| `Offset` | Segundos de offset | Segundos a retroceder antes del incidente |

---

## 6. Overlays Personalizados

### 6.1 Botones de Overlays

| Botón | Descripción | Estado Inicial |
|------|-------------|----------------|
| `Banner Overlay` | Muestra banner de información | OFF |
| `Standings Overlay` | Muestra clasificación en overlay | OFF |
| `Focused Car Overlay` | Muestra el piloto enfocado | OFF |
| `Learning Stats Overlay` | Muestra estadísticas de ML | OFF |

### 6.2 Acciones

- **Clic simple**: Activa/desactiva el overlay
- **Color verde**: Overlay activo
- **Color gris**: Overlay inactivo

---

## 7. Panel de Incidentes

### 7.1 Lista de Incidentes

Cada incidente muestra:
- **Hora** del incidente
- **Tipo** (spin, crash, etc.)
- **Coche** involucrado
- **Vuelta** en que ocurrió

### 7.2 Botones

| Botón | Función |
|------|---------|
| `Clear` | Limpia la lista de incidentes |

---

## 8. Menú

### 8.1 Archivo

| Opción | Descripción |
|-------|-------------|
| `Exit` | Cierra la aplicación |

### 8.2 Ver

| Opción | Descripción |
|-------|-------------|
| `Learning Statistics` | Muestra ventana de estadísticas |

### 8.3 Herramientas

| Opción | Descripción |
|-------|-------------|
| `Toggle Banner Overlay` | Muestra/oculta banner |
| `Toggle Standings Overlay` | Muestra/oculta clasificación |
| `Toggle Focused Car Overlay` | Muestra/oculta piloto enfocado |

### 8.4 Ayuda

| Opción | Descripción |
|-------|-------------|
| `About` | Información de la aplicación |

---

## 9. LMU Overlays

### 9.1 Botones de LMU

| Botón | Descripción |
|-------|-------------|
| `Open LMU Control Panel` | Abre el panel de control de LMU |
| `Open LMU Overlay Display` | Abre la pantalla de overlays de LMU |

---

## 10. Atajos de Teclado

| Atajo | Acción |
|-------|--------|
| `Ctrl+Q` | Salir de la aplicación |
| `Ctrl+S` | Alternar Standings Overlay |
| `Ctrl+B` | Alternar Banner Overlay |
| `Ctrl+F` | Alternar Focused Car Overlay |
| `Espacio` | Pausar/Reanudar autopilot |

---

## 11. Solución de Problemas

### 11.1 Problemas Comunes

| Problema | Solución |
|----------|---------|
| Driver Autopilot no responde | Verificar conexión con servidor LMU |
| ML no está disponible | Instalar dependencias de ML (`scikit-learn`, `numpy`) |
| LSTM no funciona | Establecer variable `LMU_USE_LSTM=true` |
| No hay datos en tabla | Verificar conexión y sesión activa |
| Buttons no responden | Verificar que no hay errores en consola |

### 11.2 Indicadores de Estado

| Indicador | Color | Significado |
|----------|-------|------------|
| `Driver` | Verde | Autopilot activo |
| `Driver` | Rojo | Autopilot detenido |
| `ML` | Verde | ML aprendido |
| `ML` | Rojo | ML no disponible |
| `LSTM` | Morado | LSTM activo |
| `LSTM` | Gris | LSTM no disponible |

### 11.3 Log

Los mensajes de log aparecem en consola con el prefijo:
- `[DriverAutopilot]` - Sistema de piloto automático
- `[CameraAutopilot]` - Sistema de cámara
- `[MainWindow]` - Interfaz principal
- `[ReplayHandler]` - Sistema de replay
- `[IncidentHandler]` - Detección de incidentes

---

## 12. Configuración Avanzada

### 12.1 Variables de Entorno

| Variable | Descripción | Valores |
|----------|-------------|---------|
| `LMU_USE_LSTM` | Habilitar LSTM | `true` / `false` |
| `LMU_HOST` | Servidor LMU | IP del servidor |
| `LMU_PORT` | Puerto LMU | Puerto (default: 8080) |

### 12.2 Opciones de Configuración

En el archivo de configuración o código:
- `interval`: Segundos entre decisiones (default: 10)
- `cooldown_seconds`: Tiempo mínimo de enfoque (default: 40)
- `intensity_threshold`: Umbral de intensidad (default: 0.8)
- `ml_confidence_threshold`: Umbral de confianza ML (default: 0.2)

---

## 13. Glosario

| Término | Descripción |
|---------|------------|
| **Autopilot** | Sistema automático de selección |
| **FCY** | Full Course Yellow - bandera amarilla en todo el circuito |
| **Focus** | Coche actualmente enfocado |
| **ML** | Machine Learning |
| **LSTM** | Long Short-Term Memory (red neuronal) |
| **Replay** | Reproducción de un momento de la carrera |
| **Offset** | Segundos a retroceder en un replay |
| **Overlay** | Capa de información superpuesta |
| **Telemetry** | Datos de telemetría del coche |
| **Incident** | Incidente (accidente, spin, etc.) |

---

*Documento actualizado: Abril 2026*
*Versión: LMU Broadcasting v2.x*