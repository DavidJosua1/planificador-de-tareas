# Planificador inteligente de tareas: diseño, implementación y evaluación de algoritmos para organizar el día de un estudiante

David Josue Mamani Parillo

Escuela Profesional de Ingeniería de Sistemas, Universidad Nacional del Altiplano

SIS214: Análisis y Diseño de Algoritmos

Docentes: Allca Mamani Ubaldo y Mamani Huacani Zulema Lilian

16 de diciembre de 2026

---

# Resumen

Organizar un día con clases, tareas de distinta importancia y plazos que se cruzan es un problema de optimización combinatoria que la mayoría de estudiantes resuelve a ojo. Este trabajo presenta un planificador que construye ese horario con programación con restricciones (CP-SAT) y que implementa a mano los algoritmos del curso: flujo máximo, recorridos en grafos, backtracking, ramificación y poda, y algoritmos probabilísticos de tipo Monte Carlo y Las Vegas. El sistema se evaluó con 120 días sintéticos generados con semilla fija, pruebas de Wilcoxon con corrección de Holm y una ablación de tres componentes. CP-SAT probó el óptimo en las 120 instancias y superó de forma significativa a la heurística voraz EDF. Con cinco tareas, la ramificación y poda redujo la mediana de nodos explorados de 181 972 a 815. Un margen de seguridad ante los plazos aumentó en 9.2 puntos porcentuales la probabilidad media de cumplirlos (*p* < .001). No todo resultó como se esperaba: corregir las duraciones con el historial redujo esa probabilidad en 6.0 puntos (*p* = .002), porque el plan deja fuera más tareas, y el término de energía mejoró solo el indicador que él mismo optimiza. Ninguna conclusión se ha validado todavía con personas.

*Palabras clave:* planificación de tareas, programación con restricciones, ramificación y poda, flujo máximo, simulación de Monte Carlo, falacia de planificación

---

# Introducción

Cualquier estudiante universitario conoce la escena: es de noche, hay un informe que vence mañana, dos prácticas pendientes, clases desde temprano y la sensación de que todo debería caber en el día. A veces cabe. Otras veces no, y eso se descubre recién a las once de la noche.

Las aplicaciones de listas de tareas ayudan a recordar qué hay que hacer, pero dejan sin responder las preguntas difíciles: a qué hora conviene hacer cada cosa, qué se sacrifica cuando no alcanza el tiempo y qué tan realista es llegar a un plazo. Esas tres preguntas tienen una traducción bastante directa al lenguaje de un curso de algoritmos. La primera es un problema de asignación con restricciones; la segunda, uno de selección con capacidad limitada; la tercera, una estimación bajo incertidumbre.

De ahí nació este proyecto. El objetivo no era solo tener una aplicación que funcione, sino usar un problema cotidiano para poner a trabajar juntos los temas de Análisis y Diseño de Algoritmos y, sobre todo, medirlos. Por eso conviven en el mismo sistema un solver industrial (CP-SAT) y varios algoritmos escritos a mano que resuelven el mismo problema en instancias pequeñas. Tener ambos permite comprobar que llegan al mismo óptimo y ver dónde deja de ser viable cada uno.

El informe sigue el orden del trabajo. Primero se plantea el problema y se revisa la base teórica; después se describen los algoritmos con su pseudocódigo y su complejidad; luego, la metodología y los resultados experimentales. Algunos de esos resultados contradicen lo que se esperaba al empezar. Se reportan igual, porque terminaron siendo la parte de la que más se aprendió.

# Planteamiento del problema

Se tiene un día dividido en $T = 32$ franjas de 30 minutos (de 06:00 a 22:00 por defecto), un conjunto de eventos fijos que no se pueden mover y un conjunto de $n$ tareas. Cada tarea $i$ tiene una duración $d_i$ en franjas, una prioridad $p_i$ entre 1 y 5, un nivel de energía requerida y, opcionalmente, un plazo, ventanas horarias permitidas y dependencias con otras tareas.

Un plan asigna a cada tarea una franja de inicio $s_i$ o la deja fuera. Es válido si cumple lo siguiente:

1. No hay dos tareas, ni una tarea y un evento, en la misma franja.
2. Cada tarea cae dentro de sus ventanas y, si su plazo es duro, termina antes de él.
3. Una tarea empieza después de que terminen todas aquellas de las que depende.
4. Las tareas obligatorias están incluidas.
5. Ninguna racha de trabajo que incluya una tarea supera las 3 horas sin una pausa de al menos 30 minutos.

Entre los planes válidos se busca el mejor con un criterio lexicográfico: primero se maximiza la prioridad incluida, $\sum_i p_i o_i$, donde $o_i = 1$ si la tarea entra; luego, sin ceder nada de esa prioridad, se minimiza un costo que combina la hora de inicio, la urgencia, el déficit de energía, la fatiga, la falta de descansos y la cercanía al plazo.

El problema pertenece a la familia de la programación de tareas en una máquina con ventanas de tiempo y precedencias, para la que se conocen numerosas variantes NP-difíciles (Lenstra et al., 1977). En términos prácticos, cada tarea tiene hasta $T + 1$ opciones (empezar en alguna franja o quedar fuera), de modo que la enumeración ingenua recorre del orden de $(T+1)^n$ combinaciones. Con 5 tareas son unos 39 millones; con 10, más de $10^{15}$.

La pregunta que guía el trabajo es, entonces: ¿es posible generar en alrededor de un segundo un plan diario de hasta 20 tareas que respete todas estas restricciones, que explique sus decisiones y que informe con qué probabilidad se cumplirán los plazos?

# Justificación

Hay razones para pensar que el problema vale la pena. El metaanálisis de Aeon et al. (2021), con 53 957 participantes, encontró que la gestión del tiempo se relaciona de forma moderada con el rendimiento laboral, el rendimiento académico y el bienestar. Al mismo tiempo, planificar bien a mano es difícil por motivos documentados: subestimamos cuánto tardaremos (Buehler et al., 1994) y tendemos a atender lo urgente antes que lo importante (Zhu et al., 2018). Una herramienta que haga explícitos el tiempo disponible y el riesgo ataca ambos problemas.

También hay una justificación técnica. Se podría pensar en delegar el horario a un modelo de lenguaje, pero la evidencia disponible desaconseja hacerlo sin más: en el benchmark TravelPlanner, que evalúa planificación con múltiples restricciones, GPT-4 logró una tasa de éxito de apenas 0.6 % (Xie et al., 2024). Para un problema donde un solo solapamiento invalida el resultado, tiene más sentido un método que garantice las restricciones por construcción.

Por último, la justificación académica. El problema es lo bastante rico para que cada unidad del curso tenga un lugar natural y no forzado: las dependencias son un grafo, la factibilidad es un flujo, la búsqueda del óptimo es un árbol y la incertidumbre en las duraciones pide un método probabilístico. Eso permite comparar técnicas sobre los mismos datos en lugar de estudiarlas por separado.

# Objetivos

## Objetivo general

Diseñar, implementar y evaluar experimentalmente un planificador diario de tareas que combine programación con restricciones y los algoritmos del curso SIS214, y que estime la probabilidad de cumplir los plazos del plan generado.

## Objetivos específicos

