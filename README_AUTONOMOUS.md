# LMU Broadcasting - Sistema de Autoaprendizaje

Sistema autónomo de broadcasting para Le Mans Ultimate con capacidades de autoaprendizaje mediante machine learning.

## Tabla de Contenidos

1. [Visión General](#visión-general)
2. [Arquitectura](#arquitectura)
3. [Requisitos e Instalación](#requisitos-e-instalación)
4. [Configuración](#configuración)
5. [Ejecución](#ejecución)
6. [Flujo de Aprendizaje](#flujo-de-aprendizaje)
7. [Interpretación de Métricas](#interpretación-de-métricas)
8. [Troubleshooting](#troubleshooting)
9. [Ejemplo de Salida](#ejemplo-de-salida)
10. [Roadmap de Mejoras](#roadmap-de-mejoras)

---

## Visión General

Este sistema extiende el broadcasting automático de LMU con capacidades de aprendizaje. En lugar de reglas estáticas, el sistema:

- **Observa** las decisiones de broadcasting
- **Evalúa** si fueron buenas o malas
- **Aprende** patrones que funcionan mejor
- **Mejora** progresivamente su rendimiento

### Características Principales

- 🎯 Selección automática de piloto a enfocar
- 📹 Cambio automático de cámaras
- 📊 Evaluación de decisiones en tiempo real
- 🧠 Aprendizaje de patrones de audiencia
- 📈 Dashboard de métricas y visualizaciones
- 💾 Persistencia de modelos para reuse

---

## Arquitectura

```
┌─────────────────────────────────────────────────────────────┐
│                    LMU Broadcasting                        │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────┐  │
│  │ LMU Client   │───▶│ RaceData     │───▶│  Telemetry   │  │
│  │ (REST/WS)    │    │ Service      │    │  Service    │  │
│  └──────────────┘    └──────────────┘    └──────────────┘  │
│                            │                                 │
│                            ▼                                 │
│  ┌──────────────────────────────────────────────────────┐  │
│  │              AUTOPILOTOS V2 (con aprendizaje)          │  │
│  │  ┌─────────────────────┐  ┌─────────────────────┐   │  │
│  │  │  DriverAutopilotV2   │  │  CameraAutopilotV2   │   │  │
│  │  └──────────┬──────────┘  └──────────┬──────────┘   │  │
│  │             │                       │               │  │
│  │             ▼                       ▼               │  │
│  │  ┌──────────────────────────────────────────────┐   │  │
│  │  │              CORE (Aprendizaje)                │   │  │
│  │  │  ┌────────────┐ ┌────────────┐ ┌────────────┐ │   │  │
│  │  │  │  Feature  │ │  Feedback  │ │  Learning  │ │   │  │
│  │  │  │ Extractor │ │ Evaluator  │ │   Engine   │ │   │  │
│  │  │  └────────────┘ └────────────┘ └────────────┘ │   │  │
│  │  └──────────────────────────────────────────────┘   │  │
│  └──────────────────────────────────────────────────────┘  │
│                            │                                 │
│                            ▼                                 │
│  ┌──────────────────────────────────────────────────────┐  │
│  │                 LearningDashboard                        │  │
│  │  - Gráficos  - Reportes HTML  - Estadísticas Live     │  │
│  └──────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────┘
```

### Componentes

| Componente | Descripción |
|------------|-------------|
| `feature_extractor.py` | Extrae 30 características numéricas del estado de carrera |
| `feedback_evaluator.py` | Evalúa decisiones y genera scores de feedback |
| `learning_engine.py` | Motor ML con RandomForest para predicciones |
| `camera_autopilot_v2.py` | Cámaras con aprendizaje |
| `driver_autopilot_v2.py` | Pilotos con aprendizaje |
| `metrics_dashboard.py` | Dashboard de métricas y visualizaciones |

---

## Requisitos e Instalación

### Requisitos Mínimos

- Python 3.10+
- pip
- ~500MB de espacio en disco

### Requisitos para ML Completo (Opcional)

```bash
pip install numpy scikit-learn matplotlib seaborn
```

### Instalación

```bash
# Clonar o descargar el proyecto
cd PYTHON-LMUBROADCASTING

# Instalar dependencias básicas
pip install -r requirements.txt

# (Opcional) Instalar dependencias de ML
pip install numpy scikit-learn matplotlib seaborn

# Verificar instalación
python -m src.main_autonomous --help
```

---

## Configuración

### Variables de Entorno

| Variable | Default | Descripción |
|----------|---------|-------------|
| `LMU_API_URL` | `http://localhost:6397` | URL de la API de LMU (REST) |
| `LMU_WS_URL` | `ws://localhost:6398` | URL del WebSocket de LMU |
| `MODEL_DIR` | `models` | Directorio para guardar modelos |
| `REPORTS_DIR` | `reports` | Directorio para reportes |
| `LEARNING_ENABLED` | `true` | Habilitar/deshabilitar aprendizaje |
| `DRIVER_INTERVAL` | `10` | Segundos entre cambios de piloto |
| `CAMERA_INTERVAL` | `30` | Segundos entre cambios de cámara |

### Archivo .env (Opcional)

```bash
# Crear archivo .env
cat > .env << EOF
LMU_API_URL=http://localhost:6397
MODEL_DIR=models
REPORTS_DIR=reports
LEARNING_ENABLED=true
DRIVER_INTERVAL=10
CAMERA_INTERVAL=30
EOF
```

---

## Ejecución

### Modo Demo (Sin LMU)

```bash
python -m src.main_autonomous --mock
```

### Modo Real (Requiere LMU ejecutándose)

```bash
python -m src.main_autonomous
```

### Modo Debug

```bash
python -m src.main_autonomous --debug
```

### Reset de Aprendizaje

```bash
# Reset completo y empezar desde cero
python -m src.main_autonomous --mock --reset-learning
```

### Usando el Batch File

```batch
start_autonomous.bat
```

---

## Flujo de Aprendizaje

### 1. Extracción de Características

Cada ciclo de decisión, el sistema extrae 30 características del estado de carrera:

```python
features = {
    # Posición
    'gap_to_leader': 0.25,      # Normalizado 0-1
    'gap_to_next': 0.15,
    'leader_gap': 0.05,
    'battle_count': 0.33,
    
    # Estrategia
    'pit_stop_probability': 0.7,
    'tire_degradation': 0.45,
    
    # Condiciones
    'race_time_ratio': 0.5,
    'weather_code': 0.0,  # 0=dry, 0.5=wet, 1=rain
    
    # ... (30 características totales)
}
```

### 2. Decisión con ML

```
┌─────────────┐
│  Estado    │
│  Carrera   │
└─────┬───────┘
      │
      ▼
┌─────────────┐     ┌─────────────┐
│  Feature   │────▶│   ML Model  │
│  Extract   │     │ (RandomForest)
└─────────────┘     └──────┬──────┘
                           │
                    ┌──────▼──────┐
                    │  Predicción  │
                    │  + Confianza │
                    └──────┬──────┘
                           │
              ┌────────────┴────────────┐
              │                         │
              ▼ Confianza >= 0.7       ▼ Confianza < 0.7
     ┌───────────────┐         ┌───────────────┐
     │ Usar predicción│         │ Fallback a    │
     │ del modelo ML  │         │ lógica estática│
     └───────────────┘         └───────────────┘
```

### 3. Evaluación de Feedback

Después de cada decisión, el sistema evalúa el resultado:

**Para cámaras:**
| Evento | Score |
|--------|-------|
| Capturó adelantamiento | +0.3 |
| Capturó incidente | +0.3 |
| Mostró pit stop | +0.2 |
| Mostró batalla | +0.2 |
| Mostró líder sin acción | -0.2 |

**Para pilotos:**
| Evento | Score |
|--------|-------|
| Piloto adelantó mientras estaba enfocado | +0.3 |
| Piloto mejoró tiempo | +0.1 |
| Hubo incidente cerca | +0.2 |
| Piloto en batalla cerrada | +0.2 |
| Piloto en pits | -0.2 |
| Piloto cayó posiciones | -0.1 |

### 4. Entrenamiento del Modelo

```
Memoria (máx 1000 experiencias)
        │
        ▼
┌───────────────────┐
│  100+ muestras?    │
└────────┬──────────┘
         │
    ┌────┴────┐
    │   SÍ    │    NO
    └────┬────┘   │
         │         │
         ▼         │
┌─────────────────┐│
│  Entrenar modelo ││
│  RandomForest    ││
└────────┬─────────┘│
         │           │
         ▼           │
┌─────────────────┐   │
│ Guardar modelo  │   │
│ en disco        │   │
└─────────────────┘   │
```

---

## Interpretación de Métricas

### Dashboard de Estadísticas

```
╔══════════════════════════════════════════════╗
║     LMU BROADCASTING - LEARNING STATS         ║
╠══════════════════════════════════════════════╣
║  Total Decisions:    1234                        ║
║  Successes:          987                          ║
║  Accuracy:          80.0%                        ║
║  Avg Feedback:      0.72                         ║
╠══════════════════════════════════════════════╣
║  By Type:                                     ║
║    - camera: 500 decisions, 82.0% accuracy    ║
║    - driver: 734 decisions, 78.5% accuracy    ║
╚══════════════════════════════════════════════╝
```

### Significado de Métricas

| Métrica | Significado | Valor Ideal |
|---------|-------------|-------------|
| **Accuracy** | Porcentaje de decisiones exitosas | > 70% |
| **Avg Feedback** | Score medio (0-1) de feedback | > 0.6 |
| **ML vs Fallback** | Ratio de decisiones ML | Creciendo |
| **Overtakes Captured** | Adelantamientos filmados | Depende de la carrera |

### Importancia de Características

El modelo aprende qué características son más importantes:

```
battle_intensity        ████████████████ 0.152
gap_to_next            ██████████████    0.134
pit_stop_probability   ██████████        0.098
race_time_ratio        ████████          0.076
...
```

---

## Troubleshooting

### Problemas Comunes

#### 1. "scikit-learn not available"

```bash
# Solución: Instalar dependencias de ML
pip install numpy scikit-learn
```

#### 2. "Connection refused" a LMU

```bash
# Verificar que LMU esté ejecutándose
# Usar modo mock para pruebas
python -m src.main_autonomous --mock
```

#### 3. Modelo no mejora

```bash
# El modelo necesita ~100 decisiones para empezar a mejorar
# Verificar que hay suficientes datos
# O forzar reset si hay datos corruptos
python -m src.main_autonomous --reset-learning
```

#### 4. Error de memoria

```
# Reducir memoria de experiencias
# Editar src/autopilot/driver_autopilot_v2.py
self._learning_engine = LearningEngine(max_memory=500)  # Default: 1000
```

### Modo Verbose

```bash
# Para debugging detallado
python -m src.main_autonomous --debug --mock
```

---

## Ejemplo de Salida

### Inicio del Sistema

```
2026-03-24 10:00:00 | INFO     | [System] Initializing components...
2026-03-24 10:00:00 | INFO     | [System] Using MOCK LMU client
2026-03-24 10:00:00 | INFO     | [System] Learning engine initialized
2026-03-24 10:00:00 | INFO     | [System] Driver autopilot V2 initialized (learning: True)
2026-03-24 10:00:00 | INFO     | [System] Camera autopilot V2 initialized (learning: True)

╔══════════════════════════════════════════════════════════╗
║                  AUTONOMOUS BROADCASTING                  ║
╠══════════════════════════════════════════════════════════╣
║  Driver Autopilot:  ENABLED  (with learning)                ║
║  Camera Autopilot: ENABLED  (with learning)                ║
╚══════════════════════════════════════════════════════════╝
```

### Decisiones en Tiempo Real

```
2026-03-24 10:05:32 | INFO     | [DriverAutopilotV2] Decision feedback: 0.80 - ['Driver overtook 1 car(s)']
2026-03-24 10:06:15 | INFO     | [CameraAutopilotV2] Decision feedback: 0.70 - ['Captured 1 overtake(s)']
2026-03-24 10:07:45 | WARNING  | [DriverAutopilotV2] Focused car pitting, switching early
```

### Estadísticas Interactivas

```
> d
[Driver Autopilot Stats]
  Total decisions: 156
  ML decisions: 89
  Fallback: 67
  Avg feedback: 0.74
  Overtakes captured: 23
```

---

## Roadmap de Mejoras

### Fase 1: Estabilización (Completado ✅)
- [x] Extracción de características base
- [x] Feedback evaluation
- [x] RandomForest model
- [x] Persistencia de modelos

### Fase 2: Mejora de ML
- [ ] Implementar XGBoost/LightGBM
- [ ] Deep Learning para sequence modeling
- [ ] A/B testing de estrategias
- [ ] Transfer learning entre sesiones

### Fase 3: Integración Avanzada
- [ ] Detección de incidentes con OpenCV
- [ ] Integración con chat de Twitch para feedback humano
- [ ] Predicción de eventos futuros
- [ ] Análisis de sentimiento

### Fase 4: Optimización
- [ ] GPU acceleration para inferencia
- [ ] Caching inteligente
- [ ] Parallel training
- [ ] Model compression

---

## Contribuir

Para contribuir al proyecto:

1. Fork el repositorio
2. Crear branch para feature (`git checkout -b feature/nueva-caracteristica`)
3. Commit cambios (`git commit -am 'Añadir nueva característica'`)
4. Push al branch (`git push origin feature/nueva-caracteristica`)
5. Crear Pull Request

---

## Licencia

MIT License - Ver archivo LICENSE para más detalles.

---

## Autores

LMU Broadcasting Team

## Enlaces

- [Repositorio](https://github.com/)
- [Documentación](docs/)
- [Issues](https://github.com/issues)
