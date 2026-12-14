"""Cómo crece el tiempo de cada solver con el número de tareas.

    python -m experimentos.crecimiento [--rapido] [--salida CARPETA] [--reiniciar]

Guarda el avance tras cada instancia: si se interrumpe, al volver a ejecutarlo
sigue donde quedó.

Las tareas duran de 1 a 4 franjas en todos los tamaños, para que solo cambie
cuántas son. Los solvers propios se miden de 3 a 8 tareas con un límite de nodos:
una corrida cortada no probó el óptimo y su tiempo es solo una cota inferior.
CP-SAT se mide además con 10, 15 y 20 tareas.

El límite es de nodos y no de tiempo para que el corte no dependa de la máquina.
"""

from collections.abc import Sequence
from time import perf_counter

from experimentos.comun import Avance, escribir_csv, leer_argumentos
from planificador.algoritmos_curso.backtracking import resolver_backtracking
from planificador.algoritmos_curso.branch_and_bound import resolver_branch_and_bound
from planificador.algoritmos_curso.las_vegas import resolver_las_vegas
from planificador.generador_instancias import CARGA_LIBRE, generar_instancias
from planificador.solver_cpsat import resolver_cpsat

TAMANOS_PROPIOS = (3, 4, 5, 6, 7, 8)
TAMANOS_SOLO_CPSAT = (10, 15, 20)
INSTANCIAS = 20
LIMITE_NODOS = 1_000_000
LIMITE_CPSAT_S = 10.0
_PROPIOS = {
    "backtracking": resolver_backtracking,
    "branch_and_bound": resolver_branch_and_bound,
    "las_vegas": resolver_las_vegas,
}


def medir(avance: Avance, rapido: bool = False) -> list[dict]:
    """Una fila por tamaño, instancia y solver. Salta lo que ya está en `avance`."""
    propios = (3, 4) if rapido else TAMANOS_PROPIOS
    solo_cpsat = (10,) if rapido else TAMANOS_SOLO_CPSAT
    cantidad = 2 if rapido else INSTANCIAS
    limite_nodos = 20_000 if rapido else LIMITE_NODOS

    calentamiento = generar_instancias(3, 1, CARGA_LIBRE)[0][0]
    resolver_cpsat(calentamiento.tareas, calentamiento.eventos)
    filas = []
    for n in (*propios, *solo_cpsat):
        instancias, _ = generar_instancias(n, cantidad, CARGA_LIBRE, semilla_base=100 * n)
        for instancia in instancias:
            clave = f"{n}/{instancia.nombre}"
            if clave in avance.hechas:
                filas += avance.hechas[clave]
                continue
            nuevas = []
            dia = (instancia.tareas, instancia.eventos)
            for solver, trabajadores in (("cpsat", None), ("cpsat_1_nucleo", 1)):
                conf = instancia.configuracion.model_copy(
                    update={"limite_tiempo_s": LIMITE_CPSAT_S, "num_trabajadores": trabajadores}
                )
                comienzo = perf_counter()
                plan = resolver_cpsat(*dia, conf)
                tiempo = perf_counter() - comienzo
                nuevas.append(_fila(n, instancia.nombre, solver, plan.estado, tiempo, None))
            for solver, resolver in _PROPIOS.items() if n in propios else ():
                comienzo = perf_counter()
                r = resolver(*dia, instancia.configuracion, limite_nodos=limite_nodos)
                tiempo = perf_counter() - comienzo
                nuevas.append(_fila(n, instancia.nombre, solver, r.plan.estado, tiempo, r.nodos))
            avance.guardar(clave, nuevas)
            filas += nuevas
        print(f"  crecimiento: {n} tareas listo", flush=True)
    return filas


def _fila(
    n: int, nombre: str, solver: str, estado: str, tiempo: float, nodos: int | None
) -> dict:
    return {
        "tareas": n,
        "instancia": nombre,
        "solver": solver,
        "estado": estado,
        "tiempo_s": tiempo,
        "nodos": nodos,
        "cortado": int(estado != "OPTIMAL"),
    }


def main(argumentos: Sequence[str] | None = None) -> None:
    opciones = leer_argumentos(__doc__.splitlines()[0], argumentos)
    avance = Avance(opciones.salida / "crecimiento.avance.jsonl", opciones.reiniciar)
    escribir_csv(opciones.salida / "crecimiento.csv", medir(avance, opciones.rapido))
    print(f"Resultados en {opciones.salida}")


if __name__ == "__main__":
    main()
