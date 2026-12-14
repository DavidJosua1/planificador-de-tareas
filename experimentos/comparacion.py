"""Comparación de solvers, chequeo por flujo máximo y mochila frente a CP-SAT.

    python -m experimentos.comparacion [--rapido] [--salida CARPETA]

Tres partes:

1. CP-SAT (con todos los núcleos y con uno) y EDF en todas las instancias;
   backtracking, branch and bound y Las Vegas solo en las de 5 tareas. Prueba de
   Wilcoxon pareada contra CP-SAT con todos los núcleos.
2. Cuántas instancias sin solución detecta el flujo máximo antes de CP-SAT y
   cuánto tiempo ahorra.
3. En las instancias sobrecargadas, las tareas que elige la mochila frente a las
   que programa CP-SAT. La mochila solo cuenta franjas: ignora el tope de trabajo
   seguido, así que parte de lo que elige puede no caber.

Los tiempos son de pared e incluyen validar, construir el modelo y resolver.
"""

from collections.abc import Sequence
from statistics import mean, median
from time import perf_counter

from ortools.sat.python import cp_model

from experimentos.comun import (
    construir_instancias,
    escribir_csv,
    filas_de_pruebas,
    leer_argumentos,
    wilcoxon_pareado,
)
from planificador.algoritmos_curso.backtracking import resolver_backtracking
from planificador.algoritmos_curso.branch_and_bound import resolver_branch_and_bound
from planificador.algoritmos_curso.flujo_maximo import comprobar_factibilidad
from planificador.algoritmos_curso.las_vegas import resolver_las_vegas
from planificador.algoritmos_curso.mochila import franjas_libres, seleccionar_opcionales
from planificador.generador_instancias import (
    Instancia,
    Rechazada,
    generar_candidata,
    motivo_infactible,
)
from planificador.metricas import calcular_metricas
from planificador.modelos import Configuracion, Plan, Tarea
from planificador.solver_cpsat import ModeloCPSAT, ejecutar_por_etapas, resolver_cpsat
from planificador.solver_edf import resolver_edf
from planificador.validacion import analizar

LIMITE_CPSAT_S = 10.0  # holgado, para medir cuánto tarda en probar el óptimo
LIMITE_NODOS = 1_000_000
TAREAS_EXACTOS = 5  # backtracking y los demás solo en este tamaño
PRODUCCION_S = 1.0


def _configurar(instancia: Instancia, trabajadores: int | None) -> Configuracion:
    return instancia.configuracion.model_copy(
        update={"limite_tiempo_s": LIMITE_CPSAT_S, "num_trabajadores": trabajadores}
    )


def _fila(
    instancia: Instancia,
    solver: str,
    plan: Plan,
    tiempo: float,
    nodos: int | None = None,
    semilla: int | None = None,
) -> dict:
    fila = {
        "instancia": instancia.nombre,
        "tareas": instancia.num_tareas,
        "carga": instancia.carga,
        "solver": solver,
        "semilla": semilla,
        "estado": plan.estado,
        "prioridad_incluida": None
        if plan.costo is None
        else sum(
            t.prioridad
            for t in instancia.tareas
            if t.id in {a.id_tarea for a in plan.asignaciones}
        ),
        "costo": plan.costo,
        "tiempo_s": tiempo,
        "nodos": nodos,
        "omitidas": None,
        "ajuste_energia": None,
        "racha_maxima": None,
        "incumplimientos": None,
    }
    if plan.costo is not None:
        m = calcular_metricas(plan, instancia.tareas, instancia.eventos, instancia.configuracion)
        fila |= {
            "omitidas": m.omitidas,
            "ajuste_energia": m.ajuste_energia,
            "racha_maxima": m.racha_maxima,
            "incumplimientos": len(m.incumplimientos),
        }
    return fila


def _cronometrar(funcion, *args, **kwargs):
    comienzo = perf_counter()
    resultado = funcion(*args, **kwargs)
    return resultado, perf_counter() - comienzo


