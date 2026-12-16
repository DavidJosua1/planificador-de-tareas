# CLAUDE.md — Planificador inteligente de tareas

Este archivo es el contexto del proyecto para Claude Code. Léelo completo antes de cualquier cambio.

## Qué es el proyecto

Un planificador diario que arma el horario óptimo de un usuario con **CP-SAT (Google OR-Tools)**. Considera:

- prioridad, urgencia y fechas límite,
- clases y eventos fijos,
- dependencias entre tareas,
- el **nivel de energía del usuario a cada hora**, con la curva E(t).

Además:

- estima la **probabilidad de cumplir cada plazo** con una simulación de Monte Carlo,
- **aprende las duraciones reales** del usuario para corregir la falacia de planificación.

Proyecto académico de Ingeniería de Sistemas (UNAP, Puno, Perú), para el curso SIS214 Análisis y Diseño de Algoritmos. El docente evalúa grafos, árboles, backtracking, flujo máximo y algoritmos probabilísticos (Monte Carlo y Las Vegas): ver la tabla "Temas del curso". Se prioriza la aplicabilidad real, la transparencia del algoritmo y un diseño basado en evidencia.

Documento de diseño completo: https://claude.ai/artifact/BRnALVckWt4489QCiXLVxR

## Reglas para Claude

- **Idioma**: todo el código usa nombres en español (variables, funciones, clases, módulos), en `snake_case` y sin tildes (`duracion`, `prioridad`, `franja_inicio`). Docstrings y comentarios también en español.
- **Nada cuántico**: no agregar QAOA, Qiskit ni QUBO. El proyecto es clásico.
- **El LLM nunca decide el plan.** Si en la versión 2 se agrega entrada en lenguaje natural, el LLM solo llena un JSON que se valida. El plan siempre lo genera el solver.
- **No agregar dependencias** fuera de las listadas sin preguntar primero.
- **Tests obligatorios**: cada módulo nuevo lleva sus tests en `tests/`. Ejecuta `pytest` después de cada cambio y no termines una tarea con tests fallando.
- **Trabajo por fases**: implementa una fase a la vez (ver "Fases"). No avances a la siguiente sin que se cumplan los criterios de aceptación de la actual.
- Cambios pequeños y revisables. Explica qué cambiaste al terminar cada tarea.
- Usa type hints en todas las funciones públicas.

## Temas del curso

| Tema SIS214 | Dónde se implementa |
|---|---|
| Voraces (selección de actividades) | `solver_edf.py` |
| Programación dinámica (mochila) | `algoritmos_curso/mochila.py` |
| Árboles | `estructuras/heap.py`, `estructuras/arbol_intervalos.py` |
| Grafos BFS/DFS | `validacion.py` (DFS de ciclos), `flujo_maximo.py` (BFS) |
| Caminos (Bellman-Ford) | Ruta crítica con Bellman-Ford |
| Flujo máximo | `algoritmos_curso/flujo_maximo.py` |
| Backtracking y ramificación y poda | `algoritmos_curso/backtracking.py`, `branch_and_bound.py` |
| Probabilísticos: Las Vegas | `algoritmos_curso/las_vegas.py` |
| Probabilísticos: Monte Carlo | `riesgo.py` |
| Complejidad | Análisis en docstrings y experimentos de la fase 5 |

Cada uno de estos módulos lleva en su docstring la complejidad temporal del algoritmo.

## Stack

- Python 3.11+
- `ortools` (CP-SAT)
- `pydantic` (modelos y validación de datos)
- `numpy` (Monte Carlo)
- `scipy` (ajuste de la curva de energía y prueba de Wilcoxon)
- `matplotlib` (gráficos de los experimentos)
- `pytest` (tests)
- `streamlit` (interfaz, solo en la fase 6)

## Estructura del repositorio