1. Modelar el problema de planificación diaria con restricciones duras y una función objetivo en dos etapas, y resolverlo con CP-SAT.
2. Implementar a mano algoritmos de grafos (DFS, orden topológico, Bellman-Ford y flujo máximo) para validar la entrada y explicar por qué un día no tiene solución.
3. Implementar backtracking, ramificación y poda y un algoritmo Las Vegas, verificar que alcanzan el mismo óptimo que CP-SAT en instancias pequeñas y comparar su esfuerzo de cómputo.
4. Estimar mediante simulación de Monte Carlo la probabilidad de cumplir cada plazo.
5. Medir, con una ablación y pruebas estadísticas, el aporte del término de energía, de la corrección de duraciones y del margen ante los plazos.
6. Integrar el sistema en una interfaz utilizable, con persistencia local y planificación semanal.

# Marco teórico

## Gestión del tiempo y evidencia

### La falacia de planificación

Buehler et al. (1994) mostraron que las personas predicen tiempos de finalización demasiado optimistas para tareas propias, tanto académicas como de otro tipo. Su explicación es que, al estimar, nos concentramos en el escenario de cómo vamos a hacer la tarea y dejamos de lado cuánto tardamos en tareas parecidas en el pasado. Un detalle relevante para este proyecto es que, cuando se indujo a los participantes a conectar su predicción con esa experiencia pasada, el sesgo optimista desapareció.

En el planificador esto se traduce en dos decisiones. Sin historial, la simulación de riesgo supone que todo tardará 1.25 veces lo estimado. Con historial suficiente (al menos tres tareas terminadas de una categoría), ese valor se reemplaza por la mediana del cociente entre duración real y estimada. El 1.25 es un supuesto conservador del diseño; no es una cifra tomada de Buehler et al.

### El bajón de media tarde

Monk (2005) describe una caída del desempeño a media tarde, asociada a un aumento de la propensión al sueño, que puede presentarse incluso sin haber almorzado y sin que la persona sepa qué hora es. El autor la vincula con el sistema circadiano y precisa que se observa en algunas medidas de desempeño y en algunas personas, no en todas.

El planificador representa esta idea con una curva de energía $E(t)$, normalizada entre 0 y 1, y penaliza ubicar tareas exigentes donde la curva es baja. Dada la variabilidad entre personas que señala el propio Monk, la curva se trata como una hipótesis ajustable con autorreportes y no como un hecho sobre cada usuario.

### Urgencia frente a importancia

Zhu et al. (2018) documentaron en cinco experimentos el llamado efecto de mera urgencia: la tendencia a preferir tareas con un plazo aparente corto por encima de tareas objetivamente más valiosas, incluso cuando se controlan las razones que justificarían esa elección. Este resultado motivó el objetivo lexicográfico del sistema. Qué entra en el día lo decide la prioridad; la urgencia solo participa después, al decidir en qué orden.

### Cambios de tarea e intenciones de implementación

Dos resultados más respaldan la idea de producir un horario con horas concretas. El primero es el costo de alternar entre tareas: Monsell (2003) revisa evidencia de que las respuestas son más lentas y, por lo general, más propensas a error inmediatamente después de un cambio de tarea, un costo que la preparación reduce pero no elimina. Es coherente con modelar las tareas como bloques contiguos. El segundo es el efecto de las intenciones de implementación, planes que especifican cuándo, dónde y cómo se actuará. Gollwitzer y Sheeran (2006) reportan, a partir de 94 pruebas independientes, un efecto de magnitud media a grande (*d* = 0.65) sobre el logro de metas. Un plan que dice «informe, de 9:00 a 11:00» se parece más a eso que un ítem en una lista.

## Problemas NP-difíciles

Un problema es NP-difícil si cualquier problema de la clase NP se puede reducir a él en tiempo polinomial; para ellos no se conoce ningún algoritmo exacto de tiempo polinomial (Cormen et al., 2022). Lenstra et al. (1977) establecieron la complejidad de una amplia variedad de problemas de programación de tareas en máquinas y mostraron que añadir elementos aparentemente menores, como fechas de disponibilidad o precedencias, puede convertir un problema tratable en uno NP-difícil.

Ante esto hay, a grandes rasgos, tres salidas: buscar de forma exacta podando lo más posible, usar una heurística rápida sin garantía de optimalidad o relajar el problema para obtener cotas. El proyecto usa las tres: ramificación y poda y CP-SAT en el primer grupo, EDF y First Fit Decreasing en el segundo, y flujo máximo y mochila fraccionaria en el tercero.

## Programación con restricciones y CP-SAT

En programación con restricciones se declaran variables, sus dominios y las condiciones que deben cumplir, y el solver se encarga de la búsqueda combinando propagación de restricciones con exploración. CP-SAT es el solver de este tipo incluido en Google OR-Tools (Google, s. f.). Ofrece variables de intervalo y restricciones de no solapamiento, que encajan de manera natural con un horario, y puede informar si la solución devuelta es óptima o solo factible.

No es una elección exótica. Naderi et al. (2023) compararon modelos de programación entera mixta y de programación con restricciones en 12 problemas de programación de tareas y sostienen que los desarrollos recientes han convertido a la segunda en una alternativa viable a la primera. En el dominio específico de las agendas personales, Refanidis y Alexiadis (2011) desplegaron y evaluaron SelfPlanner, un calendario inteligente que ubica tareas individuales en el tiempo mediante *Squeaky Wheel Optimization*, lo que muestra que el problema se ha abordado antes con técnicas de optimización.

## Los algoritmos del curso

**Grafos.** La búsqueda en profundidad permite detectar ciclos en tiempo lineal (Tarjan, 1972; Cormen et al., 2022) y el algoritmo de Kahn (1962) produce un orden topológico. El camino más corto con pesos negativos se puede calcular por relajaciones sucesivas, en el método asociado a Bellman (1958) conocido como Bellman-Ford.

**Flujo máximo.** Ford y Fulkerson (1956) formularon el método de caminos aumentantes para hallar el flujo máximo en una red. Edmonds y Karp (1972) mostraron que elegir siempre el camino aumentante con menos arcos, lo que se logra con BFS, garantiza un número polinomial de iteraciones con independencia de las capacidades. El valor del flujo máximo coincide con la capacidad del corte mínimo, y ese corte identifica el cuello de botella de la red.

**Árboles y búsqueda.** El backtracking recorre en profundidad el árbol de decisiones parciales y abandona una rama cuando viola una restricción. La ramificación y poda añade cotas: abandona también las ramas que no pueden mejorar la mejor solución conocida. Para que no se pierda el óptimo, la cota debe ser admisible, es decir, no sobreestimar lo que falta por pagar.

**Algoritmos probabilísticos.** El método de Monte Carlo aproxima una cantidad por muestreo aleatorio (Metropolis & Ulam, 1949): el tiempo de cómputo está acotado y la respuesta tiene error. Un algoritmo Las Vegas es el caso opuesto: la respuesta es correcta y lo aleatorio es el tiempo que tarda. Luby et al. (1993) estudiaron cómo acelerar este segundo tipo de algoritmos mediante reinicios.

**Empaquetamiento.** En *bin packing* se busca guardar objetos en el menor número de contenedores. La heurística First Fit Decreasing ordena los objetos de mayor a menor y coloca cada uno en el primer contenedor donde cabe; usa como máximo $\tfrac{11}{9}\,OPT + \tfrac{6}{9}$ contenedores, y esa cota es ajustada (Dósa, 2007).

# Análisis y diseño de algoritmos

## Arquitectura general