def comparar_solvers(
    instancias: Sequence[Instancia], rapido: bool = False
) -> tuple[list[dict], dict[str, Plan]]:
    """Una fila por instancia y solver, y el plan de CP-SAT de cada instancia."""
    limite_nodos = 20_000 if rapido else LIMITE_NODOS
    semillas = range(2 if rapido else 5)
    resolver_cpsat(instancias[0].tareas, instancias[0].eventos)  # calienta el solver
    filas: list[dict] = []
    planes: dict[str, Plan] = {}
    for posicion, instancia in enumerate(instancias, start=1):
        dia = (instancia.tareas, instancia.eventos)
        for solver, trabajadores in (("cpsat", None), ("cpsat_1_nucleo", 1)):
            plan, tiempo = _cronometrar(
                resolver_cpsat, *dia, _configurar(instancia, trabajadores)
            )
            filas.append(_fila(instancia, solver, plan, tiempo))
            if trabajadores is None:
                planes[instancia.nombre] = plan
        plan, tiempo = _cronometrar(resolver_edf, *dia, instancia.configuracion)
        filas.append(_fila(instancia, "edf", plan, tiempo))

        if instancia.num_tareas <= TAREAS_EXACTOS:
            exactos = [
                ("backtracking", resolver_backtracking, None),
                ("branch_and_bound", resolver_branch_and_bound, None),
                *[("las_vegas", resolver_las_vegas, s) for s in semillas],
            ]
            for solver, resolver, semilla in exactos:
                extra = {} if semilla is None else {"semilla": semilla}
                r, tiempo = _cronometrar(
                    resolver, *dia, instancia.configuracion, limite_nodos=limite_nodos, **extra
                )
                filas.append(_fila(instancia, solver, r.plan, tiempo, r.nodos, semilla))
        print(f"  comparación {posicion}/{len(instancias)} {instancia.nombre}", flush=True)
    return filas, planes


def _por_instancia(filas: list[dict]) -> dict[tuple[str, str], dict]:
    """Une las semillas de Las Vegas en una fila: medianas de tiempo, nodos y costo."""
    grupos: dict[tuple[str, str], list[dict]] = {}
    for fila in filas:
        grupos.setdefault((fila["instancia"], fila["solver"]), []).append(fila)
    unidas = {}
    for clave, grupo in grupos.items():
        unida = dict(grupo[0])
        for campo in ("tiempo_s", "nodos", "costo", "prioridad_incluida"):
            valores = [f[campo] for f in grupo if f[campo] is not None]
            unida[campo] = median(valores) if valores else None
        if any(f["estado"] != "OPTIMAL" for f in grupo):
            unida["estado"] = next(f["estado"] for f in grupo if f["estado"] != "OPTIMAL")
        unidas[clave] = unida
    return unidas


def resumir(filas: list[dict]) -> list[dict]:
    """Promedios por tamaño y solver."""
    unidas = _por_instancia(filas)
    grupos: dict[tuple[int, str], list[dict]] = {}
    for fila in unidas.values():
        grupos.setdefault((fila["tareas"], fila["solver"]), []).append(fila)

    resumen = []
    for (n, solver), grupo in sorted(grupos.items()):
        con_plan = [f for f in grupo if f["costo"] is not None]
        brechas, perdidas = [], []
        for f in con_plan:
            referencia = unidas[(f["instancia"], "cpsat")]
            perdidas.append(referencia["prioridad_incluida"] - f["prioridad_incluida"])
            if referencia["costo"]:
                brechas.append(100 * (f["costo"] - referencia["costo"]) / referencia["costo"])
        tiempos = [f["tiempo_s"] for f in grupo]
        nodos = [f["nodos"] for f in grupo if f["nodos"] is not None]
        resumen.append(
            {
                "tareas": n,
                "solver": solver,
                "instancias": len(grupo),
                "sin_plan": len(grupo) - len(con_plan),
                "optimos": sum(f["estado"] == "OPTIMAL" for f in grupo),
                "prioridad_perdida_media": mean(perdidas) if perdidas else None,
                "brecha_media_pct": mean(brechas) if brechas else None,
                "brecha_maxima_pct": max(brechas) if brechas else None,
                "tiempo_medio_s": mean(tiempos),
                "tiempo_mediano_s": median(tiempos),
                "tiempo_maximo_s": max(tiempos),
                "resueltas_en_1s": sum(t <= PRODUCCION_S for t in tiempos),
                "nodos_medianos": median(nodos) if nodos else None,
                "omitidas_media": mean(f["omitidas"] for f in con_plan) if con_plan else None,
                "ajuste_energia_medio": mean(f["ajuste_energia"] for f in con_plan)
                if con_plan
                else None,
                "incumplimientos": sum(f["incumplimientos"] for f in con_plan),
            }
        )
    return resumen