```
planificador/
├── CLAUDE.md
├── README.md
├── requirements.txt
├── planificador/
│   ├── __init__.py
│   ├── __main__.py             # comando: planifica un día desde un JSON
│   ├── ejecucion.py            # ejecuta cualquier solver; define el predeterminado (CP-SAT)
│   ├── presentacion.py         # tablas y gráficos de la interfaz, sin Streamlit
│   ├── modelos.py              # Tarea, EventoFijo, Configuracion, Plan (pydantic)
│   ├── tiempo.py               # conversión hora <-> franja
│   ├── validacion.py           # DFS de ciclos, orden topológico, ruta crítica, poda de dominios
│   ├── energia.py              # curva E(t), déficit de energía, ajuste por mínimos cuadrados
│   ├── tope.py                 # tope obligatorio de trabajo seguido
│   ├── objetivo.py             # función de costo común a todos los solvers
│   ├── solver_cpsat.py         # modelo CP-SAT
│   ├── solver_edf.py           # respaldo voraz EDF con heap propio
│   ├── estructuras/
│   │   ├── heap.py             # min-heap implementado a mano (sin heapq)
│   │   └── arbol_intervalos.py # árbol de intervalos para huecos libres
│   ├── algoritmos_curso/
│   │   ├── backtracking.py     # solver por backtracking
│   │   ├── branch_and_bound.py # backtracking con poda por cota
│   │   ├── las_vegas.py        # backtracking aleatorizado con reinicios
│   │   ├── flujo_maximo.py     # Edmonds-Karp (BFS) para chequeo de factibilidad
│   │   ├── bellman_ford.py     # ruta crítica con Bellman-Ford
│   │   ├── first_fit.py        # First Fit Decreasing: baseline del reparto por días
│   │   └── mochila.py          # selección de tareas con programación dinámica
│   ├── riesgo.py               # simulación de Monte Carlo
│   ├── aprendizaje.py          # corrección de duraciones por categoría
│   ├── almacen.py              # persistencia en SQLite: tareas frecuentes, eventos fijos, hechas y cambios por fecha
│   ├── rutina.py               # arma el día de una fecha con lo guardado y lo cambiado a mano; calcula las sugerencias
│   ├── replanificacion.py      # replanificación estable con AddHint y tareas fijadas a mano
│   ├── dias_guardados.py       # mover, quitar, soltar y devolver tareas de un plan guardado
│   ├── semana.py               # qué hay en cada día de una semana y su gráfico de calendario
│   ├── hechas.py               # marcar una tarea como hecha, con sus minutos reales
│   ├── duraciones.py           # resolver un día con las duraciones aprendidas
│   ├── calendario_ics.py       # exportar un día o una semana a .ics, con VALARM
│   ├── importar_ics.py         # leer un .ics o la dirección iCal de Google; proponer y aplicar
│   ├── macro.py                # nivel macro: qué día va cada bloque, con CP-SAT
│   ├── reparto_semanal.py      # une macro y planificador diario; proponer y aplicar la semana
│   ├── riesgo_semana.py        # Monte Carlo de varios días
│   ├── habitos.py              # detecta hábitos en el historial
│   ├── propuesta_semana.py     # la semana propuesta: aprobar, editar o rechazar
│   ├── preferencias.py         # pesos aprendidos de mover, fijar y quitar
│   ├── demo.py                 # caso de demostración en una base aparte (datos/demo.db)
│   ├── metricas.py             # métricas de calidad del plan
│   └── generador_instancias.py # instancias aleatorias con semilla fija
├── tests/
├── datos/ejemplos/             # días de ejemplo en JSON
├── experimentos/
│   ├── comun.py                # instancias, CSV, avance guardado y estadística
│   ├── comparacion.py          # solvers, flujo máximo y mochila
│   ├── crecimiento.py          # tiempo vs. número de tareas
│   ├── ablacion.py             # energía × corrección × margen
│   ├── reparto.py              # CP-SAT frente a First Fit Decreasing
│   ├── diagnostico_correccion.py  # qué gana y pierde el plan al corregir duraciones
│   ├── graficos.py
│   └── resultados/             # CSV, gráficos, RESUMEN.md, entorno.json y tests.txt
├── EVIDENCIA.md                # comandos, temas del curso y guion de demostración
├── .streamlit/config.toml      # sin telemetría ni pregunta de correo
├── assets/styles.css           # estilos de la interfaz que el tema no cubre
├── app.py                      # interfaz Streamlit: solo widgets y estado
├── interfaz_dia.py             # pestaña Día: filas, diálogos y alcance (solo hoy o todos los días)
├── interfaz_plan.py            # pestaña Plan: guardar, reabrir y editar el plan de una fecha
├── interfaz_semana.py          # vista «Semana» dentro de la pestaña Plan
├── interfaz_hechas.py          # botón y diálogo «Marcar como hecha»
├── interfaz_calendario.py      # diálogos de exportar e importar calendario
├── interfaz_reparto.py         # tareas para repartir y «Planificar la semana»
├── interfaz_propuestas.py      # sugerencias: semana propuesta, hábitos y lo aprendido
├── interfaz_datos.py           # pestañas de tareas frecuentes, eventos fijos e historial
├── DECISIONES.md               # decisiones tomadas en el trabajo autónomo y lo pendiente
└── docs/                       # ALGORITMOS.md (SIS214), capturas, .ics de prueba
```

## Convenciones del dominio

- **Tiempo discreto**: el día se divide en **franjas de 30 minutos**. La franja 0 es la hora de inicio del día configurada (por defecto 06:00). Todo el solver trabaja con enteros (franjas), nunca con `datetime`.
- `tiempo.py` es el único módulo que convierte entre hora real y franja.
- **Plazos en JSON**: en los archivos de entrada el plazo se escribe como fecha y hora ISO (`"2026-12-18T23:59"`). Al cargar el día, `tiempo.py` lo convierte a franja; dentro del sistema el plazo siempre es un entero.
- **Entorno (Windows)**: usar `.venv` con `py -3.14`; el `python` del PATH (msys64) no tiene pip.
- **Energía requerida** de una tarea: `baja = 0.3`, `media = 0.6`, `alta = 0.9`. E(t) está normalizada a [0, 1].
- **CP-SAT solo acepta coeficientes enteros**: escalar todos los pesos ×100 y redondear antes de construir el objetivo.

### Modelo de datos (resumen)

`Tarea`:

| Campo | Tipo | Descripción |
|---|---|---|
| `id` | str | Identificador de la tarea |
| `nombre` | str | Nombre visible |
| `duracion` | int | En franjas |
| `prioridad` | int | De 1 a 5 |
| `plazo` | int \| None | Franja límite de fin |
| `plazo_duro` | bool | Si el plazo es restricción dura |
| `energia` | `"baja"` \| `"media"` \| `"alta"` | Energía que requiere |
| `categoria` | str | Para historial de duraciones y agrupación |
| `depende_de` | list[str] | Tareas que deben terminar antes |
| `obligatoria` | bool | Si no puede quedar fuera del día |
| `ventanas` | list[tuple[int, int]] \| None | Franjas permitidas |
| `duracion_corregida` | bool | La duración ya incluye el factor aprendido (lo marca `aprendizaje.py`) |

`EventoFijo`:

| Campo | Tipo |
|---|---|
| `id` | str |
| `nombre` | str |
| `inicio` | int |
| `fin` | int |

