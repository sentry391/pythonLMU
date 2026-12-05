# Auto Session (beta.3)

Modo de realización predeterminado para instalaciones nuevas. Las preferencias
guardadas de instalaciones existentes no se migran por la fuerza: se puede
seleccionar Auto Session en el desplegable Modo de realización.

- Entrenamientos: puntuación por mejoras de tiempo y rotación de pilotos, con
  compensación de categorías disponibles.
- Clasificación: puntuación por vuelta rápida, pole y ganancias de parrilla
  por categoría. Mantiene la protección existente de la vuelta relevante.
- Carrera: perfiles de formación, salida, desarrollo, lucha intensa y final.
  Las últimas vueltas se detectan por fase o por los últimos 120 s de un
  reloj válido. La compensación por categoría es acotada, no una cuota rígida.
- Estado desconocido o no verde: perfil Balanced conservador.
- Se conserva el filtro de coches en boxes, protección de planos, preferencias,
  anclajes y los intervalos elegidos por el usuario. No se fuerza un plano de
  un coche estacionado en parrilla si no puede verificarse su elegibilidad.
- Los perfiles manuales de carrera usan pesos de presets; Custom conserva
  los pesos editables. Practice/Qualifying mantienen su algoritmo deportivo
  especializado.
- Auto Session usa selección convencional, sin ML/LSTM en el ranking activo.
  La recopilación y la observación adaptativa siguen siendo independientes.
- El modo autónomo utiliza la misma configuración y lógica de selección.

El panel principal ofrece un único botón para iniciar/detener ambos autopilotos,
con estado individual visible. Si solo uno está activo, el botón inicia el
que falta. Durante una repetición gestionada, no se permite el cambio.
Los modos manuales, pesos, intervalos y controles separados están en
Configuración avanzada. La recopilación experimental y el diagnóstico
editorial conservan sus propios apartados plegables.

Los umbrales y la compensación son iniciales y requieren validación en vivo.
