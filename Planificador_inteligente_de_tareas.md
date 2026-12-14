# Planificador inteligente de tareas

Dec 13, 2026 · @limon

## Resumen

El proyecto construye un planificador que arma el horario del día con un solver de optimización exacto (CP-SAT de Google OR-Tools), considerando prioridad, fechas límite, clases fijas y el nivel de energía del usuario a cada hora. Además estima la probabilidad de cumplir cada plazo y aprende con el uso cuánto tarda realmente el usuario.

**Propuesta de valor.** Las apps comerciales revisadas (Motion, Reclaim, Sunsama, Akiflow) planifican con duración, plazo, prioridad y disponibilidad, pero ninguna declara usar la energía del usuario a lo largo del día ni muestra la probabilidad de cumplir un plazo, y no publican sus algoritmos. Este planificador aporta cinco diferencias:

1. **Planificación según la energía del usuario**: las tareas exigentes van en sus horas de mayor energía, considerando el bajón de media tarde.
2. **Riesgo cuantificado**: indica la probabilidad de cumplir cada plazo mediante simulación de Monte Carlo.
3. **Corrección de la falacia de planificación**: ajusta las duraciones con el historial real del usuario.
4. **Transparencia**: solver exacto con óptimo verificable y explicación de qué tareas no caben y por qué.
5. **Diseño basado en evidencia**: cada regla del modelo está respaldada por estudios, y se excluyen técnicas populares sin evidencia.

## Problema y evidencia

Organizar el día es un problema combinatorio: con 10 tareas y 16 franjas hay billones de combinaciones, y una persona decide por intuición sin considerar a la vez plazos, prioridades, clases fijas y su nivel de energía. La evidencia muestra tres errores frecuentes: priorizar lo urgente sobre lo importante, subestimar cuánto tardan las tareas y ubicar trabajo exigente en horas de baja energía.

| Hallazgo | Respaldo | Consecuencia para el diseño |
| --- | --- | --- |
| La gestión del tiempo mejora moderadamente el rendimiento y más aún el bienestar | Sólido: metaanálisis de Aeon et al. (2021), 158 estudios, más de 53.000 participantes | Medir también carga equilibrada y satisfacción, no solo tareas completadas |
| Asignar hora concreta a cada tarea mejora el cumplimiento | Moderado: planes si-entonces (Gollwitzer y Sheeran); el efecto baja al corregir el sesgo de publicación | La salida es un horario con horas de inicio, no una lista |
| La gente elige lo urgente sobre lo importante | Sólido en el mecanismo: "mere urgency effect" (Zhu, Yang y Hsee, 2018) | Urgencia e importancia como dos pesos distintos |
| Subestimamos la duración de las tareas | Sólido: falacia de planificación (Buehler, Griffin y Ross, 1994) | Corregir duraciones con el historial |
| Existe un bajón de rendimiento a media tarde | Sólido: origen circadiano (Monk, 2005) | Curva de energía con un valle hacia las 14:00–16:00 |
| Cambiar de tarea tiene un costo | Sólido: Monsell (2003) | Agrupar tareas similares (versión 2) |
| El cronotipo afecta el rendimiento según la hora | Moderado-débil y heterogéneo | Personalizar la energía con peso moderado |
| "Fatiga de decisión", ciclos de 90 min, "eat the frog" | Sin evidencia o no replicado | No se modelan |

## Objetivos y alcance

**Objetivo general.** Desarrollar un planificador diario que genere horarios óptimos con CP-SAT, adaptados a la energía del usuario, con estimación del riesgo de incumplir plazos y aprendizaje a partir del uso.

**Objetivos específicos.**

1. Formular la planificación diaria como un modelo de optimización con restricciones duras y preferencias ponderadas.
2. Implementar el solver con CP-SAT y un respaldo voraz (EDF).
3. Modelar la curva de energía E(t) y ajustarla con autorreportes del usuario.
4. Estimar la probabilidad de cumplir cada plazo mediante simulación de Monte Carlo.
5. Corregir las duraciones estimadas con el historial real.
6. Evaluar el sistema con métricas de calidad del plan, rendimiento del solver y una prueba piloto con usuarios.

**Alcance.**

| Incluye (versión 1) | Queda para la versión 2 |
| --- | --- |
| Un usuario, un día, 5–20 tareas, franjas de 30 min | Planificación semanal y varios usuarios |
| Clases y eventos fijos, plazos, prioridades, dependencias | Ubicación y tiempos de traslado |
| Curva de energía, fatiga, descansos | Agrupación por contexto (batching) |
| Simulación de riesgo y corrección de duraciones | Aprendizaje automático de pesos de preferencia |
| Entrada estructurada (formulario o JSON) | Entrada en lenguaje natural con LLM |