`Configuracion` incluye: inicio del día, número de franjas, pesos (`w_prioridad`, `w_urgencia`, `w_energia`, `w_fatiga`, `w_descanso`, `w_descanso_fuerte`, `w_omitir`, `w_margen`), parámetros de E(t), regla de descanso y tope (`franjas_descanso = 1`, `max_franjas_seguidas = 6`), parámetros de riesgo y aprendizaje (`sigma_duracion`, `factor_sesgo_inicial`, `min_registros_factor`) y límite de tiempo del solver.

## Modelo CP-SAT

**Variables por tarea i:**

- inicio `s_i` y fin `e_i = s_i + d_i`,
- `IntervalVar` opcional con literal de presencia `o_i`,
- literales `y[i][t]` = la tarea i empieza en la franja t (`AddExactlyOne` condicionado a `o_i`).

**Tope de trabajo seguido** (decisión de la fase 5, `tope.py`):

- Una racha son franjas de trabajo sin una pausa de al menos `franjas_descanso` (30 min). Ninguna racha **que incluya una tarea** puede pasar de `max_franjas_seguidas` (6 franjas = 3 h; `None` lo quita).
- Las rachas formadas solo por clases o eventos (o por tareas ya empezadas, al replanificar) se respetan, pero no se les puede pegar trabajo. "comida" y "descanso" cuentan como pausa.
- Vale en CP-SAT, EDF, backtracking, branch and bound y Las Vegas, y `metricas.py` lo cuenta como restricción dura. Como añadir trabajo nunca acorta una racha, también poda los dominios en `validacion.py`.
- En CP-SAT, con pausa de una franja: en toda ventana de 7 franjas que no sea solo clases, a lo más 6 activas.
- **Motivo de las omitidas:** se culpa al tope solo si se demuestra (hay un hueco que solo el tope prohíbe o, con el plan óptimo, existe sin tope uno de más prioridad que la incluye). CP-SAT lo comprueba con una resolución más sin tope.
- **Límite conocido:** una tarea de más de 3 h (también una cuya duración corregida las pase) no se puede programar; hay que partirla a mano. Su motivo lo dice: "divídela en bloques de máximo 3 h".

**Chequeo previo:** antes de construir el modelo, `resolver_cpsat` llama a `flujo_maximo.py`. Si las obligatorias no caben, devuelve un `Plan` infactible sin ejecutar CP-SAT y lo explica con el **corte mínimo**: qué tareas compiten, cuántas franjas necesitan, cuántas tienen permitidas y cuántas faltan. Es una relajación; si no detecta nada, decide CP-SAT.

**Restricciones duras:**

- El tope de trabajo seguido (arriba).
- `AddNoOverlap` sobre todas las tareas y los eventos fijos (los eventos son intervalos fijos).
- Tareas obligatorias: `o_i = 1`.
- Plazo duro: `e_i <= plazo_i`.
- Dominio de `s_i` limitado a sus ventanas (`Domain.FromIntervals`), ya podado por `validacion.py`.
- Dependencias: `s_j >= e_i`.

**Objetivo en dos etapas** (decisión de la fase 5):

1. **Maximizar la prioridad incluida**, `Σ p_i · o_i`.
2. Con ese valor fijo (`Σ p_i · o_i >= V`), **minimizar el costo** de abajo, con la solución de la primera etapa como sugerencia.

`ejecutar_por_etapas` reparte `limite_tiempo_s` entre las dos (la segunda recibe al menos un 10 %). El estado es `OPTIMAL` solo si se probaron ambas. Todos los solvers comparan con el mismo criterio, `objetivo.clave_plan`: (prioridad omitida, costo). `Plan.costo` solo compara planes que incluyen la misma prioridad.

**Por qué dos etapas:** con un solo objetivo, el descanso escalonado llegaba a costar más que omitir, y en 28 de 120 instancias quedaba fuera una tarea que cabía.

**Por qué el tope:** con solo las dos etapas, el descanso ya no frenaba nada y en esas 28 la racha con tareas llegó a 11.7 h de media. Con el tope queda en 3 h como máximo; a cambio incluyen un 7 % menos de prioridad (1000 frente a 1076) y omiten 67 tareas en vez de 19.

**Costo a minimizar en la segunda etapa** (pesos escalados a enteros):

- prioridad y urgencia: `w_P · p_i · t̂` y `w_U · u_i · t̂` por cada `y[i][t]`, donde t̂ es la franja normalizada;
- energía: `w_E · deficit[i][t]` por cada `y[i][t]`, con `deficit = Σ max(0, req_i − E(τ))` sobre las franjas que ocupa la tarea;
- fatiga: `w_F` por cada par de tareas de energía alta que quedan consecutivas;
- omisión: `w_O · r_i · (1 − o_i)` para tareas opcionales, con `r_i = prioridad`;
- descanso, **escalonado**: `w_descanso` (0.2) por cada franja de trabajo que pase de 2 h seguidas y, además, `w_descanso_fuerte` (1.0) por cada una que pase de 3 h. Los eventos fijos cuentan como trabajo; "comida" y "descanso" cuentan como pausa. Con el tope, el tramo que decide es el de 2 a 3 h; el fuerte solo actúa si el tope se quita o se sube.
- margen ante el plazo: `w_margen` (3.0) por la fracción de la duración pesimista que queda después del plazo, `min(1, max(0, s_i + P90_i − plazo_i) / P90_i)`. `P90_i` es el percentil 90 de la log-normal del riesgo, así que se penaliza cuando `fin + colchón > plazo`, con `colchón = P90 − duración`. Vale para plazos blandos y duros. Omitir una tarea que vence dentro del día también lo paga.

**Calibración de pesos (decisión tomada tras la fase 2):**