El sistema es una tubería (Figura 1). La entrada se valida, se podan las franjas imposibles para cada tarea, se comprueba con flujo máximo si las obligatorias pueden caber y recién entonces se llama al solver. El plan resultante pasa por la simulación de riesgo. Todos los solvers comparten la misma validación, la misma función objetivo y el mismo tope de trabajo seguido, que es lo que hace justa la comparación entre ellos.

**Figura 1**

*Arquitectura del planificador*

![Arquitectura del planificador](figuras/arquitectura.png)

*Nota.* Las líneas discontinuas indican componentes que alimentan a la planificación diaria desde fuera: el reparto semanal y las duraciones aprendidas. Elaboración propia.

El pseudocódigo de esta sección sigue al código del repositorio; en cada caso se indica el archivo. La Tabla 1 resume las complejidades.

**Tabla 1**

*Complejidad temporal de los algoritmos implementados*

| Algoritmo | Archivo | Complejidad |
|---|---|---|
| Detección de ciclos (DFS) | `validacion.py` | $O(V + E)$ |
| Orden topológico (Kahn) | `validacion.py` | $O(V + E)$ |
| Ruta crítica sobre orden topológico | `validacion.py` | $O(V + E)$ |
| Ruta crítica con Bellman-Ford | `bellman_ford.py` | $O(V \cdot E)$ |
| Edmonds-Karp en esta red | `flujo_maximo.py` | $O(T \cdot E)$, con $E = O(nT)$ |
| Min-heap: insertar y extraer | `heap.py` | $O(\log n)$ |
| Min-heap: construir | `heap.py` | $O(n)$ |
| Árbol de intervalos: construir | `arbol_intervalos.py` | $O(n \log n)$ |
| Árbol de intervalos: consultar | `arbol_intervalos.py` | $O(\log n + k)$ sin solapes |
| Backtracking | `backtracking.py` | $O((T+1)^n (n + T))$ |
| Ramificación y poda | `branch_and_bound.py` | $O((T+1)^n)$ nodos en el peor caso |
| Las Vegas | `las_vegas.py` | $O((T+1)^n)$ en el peor caso |
| Monte Carlo | `riesgo.py` | $O(n \log n + k \log k + N n (k+1))$ |
| First Fit Decreasing | `first_fit.py` | $O(n^2 + E + BD)$ |

*Nota.* $n$ = tareas (o intervalos); $T$ = franjas del día; $V$, $E$ = vértices y arcos; $k$ = eventos fijos o resultados de la consulta; $N$ = simulaciones; $B$ = bloques; $D$ = días.

## Grafos

### Flujo máximo con corte mínimo

Antes de invocar a CP-SAT conviene responder una pregunta más barata: ¿hay siquiera franjas suficientes para las tareas obligatorias? Se construye una red de cuatro capas. De la fuente sale un arco hacia cada tarea obligatoria, con capacidad igual a su duración; de cada tarea, un arco de capacidad 1 hacia cada franja que tiene permitida; y de cada franja, un arco de capacidad 1 hacia el sumidero.

```
EDMONDS-KARP(capacidades, s, t)
    residual ← copia de capacidades, con un arco inverso de capacidad 0 por cada arco
    total ← 0
    mientras BFS encuentre un camino de s a t por arcos con capacidad residual > 0:
        cuello ← mínima capacidad residual del camino
        para cada arco (u, v) del camino:
            residual[u][v] ← residual[u][v] − cuello
            residual[v][u] ← residual[v][u] + cuello
        total ← total + cuello
    devolver total, residual

COMPROBAR-FACTIBILIDAD(tareas, eventos)
    red ← construir la red con las obligatorias y sus dominios ya podados
    flujo, residual ← EDMONDS-KARP(red, fuente, sumidero)
    si flujo = suma de duraciones:
        devolver "puede que quepan"
    S ← nodos alcanzables desde la fuente en residual
    A ← tareas que pertenecen a S
    N(A) ← unión de las franjas permitidas a las tareas de A
    devolver "no caben", A, N(A), faltan = demanda − flujo
```

Si existiera un plan, bastaría enviar una unidad de flujo por cada franja que ocupa cada tarea para saturar la demanda. Por lo tanto, un flujo menor que la demanda demuestra que no hay plan. La implicación inversa es falsa: la red permite partir una tarea en franjas sueltas, así que es una relajación.

Lo más útil del algoritmo es el corte mínimo, porque convierte un «no se puede» en una explicación. Los nodos alcanzables desde la fuente en el grafo residual contienen un conjunto de tareas $A$ que necesita más franjas que las disponibles en $N(A)$, lo que corresponde a una violación de la condición de Hall. Al usuario se le puede decir qué tareas compiten, en qué horario y cuántas franjas faltan.

En general Edmonds-Karp es $O(VE^2)$. En esta red el flujo no puede pasar de $T$, porque cada franja aporta a lo más una unidad al sumidero, de modo que bastan $T$ caminos aumentantes y el costo baja a $O(T \cdot E)$.

### Detección de ciclos con DFS

Si el informe depende de la encuesta y la encuesta depende del informe, no hay horario posible. La detección es un DFS con pila explícita, que además devuelve el ciclo encontrado para mostrárselo al usuario (`validacion.detectar_ciclo`).

```
DETECTAR-CICLO(grafo)
    terminadas ← ∅
    para cada raíz que no esté en terminadas:
        camino ← [raíz]
        pila ← [iterador sobre sucesoras(raíz)]
        mientras camino no esté vacío:
            v ← siguiente elemento del iterador en el tope de la pila
            si el iterador se agotó:
                sacar el iterador y el último nodo del camino
                añadir ese nodo a terminadas
            si no, si v está en camino:
                devolver camino desde v, seguido de v        // arco hacia atrás
            si no, si v no está en terminadas:
                añadir v al camino y apilar el iterador de sus sucesoras
    devolver "no hay ciclos"
```

Cada nodo entra al camino una vez y cada arco se examina una vez, por lo que el recorrido es $O(V + E)$. La versión iterativa evita depender del límite de recursión de Python en cadenas largas de dependencias.

### Orden topológico y ruta crítica

Con la garantía de que no hay ciclos, el algoritmo de Kahn ordena las tareas de modo que cada una quede después de sus dependencias. Sobre ese orden, la hora más temprana a la que puede empezar cada tarea se calcula en una sola pasada.

```
ORDEN-TOPOLÓGICO(grafo)
    cola ← nodos con grado de entrada 0
    orden ← []
    mientras la cola no esté vacía:
        u ← sacar de la cola
        añadir u a orden
        para cada sucesora v de u:
            grado[v] ← grado[v] − 1
            si grado[v] = 0: encolar v
    si |orden| ≠ número de nodos: error, hay un ciclo
    devolver orden

RUTA-CRÍTICA(tareas)
    para cada i en ORDEN-TOPOLÓGICO(tareas):
        inicio[i] ← 0; previa[i] ← nulo
        para cada dependencia d de i:
            si inicio[d] + duración[d] > inicio[i]:
                inicio[i] ← inicio[d] + duración[d]
                previa[i] ← d
    u ← tarea que maximiza inicio[u] + duración[u]
    devolver inicio, camino reconstruido desde u siguiendo previa
```

Ambos son $O(V + E)$. El proyecto incluye además la misma ruta crítica calculada con Bellman-Ford, negando los pesos para convertir el camino más largo en uno más corto. Devuelve los mismos inicios a un costo de $O(V \cdot E)$, y sirve para ilustrar cuánto se gana al aprovechar que el grafo es acíclico.

## Árboles

### Backtracking frente a ramificación y poda

