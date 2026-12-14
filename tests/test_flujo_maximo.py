"""Tests de Edmonds-Karp y del chequeo de factibilidad."""

import itertools
import random

import pytest

from ortools.sat.python import cp_model

from planificador.algoritmos_curso.flujo_maximo import comprobar_factibilidad, flujo_maximo
from planificador.modelos import Configuracion
from planificador.solver_cpsat import resolver_cpsat
from utilidades import evento, instancia_aleatoria, planes_validos, tarea

DIA = Configuracion(num_franjas=10)


def test_red_del_libro() -> None:
    red = {
        "s": {"v1": 16, "v2": 13},
        "v1": {"v3": 12},
        "v2": {"v1": 4, "v4": 14},
        "v3": {"v2": 9, "t": 20},
        "v4": {"v3": 7, "t": 4},
    }
    assert flujo_maximo(red, "s", "t") == 23


@pytest.mark.parametrize("semilla", range(100))
def test_flujo_igual_al_corte_minimo(semilla: int) -> None:
    """Teorema de flujo máximo y corte mínimo, con el corte por fuerza bruta."""
    azar = random.Random(semilla)
    nodos = list(range(6))
    red = {
        u: {v: azar.randint(1, 9) for v in nodos if v != u and azar.random() < 0.4} for u in nodos
    }
    cortes = []
    for r in range(len(nodos) - 1):
        for lado in itertools.combinations(nodos[1:-1], r):
            fuente = {0, *lado}
            cortes.append(sum(c for u in fuente for v, c in red[u].items() if v not in fuente))
    assert flujo_maximo(red, 0, 5) == min(cortes)


def test_detecta_obligatorias_que_no_caben() -> None:
    tareas = [tarea("a", 6, obligatoria=True), tarea("b", 6, obligatoria=True)]
    resultado = comprobar_factibilidad(tareas, [], DIA)
    assert (resultado.demanda, resultado.flujo, resultado.factible) == (12, 10, False)


def test_detecta_que_compiten_por_las_mismas_franjas() -> None:
    tareas = [
        tarea("a", 3, obligatoria=True, plazo=4, plazo_duro=True),
        tarea("b", 2, obligatoria=True, plazo=4, plazo_duro=True),
    ]
    assert not comprobar_factibilidad(tareas, [], DIA).factible


def test_obligatoria_sin_hueco() -> None:
    tareas = [tarea("a", 4, obligatoria=True)]
    assert not comprobar_factibilidad(tareas, [evento("c", 3, 7)], DIA).factible


def test_es_una_relajacion_no_exige_franjas_contiguas() -> None:
    """Quedan 4 + 4 franjas libres: caben 3 + 3 + 2, pero no tres bloques de 3 o más."""
    tareas = [tarea(i, d, obligatoria=True) for i, d in (("a", 3), ("b", 3), ("c", 2))]
    eventos = [evento("c", 4, 6)]
    assert list(planes_validos(tareas, eventos, 10)) == []
    assert comprobar_factibilidad(tareas, eventos, DIA).factible


@pytest.mark.parametrize("semilla", range(200))
def test_nunca_descarta_un_dia_con_solucion(semilla: int) -> None:
    tareas, eventos = instancia_aleatoria(semilla)
    if next(planes_validos(tareas, eventos, 10), None) is not None:
        assert comprobar_factibilidad(tareas, eventos, DIA).factible


def test_el_corte_minimo_senala_solo_a_las_que_compiten() -> None:
    tareas = [
        tarea("a", 3, obligatoria=True, plazo=4, plazo_duro=True),
        tarea("b", 2, obligatoria=True, plazo=4, plazo_duro=True),
        tarea("c", 2, obligatoria=True),  # tiene sitio de sobra
    ]
    resultado = comprobar_factibilidad(tareas, [], DIA)
    assert resultado.tareas_cuello == ("a", "b")
    assert resultado.franjas_cuello == (0, 1, 2, 3)
    motivo = resultado.explicacion(tareas, DIA)
    assert "'A', 'B' necesitan 5 franjas (2.5 h)" in motivo
    assert "4 franjas (2 h) permitidas (06:00-08:00)" in motivo
    assert "Faltan 1 franja (0.5 h)" in motivo
    assert "'C'" not in motivo


@pytest.mark.parametrize("semilla", range(200))
def test_el_corte_cumple_la_condicion_de_hall(semilla: int) -> None:
    """Lo que necesitan las del cuello menos sus franjas es lo que falta."""
    tareas, eventos = instancia_aleatoria(semilla, num_tareas=5, num_franjas=8)
    conf = Configuracion(num_franjas=8)
    try:
        resultado = comprobar_factibilidad(tareas, eventos, conf)
    except ValueError:
        pytest.skip("día inválido")
    if resultado.factible:
        assert resultado.explicacion(tareas, conf) is None
        return
    necesitan = sum(t.duracion for t in tareas if t.id in resultado.tareas_cuello)
    faltan = resultado.demanda - resultado.flujo
    assert necesitan - len(resultado.franjas_cuello) == faltan > 0


def test_cpsat_explica_con_el_corte_sin_llamar_al_solver(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_llamar(*_: object) -> None:
        raise AssertionError("CP-SAT no debía ejecutarse")

    monkeypatch.setattr(cp_model.CpSolver, "solve", no_llamar)
    tareas = [tarea("a", 6, obligatoria=True), tarea("b", 6, obligatoria=True)]
    plan = resolver_cpsat(tareas, [], DIA)
    assert plan.estado == "INFEASIBLE"
    assert plan.asignaciones == []
    assert "'A', 'B' necesitan 12 franjas (6 h)" in plan.motivo
    assert "Faltan 2 franjas (1 h)" in plan.motivo


def test_entrada_invalida() -> None:
    with pytest.raises(ValueError, match="circular"):
        comprobar_factibilidad([tarea("a", depende_de=["a"])], [], DIA)
