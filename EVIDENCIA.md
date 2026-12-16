# Evidencia del proyecto

Planificador inteligente de tareas · SIS214 Análisis y Diseño de Algoritmos · UNAP.

## Entorno

| | |
|---|---|
| Procesador | Intel Core i5-12500H (12 núcleos, 16 hilos) |
| RAM | 7.63 GiB |
| Sistema | Windows 11 Home 10.0.26300, 64 bits |
| Python | 3.14.4 |
| Paquetes | OR-Tools 9.15.6755 · NumPy 2.5.5 · SciPy 1.18.1 · matplotlib 3.11.2 · pydantic 2.14.4 · pytest 9.2.0 · Streamlit 1.68.0 (con Altair 6.4.0) |
| Corrida | 13 y 14 de diciembre de 2026, commit `423f57d` |

El detalle está en `experimentos/resultados/entorno.json`.

## Preparación

Desde la carpeta del proyecto, en PowerShell:

```powershell
cd E:\documentos\proyectoADA
py -3.14 -m venv .venv            # solo la primera vez
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt   # solo la primera vez
```

Los comandos siguientes suponen el entorno activado.

## Comandos

Los tiempos son de este equipo.

### Tests

| Comando | Qué hace | Tarda |
|---|---|---|
| `pytest` | Los 3786 tests de la suite normal (3744 pasan, 42 se omiten), al cierre de la fase 9 | 2 a 5 min |
| `pytest -v -rs` | Igual, con el nombre de cada test; así se hizo `tests.txt` | 2 a 3 min |
| `pytest tests/test_flujo_maximo.py tests/test_heap.py tests/test_mochila.py tests/test_bellman_ford.py` | Una muestra de algoritmos del curso (866 tests) | 13 s |

Los algoritmos del curso están explicados, con pseudocódigo, tests y guion de
exposición, en [`docs/ALGORITMOS.md`](docs/ALGORITMOS.md).

El reparto de la semana se compara con First Fit Decreasing con
`python -m experimentos.reparto --rapido` (unos 10 s); los CSV quedan en
`experimentos/resultados/reparto_rapido/`.

Los tests marcados `rendimiento` miden tiempo real y dependen de la máquina y de
su carga, así que `pytest` los excluye (`pytest.ini`). Se ejecutan aparte, mejor
con el equipo enchufado y sin otros programas pesados abiertos:

```powershell
pytest -m rendimiento -s
```

`test_veinte_tareas_en_menos_de_segundo_y_medio` resuelve 5 veces el mismo día de
20 tareas y exige que la **mediana** baje de 1,5 s; `-s` muestra los cinco tiempos.
El plan de ese día se comprueba en la suite normal, con `test_veinte_tareas`. En
este equipo, siete mediciones dieron medianas de 0,88 a 1,11 s.

Para volver a guardar la evidencia (con `cmd`, para no dañar las tildes):

```powershell
cmd /c 'set "PYTHONUTF8=1" && pytest -v -rs > experimentos\resultados\tests.txt'
```

### Planificador

| Comando | Qué hace | Tarda |
|---|---|---|
| `python -m planificador datos/ejemplos/dia_universitario.json` | Día de 10 tareas y 3 clases: plan, riesgo y omitidas | 4 s |
| `python -m planificador datos/ejemplos/dia_con_holgura.json` | Un día al que le sobra tiempo | 3 s |
| `python -m planificador datos/ejemplos/dia_pequeno.json` | Día corto de 7 tareas | 3 s |
| `python -m planificador datos/ejemplos/dia_infactible.json` | Explica con el flujo máximo por qué no hay plan | 3 s |
| `python -m planificador datos/ejemplos/dia_universitario.json --reproducible` | El mismo plan en cada corrida, como la interfaz | 5 s |
| `... dia_pequeno.json --solver edf` | Voraz por plazo más cercano | 3 s |
| `... dia_pequeno.json --solver backtracking` | Búsqueda exhaustiva (21 979 nodos) | 3 s |
| `... dia_pequeno.json --solver branch_and_bound` | Con poda (299 nodos) | 3 s |
| `... dia_pequeno.json --solver las_vegas` | Aleatorizado con reinicios (1140 nodos) | 3 s |
| `... dia_universitario.json --solver backtracking` | El mismo esquema con 10 tareas (322 719 nodos) | 16 s |