Ambos algoritmos recorren el mismo árbol. Cada nivel corresponde a una tarea y cada rama, a una hora de inicio posible o a la decisión de dejarla fuera.

```
EXPLORAR(nivel, costo)
    nodos ← nodos + 1
    si nivel = n:                                  // hoja: un plan completo
        clave ← (prioridad omitida, costo + fatiga + descanso)
        si clave < mejor_clave: guardar este plan
        volver
    si PODAR(nivel, costo): volver                 // en backtracking simple, siempre falso
    t ← orden[nivel]
    para cada opción en OPCIONES(t):
        si opción = fuera:
            si t no es obligatoria y ninguna tarea ya ubicada depende de ella:
                marcar t como omitida
                EXPLORAR(nivel + 1, costo + costo_omitir(t))
                desmarcar t
        si no, si no solapa, respeta las dependencias y no rompe el tope:
            ocupar las franjas de t
            EXPLORAR(nivel + 1, costo + costo_inicio(t, opción))
            liberar las franjas de t
```

La comparación de `clave` es lexicográfica: un plan que omite menos prioridad siempre gana, sin importar el costo. En el peor caso hay $(T+1)^n$ hojas y evaluar cada una cuesta $O(n + T)$.

La ramificación y poda cambia tres cosas. Ordena las tareas de menor a mayor número de horas posibles (heurística MRV), prueba primero las opciones más baratas e implementa `PODAR` con dos cotas inferiores:

```
PODAR(nivel, costo)
    omitida ← prioridad ya omitida
    caben ← ∅; cota_libre ← 0; cota_colocando ← 0
    para cada tarea pendiente t:
        C ← costos de las horas donde t todavía cabe
        O ← {costo_omitir(t)} si t se puede omitir, si no ∅
        si C ∪ O = ∅: devolver verdadero           // rama sin solución
        cota_libre ← cota_libre + mín(C ∪ O)
        cota_colocando ← cota_colocando + mín(C, o bien O si C = ∅)
        si C ≠ ∅: añadir t a caben
        si no: omitida ← omitida + prioridad(t)
    si aún no hay ninguna solución: devolver falso

    // Cota 1: prioridad que se perderá de todos modos (mochila fraccionaria)
    mínima ← omitida + LO-QUE-NO-ENTRA(caben, franjas libres)
    si mínima ≠ mejor_omitida: devolver (mínima > mejor_omitida)

    // Cota 2: empatan en prioridad, decide el costo
    cota ← cota_colocando si omitida = mejor_omitida, si no cota_libre
    devolver costo + fatiga y descanso actuales + cota ≥ mejor_costo
```

`LO-QUE-NO-ENTRA` llena las franjas libres con las tareas de mayor prioridad por franja, admitiendo una fracción de la primera que no cabe entera. Como la mochila fraccionaria nunca obtiene menos valor que la entera, la prioridad que deja fuera es una cota inferior de la que se perderá en realidad. La segunda cota también es admisible: cada tarea paga al menos su opción más barata, y la fatiga y el descanso no disminuyen al añadir tareas. Por eso la poda no puede eliminar la rama del óptimo.

El peor caso sigue siendo exponencial y cada nodo es más caro, ya que calcular la cota cuesta $O(n \cdot T \cdot d)$, con $d$ la duración máxima. Que el intercambio valga la pena es una pregunta empírica, y se responde en la sección de resultados.

### Min-heap

El solver voraz EDF (*earliest deadline first*) necesita extraer repetidamente la tarea con el plazo más cercano. Para eso usa un min-heap binario implementado a mano, sin `heapq`: un árbol binario completo guardado en un arreglo, donde los hijos del nodo $i$ están en $2i+1$ y $2i+2$.

```
INSERTAR(x)
    poner x al final del arreglo
    mientras x sea menor que su padre: intercambiarlos

EXTRAER-MÍNIMO()
    menor ← A[0]
    mover el último elemento a A[0]
    HUNDIR(0)
    devolver menor

HUNDIR(i)
    repetir:
        m ← el menor entre A[i], A[2i+1] y A[2i+2] (los que existan)
        si m está en i: terminar
        intercambiar A[i] con A[m]; i ← m

HEAPIFY(A)
    para i desde ⌊|A|/2⌋ − 1 hasta 0: HUNDIR(i)
```

Insertar y extraer recorren a lo más la altura del árbol, $O(\log n)$. Construir el heap con `HEAPIFY` es $O(n)$ y no $O(n \log n)$, porque la mayoría de los nodos está cerca de las hojas y baja muy pocos niveles (Cormen et al., 2022).

### Árbol de intervalos

Para responder qué huecos quedan libres entre los eventos del día se usa un árbol binario de búsqueda ordenado por inicio y construido por la mediana, de modo que queda balanceado. Cada nodo guarda además el mayor fin de su subárbol, que es lo que permite descartar ramas enteras.

```
SOLAPADOS(nodo, [a, b))
    si nodo es nulo o nodo.max_fin ≤ a: volver     // todo el subárbol termina antes
    SOLAPADOS(nodo.izquierdo, [a, b))
    si nodo.inicio ≥ b: volver                     // este y los de la derecha empiezan después
    si nodo.fin > a: añadir nodo al resultado
    SOLAPADOS(nodo.derecho, [a, b))

HUECOS-LIBRES(desde, hasta)
    cursor ← desde
    para cada intervalo [x, y) en SOLAPADOS(desde, hasta), en orden, y al final [hasta, hasta):
        si mín(x, hasta) − cursor ≥ 1: emitir [cursor, mín(x, hasta))
        cursor ← máx(cursor, y)
```

La construcción cuesta $O(n \log n)$ por el ordenamiento y, cuando los intervalos no se solapan entre sí, una consulta con $k$ resultados cuesta $O(\log n + k)$.

## Algoritmos probabilísticos: Monte Carlo frente a Las Vegas

Estos dos algoritmos se entienden mejor juntos, porque cada uno fija lo que el otro deja al azar.

### Monte Carlo: ¿llego al plazo?

Nadie tarda exactamente lo que estimó. Se modela la duración real de cada tarea como $d \cdot f \cdot e^{\sigma Z}$, con $Z \sim \mathcal{N}(0,1)$: una distribución log-normal de mediana $d \cdot f$, donde $f$ es el factor de su categoría y $\sigma = 0.3$. Se usa la log-normal porque una duración no puede ser negativa y los retrasos tienen cola larga.

```
SIMULAR-RIESGO(plan, tareas, eventos, N = 10 000)
    fin_anterior ← vector de N ceros
    para cada tarea del plan, en orden de inicio:
        duración ← d · f · exp(σ · Z)              // Z: N muestras normales
        comienzo ← máx(hora planificada, fin_anterior)
        fin ← comienzo + duración
        para cada evento fijo, en orden:
            si el evento cae entre comienzo y fin:
                fin ← fin + parte del evento que interrumpe
        si la tarea tiene plazo:
            P[tarea] ← fracción de simulaciones con fin ≤ plazo
        fin_anterior ← fin
    para cada tarea omitida que vence hoy: P[tarea] ← 0
    devolver P
```

Cada variable es un arreglo de NumPy con las $N$ simulaciones, así que el ciclo de Python recorre solo tareas y eventos. El atraso se propaga a través de `fin_anterior`: si la primera tarea se alarga, todas las siguientes empiezan más tarde. El error estándar de cada probabilidad estimada es como máximo $0.5/\sqrt{N}$, es decir, medio punto porcentual con $N = 10\,000$. Para reducirlo a la mitad habría que cuadruplicar las simulaciones.

