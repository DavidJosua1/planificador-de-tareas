# Resumen de hallazgos (fase 5)

Corrida del 13 y 14 de diciembre de 2026 sobre el commit `423f57d`. El equipo y
las versiones están en `entorno.json`.

**Instancias.** 120 días aleatorios con semilla fija (30 de 5, 10, 15 y 20
tareas), con carga holgada, justa o sobrecargada. Son sintéticos: nada de esto se
midió con personas.

## Lo que contradice la propuesta de valor

Léase antes que el resto.

1. **Corregir las duraciones baja la probabilidad media de cumplir los plazos**,
   de 62.5 % a 56.5 % (p = 0.002), y deja fuera 1.5 tareas más por día.
2. **El planificador completo no mejora los plazos frente a uno sin nada**: 56.5 %
   con energía, corrección y margen; 56.6 % sin ninguno. La corrección anula lo
   que gana el margen.
3. **La energía mejora poco**: el ajuste sube de 82 % a 86 %, medido con la misma
   curva que el solver optimiza, y no cambia la probabilidad de cumplir plazos.
4. **Con 20 tareas CP-SAT no siempre baja de 1 s**: 27 de 30 en la comparación y
   8 de 20 en el experimento de crecimiento.

El punto 1 tiene una explicación (ver "Qué hay detrás de la corrección"), pero la
frase "aprende tus duraciones y por eso cumples más plazos" no está respaldada.

Lo que sí se sostiene: el **margen** ante el plazo sube la probabilidad en todas
las realidades probadas, CP-SAT supera con claridad a EDF, y el flujo máximo
explica a tiempo muchos días imposibles.

## 1. Comparación de solvers

CP-SAT con todos los núcleos y límite de 10 s es la referencia. Probó el óptimo
en las 120 instancias.

| Tareas | CP-SAT, mediana / máximo (s) | EDF: instancias con menos prioridad | EDF: prioridad perdida media |
|---|---|---|---|
| 5 | 0.08 / 0.35 | 10 de 30 | 0.7 |
| 10 | 0.26 / 0.45 | 16 de 29 | 2.3 |
| 15 | 0.42 / 0.83 | 18 de 30 | 3.6 |
| 20 | 0.66 / 1.07 | 29 de 30 | 8.2 |

- EDF tarda milisegundos, pero solo igualó el plan de CP-SAT en 5 de los 30 días
  de 5 tareas y en ninguno de los de 10, 15 y 20. En un día de 10 tareas no ubicó
  las obligatorias.
- La pérdida de prioridad de EDF es significativa en los cuatro tamaños
  (Wilcoxon con corrección de Holm, p < 0.01).
- Cuando EDF incluye la misma prioridad que CP-SAT, su costo es mayor: 22 % de
  media con 5 tareas (20 instancias), 86 % con 10 (13) y 76 % con 15 (12). Con 20
  solo hay un caso.
- Backtracking, branch and bound y Las Vegas (5 tareas, 30 instancias) dieron
  siempre el mismo óptimo que CP-SAT. Nodos medianos: 702, 83 y 237.

El panel derecho de `comparacion_brecha_edf.png` (28 % a 112 %) mezcla planes que
incluyen distinta prioridad, cuyos costos no son comparables. Úsense las cifras
de arriba.

## 2. CP-SAT con 1 núcleo frente a todos

| Tareas | Mediana 1 núcleo / todos (s) | Óptimo probado con 1 núcleo |
|---|---|---|
| 5 | 0.05 / 0.08 | 30 de 30 |
| 10 | 0.34 / 0.26 | 28 de 30 |
| 15 | 2.08 / 0.42 | 19 de 30 |
| 20 | 11.03 / 0.66 | 6 de 30 |

- Con 1 núcleo nunca se perdió prioridad: lo que falla es probar y pulir el costo.
- La diferencia de costo solo es significativa con 20 tareas: 5.6 % de media y
  43 % en el peor caso.
- Con 5 tareas un solo núcleo es más rápido: repartir el trabajo cuesta.

## 3. Flujo máximo

268 días o variantes puestos a prueba: 68 descartados al generar y 200 con 70 % de
tareas obligatorias.