Casi todo el tiempo es el arranque de Python; el solver tarda menos de 1 s,
salvo el backtracking y Las Vegas con días grandes. El código de salida es 0 si
hay plan, 1 si no lo hay y 2 si no se puede leer el archivo.

### Interfaz

| Comando | Qué hace | Tarda |
|---|---|---|
| `streamlit run app.py` | Abre la interfaz en `http://localhost:8501` | unos segundos la primera vez |

Se detiene con `Ctrl+C`. Dentro:

- **Barra lateral:** día (ejemplo o vacío), fecha, solver (CP-SAT por defecto),
  umbral de riesgo (80 %), "Modo reproducible", "Planificar" y "Descargar día
  (JSON)". El archivo descargado se puede pasar a `python -m planificador`.
- **Modo reproducible** (encendido): el mismo día da siempre el mismo plan en este
  equipo. En la consola es la opción `--reproducible`; sin ella, CP-SAT puede
  mostrar otro plan de igual costo.
- **Día:** agregar o quitar tareas, clases y eventos. La opción "Mi día" del selector
  arma la fecha elegida con las tareas frecuentes y los eventos fijos guardados.
- **Tareas frecuentes, Eventos fijos e Historial:** lo que se guarda en
  `datos/planificador.db`, o en la ruta de la variable `PLANIFICADOR_BD`.
- **Plan:** línea de tiempo por energía requerida, curva E(t), probabilidad de
  cada plazo y motivo de las omitidas.
- **Algoritmos del curso:** los cinco solvers sobre el mismo día (hasta 10
  tareas), con corte de 200 000 nodos editable. Las corridas cortadas salen
  resaltadas. Con `dia_universitario.json` el backtracking se corta; necesita
  322 719 nodos.

### Experimentos completos

| Comando | Qué hace | Tardó |
|---|---|---|
| `python -m experimentos.comparacion` | Solvers, 1 vs. todos los núcleos, flujo máximo y mochila | 9 min |
| `python -m experimentos.crecimiento --reiniciar` | Tiempo según el número de tareas | 20 min |
| `python -m experimentos.ablacion --reiniciar` | Energía × corrección × margen y sensibilidad | 38 min |
| `python -m experimentos.graficos` | Los 6 PNG a partir de los CSV | 5 s |
| `python -m experimentos.diagnostico_correccion` | Qué gana y pierde el plan al corregir duraciones | 16 min |

- **Sobrescriben** los resultados guardados. `git restore experimentos/resultados`
  recupera los del repositorio.
- `crecimiento` y `ablacion` guardan el avance y lo retoman sin `--reiniciar`. La
  opción hace falta cuando el código cambió desde ese avance.
- Las duraciones de los cuatro primeros se estimaron por las fechas de los archivos.

Las corridas de Las Vegas con 30 semillas (8 s):

```powershell
python -c "from planificador.modelos import cargar_dia; from planificador.riesgo import medir_variacion_las_vegas as m; d = cargar_dia('datos/ejemplos/dia_pequeno.json'); m(d.tareas, d.eventos, d.configuracion).guardar_csv('experimentos/resultados/las_vegas_30_semillas.csv')"
```

### Experimentos rápidos

Escriben en `experimentos/resultados/rapido/` (fuera de git), sin tocar los
resultados reales.

| Comando | Tarda |
|---|---|
| `python -m experimentos.comparacion --rapido` | 4 s |
| `python -m experimentos.crecimiento --rapido --reiniciar` | 7 s |
| `python -m experimentos.ablacion --rapido --reiniciar` | 4 s |
| `python -m experimentos.graficos --rapido` | 6 s |
| `python -m experimentos.diagnostico_correccion --rapido` | 3 s |

### Historial