### Las Vegas: la respuesta exacta en un tiempo incierto

El segundo algoritmo resuelve el mismo problema que la ramificación y poda, con la misma cota, pero elige al azar el orden de las tareas y de las horas. Si un intento agota su presupuesto de nodos, vuelve a empezar con otro orden y con el doble de presupuesto.

```
LAS-VEGAS(tareas, semilla)
    presupuesto ← 100
    repetir:
        orden de tareas y de opciones ← al azar, según semilla
        explorar con la poda de ramificación y poda, hasta `presupuesto` nodos
        si el árbol se agotó: devolver la mejor solución      // óptimo demostrado
        conservar la mejor solución vista, que sirve para podar
        presupuesto ← 2 · presupuesto
        volver a la raíz
```

Solo termina cuando un recorrido agota el árbol, de modo que la respuesta es óptima (si no se le impone un límite externo de nodos, en cuyo caso lo informa). Termina siempre, porque el presupuesto se duplica y en algún momento supera el tamaño del árbol; y como los presupuestos crecen en progresión geométrica, todos los intentos fallidos suman a lo más un múltiplo constante del último.

## Bin packing con First Fit Decreasing

La planificación semanal añade un problema nuevo: antes de decidir a qué hora va cada cosa hay que decidir en qué día. Las tareas largas se parten en bloques de máximo 3 horas y el problema adquiere la forma de un *bin packing*, con los días como contenedores y los bloques como objetos, más plazos y dependencias. La línea base es First Fit Decreasing.

```
FIRST-FIT-DECREASING(tareas, días)
    mientras queden tareas pendientes:
        t ← la de mayor duración total entre las que ya tienen resueltas sus dependencias
        si alguna dependencia de t quedó fuera: t queda fuera; continuar
        desde ← el día siguiente al último día de sus dependencias
        copia ← capacidades libres
        para cada bloque de t:
            j ← el primer día ≥ desde donde el bloque cabe en copia
                 y que no pasa del plazo duro de t
            si no existe j: t queda fuera (se descarta copia); continuar con otra tarea
            copia[j] ← copia[j] − bloque
            desde ← j                               // los bloques no retroceden
        capacidades libres ← copia; registrar los días de t
```

La garantía de $\tfrac{11}{9}\,OPT + \tfrac{6}{9}$ (Dósa, 2007) **no se traslada** a esta versión. Aquella acota cuántos contenedores se necesitan para guardar todo, mientras que aquí el número de días es fijo, puede quedar trabajo fuera y existen plazos y precedencias. Además, FFD no mira la prioridad. Por eso el sistema usa en producción un modelo CP-SAT que primero maximiza la prioridad incluida y después equilibra la carga entre días, y conserva FFD para comparar.

# Metodología

## Fases de desarrollo

El proyecto se desarrolló en Python 3.14, de forma incremental y con control de versiones en Git. Cada fase tenía criterios de aceptación que debían cumplirse antes de pasar a la siguiente (Tabla 2).

**Tabla 2**

*Fases de desarrollo del proyecto*

| Fase | Contenido | Criterio de aceptación principal |
|---|---|---|
| 1 | Modelo de datos y validación | Detección de ciclos, poda de dominios y conversión de horas con tests |
| 2 | CP-SAT y respaldo EDF | Plan factible sin solapes; 20 tareas en menos de 1.5 s (mediana de 5 corridas)ᵃ |
| 2B | Algoritmos del curso | Mismo óptimo que CP-SAT en instancias pequeñas |
| 3 | Métricas y riesgo | 10 000 simulaciones de 20 tareas en menos de 1 s |
| 4 | Aprendizaje y replanificación | Un retraso de una franja mueve el menor número posible de tareas |
| 5 | Experimentos | Resultados en CSV y gráficos reproducibles |
| 6 | Interfaz en Streamlit | Flujo completo desde ingresar tareas hasta ver el plan con su riesgo |
| 7 | Persistencia en SQLite | Los datos y los planes guardados sobreviven a un reinicio |
| 8 | Planificación semanal | Reparto de tareas largas en bloques a lo largo de los días |
| 9 | Propuesta semanal | Hábitos y sugerencias que solo se aplican con aprobación del usuario |

*Nota.* ᵃ El criterio inicial era 1 s. Se revisó a 1.5 s después de incorporar el objetivo en dos etapas y el tope de 3 horas.

Dos decisiones de diseño salieron de medir durante el desarrollo y no estaban en el plan original. La primera es el objetivo en dos etapas: con un único objetivo ponderado, la penalización por falta de descanso llegaba a costar más que omitir una tarea, y en 28 de 120 instancias quedaba fuera una tarea que sí cabía. La segunda es el tope de 3 horas: una vez corregido lo anterior, en esas mismas instancias la racha de trabajo seguido llegó a 11.7 horas de media. El tope lo impide, a cambio de incluir alrededor de un 7 % menos de prioridad en esos días.

## Pruebas automatizadas

Cada módulo tiene sus pruebas en pytest. Al cierre del proyecto, la suite normal tiene 3839 pruebas que pasan y 48 que se omiten (corrida del 16 de diciembre de 2026). Más que la cantidad, interesa el tipo de prueba. Los algoritmos escritos a mano se contrastan contra una referencia independiente: el heap contra `sorted()`, el árbol de intervalos contra un recorrido lineal, Bellman-Ford contra la versión por orden topológico, la mochila contra fuerza bruta y los tres solvers de búsqueda contra CP-SAT. El flujo máximo tiene, además, una prueba de que nunca declara infactible un día que sí tiene solución.

Las pruebas que miden tiempo real dependen de la máquina y se ejecutan por separado.

## Diseño de los experimentos

### Instancias

Los experimentos de comparación y de ablación usan el mismo conjunto de 120 días sintéticos, producidos por un generador con semilla fija: 30 días de cada tamaño (5, 10, 15 y 20 tareas). Los de 5, 10 y 15 tareas se dividen en partes iguales entre carga holgada (alrededor del 65 % de las franjas libres), justa (95 %) y sobrecargada (135 %); los de 20 tareas, entre justa y sobrecargada. El generador solo acepta días que sean factibles tanto con las duraciones estimadas como con las corregidas, para que todas las variantes de la ablación se comparen sobre los mismos días.

### Experimentos realizados

1. **Comparación de solvers.** CP-SAT con todos los núcleos y un límite de 10 s como referencia, frente a EDF y a CP-SAT con un solo núcleo en las 120 instancias, y frente a backtracking, ramificación y poda y Las Vegas en las 30 instancias de 5 tareas.
2. **Crecimiento.** Tiempo de resolución entre 3 y 20 tareas, con 20 instancias por tamaño y un límite de 1 000 000 de nodos para los solvers de búsqueda (que se midieron hasta 8 tareas).
3. **Factibilidad.** Cuántos días sin solución detecta el flujo máximo, sobre 268 días o variantes.
4. **Ablación.** Diseño factorial 2 × 2 × 2 con energía, corrección de duraciones y margen ante el plazo, encendidos o apagados. Son 960 resoluciones (120 días × 8 configuraciones), con CP-SAT en modo reproducible y 8 trabajadores. Cada plan se evalúa con la simulación de Monte Carlo usando los factores *reales* de la instancia, no los aprendidos, sobre las tareas que vencen ese día. Una tarea omitida cuenta como probabilidad 0.
5. **Sensibilidad.** Los mismos planes, sin volver a planificar, evaluados bajo seis supuestos distintos sobre la realidad: factores de 1.00, 1.25 y 1.50, cada uno con σ de 0.3 y 0.5.