- Cada término blando se **normaliza a [0, 1] por tarea** antes de aplicar su peso, para que los pesos sean comparables.
- **Roles de cada término:**
  - La **prioridad** decide **qué entra** al día, de forma estricta (primera etapa), y además empuja suavemente a empezar antes. `w_omitir` sigue en el costo, que usa la replanificación.
  - El **plazo** garantiza que la tarea termine a tiempo.
  - Dentro de la ventana factible, la **energía** decide **a qué hora** va cada tarea.
- Por eso, en el término de colocación, `w_energia >= w_prioridad`; la importancia ya está asegurada por la primera etapa. Así se mantiene "importancia antes que urgencia" sin anular el efecto de la energía.
- **Test de calibración obligatorio:** una tarea de energía alta con plazo hoy no debe quedar en la franja de menor energía si existe otra franja de más energía, libre, que le deje margen antes de su plazo. La regla es entre energía y **prioridad/urgencia**, así que se prueba sin el término de descanso.
- **El margen puede pesar más que la energía:** con un plazo cercano, la tarea se adelanta aunque caiga en una hora de poca energía. Lo fija un test.
- **El descanso fuerte puede pesar más que la energía** (decisión de la fase 3): antes que juntar más de 3 h seguidas se acepta una hora de menos energía. Lo fija un test, sin el tope (que desde la fase 5 lo prohíbe).
- Pesos de descanso elegidos midiendo los días de ejemplo: con 0.1 y 0.5 quedaban tramos de 3 h en el día con holgura; con 0.2 y 1.0 no pasa de 2 h.

**Parámetros:** `max_time_in_seconds = 1.0` y `num_workers` según los núcleos disponibles. `Configuracion.reproducible` activa `interleave_search` para obtener siempre el mismo plan (más lento; lo usa la ablación). Con días difíciles de 20 tareas y el límite de 1 s, en 11 de 30 no se prueba el óptimo (nunca se perdió prioridad; sobrecosto medio 0.9 %) y el tiempo total llega a 1.6 s. Si no hay solución factible, devolver un `Plan` vacío con el motivo. Si se corta por tiempo, devolver la mejor solución encontrada e indicar su estado (`OPTIMAL` o `FEASIBLE`).

## Riesgo (Monte Carlo)

- Duración simulada: `d · f · exp(sigma · Z)`, log-normal con mediana `d · f`.
- `sigma = Configuracion.sigma_duracion` (0.3).
- `f` es el factor real/estimada de la categoría. **Sin historial, `f = factor_sesgo_inicial` (1.25)**, por la falacia de planificación. La fase 4 entrega los factores aprendidos en el argumento `factores`.
- El riesgo recibe siempre la duración **estimada original**; si el plan se armó con duraciones corregidas, no se vuelve a corregir la entrada.
- Ejecución simulada: las tareas en el orden del plan, ninguna antes de su hora, y los eventos fijos interrumpen la tarea en curso, que se retoma al salir.
- El solver no simula: usa el término de margen, que mira cada tarea por separado. No ve el retraso acumulado de las anteriores ni las interrupciones por eventos, así que una tarea puede seguir en riesgo.

## Fases y criterios de aceptación

### Fase 1 — Datos y validación ✅ (completada)
- `modelos.py`, `tiempo.py` y `validacion.py`.
- DFS detecta dependencias circulares y devuelve el ciclo encontrado.
- Orden topológico y ruta crítica (hora más temprana de inicio).
- Poda: eliminar franjas imposibles por ventanas, eventos fijos, plazos duros y dependencias.
- **Aceptación**: tests de ciclos, poda y conversión de tiempo pasan.

### Fase 2 — Solver CP-SAT y respaldo EDF ✅ (completada, con los pesos ya recalibrados)
- `solver_cpsat.py` con restricciones duras y objetivo completo.
- `solver_edf.py`: EDF con el heap propio de `estructuras/heap.py` (no `heapq`), respetando eventos fijos y dependencias.
- `energia.py`: curva E(t) con el modelo de coseno y cálculo del déficit.
- **Aceptación**:
  - un día de ejemplo con 10 tareas y 3 clases devuelve un plan factible;
  - CP-SAT resuelve 20 tareas en menos de 1,5 s (medirlo y reportarlo). **Criterio revisado de 1 s a 1,5 s** después de las fases 5 y 6, que añadieron el objetivo en dos etapas y el tope de 3 h. Se mide como la mediana de 5 corridas (`pytest -m rendimiento -s`); en el equipo de referencia, siete mediciones dieron medianas de 0,88 a 1,11 s (la central, 0,95 s);
  - test que verifica que no hay solapes y que los plazos duros se cumplen.

### Fase 2B — Algoritmos del curso (SIS214) ✅ (completada)
Objetivo: que cada tema de la Unidad 2 del curso de Análisis y Diseño de Algoritmos esté **implementado a mano** y se compare con CP-SAT. Estos solvers son para instancias pequeñas (hasta ~8 tareas); CP-SAT sigue siendo el solver de producción.

