"""El punto común que ejecuta los solvers para la consola y la interfaz."""

from pathlib import Path

import pytest

from planificador.ejecucion import SOLVER_PREDETERMINADO, SOLVERS, resolver_dia
from planificador.modelos import cargar_dia

EJEMPLOS = Path(__file__).parent.parent / "datos" / "ejemplos"


def test_cpsat_es_el_solver_predeterminado() -> None:
    assert SOLVER_PREDETERMINADO == "cpsat"
    assert resolver_dia(cargar_dia(EJEMPLOS / "dia_pequeno.json")).solver == "cpsat"


@pytest.mark.parametrize("solver", SOLVERS)
def test_solo_los_de_busqueda_cuentan_nodos(solver: str) -> None:
    ejecucion = resolver_dia(cargar_dia(EJEMPLOS / "dia_pequeno.json"), solver)
    assert (ejecucion.nodos is None) == (solver in ("cpsat", "edf"))
    assert (ejecucion.reinicios is None) == (solver != "las_vegas")
    assert ejecucion.segundos >= 0
    assert not ejecucion.cortada_por_nodos


@pytest.mark.parametrize("solver", ["backtracking", "branch_and_bound", "las_vegas"])
def test_el_limite_de_nodos_marca_la_corrida_como_cortada(solver: str) -> None:
    dia = cargar_dia(EJEMPLOS / "dia_universitario.json")
    ejecucion = resolver_dia(dia, solver, limite_nodos=200)
    assert ejecucion.cortada_por_nodos
    assert ejecucion.nodos <= 200


def test_un_dia_infactible_no_es_una_corrida_cortada() -> None:
    dia = cargar_dia(EJEMPLOS / "dia_infactible.json")
    ejecucion = resolver_dia(dia, "backtracking")
    assert ejecucion.plan.estado == "INFEASIBLE"
    assert not ejecucion.cortada_por_nodos


def test_un_solver_desconocido_se_rechaza() -> None:
    with pytest.raises(ValueError, match="solver desconocido"):
        resolver_dia(cargar_dia(EJEMPLOS / "dia_pequeno.json"), "magia")
