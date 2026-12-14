"""Ejecuta cualquiera de los cinco solvers sobre un día.

Es el único punto donde se decide el solver predeterminado: lo usan la consola
(`python -m planificador`) y la interfaz (`app.py`), así que no pueden diferir.
"""

from collections.abc import Callable
from dataclasses import dataclass
from time import perf_counter
from typing import Any

from planificador.algoritmos_curso.backtracking import ResultadoBusqueda, resolver_backtracking
from planificador.algoritmos_curso.branch_and_bound import resolver_branch_and_bound
from planificador.algoritmos_curso.las_vegas import resolver_las_vegas
from planificador.modelos import Dia, Plan
from planificador.solver_cpsat import resolver_cpsat
from planificador.solver_edf import resolver_edf

SOLVER_PREDETERMINADO = "cpsat"
LIMITE_NODOS = 1_000_000  # corte de los solvers del curso en la consola
# La búsqueda reproducible de CP-SAT es más lenta. Solo da siempre el mismo plan si
# no se corta por tiempo, así que se le deja margen de sobra.
LIMITE_REPRODUCIBLE_S = 10.0
AVISO_REPRODUCIBLE_CORTADO = (
    "CP-SAT se cortó por tiempo antes de probar el óptimo: aun en modo "
    "reproducible, otra corrida puede dar un plan distinto."
)

_DIRECTOS: dict[str, Callable[..., Plan]] = {"cpsat": resolver_cpsat, "edf": resolver_edf}
_DE_BUSQUEDA: dict[str, Callable[..., ResultadoBusqueda]] = {
    "backtracking": resolver_backtracking,
    "branch_and_bound": resolver_branch_and_bound,
    "las_vegas": resolver_las_vegas,
}
SOLVERS = (*_DIRECTOS, *_DE_BUSQUEDA)
SOLVERS_DE_BUSQUEDA = tuple(_DE_BUSQUEDA)
ESTADOS = {
    "OPTIMAL": "óptimo probado",
    "FEASIBLE": "plan válido, sin probar que sea el mejor",
    "INFEASIBLE": "no existe ningún plan",
    "UNKNOWN": "no se encontró un plan",
}


@dataclass(frozen=True)
class Ejecucion:
    """Plan de un solver y lo que costó obtenerlo."""

    solver: str
    plan: Plan
    segundos: float
    nodos: int | None = None  # solo los solvers de búsqueda los cuentan
    reinicios: int | None = None

    @property
    def cortada_por_nodos(self) -> bool:
        """Si la búsqueda llegó al límite de nodos sin recorrer todo el árbol."""
        return self.solver in SOLVERS_DE_BUSQUEDA and self.plan.estado in ("FEASIBLE", "UNKNOWN")


def con_modo_reproducible(dia: Dia, reproducible: bool) -> Dia:
    """Copia del día con el modo de CP-SAT elegido. El día original no cambia."""
    cambios: dict[str, Any] = {"reproducible": reproducible}
    if reproducible:
        cambios["limite_tiempo_s"] = max(dia.configuracion.limite_tiempo_s, LIMITE_REPRODUCIBLE_S)
    return dia.model_copy(update={"configuracion": dia.configuracion.model_copy(update=cambios)})


def puede_variar(dia: Dia, solver: str, plan: Plan) -> bool:
    """Si se pidió un plan reproducible y CP-SAT se cortó antes de poder darlo."""
    return dia.configuracion.reproducible and solver == "cpsat" and plan.estado == "FEASIBLE"


def resolver_dia(
    dia: Dia, solver: str = SOLVER_PREDETERMINADO, limite_nodos: int = LIMITE_NODOS
) -> Ejecucion:
    """Resuelve el día con `solver`. El límite de nodos solo afecta a los de búsqueda."""
    if solver not in SOLVERS:
        raise ValueError(f"solver desconocido: {solver!r}")
    entrada = (dia.tareas, dia.eventos, dia.configuracion)
    comienzo = perf_counter()
    if solver in _DIRECTOS:
        plan = _DIRECTOS[solver](*entrada)
        return Ejecucion(solver, plan, perf_counter() - comienzo)
    resultado = _DE_BUSQUEDA[solver](*entrada, limite_nodos=limite_nodos)
    reinicios = resultado.reinicios if solver == "las_vegas" else None
    return Ejecucion(
        solver, resultado.plan, perf_counter() - comienzo, resultado.nodos, reinicios
    )