| Comando | Qué muestra | Tarda |
|---|---|---|
| `git log --oneline` | Un commit por fase y por decisión | menos de 1 s |
| `git log --stat -1 423f57d` | Los archivos del commit de la corrida | menos de 1 s |

## Temas del curso (SIS214)

Las rutas de módulo son relativas a `planificador/`; las de test, a `tests/`.

| Tema | Módulo | Se usa en | Tests | Tests principales |
|---|---|---|---|---|
| Voraces | `solver_edf.py` | Respaldo de CP-SAT y `--solver edf` | `test_solver_edf.py` | `test_primero_el_plazo_mas_cercano`, `test_todo_plan_es_valido` |
| Programación dinámica (mochila) | `algoritmos_curso/mochila.py` | Comparación de la fase 5 | `test_mochila.py` | `test_coincide_con_la_fuerza_bruta`, `test_descuenta_eventos_y_obligatorias` |
| Árboles: heap | `estructuras/heap.py` | EDF | `test_heap.py` | `test_heapify_da_el_mismo_orden_que_sorted`, `test_insertar_y_extraer_intercalados` |
| Árboles: intervalos | `estructuras/arbol_intervalos.py` | Mochila | `test_arbol_intervalos.py` | `test_coincide_con_el_recorrido_lineal`, `test_huecos_libres` |
| Grafos: DFS | `validacion.py` | Todos los solvers | `test_validacion.py` | `test_ciclo_devuelto_en_orden_de_dependencia`, `test_cadena_larga_no_desborda_la_recursion` |
| Grafos: BFS y flujo máximo | `algoritmos_curso/flujo_maximo.py` | Chequeo previo de CP-SAT y replanificación | `test_flujo_maximo.py` | `test_red_del_libro`, `test_flujo_igual_al_corte_minimo`, `test_nunca_descarta_un_dia_con_solucion` |
| Caminos: Bellman-Ford | `algoritmos_curso/bellman_ford.py` | Solo se compara con el orden topológico | `test_bellman_ford.py` | `test_coincide_con_el_orden_topologico`, `test_rechaza_ciclos_y_referencias` |
| Backtracking | `algoritmos_curso/backtracking.py` | `--solver backtracking` | `test_busqueda.py` | `test_mismo_optimo_que_cpsat` |
| Ramificación y poda | `algoritmos_curso/branch_and_bound.py` | `--solver branch_and_bound` | `test_busqueda.py` | `test_mismo_optimo_que_cpsat`, `test_branch_and_bound_explora_menos_nodos` |
| Las Vegas | `algoritmos_curso/las_vegas.py` | `--solver las_vegas` | `test_busqueda.py`, `test_riesgo.py` | `test_las_vegas_reinicia_y_sigue_siendo_optimo`, `test_variacion_de_las_vegas_entre_treinta_semillas` |
| Monte Carlo | `riesgo.py` | Probabilidad de cada plazo | `test_riesgo.py` | `test_sin_varianza_la_probabilidad_es_cero_o_uno`, `test_diez_mil_simulaciones_de_veinte_tareas_en_menos_de_un_segundo` |
| Complejidad | Docstring de cada módulo de algoritmos | Experimento de crecimiento | `test_experimentos.py` | `test_los_exactos_coinciden_con_cpsat` |

## Dónde está cada resultado

Todo en `experimentos/resultados/`.

| Qué | Archivos |
|---|---|
| Hallazgos y limitaciones | `RESUMEN.md` |
| Entorno y duraciones | `entorno.json` |
| Salida de los tests | `tests.txt` |
| Instancias generadas | `comparacion_instancias.csv` |
| Comparación de solvers y núcleos | `comparacion_solvers.csv`, `comparacion_resumen.csv`, `comparacion_pruebas.csv`, `comparacion_brecha_edf.png`, `comparacion_nucleos.png` |
| Flujo máximo | `comparacion_infactibles.csv` |
| Mochila | `comparacion_mochila.csv` |
| Crecimiento | `crecimiento.csv`, `crecimiento_tiempo.png` |
| Ablación | `ablacion.csv`, `ablacion_resumen.csv`, `ablacion_pruebas.csv`, `ablacion_probabilidad.png`, `ablacion_energia.png` |
| Sensibilidad | `ablacion_sensibilidad.csv`, `ablacion_sensibilidad.png` |
| Corrección de duraciones | `diagnostico_correccion.csv`, `diagnostico_correccion_resumen.csv` |
| Las Vegas con 30 semillas | `las_vegas_30_semillas.csv` |