### Análisis estadístico

Como cada configuración se aplica a los mismos días, las comparaciones son pareadas. No hay motivo para suponer que las diferencias se distribuyan normalmente, así que se usó la prueba de rangos con signo de Wilcoxon (1945), bilateral, descartando los empates exactos. Dado que se hacen varias pruebas a la vez, los valores *p* se ajustaron con el procedimiento secuencial de Holm (1979) dentro de cada familia de comparaciones. Se tomó α = .05.

### Entorno

Todas las mediciones se hicieron en una portátil con procesador Intel Core i5-12500H (12 núcleos, 16 hilos), 7.63 GiB de RAM y Windows 11, con Python 3.14.4 y OR-Tools 9.15.6755. La corrida completa se realizó el 13 y 14 de diciembre de 2026 sobre el commit `423f57d`.

# Resultados

## Comparación de solvers

CP-SAT con todos los núcleos probó el óptimo en las 120 instancias, con tiempos medianos inferiores a 0.7 s incluso con 20 tareas (Tabla 3). EDF responde en milisegundos, pero paga por ello: deja fuera prioridad que sí cabía, y la diferencia crece con el tamaño del día. Con 5 tareas igualó el plan de CP-SAT en 5 de 30 días y con 10, 15 o 20, en ninguno.

**Tabla 3**

*Tiempo de CP-SAT y prioridad perdida por EDF según el número de tareas*

| Tareas | CP-SAT, mediana (s) | CP-SAT, máximo (s) | Días en que EDF incluye menos prioridad | Prioridad perdida por EDF, media | *p* (Holm) |
|---:|---:|---:|---:|---:|---:|
| 5 | 0.08 | 0.35 | 10 de 30 | 0.7 | .005 |
| 10 | 0.26 | 0.45 | 16 de 29 | 2.3 | < .001 |
| 15 | 0.42 | 0.83 | 18 de 30 | 3.6 | < .001 |
| 20 | 0.66 | 1.07 | 29 de 30 | 8.2 | < .001 |

*Nota.* Valores *p* de la prueba de Wilcoxon pareada sobre la prioridad incluida, con corrección de Holm. En un día de 10 tareas EDF no logró ubicar las obligatorias; ese día se excluye de la comparación.

En las 30 instancias de 5 tareas, backtracking, ramificación y poda y Las Vegas obtuvieron exactamente el mismo óptimo que CP-SAT. La coincidencia de cuatro métodos implementados de forma distinta es una evidencia razonable de que el modelo está bien codificado.

## Crecimiento del tiempo de cómputo

La Figura 2 y la Tabla 4 muestran lo que la teoría anticipa. El backtracking se vuelve inviable muy pronto: con 7 tareas se cortó en 12 de 20 días y con 8, en 18, por lo que sus tiempos en esos puntos son solo cotas inferiores. La ramificación y poda, sobre el mismo árbol, resuelve 8 tareas en un cuarto de segundo de mediana. Con 5 tareas la mediana de nodos explorados bajó de 181 972 a 815.

**Tabla 4**

*Tiempo mediano de resolución, en segundos, por algoritmo y número de tareas*

| Tareas | Backtracking | Ramificación y poda | Las Vegas | CP-SAT | CP-SAT, 1 núcleo |
|---:|---:|---:|---:|---:|---:|
| 3 | 0.028 | 0.004 | 0.006 | 0.063 | 0.042 |
| 5 | 2.86 | 0.037 | 0.100 | 0.112 | 0.088 |
| 6 | 3.17 | 0.036 | 0.175 | 0.120 | 0.098 |
| 8 | 14.8ᵃ | 0.243 | 1.57 | 0.185 | 0.164 |
| 10 | — | — | — | 0.30 | 0.38 |
| 15 | — | — | — | 0.59 | 1.31 |
| 20 | — | — | — | 1.04 | 11.0ᵇ |

*Nota.* 20 instancias por tamaño. Un guion indica que el algoritmo no se ejecutó con ese tamaño. ᵃ 18 de 20 corridas se cortaron por el límite de nodos. ᵇ En 13 de 20 corridas no se probó el óptimo.

**Figura 2**

*Tiempo mediano de resolución según el número de tareas*

![Tiempo mediano de resolución según el número de tareas](../experimentos/resultados/crecimiento_tiempo.png)

*Nota.* Eje vertical en escala logarítmica. Elaboración propia a partir de `crecimiento.csv`.

Dos matices. Hasta 6 tareas, la ramificación y poda es más rápida en mediana que CP-SAT, que tiene un costo fijo de construcción del modelo; pero su cola es larga, con un caso de 8.7 s con 8 tareas. Y CP-SAT no garantiza responder en menos de un segundo: con 20 tareas su mediana en este experimento fue de 1.04 s.

El paralelismo también importa (Figura 3). Con 20 tareas, la mediana pasa de 0.66 s con todos los núcleos a 11.03 s con uno solo, que además probó el óptimo en apenas 6 de 30 días. En ningún caso se perdió prioridad por usar un núcleo; lo que se resiente es la optimización del costo. Con 5 tareas ocurre lo contrario y un solo núcleo es más rápido, porque coordinar hilos cuesta más que el propio problema.

**Figura 3**

*Tiempo de CP-SAT con todos los núcleos y con un solo núcleo*

![Tiempo de CP-SAT con todos los núcleos y con uno](../experimentos/resultados/comparacion_nucleos.png)

*Nota.* Elaboración propia a partir de `comparacion_solvers.csv`.

## Algoritmos probabilísticos en la práctica

El comportamiento Las Vegas se puede observar directamente. Sobre un mismo día de ejemplo (`dia_pequeno.json`), 30 ejecuciones con semillas distintas devolvieron un plan del mismo costo, pero exploraron entre 565 y 6 681 nodos: una diferencia de casi doce veces en esfuerzo y ninguna en el resultado. En el experimento de crecimiento, con 8 tareas, su mediana fue de 1.57 s y su peor caso, de 24.6 s.

## Detección de días sin solución

De los 268 días o variantes evaluados, 88 tenían plan, en 63 la validación básica ya detectaba una tarea que por sí sola no cabía y quedaban 117 días infactibles por la combinación de tareas. De esos 117, el flujo máximo detectó 69 (59 %) y los otros 48 solo los descubrió CP-SAT, como cabe esperar de una relajación que no exige franjas contiguas (Tabla 5).

**Tabla 5**

*Método que detecta la ausencia de un plan*

| Resultado | Días |
|---|---:|
| Detectado por la validación básica | 63 |
| Detectado por el flujo máximo | 69 |
| Detectado solo por CP-SAT | 48 |
| El día sí tenía plan | 88 |
| **Total** | **268** |

En esos días el flujo tardó 0.4 ms de mediana frente a 10.6 ms de CP-SAT. El ahorro acumulado, menos de un segundo, es irrelevante; el valor está en que el flujo puede explicar por qué no hay plan.

Algo parecido pasó con la mochila por programación dinámica. En 45 días sobrecargados, su selección de tareas sumó más prioridad que la de CP-SAT en 44, pero en ninguno de esos 44 la selección se podía programar de verdad: en 37 no cabía y en 7 incluía una tarea sin aquella de la que dependía. Contar franjas da una cota superior, no un horario.

## Ablación: energía, corrección de duraciones y margen