- `estructuras/heap.py`: min-heap propio (insertar, extraer mínimo, `heapify`) con su análisis O(log n). Lo usa el EDF.
- `estructuras/arbol_intervalos.py`: árbol de intervalos para consultar huecos libres entre eventos fijos.
- `algoritmos_curso/backtracking.py`: asigna tareas una por una a sus inicios posibles (los dominios ya podados de `validacion.py`) y retrocede ante un solapamiento o una dependencia rota. Mismo esquema que N-reinas o Sudoku. Devuelve el plan de menor costo y cuenta los nodos explorados.
- `algoritmos_curso/branch_and_bound.py`: el mismo backtracking, pero poda una rama cuando las cotas de prioridad omitida (con mochila fraccionaria sobre las franjas libres) y de costo ya no pueden mejorar la mejor solución encontrada. Orden de exploración: primero las tareas con menos inicios posibles (heurística MRV).
- `algoritmos_curso/las_vegas.py`: backtracking con orden aleatorio de tareas e inicios, y reinicios cuando supera un límite de nodos. La respuesta siempre es válida; lo aleatorio es el tiempo. Semilla configurable.
- `algoritmos_curso/flujo_maximo.py`: Edmonds-Karp (Ford-Fulkerson con BFS). Grafo fuente → tareas (capacidad = duración) → franjas libres permitidas (capacidad 1) → sumidero (capacidad 1). Si el flujo máximo es menor que la suma de duraciones de las obligatorias, el día es infactible. Es un chequeo rápido previo al solver: es una relajación, porque no exige franjas contiguas.
- `algoritmos_curso/mochila.py`: mochila 0/1 con programación dinámica para elegir qué tareas opcionales incluir: capacidad = franjas libres, peso = duración, valor = prioridad. Reconstruye la selección.
- En `validacion.py` (o en `algoritmos_curso/`): ruta crítica también con **Bellman-Ford** (pesos negados, camino más largo en un DAG), comparada con la versión por orden topológico.
- **Aceptación**:
  - en instancias pequeñas aleatorias, backtracking, branch and bound y Las Vegas obtienen el mismo costo óptimo que CP-SAT (test contra CP-SAT);
  - branch and bound explora menos nodos que el backtracking simple (se reporta);
  - el flujo máximo detecta como infactibles los días donde las obligatorias no caben;
  - el heap propio da el mismo orden que `sorted()` en listas aleatorias (test).

### Fase 3 — Métricas y riesgo ✅ (completada)
- `metricas.py`: factibilidad, retraso ponderado, ajuste de energía, racha máxima sin descanso, pares pesados consecutivos.
- `riesgo.py`: duraciones log-normales, 10.000 simulaciones vectorizadas con NumPy y probabilidad de cumplir cada plazo.
- **Aceptación**:
  - con varianza cero, la probabilidad es 0 o 1, según el plan determinista (con factor 1, el plan tal cual);
  - 10.000 simulaciones de 20 tareas toman menos de 1 s.

### Fase 4 — Aprendizaje y replanificación ✅ (completada)
- `aprendizaje.py`: historial por categoría, factor = mediana de real/estimada, con un factor inicial conservador cuando hay pocos datos.
- `energia.py`: ajuste de E(t) con `scipy.optimize.curve_fit` a partir de autorreportes (escala 1–5).
- `replanificacion.py`: congela las tareas pasadas o en curso, usa `AddHint` con el plan anterior y penaliza mover tareas.
- **Aceptación**: replanificar tras un retraso de 1 franja mueve el menor número de tareas posible (test).
- **Decisiones**:
  - el factor aprendido exige `min_registros_factor` (3) registros; corrige las duraciones del plan y del riesgo. Sin historial, el 1.25 solo afecta al riesgo;
  - E(t) se ajusta en su forma lineal (cosenos y senos), anclada a la curva inicial, donde cada hora pesa como un reporte;
  - replanificar tiene un orden estricto: no perder obligatorias, no perder las demás, mover las menos posibles y, por último, el costo. Lo ya empezado es un hecho aunque pise una clase;
  - **al replanificar**, si una obligatoria ya no cabe no se devuelve un plan vacío: se planifica el resto y `Plan.avisos` dice cuál quedó fuera y por qué. Es la excepción a `o_i = 1`; al armar el día desde cero se mantiene el `Plan` infactible.

### Fase 5 — Experimentos ✅ (completada)
- `generador_instancias.py`: instancias con semilla fija (5, 10, 15 y 20 tareas; 20–30 por tamaño).
- `experimentos/`:
  - comparación de solvers: CP-SAT, EDF, backtracking, branch and bound y Las Vegas (calidad, tiempo y nodos explorados), con prueba de Wilcoxon;
  - gráfico de tiempo vs. número de tareas para mostrar el crecimiento exponencial del backtracking frente a CP-SAT;
  - ablación con y sin término de energía, y con y sin corrección de duraciones.
- **Aceptación**: resultados guardados en CSV y gráficos en `experimentos/resultados/`.
- **Estado**: corrida completa hecha sobre el commit `423f57d`. Hallazgos en `experimentos/resultados/RESUMEN.md`.
- **Hallazgos que contradicen la propuesta de valor** (detalle en el resumen): la corrección de duraciones baja la probabilidad media de cumplir los plazos de hoy, porque hace omitir más tareas, y anula lo que gana el margen (a cambio, lo programado se cumple el 85 % frente al 74 %); la energía mejora el ajuste solo 4 puntos; con 20 tareas CP-SAT no siempre baja de 1 s.
- **Decisiones**:
  - con el tope, el generador no crea tareas de más de 3 h;
  - el generador solo acepta instancias factibles con las duraciones estimadas y con las corregidas, para que las variantes de la ablación comparen los mismos días; las rechazadas sirven para medir el flujo máximo;
  - la probabilidad de la ablación se simula con los factores **reales** de la instancia, no con los aprendidos, sobre las tareas que vencen hoy;
  - la ablación usa CP-SAT reproducible con 8 trabajadores: con un núcleo muchas veces no prueba el óptimo;
  - `crecimiento` y `ablacion` guardan el avance tras cada instancia y lo retoman; `--reiniciar` lo descarta, y si el código cambió se niegan a mezclar resultados;
  - `experimentos/__init__.py` limita OpenBLAS a un hilo, que reservaba cerca de 1 GB.