| Quién detecta que no hay plan | Días |
|---|---|
| Validación (una tarea sola ya no cabe) | 63 |
| Flujo máximo | 69 |
| Solo CP-SAT | 48 |
| (Sí había plan) | 88 |

- De los 117 días sin plan que pasan la validación, el flujo detecta **69 (59 %)**.
- Tarda 0.4 ms (mediana) frente a 10.6 ms de CP-SAT en esos días.
- El ahorro total es de 0.95 s en 69 días. **La ganancia real no es el tiempo,
  sino la explicación**: qué tareas compiten y cuántas franjas faltan.
- Es una relajación: no ve que las tareas necesitan franjas seguidas, y por eso
  deja pasar 48.

## 4. Mochila frente a CP-SAT (45 días sobrecargados)

- La mochila suma más prioridad en 44 de 45 días (5.1 puntos de media).
- **En ninguno de esos 44 su selección se puede programar**: en 37 no cabe y en 7
  elige una tarea sin la que depende. El otro día nadie programa nada.
- Sirve como cota superior, no como planificador: solo cuenta franjas, sin
  contigüidad, ventanas, plazos, dependencias ni el tope de 3 h.

## 5. Crecimiento del tiempo

Mediana en segundos, 20 instancias por tamaño, límite de 1 000 000 de nodos.

| Tareas | Backtracking | Branch and bound | Las Vegas | CP-SAT | CP-SAT 1 núcleo |
|---|---|---|---|---|---|
| 3 | 0.028 | 0.004 | 0.006 | 0.063 | 0.042 |
| 5 | 2.86 | 0.037 | 0.100 | 0.112 | 0.088 |
| 6 | 3.17 | 0.036 | 0.175 | 0.120 | 0.098 |
| 8 | 14.8 (18 de 20 cortadas) | 0.243 | 1.57 | 0.185 | 0.164 |
| 10 | | | | 0.30 | 0.38 |
| 15 | | | | 0.59 | 1.31 |
| 20 | | | | 1.04 | 11.0 (13 de 20 sin probar) |

- El backtracking crece de forma exponencial: con 7 tareas ya se corta en 12 de 20,
  así que sus tiempos de 7 y 8 son cotas inferiores.
- La poda funciona: con 5 tareas, 815 nodos medianos frente a 181 972.
- Branch and bound gana a CP-SAT en mediana hasta 6 tareas, pero tiene casos
  largos (8.7 s con 8).
- Las Vegas depende de la suerte: hasta 24.6 s con 8 tareas. En `dia_pequeno.json`,
  30 semillas dan el mismo costo con entre 565 y 6681 nodos
  (`las_vegas_30_semillas.csv`).

## 6. Ablación: energía, corrección y margen

Probabilidad de cumplir los plazos de hoy (%), simulada con los factores **reales**
de cada instancia. Una tarea omitida vale 0. Energía encendida.

| Carga | Ni corrección ni margen | Solo margen | Solo corrección | Los dos |
|---|---|---|---|---|
| Holgado | 80.9 | **88.5** | 74.2 | 84.8 |
| Justo | 50.3 | **61.5** | 45.7 | 58.1 |
| Sobrecargado | 40.7 | **46.1** | 30.9 | 36.0 |
| Todas | 54.4 | **62.5** | 47.3 | 56.5 |
| Peor tarea del día (todas) | 7.1 | **15.9** | 5.7 | 12.2 |

Efecto de cada componente en el planificador completo, instancia a instancia:

| Componente | Probabilidad media | Peor tarea | Ajuste de energía | Omitidas |
|---|---|---|---|---|
| Margen | **+9.2** puntos (p < 0.001) | +6.5 (p = 0.001) | −1.4 puntos | sin cambio claro |
| Corrección | **−6.0** puntos (p = 0.002) | −3.7 (no significativo) | sin cambio | +1.5 |
| Energía | −0.7 puntos (no significativo) | −1.1 (no significativo) | +4.1 puntos | sin cambio |

(Valores p con corrección de Holm; 119 instancias con plazos hoy.)

Las 960 resoluciones probaron el óptimo.

### Qué hay detrás de la corrección