La Tabla 6 resume el efecto de cada componente sobre el planificador completo.

**Tabla 6**

*Efecto de encender cada componente en el planificador completo*

| Componente | Probabilidad media de cumplir plazos | Probabilidad de la peor tarea | Ajuste de energía | Tareas omitidas por día |
|---|---|---|---|---|
| Margen | +9.2 puntos (*p* < .001) | +6.5 puntos (*p* = .001) | −1.4 puntos (*p* < .001) | −0.05 (*p* = .068) |
| Corrección | −6.0 puntos (*p* = .002) | −3.7 puntos (*p* = .067) | −0.03 puntos (*p* = .162) | +1.53 (*p* < .001) |
| Energía | −0.7 puntos (*p* = .123) | −1.1 puntos (*p* = .067) | +4.1 puntos (*p* < .001) | 0.00 (*p* = 1.000) |

*Nota.* Diferencia media pareada entre el planificador con los tres componentes y el mismo planificador sin el componente indicado. Valores *p* de Wilcoxon con corrección de Holm. *n* = 119 días para las probabilidades (los que tienen plazos ese día) y *n* = 120 para el resto.

El margen es el componente que funciona sin ambigüedad: adelantar las tareas que corren riesgo de no llegar sube la probabilidad media de cumplir los plazos en 9.2 puntos, al costo de 1.4 puntos de ajuste de energía.

### Un resultado que no favorece la propuesta: la corrección de duraciones

Al empezar el proyecto, aprender las duraciones reales del usuario parecía la mejora más obvia. Los datos no lo confirman. Encender la corrección *redujo* la probabilidad media de cumplir los plazos en 6.0 puntos, y la variante que solo usa corrección es la peor en todos los niveles de carga (Figura 4).

**Figura 4**

*Probabilidad de cumplir los plazos del día según la corrección y el margen*

![Probabilidad de cumplir los plazos según corrección y margen](../experimentos/resultados/ablacion_probabilidad.png)

*Nota.* Variantes con el término de energía encendido. Una tarea omitida cuenta como probabilidad 0. Elaboración propia a partir de `ablacion.csv`.

La explicación está en qué hace el plan cuando cree que todo tardará más: programa menos cosas. Un análisis posterior, hecho específicamente para entender este resultado, separa ambos efectos (Tabla 7).

**Tabla 7**

*Qué gana y qué pierde el plan al corregir las duraciones*

| Medida, media por día | Sin corrección | Con corrección | *p* (Holm) |
|---|---:|---:|---:|
| Tareas programadas | 10.0 | 8.5 | < .001 |
| Porcentaje de lo programado que se cumple | 74 % | 85 % | < .001 |
| Tareas que se espera terminar | 7.55 | 7.30 | .024 |
| Prioridad que se espera terminar | 24.9 | 23.8 | .006 |

*Nota.* 120 días (113 pares en el porcentaje de cumplimiento). Análisis posterior a la ablación.

El plan corregido es más fiable: promete menos y cumple 11 puntos más de lo que promete. A cambio, termina algo menos en total, y esa pérdida se concentra en los días sobrecargados. Como la métrica principal trata igual a una tarea omitida y a una programada que no se terminó, en ese modelo prometer de más no tiene costo. La conclusión honesta es que la frase «aprende tus duraciones y por eso cumples más plazos» no está respaldada. Lo que sí se puede decir es que la corrección produce planes más creíbles, y que si eso es deseable depende de lo que valore el usuario.

### La energía sigue siendo una hipótesis

El término de energía hace lo que se le pide: el ajuste entre la exigencia de las tareas y la curva $E(t)$ sube de 82 % a 86 % (Figura 5). Pero ese resultado es en buena medida circular, porque se mide con la misma curva que el solver optimiza. Demuestra que el término actúa; no demuestra que una persona rinda más siguiendo ese horario. Sobre la probabilidad de cumplir plazos no se encontró un efecto significativo.

**Figura 5**

*Ajuste de energía con y sin el término de energía en el objetivo*

![Ajuste de energía con y sin el término de energía](../experimentos/resultados/ablacion_energia.png)

*Nota.* El ajuste se calcula con la misma curva $E(t)$ que usa el solver. Elaboración propia a partir de `ablacion.csv`.

## Análisis de sensibilidad

Como los factores reales de duración los fijó el generador, cabe preguntarse si las conclusiones dependen de esa elección. La Figura 6 evalúa los mismos planes bajo seis supuestos distintos. El margen ayuda en los seis, aunque menos cuanto peor es la realidad: aporta 12.7 puntos cuando no hay sesgo y σ = 0.3, y 3.2 puntos con factor 1.5 y σ = 0.5. La variante que solo corrige queda última en los seis, incluso cuando las tareas tardan de verdad un 50 % más.

**Figura 6**

*Probabilidad media de cumplir los plazos bajo distintos supuestos sobre la realidad*

![Análisis de sensibilidad](../experimentos/resultados/ablacion_sensibilidad.png)

*Nota.* Los planes son los mismos en todos los puntos; solo cambian el factor real y la dispersión con que se simulan. Elaboración propia a partir de `ablacion_sensibilidad.csv`.

## Reparto semanal: CP-SAT frente a First Fit Decreasing

La Tabla 8 compara ambos métodos en un experimento pequeño. CP-SAT coloca más prioridad en los dos tamaños y reparte la carga de forma más pareja; FFD es prácticamente instantáneo, pero llena los primeros días y elige sin mirar qué es importante. Con 10 instancias por tamaño y sin prueba estadística, esto ilustra la diferencia entre los métodos y no permite concluir más.

**Tabla 8**

*Reparto de tareas en siete días con CP-SAT y con First Fit Decreasing*

| Tareas | Método | Tareas colocadas | Prioridad colocada | Desequilibrio de carga | Tiempo (s) |
|---:|---|---:|---:|---:|---:|
| 8 | CP-SAT | 7.4 | 22.8 | 1.99 | 0.23 |
| 8 | FFD | 6.1 | 17.5 | 4.63 | < 0.01 |
| 15 | CP-SAT | 10.3 | 35.2 | 2.57 | 0.44 |
| 15 | FFD | 7.5 | 23.1 | 3.35 | < 0.01 |

*Nota.* Medias de 10 instancias por tamaño. El desequilibrio es la desviación estándar de las franjas asignadas por día; un valor menor indica un reparto más parejo.

## Limitaciones

Los resultados deben leerse con las siguientes reservas.

*Sobre los datos.* Todo es sintético. Los factores reales de duración provienen de una distribución uniforme entre 1.0 y 1.7 elegida para el experimento, y el historial del que aprende el sistema se genera con el mismo modelo log-normal que usa la simulación. No se recogieron duraciones ni niveles de energía de personas. El generador, además, descarta los días que no son factibles en ambas variantes, así que los casos más difíciles quedan fuera.

*Sobre la simulación.* Ninguna tarea simulada empieza antes de su hora planificada, mientras que una persona que termina pronto adelantaría trabajo; esto perjudica a la corrección, que deja huecos más largos. Por otro lado, el margen se calcula con la misma forma log-normal con la que luego se evalúa, de modo que su ganancia está favorecida por construcción.

*Sobre el modelo.* La resolución de 30 minutos es gruesa: corregir una tarea corta puede duplicar su duración. El tope de 3 horas obliga a partir las tareas más largas. Los pesos de la función de costo se calibraron a mano con pocos días de ejemplo.