def probar(filas: list[dict]) -> list[dict]:
    """Wilcoxon de cada solver contra CP-SAT, por tamaño. Holm dentro de cada medida."""
    unidas = _por_instancia(filas)
    tamanos = sorted({f["tareas"] for f in filas})
    solvers = [s for s in dict.fromkeys(f["solver"] for f in filas) if s != "cpsat"]
    salida = []
    for medida in ("prioridad_incluida", "costo", "tiempo_s"):
        pruebas = []
        for n in tamanos:
            for solver in solvers:
                pares = [
                    (f[medida], unidas[(f["instancia"], "cpsat")][medida])
                    for f in unidas.values()
                    if f["tareas"] == n and f["solver"] == solver
                ]
                pares = [(a, b) for a, b in pares if a is not None and b is not None]
                if pares:
                    a, b = zip(*pares)
                    etiqueta = {"tareas": n, "solver": solver, "contra": "cpsat"}
                    pruebas.append((etiqueta, wilcoxon_pareado(a, b)))
        salida += filas_de_pruebas({"medida": medida}, pruebas)
    return salida


def _medir_factibilidad(
    nombre: str, origen: str, tareas: list[Tarea], instancia: Instancia
) -> dict:
    """Compara el chequeo por flujo con dejar que CP-SAT pruebe que no hay plan."""
    configuracion = _configurar(instancia, None)
    eventos = instancia.eventos
    validacion = analizar(tareas, eventos, configuracion)
    fila = {
        "instancia": nombre,
        "origen": origen,
        "tareas": instancia.num_tareas,
        "carga": instancia.carga,
        "resultado": "validacion",
        "tiempo_flujo_s": None,
        "tiempo_cpsat_s": None,
        "ahorro_s": None,
    }
    if not validacion.es_valido:
        return fila
    flujo, tiempo_flujo = _cronometrar(
        comprobar_factibilidad, tareas, eventos, configuracion, validacion
    )

    def sin_flujo() -> int:
        modelo = ModeloCPSAT(tareas, eventos, configuracion, validacion)
        return ejecutar_por_etapas(modelo, configuracion)[0]

    estado, tiempo_cpsat = _cronometrar(sin_flujo)
    if not flujo.factible:
        resultado = "flujo"
    elif estado == cp_model.INFEASIBLE:
        resultado = "solo_cpsat"
    elif estado == cp_model.UNKNOWN:
        resultado = "sin_determinar"
    else:
        resultado = "factible"
    return fila | {
        "resultado": resultado,
        "tiempo_flujo_s": tiempo_flujo,
        "tiempo_cpsat_s": tiempo_cpsat,
        "ahorro_s": tiempo_cpsat - tiempo_flujo if resultado == "flujo" else None,
    }


def medir_infactibles(rechazadas: Sequence[Rechazada], rapido: bool = False) -> list[dict]:
    """Candidatas descartadas al generar y un conjunto con muchas obligatorias.

    Las del conjunto "exigente" tienen 70 % de tareas obligatorias: es donde el
    día a menudo no alcanza.
    """
    filas = []
    for r in rechazadas:
        tareas = r.instancia.tareas_corregidas() if r.corregida else r.instancia.tareas
        sufijo = "-corregida" if r.corregida else ""
        filas.append(_medir_factibilidad(r.instancia.nombre + sufijo, "natural", tareas, r.instancia))

    cantidad = 2 if rapido else 25
    for n in (5,) if rapido else (5, 10, 15, 20):
        for carga in ("justo", "sobrecargado"):
            for semilla in range(cantidad):
                candidata = generar_candidata(
                    50_000 + semilla, n, carga, proporcion_obligatorias=0.7
                )
                filas.append(
                    _medir_factibilidad(candidata.nombre, "exigente", candidata.tareas, candidata)
                )
        print(f"  infactibles: {n} tareas", flush=True)
    return filas