`diagnostico_correccion.csv` es un análisis **posterior**, hecho para explicar el
resultado anterior. Mide lo que cada plan programa: cuánto de ello se termina
antes de su plazo o del fin del día.

| Por día, media de 120 | Sin corrección | Con corrección |
|---|---|---|
| Tareas programadas | 10.0 | 8.5 |
| De lo programado, se cumple | 74 % | **85 %** |
| Tareas que se espera terminar | 7.55 | 7.30 |
| Prioridad que se espera terminar | 24.9 | 23.8 |

- La corrección hace el plan **más fiable** (+11 puntos, p < 0.001): promete menos
  y cumple más.
- Termina algo menos en total (−3 % de tareas, −4 % de prioridad). En días
  holgados y justos queda igual; la pérdida está en los sobrecargados (19.3 puntos
  de prioridad frente a 22.2).
- En los 38 días donde omite el mismo número de tareas, la probabilidad media de
  la ablación casi no cambia (−0.5 puntos). La caída viene de los días en que
  omite más.

En este modelo, **prometer de más sale gratis**: una tarea programada que no se
termina cuenta igual que una omitida. Si al usuario le importa que el plan sea
creíble, la corrección ayuda; si le importa terminar lo máximo posible, no.

## 7. Sensibilidad a otras "realidades"

Los mismos planes, simulados suponiendo otros factores reales (cuánto más tarda
todo) y otra dispersión. Probabilidad media (%), energía encendida.

| Factor real | σ real | Ni una ni otra | Solo margen | Solo corrección | Los dos |
|---|---|---|---|---|---|
| 1.00 | 0.3 | 58.8 | 71.5 | 49.7 | 59.8 |
| 1.25 | 0.3 | 55.4 | 65.2 | 47.4 | 56.6 |
| 1.50 | 0.3 | 50.8 | 55.5 | 43.9 | 50.9 |
| 1.00 | 0.5 | 56.9 | 67.4 | 48.1 | 57.4 |
| 1.25 | 0.5 | 52.6 | 59.5 | 45.0 | 52.7 |
| 1.50 | 0.5 | 47.7 | 50.9 | 41.4 | 46.8 |

- El margen ayuda en las seis, y menos cuanto peor es la realidad (+12.7 puntos
  sin sesgo, +3.2 con factor 1.5 y σ 0.5).
- "Solo corrección" queda última en las seis, incluso con factor 1.5.

## Limitaciones

**De los datos**

- Todo es sintético. Los factores reales salen de una distribución uniforme entre
  1.0 y 1.7 elegida por nosotros, y el historial del que se aprende, del mismo
  modelo log-normal que usa la simulación.
- El generador solo acepta días factibles con las duraciones estimadas y con las
  corregidas, y no crea tareas de más de 3 h. Los días más difíciles quedan fuera.
- No hay datos de energía de personas reales: E(t) es la curva supuesta.

**De la simulación**

- Las tareas se hacen en el orden del plan y **ninguna empieza antes de su hora**.
  Una persona adelantaría trabajo si termina pronto. Esto perjudica a la
  corrección, que deja huecos más largos.
- Una tarea omitida vale 0, aunque alguien podría hacerla igual.
- El margen usa la misma forma log-normal con la que se evalúa: su ganancia está
  favorecida.
- El ajuste de energía se mide con la curva que se optimiza: el +4 es una
  comprobación de que el término actúa, no de que la persona rinda más.

**Del modelo**

- Las franjas son de 30 minutos: corregir una tarea corta puede duplicarla.
- El tope de 3 h impide programar tareas más largas; hay que partirlas a mano.
- Los pesos se calibraron a mano con pocos días de ejemplo.

**De las mediciones**

- Un solo equipo (portátil con Windows) y una sola corrida por instancia. Los
  tiempos varían con la carga de la máquina.
- Las duraciones de cada experimento se estimaron por las fechas de los archivos.
- Los solvers del curso solo se compararon en calidad con 5 tareas.

## Qué haría falta para decidir sobre la corrección

1. Probar una simulación que permita adelantar tareas cuando se termina antes.
2. Probar la corrección solo en el riesgo (avisar) sin alargar el plan.
3. Registrar unas semanas de duraciones y cumplimiento de personas reales.