*Sobre las mediciones.* Se usó un solo equipo y una corrida por instancia, y los tiempos varían con la carga de la máquina. Los solvers del curso solo se compararon en calidad con 5 tareas. Los experimentos principales se ejecutaron al cierre de la fase 5, antes de añadir la persistencia, la planificación semanal y la propuesta automática.

# Conclusiones y trabajo futuro

## Conclusiones

El problema planteado se puede resolver en los términos propuestos. CP-SAT, con el modelo en dos etapas, encuentra el plan óptimo de días de hasta 20 tareas en tiempos del orden de un segundo en una portátil común, y supera con claridad a la heurística voraz. No siempre baja de ese segundo, pero se mantiene dentro de lo tolerable para una aplicación interactiva.

Los algoritmos implementados a mano cumplieron un papel distinto para cada familia. Los de grafos resultaron útiles en producción, y el flujo máximo sobre todo por una razón que no anticipaba al empezar: su mayor valor no es la velocidad sino la explicación que da el corte mínimo. Los de búsqueda en árboles sirvieron para validar el modelo y para ver con números concretos qué significa una buena cota: el mismo árbol pasa de unos 182 000 nodos a unos 800. Los probabilísticos quedaron bien delimitados por sus propios resultados, uno con error acotado en tiempo fijo y el otro con respuesta fija en tiempo variable.

De los tres componentes propios del planificador, solo uno mostró el efecto esperado sobre los plazos. El margen de seguridad funciona. La corrección de duraciones hace los planes más fiables, pero reduce la probabilidad media de cumplir los plazos. El término de energía optimiza su propio indicador y su utilidad para una persona está por demostrarse.

Si tuviera que quedarme con un aprendizaje del curso aplicado a este proyecto, sería que implementar un algoritmo y medirlo son dos trabajos distintos. Varias ideas que parecían evidentes en el diseño dejaron de serlo en cuanto hubo una tabla de resultados.

## Trabajo futuro

1. **Probar con personas.** Registrar durante algunas semanas duraciones, cumplimiento y energía percibida de estudiantes reales. Es lo único que puede validar o descartar la curva $E(t)$.
2. **Mejorar la simulación** para que permita adelantar tareas cuando la anterior termina antes, y volver a evaluar la corrección de duraciones con ese modelo.
3. **Separar aviso y planificación:** usar el factor aprendido solo para advertir del riesgo, sin alargar las tareas en el plan.
4. **Ajustar la función de evaluación** para que prometer una tarea y no terminarla tenga un costo distinto de no haberla programado.
5. **Fortalecer la comparación semanal** con más instancias y pruebas estadísticas.

---

# Referencias

Aeon, B., Faber, A., & Panaccio, A. (2021). Does time management work? A meta-analysis. *PLOS ONE*, *16*(1), Artículo e0245066. https://doi.org/10.1371/journal.pone.0245066

Bellman, R. (1958). On a routing problem. *Quarterly of Applied Mathematics*, *16*(1), 87–90. https://doi.org/10.1090/qam/102435

Buehler, R., Griffin, D., & Ross, M. (1994). Exploring the "planning fallacy": Why people underestimate their task completion times. *Journal of Personality and Social Psychology*, *67*(3), 366–381. https://doi.org/10.1037/0022-3514.67.3.366

Cormen, T. H., Leiserson, C. E., Rivest, R. L., & Stein, C. (2022). *Introduction to algorithms* (4.ª ed.). MIT Press. https://www.penguinrandomhouse.com/books/704214

Dósa, G. (2007). The tight bound of first fit decreasing bin-packing algorithm is FFD(I) ≤ 11/9 OPT(I) + 6/9. En *Combinatorics, algorithms, probabilistic and experimental methodologies* (pp. 1–11). Springer. https://doi.org/10.1007/978-3-540-74450-4_1

Edmonds, J., & Karp, R. M. (1972). Theoretical improvements in algorithmic efficiency for network flow problems. *Journal of the ACM*, *19*(2), 248–264. https://doi.org/10.1145/321694.321699

Ford, L. R., & Fulkerson, D. R. (1956). Maximal flow through a network. *Canadian Journal of Mathematics*, *8*, 399–404. https://doi.org/10.4153/CJM-1956-045-5

Gollwitzer, P. M., & Sheeran, P. (2006). Implementation intentions and goal achievement: A meta-analysis of effects and processes. *Advances in Experimental Social Psychology*, *38*, 69–119. https://doi.org/10.1016/S0065-2601(06)38002-1

Google. (s. f.). *CP-SAT solver*. Google for Developers. https://developers.google.com/optimization/cp/cp_solver

Holm, S. (1979). A simple sequentially rejective multiple test procedure. *Scandinavian Journal of Statistics*, *6*(2), 65–70. https://www.jstor.org/stable/4615733

Kahn, A. B. (1962). Topological sorting of large networks. *Communications of the ACM*, *5*(11), 558–562. https://doi.org/10.1145/368996.369025

Lenstra, J. K., Rinnooy Kan, A. H. G., & Brucker, P. (1977). Complexity of machine scheduling problems. En *Studies in integer programming* (Annals of Discrete Mathematics, pp. 343–362). Elsevier. https://doi.org/10.1016/S0167-5060(08)70743-X

Luby, M., Sinclair, A., & Zuckerman, D. (1993). Optimal speedup of Las Vegas algorithms. *Information Processing Letters*, *47*(4), 173–180. https://doi.org/10.1016/0020-0190(93)90029-9

Metropolis, N., & Ulam, S. (1949). The Monte Carlo method. *Journal of the American Statistical Association*, *44*(247), 335–341. https://doi.org/10.1080/01621459.1949.10483310

Monk, T. H. (2005). The post-lunch dip in performance. *Clinics in Sports Medicine*, *24*(2), e15–e23. https://doi.org/10.1016/j.csm.2004.12.002

Monsell, S. (2003). Task switching. *Trends in Cognitive Sciences*, *7*(3), 134–140. https://doi.org/10.1016/S1364-6613(03)00028-7

Naderi, B., Ruiz, R., & Roshanaei, V. (2023). Mixed-integer programming vs. constraint programming for shop scheduling problems: New results and outlook. *INFORMS Journal on Computing*, *35*(4), 817–843. https://doi.org/10.1287/ijoc.2023.1287

Refanidis, I., & Alexiadis, A. (2011). Deployment and evaluation of SelfPlanner, an automated individual task management system. *Computational Intelligence*, *27*(1), 41–59. https://doi.org/10.1111/j.1467-8640.2010.00371.x

Tarjan, R. (1972). Depth-first search and linear graph algorithms. *SIAM Journal on Computing*, *1*(2), 146–160. https://doi.org/10.1137/0201010

Wilcoxon, F. (1945). Individual comparisons by ranking methods. *Biometrics Bulletin*, *1*(6), 80–83. https://doi.org/10.2307/3001968

Xie, J., Zhang, K., Chen, J., Zhu, T., Lou, R., Tian, Y., Xiao, Y., & Su, Y. (2024). TravelPlanner: A benchmark for real-world planning with language agents. En *Proceedings of the 41st International Conference on Machine Learning* (Proceedings of Machine Learning Research, Vol. 235, pp. 54590–54613). PMLR. https://proceedings.mlr.press/v235/xie24j.html

Zhu, M., Yang, Y., & Hsee, C. K. (2018). The mere urgency effect. *Journal of Consumer Research*, *45*(3), 673–690. https://doi.org/10.1093/jcr/ucy008