### Fase 6 — Interfaz ✅ (completada)
- `app.py` en Streamlit:
  - cargar o crear tareas y eventos fijos,
  - mostrar el plan como línea de tiempo,
  - marcar las tareas en riesgo con su probabilidad,
  - explicar las tareas que no cupieron.
- **Aceptación**: flujo completo desde ingresar las tareas hasta ver el plan con su riesgo, funcionando en local.
- **Decisiones**:
  - gráficos con Altair (viene con Streamlit). El Gantt y E(t) son dos gráficos alineados: Streamlit recortaba el `vconcat`;
  - "en riesgo" es una probabilidad menor que 80 % (ajustable en la barra lateral);
  - el modo reproducible viene encendido (interruptor en la barra lateral) y sube el límite de CP-SAT a 10 s: sin él, el mismo día daba varios planes de igual costo con distintas probabilidades. En la consola es la opción `--reproducible`;
  - el aspecto se define en `.streamlit/config.toml` (temas claro y oscuro, un solo azul de acento tomado de la rampa del Gantt); `assets/styles.css` solo cubre lo que el tema no puede, con selectores `data-testid`. Las celdas de `st.dataframe` son un canvas: el CSS no les llega;
  - los solvers del curso se limitan a días de 10 tareas y, en la interfaz, a 200 000 nodos (editable); las corridas cortadas se marcan. La consola conserva 1 000 000;
  - el día se edita con el mismo formato de los JSON, lo valida `Dia` y se puede descargar;
  - el flujo máximo explica un día infactible, no una omitida: las opcionales quedan fuera por tope, plazo duro, dependencia, horario o falta de espacio.

### Regla común de las fases 7 a 9
La planificación diaria no cambia: los días de `datos/ejemplos/`, `python -m planificador <dia.json>` y los experimentos dan lo mismo que antes, sin necesitar base de datos. Los tests existentes siguen pasando sin modificar sus aserciones. Las fases nuevas se construyen alrededor de `Dia` y `resolver_dia`, no dentro de los solvers.

### Fase 7 — Persistencia ✅ (completada)

**Orden de trabajo** (revisado tras probar la interfaz del paso 3):

1. ✅ Paso 1: `almacen.py`.
2. ✅ Paso 2: `rutina.py`.
3. ✅ Paso 3: primera versión de las pestañas y de "Mi día".
4. ✅ **Etapa A — usabilidad** (completa, A1 a A6):
   - ✅ **A1**: esquema nuevo de la base, con migraciones que conservan lo guardado y dejan antes una copia (`.bak`).
   - ✅ **A2**: **lo agregado a mano nunca se borra** al rearmar el día, cambiar de fecha o de origen ni reiniciar la app: se guarda por fecha. En un choque con lo guardado, ese día gana lo agregado a mano, y se avisa. Solo se guarda lo de "Mi día".
   - ✅ **A3**: **Eventos fijos**, en uno o varios días de la semana, con vigencia (desde/hasta) opcional y un `Tipo` obligatorio: *Ocupado* (clase, trabajo, cita) o *Pausa* (almuerzo, descanso). Como los eventos cuentan como trabajo para el tope, uno de pausa llega al solver como tarea obligatoria de categoría pausa con ventana exacta, sin tocar los solvers; en el riesgo y en el gráfico se trata como evento fijo, sin simularle la duración.
   - ✅ **A4**: **Tareas frecuentes** (ese es el nombre; reemplaza a plantillas y recurrentes), con repetición (nunca o días de la semana) y horario:
     - *flexible*: el solver elige la hora, dentro de la ventana si la tiene;
     - *fijo*: entra a su hora exacta. **Si ese día choca con un evento o rompería el tope, queda fuera con un aviso**, para no volver infactible el día entero;
     - *opcional*: no entra sola. Aparece como sugerencia del día (A6).
   - **Patrón de interfaz** (ya aplicado en Día, Eventos fijos y Tareas frecuentes):
     - ningún texto asume que el usuario tiene clases;
     - los formularios no aparecen por defecto: un botón ("Nuevo evento", "Nueva tarea") abre un `st.dialog` solo con ese formulario;
     - cada fila tiene un menú "⋯" (`st.menu_button`) con Editar y Eliminar; la única opción extra es "Restaurar original", en lo editado solo por un día. Editar abre el mismo diálogo ya lleno y Eliminar pide confirmación diciendo qué afecta ("se quita de todos los martes"). Sin clic derecho: requeriría un componente JavaScript propio;
     - sin selector "¿Qué quieres hacer?" ni selectores de una sola opción;
     - los campos opcionales solo aparecen con su casilla marcada. No usar `st.form` para eso: dentro de uno, marcar la casilla no muestra sus campos.
   - ✅ **A5 — pestaña Día**:
     - botones "Agregar tarea" y "Agregar evento" que abren una ventana emergente, sin formularios desplegados por defecto, igual que en Eventos fijos y Tareas frecuentes;
     - cada tarea y cada evento del día con su "⋯" (Editar y Eliminar), sin el selector "Tarea a quitar";
     - en "Agregar tarea", poder partir de una tarea frecuente;
     - los eventos agregados al día también llevan `Tipo` (Ocupado/Pausa);
     - los campos opcionales (horario, plazo) solo aparecen con su casilla marcada;
     - mismos textos y mismo orden que en las otras pestañas, para que todo se sienta igual;
     - como en Google Calendar, editar o eliminar desde «Mi día» algo que viene de lo guardado pregunta **«Solo este día»** o **«Todos los días»**. «Todos los días» modifica la tarea frecuente o el evento fijo original y descarta la edición de esa fecha, si la había. Eliminar en «Todos los días» borra también sus versiones editadas en las demás fechas;
     - lo editado solo por un día se guarda en la tabla `editados` con el id del original, se marca como «editada hoy» («editado hoy» en eventos) y su «⋯» incluye **Restaurar original**. «Volver a armar» no lo toca;
     - una pausa agregada a un día se escribe como tarea de descanso, igual que en A3 (id `pausa-fija-…`);
     - **tests**: al reemplazar las tablas de la pestaña Día por filas, en 10 aserciones existentes (8 que leían las tablas y 2 que leían todos los menús «⋯» de la página) **solo cambió de dónde leen los tests, no los valores esperados**. Los helpers que llenan formularios se adaptaron para abrir el diálogo.
   - ✅ **A6**: las tareas frecuentes **opcionales** aparecen como sugerencias del día (las que no tienen días, todos los días), ordenadas por prioridad, **5 como máximo** y un "Ver todas" si hay más. Al agregar una se ajusta la duración y se elige entre "Que el planificador elija la hora" y "Elegir yo la hora"; la hora elegida se rechaza si choca o rompe el tope. Lo agregado lleva el id `sugerida-<id>`. Las demás tareas frecuentes se agregan con "Agregar tarea → Partir de una tarea frecuente". El botón temporal "Agregar al día" ya no existe.
