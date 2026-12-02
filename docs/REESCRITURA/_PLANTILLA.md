# PLANTILLA — Cómo documentar cada módulo

Documentación de reescritura: sirve para rehacer este sistema en otro lenguaje.
Todo en **español**. Sé **exacto**: lee el código real y usa nombres/signaturas
reales. No inventes funciones que no existan. Si algo no está claro, descríbelo
con lo que veas en el código.

## Estructura obligatoria de cada documento

```markdown
# <Nombre módulo> (`<ruta relativa desde src/>`)

## Propósito
1-4 líneas: qué hace y por qué existe.

## Rol en el sistema
- Qué lo consume / qué consume él.
- Cuándo se ejecuta (hilo propio, bucle, evento, bajo demanda).
- Dependencias importantes (otros módulos, bibliotecas).

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| (una fila por método/clase con `Nombre.Clase.metodo` o `metodo()`) | | | |

Incluye TODAS las funciones relevantes: públicas y helpers privados que importen.
Si el archivo tiene muchas (p. ej. >15), agrupa en varias tablas por tema.

## Funciones esenciales (explicación detallada)
Para CADA función imprescindible para el funcionamiento del módulo:
- **Qué hace**: descripción.
- **Algoritmo/pasos**: los pasos concretos que sigue el código (bucles, umbrales,
  condiciones, pesos, ecuaciones, temporizadores).
- **Por qué es imprescindible**: qué pasaría si faltara.
- **Efectos secundarios**: eventos que publica, datos que escribe, sleeps, hilos.

## Constantes / config relevante
Nombres de constantes, flags, umbrales y su valor concreto.

## Notas para la reescritura
- Dependencias de bibliotecas específicas (PyQt6, numpy, pandas, scikit-learn,
  torch, websockets, requests) y qué uso se hace de ellas.
- Particularidades del lenguaje (hilos Python/venv, dicts, typing).
- Sugerencias de equivalencias en otros lenguajes si es obvio.

## Advertencias / puntos de riesgo
Cosas frágiles o poco obvias (globals, condiciones de carrera, valores mágicos).
```

## Reglas
1. Todo documento empieza con el `#` de arriba (adaptar nombre).
2. Usa tablas markdown. Código inline con backticks.
3. No dupliques código fuente completo: referencia funciones y explica algoritmos.
4. Si un módulo es trivially pequeño (una clase de 30 líneas), igual haz las
   secciones, breves.
5. Al final de cada documento añade: `→ Volver al [índice](README.md)`
