# Algoritmos del planificador (SIS214)

Qué algoritmo resuelve qué, cómo está escrito y cómo se comprobó. El pseudocódigo
sigue al código: cada sección dice el archivo, para poder abrirlo al lado. Las
cifras salen de `experimentos/resultados/RESUMEN.md` y de
`experimentos/resultados/reparto_rapido/`; son de **días sintéticos**, con semilla
fija, medidas en un solo equipo.

Notación: `n` tareas, `T` franjas de 30 minutos en el día (32 por defecto).

| Familia | Representante | También |
|---|---|---|
| [Grafos](#1-grafos) | Flujo máximo (Edmonds-Karp) con corte mínimo | DFS de ciclos, orden topológico, ruta crítica con Bellman-Ford |
| [Árboles](#2-árboles) | Árbol de búsqueda: backtracking frente a branch and bound | Min-heap, árbol de intervalos |
| [Probabilísticos](#3-probabilísticos) | Monte Carlo (riesgo) frente a Las Vegas | Monte Carlo de varios días |
| [Voraces y optimización](#4-bin-packing-first-fit-decreasing-fase-8) | First Fit Decreasing (bin packing) | Frente a CP-SAT en el reparto semanal |

---

## 1. Grafos

### 1.1 Flujo máximo: Edmonds-Karp y corte mínimo

**Qué resuelve.** Antes de llamar a CP-SAT: ¿caben las tareas obligatorias en las
franjas que tienen permitidas? Y si no caben, ¿quiénes compiten y cuánto falta?

**La red.**

```
                 cap = duración          cap = 1             cap = 1
     fuente  ───────────────────▶  tarea  ────────▶  franja  ────────▶  sumidero
                (una por tarea             (solo a sus franjas
                 obligatoria)               permitidas)
```

**Pseudocódigo** (`_edmonds_karp`, `corte_minimo`, `comprobar_factibilidad`):

```
EDMONDS-KARP(capacidades, s, t)
    residual ← copia de capacidades, con un arco inverso de capacidad 0 por cada arco
    total ← 0
    mientras BFS encuentre un camino de s a t por arcos con capacidad residual > 0:
        cuello ← mínima capacidad residual del camino
        para cada arco (u, v) del camino:
            residual[u][v] -= cuello
            residual[v][u] += cuello          // permite deshacer después
        total += cuello
    devolver total, residual

COMPROBAR(tareas)
    construir la red con las obligatorias (y sus dependencias)
    flujo, residual ← EDMONDS-KARP(red, fuente, sumidero)
    si flujo = suma de duraciones: "puede que quepan"
    S ← nodos alcanzables desde la fuente en residual      // lado de la fuente del corte mínimo
    A ← tareas que están en S                              // el cuello de botella
    N(A) ← unión de las franjas permitidas a las tareas de A
    devolver "A necesita Σ duración(A) franjas, solo tiene |N(A)|, faltan demanda − flujo"
```

**Por qué funciona.** Si hubiera un plan, mandar una unidad de flujo por cada
franja que ocupa cada tarea saturaría la demanda. Luego, flujo < demanda implica
que no hay plan. Lo contrario no vale: es una **relajación**, porque permite partir
una tarea en franjas sueltas. La explicación es la condición de Hall: un conjunto
de tareas `A` que necesita más franjas que `|N(A)|`.

**Complejidad.** Edmonds-Karp es `O(V·E²)` en general. Aquí el flujo nunca pasa de
`T` (cada franja entra al sumidero con capacidad 1), así que bastan `T` caminos:
`O(T·E)`, con `E = O(n·T)`.

**Archivo.** `planificador/algoritmos_curso/flujo_maximo.py`

**Tests** (`tests/test_flujo_maximo.py`):

- `test_red_del_libro`: el valor conocido de una red de libro de texto.
- `test_flujo_igual_al_corte_minimo`: teorema de flujo máximo y corte mínimo.
- `test_el_corte_cumple_la_condicion_de_hall`: la explicación es correcta.
- `test_nunca_descarta_un_dia_con_solucion`: no hay falsos "infactible".
- `test_es_una_relajacion_no_exige_franjas_contiguas`: el límite, documentado.

**Resultados.** De 117 días sin plan que pasan la validación básica, el flujo
detecta 69 (59 %); los otros 48 solo los descubre CP-SAT. Tarda 0,4 ms de mediana
frente a 10,6 ms de CP-SAT en esos días. La ganancia principal no es el tiempo,
sino poder decir qué tareas compiten.

### 1.2 DFS para detectar dependencias circulares

**Qué resuelve.** "A depende de B, que depende de A" no se puede planificar, y al
usuario hay que enseñarle el ciclo.

**Pseudocódigo** (`validacion.detectar_ciclo`, iterativo):

```
DETECTAR-CICLO(grafo)
    terminadas ← ∅
    para cada raíz no terminada:
        camino ← [raíz]; pila de iteradores ← [sucesoras(raíz)]
        mientras camino no esté vacío:
            v ← siguiente sucesora del último nodo del camino
            si no queda ninguna:  sacar el nodo del camino y marcarlo terminado   // negro
            si v está en camino:  devolver camino[desde v] + [v]                  // arco hacia atrás
            si v no está terminada: añadir v al camino y apilar sus sucesoras     // blanco → gris
    devolver "no hay ciclos"
```

Usa una pila explícita en lugar de recursión, así que una cadena larga de
dependencias no desborda la pila de Python.

**Complejidad.** `O(V + E)` recorrer el grafo.

**Tests** (`tests/test_validacion.py`): `test_ciclo_devuelto_en_orden_de_dependencia`,
`test_autociclo`, `test_sin_ciclo_en_un_rombo`, `test_cadena_larga_no_desborda_la_recursion`.

### 1.3 Orden topológico y ruta crítica

**Qué resuelve.** En qué orden pueden ir las tareas y cuál es la hora más temprana
a la que puede empezar cada una. Alimenta la poda de dominios que usan todos los
solvers.

**Pseudocódigo** (`validacion.orden_topologico` es Kahn; `calcular_ruta_critica`):

```
KAHN(grafo)                                  RUTA-CRÍTICA(tareas)
    cola ← nodos con grado de entrada 0          para cada i en KAHN(tareas):
    mientras la cola no esté vacía:                  inicio[i] ← 0
        u ← sacar de la cola; emitir u               para cada dependencia d de i:
        para cada sucesora v de u:                       si inicio[d] + dur[d] > inicio[i]:
            grado[v] -= 1                                    inicio[i] ← inicio[d] + dur[d]
            si grado[v] = 0: encolar v                       previa[i] ← d
    si faltan nodos: hay un ciclo                reconstruir el camino por previa[]
```

**Complejidad.** `O(V + E)` ambos.

### 1.4 La misma ruta crítica con Bellman-Ford

**Idea.** El camino más largo es el más corto con los pesos negados.

**Pseudocódigo** (`ruta_critica_bellman_ford`):

```
arcos ← (d → j, peso −duración(d)) por cada "j depende de d"
dist[i] ← 0 para todo i                     // equivale a un origen ficticio con arcos de peso 0
repetir hasta V + 1 veces:
    para cada arco (u, v, w): si dist[u] + w < dist[v]: dist[v] ← dist[u] + w; previa[v] ← u
    si ninguna distancia cambió: terminar
si aún cambiaba en la última pasada: hay un ciclo
inicio_más_temprano[i] ← −dist[i]
```

**Complejidad.** `O(V·E)`, frente a `O(V + E)` por orden topológico. Está en el
proyecto para comparar: el orden topológico gana porque aprovecha que el grafo es
acíclico.

**Archivo y tests.** `planificador/algoritmos_curso/bellman_ford.py`;
`tests/test_bellman_ford.py`: `test_coincide_con_el_orden_topologico`,
`test_rechaza_ciclos_y_referencias`.

---

## 2. Árboles

### 2.1 Árbol de búsqueda: backtracking

**Qué resuelve.** El plan óptimo del día por enumeración, como N-reinas: un nivel
por tarea y, en cada nivel, una rama por cada hora posible más la rama "dejarla
fuera".

```
                         (raíz)
                 ┌─────────┼──────────┐
   tarea 1     08:00     08:30     fuera
              ┌──┼──┐   ┌──┼──┐   ┌──┼──┐
   tarea 2   09:00 … fuera  …         …          hasta T + 1 hijos por nodo
```

**Pseudocódigo** (`Busqueda.explorar`):

```
EXPLORAR(nivel, costo)
    nodos += 1
    si nivel = n:                                   // hoja: un plan completo
        clave ← (prioridad omitida, costo + fatiga + descanso)
        si clave < mejor_clave: guardar este plan
        volver
    si PODAR(nivel, costo): volver                  // en backtracking simple, nunca
    t ← orden[nivel]
    para cada opción en OPCIONES(t):
        si opción = fuera:
            si t no es obligatoria y ninguna tarea ya puesta depende de ella:
                marcar t omitida; EXPLORAR(nivel + 1, costo + costo_omitir(t)); desmarcar
        si no, si no solapa, respeta dependencias y no pasa el tope de 3 h:
            ocupar sus franjas; EXPLORAR(nivel + 1, costo + costo_inicio(t, opción)); liberar
```

Los planes se comparan por **(prioridad omitida, costo)**, en ese orden: primero
que entre lo importante y después a qué hora.

**Complejidad.** `O((T + 1)^n · (n + T))` en el peor caso.

**Archivo.** `planificador/algoritmos_curso/backtracking.py`

### 2.2 El mismo árbol con ramificación y poda

**Qué cambia.** Tres métodos: el orden de las tareas (MRV: primero la que tiene
menos horas posibles), el orden de las opciones (primero la más barata) y `PODAR`.

**Pseudocódigo** (`BusquedaConPoda.podar`):

```
PODAR(nivel, costo)
    para cada tarea pendiente:
        si no le cabe ninguna hora y tampoco se puede omitir: podar     // rama muerta
        si no le cabe ninguna hora: su prioridad ya está perdida
        acumular su opción más barata en cota_libre
        acumular su colocación más barata en cota_colocando
    si todavía no hay ninguna solución: no podar

    // Cota 1: prioridad que se va a perder sí o sí
    mínima ← omitida + LO-QUE-NO-ENTRA(pendientes, franjas libres)      // mochila fraccionaria
    si mínima ≠ mejor_omitida: podar ⟺ mínima > mejor_omitida

    // Cota 2: empatan en prioridad; decide el costo
    cota ← cota_colocando si ya no se puede omitir nada más, si no cota_libre
    podar ⟺ costo + fatiga y descanso actuales + cota ≥ mejor_costo

LO-QUE-NO-ENTRA(pendientes, libres)
    recorrer las tareas de mayor a menor prioridad/duración
    meterlas enteras mientras quepan; de la primera que no cabe, meter la fracción
    devolver prioridad total − prioridad metida
```

**Por qué no pierde el óptimo.** Las dos cotas son **admisibles**: nunca
sobreestiman lo que falta por perder o por pagar. La mochila fraccionaria es una
relajación de la entera, cada tarea paga al menos su opción más barata, y la
fatiga y el descanso no bajan al añadir tareas.

**Complejidad.** Peor caso igual que el backtracking, `O((T + 1)^n)`. La cota
cuesta `O(n·T·d)` por nodo, con `d` la duración máxima.

**Archivo.** `planificador/algoritmos_curso/branch_and_bound.py`

**Tests** (`tests/test_busqueda.py`): `test_mismo_optimo_que_cpsat`,
`test_mismo_optimo_que_cpsat_con_seis_tareas`, `test_branch_and_bound_explora_menos_nodos`,
`test_el_limite_de_nodos_corta_la_busqueda`.

**Resultados.** Mismo óptimo que CP-SAT en las 30 instancias de 5 tareas.

| Tareas | Backtracking, mediana | Branch and bound, mediana |
|---:|---:|---:|
| 3 | 0,028 s | 0,004 s |
| 5 | 2,86 s | 0,037 s |
| 6 | 3,17 s | 0,036 s |
| 8 | 14,8 s (18 de 20 cortadas) | 0,243 s |

Con 5 tareas, en ese experimento: 181 972 nodos medianos sin poda y 815 con poda.

### 2.3 Min-heap

**Qué resuelve.** La cola de prioridad del planificador voraz EDF (la tarea con el
plazo más cercano primero). Implementado a mano, sin `heapq`.

**Pseudocódigo** (`MinHeap`): árbol binario completo en un arreglo; hijos de `i` en
`2i + 1` y `2i + 2`.

```
INSERTAR(x):   poner x al final y FLOTAR (subir mientras sea menor que su padre)
EXTRAER-MIN(): guardar la raíz, poner el último en la raíz y HUNDIR
               (bajar intercambiando con el menor de sus hijos)
HEAPIFY(A):    HUNDIR cada nodo desde el último padre hasta la raíz
```

**Complejidad.** Insertar y extraer `O(log n)`; mínimo `O(1)`; heapify `O(n)`,
porque la mayoría de los nodos está cerca de las hojas.

**Archivo y tests.** `planificador/estructuras/heap.py`; `tests/test_heap.py`:
`test_heapify_da_el_mismo_orden_que_sorted`, `test_insertar_y_extraer_intercalados`.

### 2.4 Árbol de intervalos

**Qué resuelve.** "¿Qué huecos libres hay entre mis eventos?"

**Pseudocódigo** (`ArbolIntervalos`): árbol binario de búsqueda por inicio,
construido por la mediana (queda balanceado), donde cada nodo guarda el **mayor
fin de su subárbol**.

```
SOLAPADOS(nodo, [a, b))
    si nodo es nulo o nodo.max_fin ≤ a: volver           // todo el subárbol termina antes
    SOLAPADOS(nodo.izquierdo, [a, b))
    si nodo.inicio ≥ b: volver                           // este y los de la derecha empiezan después
    si nodo.fin > a: añadir nodo
    SOLAPADOS(nodo.derecho, [a, b))

HUECOS-LIBRES(desde, hasta): recorrer SOLAPADOS(desde, hasta) en orden
    y emitir lo que queda entre uno y el siguiente
```

**Complejidad.** Construir `O(n log n)`; consultar `O(log n + k)` con `k`
resultados si los intervalos no se solapan entre sí.

**Archivo y tests.** `planificador/estructuras/arbol_intervalos.py`;
`tests/test_arbol_intervalos.py`: `test_coincide_con_el_recorrido_lineal`, `test_huecos_libres`.

---

## 3. Probabilísticos

La pareja se explica con una frase:

> **Monte Carlo** fija el tiempo y aproxima la respuesta.
> **Las Vegas** fija la respuesta correcta y deja al azar el tiempo.

### 3.1 Monte Carlo: probabilidad de cumplir un plazo

**Qué resuelve.** "Si sigo este plan, ¿con qué probabilidad termino el informe
antes de su plazo?", cuando nadie tarda exactamente lo que estimó.

**Modelo.** Cada tarea dura `d · f · exp(σ · Z)`, con `Z` normal estándar: `d` es la
duración estimada, `f` el factor de su categoría (1,25 sin historial) y `σ = 0,3`.

**Pseudocódigo** (`riesgo.simular_riesgo`, vectorizado con NumPy: cada variable es
un arreglo con las N simulaciones):

```
fin_anterior ← 0
para cada tarea del plan, en orden de inicio:
    duración ← d · f · exp(σ · Z)                        // N valores a la vez
    comienzo ← max(hora planificada, fin_anterior)       // el atraso se propaga
    fin ← comienzo + duración
    para cada evento fijo, en orden:
        si interrumpe: fin += parte del evento que cae encima   // se retoma al salir
    si la tarea tiene plazo: P[tarea] ← fracción de simulaciones con fin ≤ plazo
    fin_anterior ← fin
```

**Complejidad.** `O(n log n + k log k)` ordenar y `O(N · n · (k + 1))` simular, con
`k` eventos. El error estándar de cada probabilidad es a lo más `0,5 / √N`: con
N = 10 000, medio punto porcentual.

**Archivo.** `planificador/riesgo.py`

**Tests** (`tests/test_riesgo.py`): `test_sin_varianza_la_probabilidad_es_cero_o_uno`,
`test_sin_holgura_la_probabilidad_es_un_medio`, `test_el_retraso_se_propaga_a_la_siguiente_tarea`,
`test_un_evento_interrumpe_la_tarea`, `test_diez_mil_simulaciones_de_veinte_tareas_en_menos_de_un_segundo`.

**Resultados.** Sirve para medir el planificador mismo. En la ablación, añadir al
objetivo un margen ante el plazo sube la probabilidad media de cumplir 9,2 puntos
(p < 0,001). En cambio, corregir las duraciones con lo aprendido la **baja** 6
puntos, porque hace omitir más tareas, aunque lo que sí se programa se cumple más
(85 % frente a 74 %). Conviene contarlo tal cual.

### 3.2 Monte Carlo de varios días (fase 8)

Igual, con una diferencia en el borde del día: lo que no se alcanzó a hacer pasa a
ser trabajo al comienzo del día siguiente.

```
arrastre ← 0
para cada fecha, en orden:
    si no hay plan ese día: arrastre ← max(0, arrastre − T); continuar
    cursor ← AVANZAR(0, arrastre)                     // primero, lo que quedó de ayer
    para cada tarea del plan del día:
        cursor ← AVANZAR(max(hora planificada, cursor), duración simulada)
        días_extra[tarea] ← ⌈max(0, cursor − T) / T⌉
    arrastre ← max(0, cursor − T)

P(terminar antes de la fecha límite) ← fracción de simulaciones en que
    TODOS los bloques de la tarea acaban a más tardar ese día
```

**Archivo.** `planificador/riesgo_semana.py`

**Tests** (`tests/test_riesgo_semana.py`): `test_un_atraso_del_lunes_empuja_lo_del_martes`,
`test_un_dia_sin_plan_en_medio_absorbe_el_atraso`, `test_la_probabilidad_exige_todos_los_bloques`.

### 3.3 Las Vegas: backtracking aleatorizado con reinicios

**Qué resuelve.** El mismo problema que branch and bound, sin depender de que el
orden de exploración elegido sea bueno.

**Pseudocódigo** (`resolver_las_vegas`):

```
presupuesto ← 100 nodos
repetir:
    orden de tareas y de horas ← al azar (con semilla)
    explorar con la poda de branch and bound, hasta `presupuesto` nodos
    si el árbol se agotó: devolver la mejor solución      // demostrado óptimo
    conservar la mejor solución vista (sirve para podar)
    presupuesto ← 2 · presupuesto                         // así termina siempre
    volver a la raíz
```

**Por qué es Las Vegas.** Solo termina cuando un recorrido agota el árbol, así que
la respuesta nunca es incorrecta. Lo aleatorio es cuánto tarda. (Si se le pone un
tope total de nodos, puede cortarse antes y lo dice: estado `FEASIBLE`.)

**Complejidad.** Peor caso `O((T + 1)^n)`. Como los presupuestos crecen en
progresión geométrica, todos los intentos fallidos suman a lo más un múltiplo
constante del último.

**Archivo.** `planificador/algoritmos_curso/las_vegas.py`

**Tests.** `tests/test_busqueda.py`: `test_las_vegas_reinicia_y_sigue_siendo_optimo`,
`test_las_vegas_es_reproducible_con_la_misma_semilla`; `tests/test_riesgo.py`:
`test_variacion_de_las_vegas_entre_treinta_semillas`.

**Resultados.** En `dia_pequeno.json`, 30 semillas dan **el mismo costo** con entre
**565 y 6 681 nodos**. Esa es la definición, medida. Con 8 tareas su mediana es
1,57 s y su peor caso, 24,6 s.

---

## 4. Bin packing: First Fit Decreasing (fase 8)

**Qué resuelve.** Repartir trabajo de varios días: los **días son los
contenedores** (su capacidad son las franjas libres) y los **bloques de máximo 3 h
son los objetos**, con plazos y dependencias.

**Partir en bloques** (`macro.partir`): el menor número de bloques de tamaño ≤ 6
franjas, lo más parejos posible. 8 h = 16 franjas → `⌈16/6⌉ = 3` bloques → 6, 5, 5.

**Pseudocódigo** (`resolver_first_fit`):

```
FIRST-FIT-DECREASING(tareas, días)
    mientras queden tareas:
        t ← la de mayor duración total entre las que ya tienen resueltas sus dependencias
        si alguna de sus dependencias quedó fuera: t queda fuera; continuar
        desde ← el día siguiente al último día de sus dependencias
        para cada bloque de t:
            d ← el PRIMER día ≥ desde donde cabe y que no pasa de su plazo duro
            si no existe: deshacer todos los bloques de t; t queda fuera con su motivo
            poner el bloque en d; desde ← d            // los bloques no retroceden
```

**Complejidad.** `O(n² + E + B·D)`, con `B` bloques, `D` días y `E` dependencias:
`n²` por elegir en cada paso la tarea disponible más larga y `B·D` por buscar sitio.

En bin packing clásico FFD usa a lo más `11/9·OPT + 6/9` contenedores. **Esa
garantía no se traslada aquí**: el número de días es fijo y hay plazos y
dependencias.

**Contra qué se compara.** `macro.resolver_macro` modela lo mismo en CP-SAT, en dos
etapas: primero maximiza la prioridad incluida y después minimiza la suma de
cuadrados de la carga diaria (reparto parejo).

**Archivos.** `planificador/algoritmos_curso/first_fit.py`, `planificador/macro.py`

**Tests** (`tests/test_macro.py`): `test_todo_reparto_es_valido` (los dos métodos, 25
instancias), `test_cpsat_nunca_incluye_menos_prioridad_que_ffd`,
`test_la_prioridad_decide_que_entra` (un contraejemplo donde FFD elige mal),
`test_reparte_la_carga` frente a `test_ffd_llena_el_primer_dia`.

**Resultados** (`python -m experimentos.reparto --rapido`, 7 días, 10 instancias por
tamaño):

| Tareas | Método | Tareas colocadas | Prioridad colocada | Desequilibrio de carga | Tiempo |
|---:|---|---:|---:|---:|---:|
| 8 | CP-SAT | 7,4 | 22,8 | 1,99 | 0,23 s |
| 8 | FFD | 6,1 | 17,5 | 4,63 | < 0,01 s |
| 15 | CP-SAT | 10,3 | 35,2 | 2,57 | 0,44 s |
| 15 | FFD | 7,5 | 23,1 | 3,35 | < 0,01 s |

(Desequilibrio: desviación estándar de las franjas asignadas por día; menos es más
parejo.) FFD es instantáneo, pero no mira la prioridad y llena los primeros días.
Son 10 instancias por tamaño y sin prueba estadística: sirve para ilustrar, no para
concluir.

---

## 5. Guion de exposición (8 minutos)

| Tiempo | Qué decir | Qué mostrar |
|---|---|---|
| 0:00–0:50 | El problema: tareas, clases, plazos y energía. "Armar el día es un problema de optimización con restricciones; les voy a mostrar qué algoritmo del curso resuelve cada parte." | `streamlit run app.py`, día universitario, pulsar Planificar |
| 0:50–2:20 | **Grafos.** Primero DFS: ¿hay un ciclo? Después flujo máximo: ¿caben? Dibujar fuente, tareas, franjas, sumidero. El corte mínimo es la explicación. | `dia_infactible.json` y el mensaje con las tareas que compiten |
| 2:20–4:20 | **Árboles.** El mismo árbol de decisiones dos veces. Sin poda, 181 972 nodos; con dos cotas admisibles, 815. Explicar una cota: la mochila fraccionaria. | Pestaña "Algoritmos del curso" y `crecimiento.png` |
| 4:20–6:10 | **Probabilísticos.** La frase de la pareja. Monte Carlo: 10 000 días simulados y una probabilidad por plazo. Las Vegas: 30 semillas, mismo costo, de 565 a 6 681 nodos. | Probabilidades en la pestaña Plan; `las_vegas_30_semillas.csv` |
| 6:10–7:20 | **Bin packing.** La semana: días = contenedores. FFD en cuatro líneas y por qué pierde contra CP-SAT: no mira la prioridad. | Vista Semana, "Planificar la semana" |
| 7:20–8:00 | **Cierre honesto.** Qué no funcionó: corregir duraciones bajó la probabilidad media de cumplir plazos. Qué aprendimos midiendo. | `RESUMEN.md`, primera sección |

---

## 6. Preguntas probables del docente

**¿Por qué usar CP-SAT si ya implementaron backtracking?**
Porque el backtracking es exponencial: con 8 tareas se cortó en 18 de 20 días, y
CP-SAT resuelve 20 tareas en alrededor de 1 s. Los algoritmos a mano sirven para
entender el problema y para comprobar que todos llegan al mismo óptimo.

**Si el flujo máximo dice que sí caben, ¿caben?**
No necesariamente. Es una relajación: no exige franjas seguidas. Solo el "no caben"
es una garantía. Hay un test con un contraejemplo.

**¿Por qué Edmonds-Karp y no Ford-Fulkerson a secas?**
Edmonds-Karp *es* Ford-Fulkerson eligiendo cada camino con BFS. Esa elección da la
cota polinomial `O(V·E²)`, independiente del valor de las capacidades.

**¿Qué hace admisible a la cota de branch and bound?**
Que nunca sobreestima el costo de completar la rama. Si sobreestimara, podría
cortar la rama donde está el óptimo.

**¿Qué es MRV y por qué ayuda?**
*Minimum remaining values*: decidir primero la tarea con menos horas posibles. Los
callejones sin salida aparecen arriba del árbol, donde podar ahorra más.

**¿Las Vegas puede no terminar?**
El presupuesto de nodos se duplica en cada reinicio, así que alguna vez supera el
tamaño del árbol y el recorrido termina.

**¿Por qué 10 000 simulaciones?**
El error estándar de una proporción es a lo más `0,5/√N`. Con 10 000 es 0,005. Para
reducirlo a la mitad harían falta 40 000.

**¿Por qué log-normal?**
Una duración no puede ser negativa y los retrasos tienen cola larga: es más fácil
tardar el doble que terminar en cero.

**¿Por qué Bellman-Ford si el orden topológico es mejor?**
Para comparar. Bellman-Ford sirve con ciclos y pesos negativos en general y cuesta
`O(V·E)`; aquí el grafo es acíclico, así que `O(V + E)` es posible.

**¿FFD no tiene una garantía de aproximación?**
En bin packing clásico, sí. Aquí se maximiza lo que entra en un número fijo de
días, con plazos y dependencias, y esa garantía no aplica.

**¿Probaron esto con personas reales?**
No. Los experimentos usan días sintéticos y la curva de energía es supuesta. Está
en la sección de limitaciones del resumen.

**¿Qué decide la IA en este sistema?**
Nada por sí sola. El plan lo genera el solver, los hábitos son una regla de
frecuencia (3 de los últimos 6 martes) y lo que se propone para la semana no se
guarda hasta que el usuario lo aprueba.