def comparar_mochila(instancias: Sequence[Instancia], planes: dict[str, Plan]) -> list[dict]:
    """Selección de la mochila y de CP-SAT en las instancias sobrecargadas."""
    filas = []
    for instancia in instancias:
        if instancia.carga != "sobrecargado":
            continue
        tareas, eventos, conf = instancia.tareas, instancia.eventos, instancia.configuracion
        por_id = {t.id: t for t in tareas}
        obligatorias = analizar(tareas, eventos, conf).obligatorias
        mochila = obligatorias | set(seleccionar_opcionales(tareas, eventos, conf))
        cpsat = {a.id_tarea for a in planes[instancia.nombre].asignaciones}

        if any(d not in mochila for i in mochila for d in por_id[i].depende_de):
            programable = "falta_dependencia"
        else:
            elegidas = [
                t.model_copy(update={"obligatoria": True}) for t in tareas if t.id in mochila
            ]
            programable = "no_cabe" if motivo_infactible(elegidas, eventos, conf) else "si"

        filas.append(
            {
                "instancia": instancia.nombre,
                "tareas": instancia.num_tareas,
                "franjas_libres": franjas_libres(eventos, conf.num_franjas),
                "valor_total": sum(t.prioridad for t in tareas),
                "valor_mochila": sum(por_id[i].prioridad for i in mochila),
                "valor_cpsat": sum(por_id[i].prioridad for i in cpsat),
                "tareas_mochila": len(mochila),
                "tareas_cpsat": len(cpsat),
                "franjas_mochila": sum(por_id[i].duracion for i in mochila),
                "franjas_cpsat": sum(por_id[i].duracion for i in cpsat),
                "tareas_distintas": len(mochila ^ cpsat),
                "mochila_programable": programable,
            }
        )
    return filas


def describir_instancias(
    instancias: Sequence[Instancia], rechazadas: Sequence[Rechazada]
) -> list[dict]:
    """Qué se generó: las aceptadas y las candidatas descartadas."""
    todas = [(i, "", "") for i in instancias]
    todas += [(r.instancia, r.motivo, int(r.corregida)) for r in rechazadas]
    return [
        {
            "instancia": i.nombre,
            "tareas": i.num_tareas,
            "carga": i.carga,
            "ocupacion": i.ocupacion,
            "obligatorias": sum(t.obligatoria for t in i.tareas),
            "rechazada_por": motivo,
            "solo_con_duraciones_corregidas": corregida,
        }
        for i, motivo, corregida in todas
    ]


def main(argumentos: Sequence[str] | None = None) -> None:
    opciones = leer_argumentos(__doc__.splitlines()[0], argumentos)
    print("Generando instancias...", flush=True)
    instancias, rechazadas = construir_instancias(opciones.rapido)
    escribir_csv(
        opciones.salida / "comparacion_instancias.csv",
        describir_instancias(instancias, rechazadas),
    )
    filas, planes = comparar_solvers(instancias, opciones.rapido)
    escribir_csv(opciones.salida / "comparacion_solvers.csv", filas)
    escribir_csv(opciones.salida / "comparacion_resumen.csv", resumir(filas))
    escribir_csv(opciones.salida / "comparacion_pruebas.csv", probar(filas))
    escribir_csv(opciones.salida / "comparacion_mochila.csv", comparar_mochila(instancias, planes))
    escribir_csv(
        opciones.salida / "comparacion_infactibles.csv",
        medir_infactibles(rechazadas, opciones.rapido),
    )
    print(f"Resultados en {opciones.salida}")


if __name__ == "__main__":
    main()