## Arquitectura

El sistema funciona como un ciclo: planifica, observa el uso real y ajusta sus parámetros para el siguiente plan.

![arquitectura · 6 componentes en ciclo](data:image/png;base64...)

arquitectura · 6 componentes en ciclo

La validación detecta dependencias imposibles y reduce el problema antes de resolverlo. CP-SAT arma el horario y, si no termina a tiempo, el EDF voraz entrega un plan inmediato. La simulación de Monte Carlo añade la probabilidad de cumplir cada plazo, y lo que ocurre en el día real corrige duraciones y energía.

## Variables y modelo de datos

Cada tarea se describe con pocos datos que el usuario ya conoce; el resto lo calcula o aprende el sistema.

| Variable | Origen | Tipo de regla | Uso |
| --- | --- | --- | --- |
| Duración estimada dᵢ (franjas de 30 min) | Usuario, corregida por historial | Dato | Tamaño del intervalo |
| Prioridad / importancia pᵢ (1–5) | Usuario | Preferencia | Lo importante va antes |
| Fecha límite dlᵢ | Usuario | Dura (si es hoy) o preferencia | Fin de la tarea antes del plazo |
| Urgencia uᵢ = 1 / (días hasta el plazo + 1) | Calculada | Preferencia | Peso distinto de la importancia |
| Energía requerida (baja, media, alta) | Usuario o categoría | Preferencia | Ajuste con E(t) |
| Curva de energía E(t) | Cuestionario de cronotipo + autorreportes | Parámetro | Costo por hora de cada tarea |
| Clases y eventos fijos | Calendario o horario universitario | Dura | Intervalos inamovibles |
| Ventanas de disponibilidad | Usuario | Dura | Poda de horas posibles |
| Dependencias (A antes que B) | Usuario | Dura | Precedencia |
| Categoría (estudio, trámite, ejercicio) | Usuario | Dato | Historial de duraciones y agrupación |
| Tarea obligatoria u opcional | Usuario | Dura u opcional | Qué se puede dejar fuera |
| Regla de descanso | Configuración (p. ej., tras 2 h) | Preferencia | Evita rachas largas |

**Ejemplo de tarea (JSON).**

{"id": "ada-estudio", "nombre": "Estudiar ADA", "duracion": 4, "prioridad": 5,
 "plazo": "2026-12-18T23:59", "energia": "alta", "categoria": "estudio",
 "depende\_de": [], "obligatoria": true}

## Modelo de optimización con CP-SAT

El horario se resuelve con CP-SAT de Google OR-Tools: es gratuito (Apache 2.0), modela intervalos y no solapamiento de forma nativa y entrega el óptimo con prueba, o la mejor solución con brecha conocida si se corta por tiempo. Para 5–20 tareas se espera una respuesta en menos de un segundo en una computadora común (a medir en el proyecto).

**Variables de decisión.** Para cada tarea i: inicio sᵢ, fin eᵢ = sᵢ + dᵢ, un intervalo Iᵢ y un literal booleano de presencia oᵢ (1 si se programa hoy). Para el costo por hora se usan literales yᵢₜ = 1 si la tarea i empieza en la franja t, con exactamente uno activo cuando oᵢ = 1.

**Restricciones duras.**

| Restricción | Formulación | Función en OR-Tools |
| --- | --- | --- |
| Sin solapamiento (incluye clases fijas) | Los intervalos no se cruzan | AddNoOverlap |
| Tareas obligatorias | oᵢ = 1 | Literal fijo |
| Fecha límite dura | eᵢ ≤ dlᵢ | Restricción lineal |
| Disponibilidad | sᵢ dentro de las ventanas permitidas | Dominio de sᵢ (Domain.FromIntervals) |
| Dependencia A antes que B | s\_B ≥ e\_A | Restricción lineal |
| Un inicio por tarea | Σₜ yᵢₜ = oᵢ | AddExactlyOne / lineal |

**Función objetivo (minimizar).**

\min \; \sum\_i \sum\_t \big( w\_P\, p\_i\, \hat t + w\_U\, u\_i\, \hat t + w\_E\, \mathrm{deficit}\_{i,t} \big)\, y\_{i,t} \;+\; w\_F \sum\_{(i,j)\ \text{pesadas}} z\_{ij} \;+\; w\_O \sum\_i r\_i\,(1 - o\_i)