## Demostración

Los días de `datos/ejemplos` no permiten guardar planes. Para enseñar la app con
planes, historial y sugerencias hay un caso armado: la semana de un estudiante, en
una base aparte (`datos/demo.db`) que no toca la tuya.

En PowerShell, desde la carpeta del proyecto:

```powershell
.venv\Scripts\python -m planificador.demo --reiniciar
$env:PLANIFICADOR_BD = "datos\demo.db"
.venv\Scripts\streamlit run app.py
```

La variable vale solo para esa terminal. Para volver a tu base:

```powershell
Remove-Item Env:PLANIFICADOR_BD
```

Las fechas son relativas al día en que se genera, así que **conviene correrlo el
mismo día de la exposición**. `--reiniciar` también deshace lo que se haya tocado
en un ensayo; hay que cerrar antes la app. Sirve igual la primera vez.

| Qué enseñar | Dónde |
|---|---|
| La semana con clases, almuerzo, planes y tareas hechas | Plan > Semana |
| Una tarea en riesgo (cerca de 60 % de llegar a su plazo) | Plan > Semana > primer día con «Entregar la práctica de Redes»; si se ejecuta entre lunes y miércoles, es hoy |
| Una tarea fijada a mano (📌) | El plan del día que tiene «Laboratorio de grafos» |
| Lo aprendido: «Repasar apuntes» se estima en 1 h y se planifica en 1 h 30 | Cualquier día con plan, o Historial |
| Repartir 8 h antes de un plazo | Plan > Semana > Tareas para repartir > «Planificar la semana» |
| Un hábito detectado, con su explicación | Plan > Semana > Sugerencias: «lo hiciste 3 martes seguidos» |
| Una tarea frecuente opcional | Día > sugerencias: «Leer un artículo» |

## Demostración de 5 minutos

Antes: activar el entorno, cerrar el navegador y abrir `RESUMEN.md` y las dos
imágenes. La suite completa tarda 2 a 3 minutos: no se corre en vivo.

**Minuto 0 a 1,5 · El plan de un día**

```powershell
python -m planificador datos/ejemplos/dia_universitario.json
```

Señalar las clases fijas, que ninguna racha con tareas pasa de 3 h, la
probabilidad de cada plazo y el motivo de la lectura que quedó fuera. Si el
informe pesado sale a las 06:00, decirlo: cuesta lo mismo que a las 12:00.

**Minuto 1,5 a 2 · Cuando no hay plan**

```powershell
python -m planificador datos/ejemplos/dia_infactible.json
```

Tres tareas necesitan 12 franjas y solo hay 10: lo demuestra el corte mínimo, sin
ejecutar CP-SAT.

**Minuto 2 a 3 · Los algoritmos del curso**

```powershell
python -m planificador datos/ejemplos/dia_pequeno.json --solver backtracking
python -m planificador datos/ejemplos/dia_pequeno.json --solver branch_and_bound
python -m planificador datos/ejemplos/dia_pequeno.json --solver edf
```

Mismo plan óptimo con 21 979 nodos frente a 299. EDF es instantáneo y deja fuera
dos tareas.

**Minuto 3 a 4,5 · Qué dicen los experimentos**

- `crecimiento_tiempo.png`: el backtracking crece de forma exponencial.
- `ablacion_probabilidad.png`: el margen ayuda; la corrección, con esta medida,
  perjudica. Explicar por qué con la tabla "Qué hay detrás de la corrección".

**Minuto 4,5 a 5 · Que está probado**

```powershell
pytest tests/test_flujo_maximo.py tests/test_heap.py tests/test_mochila.py tests/test_bellman_ford.py
git log --oneline
```

Mostrar el final de `tests.txt`: 2814 aprobados.