5. **Etapa B — días guardados y calendario**:
   - ✅ **B1 — días guardados**:
     - guardar el plan de una fecha y volver a abrirlo tal como se calculó, sin volver a resolver ni simular;
     - editar un plan ya resuelto: mover una tarea a otra hora o quitarla. La tarea movida queda **fijada (📌)**, el resto del día se replanifica alrededor con `replanificacion.py` y el resultado se guarda. Si el cambio dejaría otra tarea fuera, se pide confirmación antes;
     - una fijada manda sobre su ventana (se avisa), pero no sobre eventos, pausas, otras fijadas, tope, plazo duro ni dependencias. Entra a CP-SAT como obligatoria con un solo inicio; **no es lo mismo que una tarea ya empezada** (`fijas`);
     - «Quitar del plan» no borra la tarea del día y se puede devolver;
     - si el día es hoy, lo que ya empezó no se toca; el plan de un día pasado no se edita;
     - si el día cambió después de guardar, el plan se ve con un aviso y **no se puede editar** hasta pulsar «Volver a planificar», que conserva fijadas y quitadas (una fijada que ya no cabe se suelta, con aviso). «Planificar» de la barra lateral sigue siendo desde cero.
   - ✅ **B2 — vista semanal** con Altair. Es una vista de la pestaña Plan (selector «Día | Semana»), no una pestaña nueva: un test fija las seis pestañas. Pulsar un día abre su plan.
6. ✅ **Paso 4**: "Marcar como hecha" desde la pestaña Día y desde la vista semanal. Marcar algo como hecho no desactualiza el plan guardado, y al editarlo lo hecho conserva su hora. Esquema 5: `hechas.inicio` y la tabla `ajustes`.
7. ✅ **Paso 5**: `duraciones.py` conecta el historial con `aprendizaje.py`, solo en «Mi día» y con el interruptor «Usar duraciones aprendidas». Si la corrección no cabe (tope, ventana o plazo duro), la tarea usa su estimación y se avisa. El plan guardado conserva `estimadas` y `factores`.
8. ✅ **Etapa C — Google Calendar sin API**: exportar `.ics` con `VALARM` e importar desde un `.ics` o desde la dirección secreta iCal, siempre con vista previa. **Pendiente del usuario:** comprobar con una importación real si Google respeta los `VALARM` (instrucciones en `DECISIONES.md`, D6). La sincronización por API queda fuera.

**Alcance y decisiones**

- SQLite con `sqlite3` de la biblioteca estándar, sin dependencias nuevas. La base es local, fuera de git; su ruta es `datos/planificador.db` o la de la variable de entorno `PLANIFICADOR_BD`. Los tests usan una temporal.
- Se guardan: tareas frecuentes, eventos fijos semanales, tareas agregadas a mano por fecha, planes de días concretos y tareas hechas con su duración real.
- Armar un día: dada una fecha, las tareas frecuentes y los eventos fijos que le tocan producen un día en el mismo formato de los JSON, que valida `Dia`.
- Las tareas hechas son el historial de `aprendizaje.py`: sus factores llegan a `corregir_duraciones` y a `simular_riesgo`. Se guarda siempre la duración **estimada original**, nunca la corregida, para que el factor no se aplique sobre sí mismo.
- Si la corrección haría pasar una tarea del tope de 3 h, esa tarea se planifica con su duración estimada y se muestra un aviso; el riesgo sigue usando el factor completo. **Es temporal**: en la fase 8 la tarea se partirá en bloques de máximo 3 h.
- Interfaz: pestañas para gestionar lo guardado y el historial, y un botón "Marcar como hecha" que pide la duración real.
- **Aceptación**:
  - lo guardado sigue ahí tras reiniciar la app, incluidas las tareas agregadas a mano;
  - un evento de tipo pausa corta una racha de trabajo;
  - un plan guardado se vuelve a abrir idéntico;
  - armar un lunes incluye las tareas frecuentes y los eventos fijos del lunes y ninguno de otro día;
  - marcar la misma tarea dos veces deja un solo registro, y se puede deshacer;
  - con `min_registros_factor` tareas hechas de una categoría, el siguiente plan y su riesgo usan el factor aprendido; con menos, no cambia nada;
  - con la base vacía, los días de ejemplo dan el mismo plan y el mismo riesgo que antes de la fase.