* Prioridad y urgencia: premian empezar antes las tareas importantes y cercanas al plazo (t̂ es la franja normalizada a [0, 1]).
* Energía: déficitᵢₜ = suma, sobre las franjas que ocupa la tarea, de max(0, energía requerida − E(t)).
* Fatiga: zᵢⱼ = 1 si dos tareas de energía alta quedan seguidas.
* Tareas opcionales: penaliza dejar fuera una tarea con valor rᵢ.

**Detalles de implementación.**

* CP-SAT solo acepta coeficientes enteros: los pesos se escalan (por ejemplo ×100) y se redondean.
* Orden de pesos inicial: w\_P > w\_U ≥ w\_E > w\_F; luego se calibran con el usuario.
* Límite de tiempo de 1 s (max\_time\_in\_seconds) y varios workers si hay núcleos disponibles.
* Si el modelo es infactible, las tareas no obligatorias pasan a opcionales y se informa al usuario cuáles quedaron fuera.

## Algoritmos por familia

El sistema combina siete familias de algoritmos. CP-SAT ya implementa internamente la búsqueda y la propagación; el resto se implementa en el proyecto.

| Familia | Algoritmo | Dónde se usa | Complejidad |
| --- | --- | --- | --- |
| Grafos | DAG de dependencias + DFS para detectar ciclos | Validar la entrada: dependencias circulares hacen el plan imposible | O(V + E) |
| Grafos | Ordenamiento topológico | Orden válido para el respaldo EDF | O(V + E) |
| Grafos | Camino más largo en DAG (ruta crítica) | Hora más temprana de inicio; poda de dominios | O(V + E) |
| Árboles | Heap (cola de prioridad) | EDF: extraer la tarea con plazo más cercano | O(log n) por operación |
| Árboles | Árbol de intervalos | Consultar huecos libres entre clases y eventos fijos | O(log n + k) |
| Árboles | Búsqueda con backtracking y branch and bound | Núcleo de CP-SAT | Exponencial en el peor caso |
| Voraces | EDF (Earliest Deadline First) | Respaldo instantáneo y línea base | O(n log n) |
| Programación dinámica | Mochila 0/1 | Línea base para elegir qué tareas incluir si no caben todas | O(n · capacidad) |
| Restricciones y lógica | Propagación, SAT con aprendizaje de cláusulas, relajación lineal, búsqueda local (LNS) | Internos de CP-SAT | — |
| Probabilísticos | Simulación de Monte Carlo | Probabilidad de cumplir cada plazo | O(simulaciones · n) |
| Probabilísticos | Búsqueda aleatorizada con semillas (tipo Las Vegas) | Portafolio de workers en CP-SAT | — |
| Estadísticos | Mínimos cuadrados no lineales | Ajuste de la curva E(t) | Iterativo |
| Estadísticos | Actualización bayesiana / mediana por categoría | Corrección de duraciones | O(1) por actualización |

**Complejidad del problema.** La planificación con plazos, restricciones y preferencias es NP-difícil: no se conoce un algoritmo exacto polinomial. La fuerza bruta crece como O(T^N); CP-SAT usa búsqueda inteligente (propagación y poda) que, a esta escala, termina en milisegundos.

## Incertidumbre: simulación de Monte Carlo del riesgo

Las duraciones no son fijas, así que el planificador informa la probabilidad de cumplir cada plazo, por ejemplo: "Con este plan tienes 92 % de probabilidad de terminar el informe antes del viernes".

**Procedimiento.**

1. Cada duración se modela como una distribución log-normal, porque las tareas suelen atrasarse más de lo que se adelantan. Sus parámetros salen del historial de la categoría.
2. Se toma el plan generado por CP-SAT con su orden de tareas.
3. Se simula el día unas 10.000 veces: en cada simulación se sortea la duración de cada tarea y las tareas se desplazan si la anterior se atrasa.
4. Para cada tarea se calcula la fracción de simulaciones en que termina antes de su plazo.

P(\text{cumplir } i) \approx \frac{1}{M} \sum\_{m=1}^{M} \mathbf{1}\big[\, e\_i^{(m)} \le dl\_i \,\big]

**Uso en el modelo.** Si una tarea queda con baja probabilidad, el sistema la marca "en riesgo". Como mejora, las fechas límite pueden planificarse con el percentil 90 de la duración en lugar de la media, lo que aproxima la regla "cumplir el plazo con al menos 90 % de probabilidad".

**Implementación.** NumPy vectorizado; 10.000 simulaciones de 20 tareas toman una fracción de segundo.

## Aprendizaje

El planificador mejora con el uso en tres aspectos: cuánto tarda el usuario, a qué horas rinde más y qué prefiere.

**1. Duraciones reales (corrección de la falacia de planificación).** Por cada categoría se guarda el cociente duración real / estimada. La duración que usa el solver es la estimada multiplicada por la mediana del cociente; con pocos datos, una actualización bayesiana parte de un factor inicial conservador y lo corrige con cada tarea terminada.

**2. Curva de energía E(t).** Es un modelo de ingeniería inspirado en la cronobiología (ritmo circadiano con un armónico de 12 h y caída por horas despierto), no una ley científica:

E(t) = b + A\_1 \cos\!\left(\frac{2\pi (t-\varphi\_1)}{24}\right) + A\_2 \cos\!\left(\frac{4\pi (t-\varphi\_2)}{24}\right) - k\,(t - t\_{\text{despertar}})

* **Arranque:** cuestionario de cronotipo (MCTQ o MEQ) para estimar la hora del pico φ₁, con valores poblacionales para el resto.
* **Calibración:** autorreportes de energía (escala 1–5) varias veces al día durante una o dos semanas, ajustados por mínimos cuadrados (scipy.optimize.curve\_fit).
* **Actualización continua:** con las tareas completadas o pospuestas en cada franja.

**3. Preferencias (versión 2).** Si el usuario mueve una tarea manualmente, se interpreta como señal de preferencia y los pesos se ajustan en esa dirección con un promedio móvil exponencial.

**Replanificación estable.** Cuando algo cambia, se congelan las tareas pasadas o en curso, se pasa el plan anterior a CP-SAT como pista (AddHint) y se penaliza mover tareas, para que el horario no cambie por completo ante un detalle.

## Comparación con herramientas existentes

El valor del proyecto está en lo que las herramientas existentes no hacen o no muestran: energía del usuario, riesgo cuantificado, duraciones aprendidas y transparencia del algoritmo. Las apps comerciales ganan en integraciones, interfaz y madurez; este proyecto no compite en eso.

| Capacidad | Motion | Reclaim.ai | Sunsama / Akiflow | SelfPlanner (académico) | Este proyecto |
| --- | --- | --- | --- | --- | --- |
| Programación automática | Sí | Sí | No (manual guiado) | Sí | Sí |
| Plazos duros y blandos | Sí | Sí | Parcial | Sí | Sí |
| Eventos fijos inamovibles | Sí | Sí | Sí | Sí | Sí |
| Curva de energía / cronotipo | No declarado | No declarado | No | No | **Sí** |
| Probabilidad de cumplir el plazo | No (solo aviso) | No ("en riesgo") | No | No | **Sí, cuantificada** |
| Duraciones corregidas con historial | No declarado | No declarado | Sugerencias con IA (Sunsama) | No | **Sí, por categoría** |
| Algoritmo publicado y óptimo verificable | No | No | No aplica | Heurística (Squeaky Wheel) | **Sí: CP-SAT exacto** |
| Explicación de lo que no cabe | Aviso "no cabe" | Parcial | Aviso de sobrecarga | No documentado | **Sí, con motivo** |
| Costo | Pago | Freemium | Pago | Prototipo | Gratuito y abierto |

**Dónde está el valor, en concreto.**

1. **Energía del usuario.** Es el hueco que ninguna de las apps revisadas declara cubrir. Se basa en evidencia sólida (bajón de media tarde) y se presenta con cautela, porque el efecto del cronotipo es moderado.
2. **Riesgo cuantificado.** Pasar de "esta tarea está en riesgo" a "tienes 72 % de probabilidad de cumplir" permite decidir con información.
3. **Transparencia.** El usuario y el evaluador pueden ver el modelo, las restricciones y por qué una tarea quedó fuera. Las apps comerciales son cajas negras.
4. **Diseño basado en evidencia.** Cada regla tiene un estudio detrás y las técnicas sin respaldo se excluyen de forma explícita.
5. **Contexto local.** Gratuito, en español y con soporte para horarios universitarios por turnos como eventos fijos.

**Limitaciones frente a la competencia.** Sin integración con calendarios ni apps móviles en la versión 1, y la curva de energía necesita una o dos semanas de autorreportes para personalizarse.

## Métricas y evaluación

El sistema se evalúa en tres niveles: calidad del plan, rendimiento del solver y efecto en usuarios reales.