### Fase 8 — Semana y mes ✅ (completada)
- **Tareas para repartir** (esquema 6): trabajo de varias horas, con prioridad y, opcionales, fecha límite y dependencias. Se gestionan y se planifican desde la vista semanal.
- Dos niveles (`reparto_semanal.py`):
  - **macro** (`macro.py`): CP-SAT asigna bloques de máximo 3 h a días, con capacidad diaria, plazos, prioridad, dependencias y reparto parejo de la carga. Una tarea entra entera o queda fuera con su motivo;
  - **detalle**: cada uno de los primeros 7 días se resuelve con el planificador diario. Si un bloque no cabe de verdad, o deja fuera algo que antes cabía, el par tarea-día se prohíbe y se reparte otra vez.
- Horizonte de 28 días que empieza mañana: 7 con hora y el resto solo con día asignado. Lo ya repartido no se mueve; un bloque pasado sin hacer vuelve a repartirse.
- La propuesta se muestra antes y solo se guarda al aprobarla. Los días quedan como planes guardados de B1 (mover, 📌, quitar).
- En el día, una tarea que la duración aprendida pasa de 3 h se parte en bloques (`duraciones.preparar(..., partir=True)`, ids `…~parteN`). La estimación con aviso queda solo para cuando tampoco se puede partir.
- **Monte Carlo de varios días** (`riesgo_semana.py`): lo que no se termina en un día ocupa el comienzo del siguiente.
- Baseline del curso: **First Fit Decreasing** en `algoritmos_curso/first_fit.py`; la comparación con CP-SAT es `python -m experimentos.reparto --rapido`.
- **Límites conocidos**: la capacidad diaria es una relajación; la probabilidad solo se calcula cuando todos los bloques nuevos de la tarea caen en los 7 días con hora.

### Fase 9 — Propuesta automática de la semana ✅ (completada)
- **Hábitos** (`habitos.py`): algo es un hábito de los martes si se marcó como hecho en 3 o más de los últimos 6 martes. Se sugiere convertirlo en tarea frecuente, con su explicación ("lo hiciste 3 martes seguidos"), y **solo se crea con confirmación**.
- **Semana propuesta** (`propuesta_semana.py`): hábitos y bloques por repartir de los próximos 7 días. Cada elemento se aprueba, se edita o se rechaza; nada viene aprobado. Lo aprobado se comprueba con el planificador diario antes de guardarse. Dos correcciones seguidas de la duración o del día al mismo valor cambian la siguiente propuesta.
- **Preferencias** (`preferencias.py`): media móvil exponencial (α = 0,15) sobre `w_energia`, `w_prioridad` y `w_descanso`, acotada a [0,5; 2], con `w_energia >= w_prioridad`. Aprende solo de cambios de plan que se guardaron, se aplica solo en «Mi día» y en la semana, y se puede apagar u olvidar. Reemplaza el "sin ajustar los pesos" del diseño original, por decisión del usuario (`DECISIONES.md`, D11).
- Reglas estadísticas transparentes, sin LLM.

## Trabajo en curso: informe final APA 7 (avance del 16 de diciembre de 2026)

- **Hecho:** `docs/INFORME.md` está redactado completo (portada con el nombre, resumen, secciones hasta Conclusiones y 22 referencias verificadas) y `docs/figuras/arquitectura.png` está generada. El usuario vio el índice y pidió continuar con el Word.
- **Quedé en:** generar `docs/Informe_Planificador.docx`. **El Word todavía no existe.**
- **Script:** `E:\documentos\proyectoADA_informe_tmp\generar.py`, fuera del repo, escrito pero **nunca ejecutado**. Uso: `python generar.py docs/INFORME.md docs/Informe_Planificador.docx`, con un entorno virtual fuera del proyecto que tenga `python-docx` (no agregarlo a `requirements.txt`). En la misma carpeta está `diagrama.py`, que regenera la figura 1 con el `.venv` del proyecto.
- **Falta:** ejecutar el script, abrir el Word y revisar el formato APA 7 (también las fórmulas, tablas, figuras y la figura 1 tras mover la etiqueta «no caben», que no se volvió a mirar) y hacer el commit final. Al terminar, borrar esta sección.
- **Avisos ya dados al usuario:** Holm (1979) no tiene DOI y conviene abrir su enlace de JSTOR; Cormen va con la URL de Penguin Random House; `EVIDENCIA.md` tiene cifras de tests viejas (hoy: 3839 pasan, 48 se omiten).

## Comandos

```bash
pip install -r requirements.txt
pytest                        # todos los tests, salvo los de rendimiento
pytest -m rendimiento -s      # tests que miden tiempo real
pytest tests/test_solver_cpsat.py -v
python -m planificador datos/ejemplos/dia_universitario.json   # --solver para elegir otro, --reproducible
python -m experimentos.comparacion   # --rapido para una prueba corta
python -m experimentos.crecimiento   # --reiniciar descarta el avance guardado
python -m experimentos.ablacion
python -m experimentos.graficos
python -m experimentos.diagnostico_correccion   # explica el efecto de la corrección
python -m experimentos.reparto --rapido         # CP-SAT frente a First Fit Decreasing
streamlit run app.py
python -m planificador.demo                     # base de demostración; --reiniciar la regenera
```

## Fuera de alcance (versión 1)

Varios usuarios, ubicaciones y traslados, agrupación por contexto, entrada en lenguaje natural con LLM, aprendizaje automático de pesos, sincronización con Google Calendar por API y app móvil. La planificación semanal y mensual entra con la fase 8, y la exportación a `.ics`, con la fase 7.