| Nivel | Métrica | Definición |
| --- | --- | --- |
| Plan | Factibilidad | Sin solapes, eventos fijos respetados, plazos duros cumplidos |
| Plan | Retraso ponderado | Σ prioridad × retraso respecto al plazo |
| Plan | Ajuste energía-tarea | Déficit promedio entre energía requerida y E(t) |
| Plan | Carga y fatiga | Racha máxima sin descanso; pares de tareas pesadas seguidas |
| Plan | Estabilidad | Tareas que cambian de franja al replanificar |
| Solver | Brecha de optimalidad | Diferencia con el óptimo probado por CP-SAT |
| Solver | Tiempo | Hasta la primera solución y hasta probar el óptimo |
| Usuario | Cumplimiento real | Tareas completadas en la franja planificada |
| Usuario | Error de estimación | Duración real / estimada, antes y después del aprendizaje |
| Usuario | Calibración del riesgo | Si las tareas con 80 % predicho se cumplen cerca del 80 % de las veces |
| Usuario | Satisfacción y estrés | Escala breve al cierre del día |

**Experimentos.**

1. **Comparación de algoritmos:** CP-SAT frente a EDF voraz y una asignación manual, en 20–30 instancias generadas con semilla fija por tamaño (5, 10, 15 y 20 tareas), con prueba de Wilcoxon.
2. **Ablación:** el mismo planificador con y sin término de energía, y con y sin corrección de duraciones, para medir el aporte de cada componente.
3. **Piloto con usuarios:** 5–10 estudiantes durante dos semanas; la primera semana calibra E(t) y las duraciones, la segunda mide cumplimiento y satisfacción.

## Plan de trabajo

* ☐ Definir el esquema de datos (tareas, eventos fijos, configuración)
* ☐ Validación de entrada: DFS para ciclos y poda de dominios
* ☐ Modelo CP-SAT con restricciones duras
* ☐ Función objetivo con prioridad, urgencia, energía y fatiga
* ☐ Respaldo EDF con heap
* ☐ Simulación de Monte Carlo del riesgo
* ☐ Curva E(t) y su ajuste por mínimos cuadrados
* ☐ Corrección de duraciones con historial
* ☐ Replanificación estable
* ☐ Experimentos de comparación y ablación
* ☐ Piloto con usuarios
* ☐ Informe final

## Riesgos

| Riesgo | Mitigación |
| --- | --- |
| Pesos mal calibrados producen planes poco naturales | Barrido de pesos y ajuste con retroalimentación del usuario |
| La curva de energía no refleja al usuario | Presentarla como hipótesis, peso moderado y calibración con autorreportes |
| Pocos datos para aprender duraciones | Factor inicial conservador y actualización bayesiana |
| Alcance excesivo | Terminar la versión 1 de punta a punta antes de la entrada con LLM y la agrupación por contexto |
| Baja participación en el piloto | Usar compañeros de curso y sesiones cortas de registro |

## Referencias

* Aeon, B., Faber, A. y Panaccio, A. (2021). [Does time management work? A meta-analysis](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7799745/). PLOS ONE.
* Buehler, R., Griffin, D. y Ross, M. (1994). Exploring the planning fallacy. Journal of Personality and Social Psychology.
* Monk, T. H. (2005). [The post-lunch dip in performance](https://www.semanticscholar.org/paper/The-post-lunch-dip-in-performance.-Monk/2a637623cc562fffcddf9aa8c41e41ef2069f3e1). Clinics in Sports Medicine.
* Monsell, S. (2003). Task switching. Trends in Cognitive Sciences.
* Zhu, M., Yang, Y. y Hsee, C. (2018). The mere urgency effect. Journal of Consumer Research.
* Naderi, B., Ruiz, R. y Roshanaei, V. (2023). [Mixed-integer programming vs. constraint programming for shop scheduling problems](https://panorama.upv.es/en/ipublic/item/10192230). INFORMS Journal on Computing.
* Refanidis, I. y Alexiadis, A. (2011). [Deployment and evaluation of SelfPlanner](https://onlinelibrary.wiley.com/doi/abs/10.1111/j.1467-8640.2010.00371.x). Computational Intelligence.
* Google OR-Tools. [Scheduling con CP-SAT](https://github.com/google/or-tools/blob/stable/ortools/sat/docs/scheduling.md).
* Xie, J. et al. (2024). [TravelPlanner: a benchmark for real-world planning with language agents](https://proceedings.mlr.press/v235/xie24j.html). ICML.
* Motion. [What auto-scheduling considers](https://www.usemotion.com/help/time-management/auto-scheduling/reference-auto-scheduling/what-auto-scheduling-considers).
* Reclaim.ai. [How Reclaim manages your schedule automatically](https://help.reclaim.ai/en/articles/6207587-how-reclaim-manages-your-schedule-automatically).