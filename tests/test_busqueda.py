"""Backtracking, branch and bound y Las Vegas frente a CP-SAT."""

import pytest

from planificador.algoritmos_curso.backtracking import resolver_backtracking
from planificador.algoritmos_curso.branch_and_bound import resolver_branch_and_bound
from planificador.algoritmos_curso.las_vegas import resolver_las_vegas
from planificador.modelos import Configuracion
from planificador.objetivo import costo_plan, prioridad_omitida
from planificador.solver_cpsat import resolver_cpsat
from utilidades import errores_del_plan, inicios_de, instancia_aleatoria, tarea

SOLVERS = (resolver_backtracking, resolver_branch_and_bound, resolver_las_vegas)


def _configuracion(num_franjas: int, semilla: int) -> Configuracion:
    """Alterna la regla de descanso para probar también ese término."""
    return Configuracion(
        num_franjas=num_franjas,
        limite_tiempo_s=10,
        max_franjas_sin_descanso=2 + semilla % 3,
        franjas_descanso=1 + semilla % 2,
        max_franjas_sin_descanso_fuerte=3 + semilla % 4,
        w_descanso=[0.1, 1.5][semilla % 2],
        w_descanso_fuerte=[1.0, 2.5, 0.0][semilla % 3],
        w_fatiga=[0.3, 2.0][semilla // 2 % 2],
        max_franjas_seguidas=[6, 3, 4, None, 2][semilla % 5],
    )


def _instancia(semilla: int, num_tareas: int, num_franjas: int):
    tareas, eventos = instancia_aleatoria(semilla, num_tareas, num_franjas)
    tareas[-1].categoria = "comida"
    return tareas, eventos, _configuracion(num_franjas, semilla)


def _comprobar_contra_cpsat(semilla: int, num_tareas: int, num_franjas: int) -> None:
    tareas, eventos, conf = _instancia(semilla, num_tareas, num_franjas)
    referencia = resolver_cpsat(tareas, eventos, conf)
    assert referencia.estado in ("OPTIMAL", "INFEASIBLE")
    for resolver in SOLVERS:
        resultado = resolver(tareas, eventos, conf)
        plan = resultado.plan
        assert plan.estado == referencia.estado, resolver.__name__
        assert plan.costo == referencia.costo, resolver.__name__
        if plan.estado == "OPTIMAL":
            inicios = inicios_de(plan)
            assert prioridad_omitida(tareas, inicios) == prioridad_omitida(
                tareas, inicios_de(referencia)
            ), resolver.__name__
            assert errores_del_plan(inicios, tareas, eventos, num_franjas, conf) == []
            assert plan.costo == costo_plan(tareas, eventos, inicios, conf)


@pytest.mark.parametrize("semilla", range(60))
def test_mismo_optimo_que_cpsat(semilla: int) -> None:
    _comprobar_contra_cpsat(semilla, num_tareas=4, num_franjas=10)


@pytest.mark.parametrize("semilla", range(8))
def test_mismo_optimo_que_cpsat_con_seis_tareas(semilla: int) -> None:
    _comprobar_contra_cpsat(semilla, num_tareas=6, num_franjas=12)


def test_branch_and_bound_explora_menos_nodos() -> None:
    simple = podado = 0
    for semilla in range(30):
        tareas, eventos, conf = _instancia(semilla, 5, 12)
        a = resolver_backtracking(tareas, eventos, conf)
        b = resolver_branch_and_bound(tareas, eventos, conf)
        assert b.nodos <= a.nodos, semilla
        simple += a.nodos
        podado += b.nodos
    print(f"\nnodos en 30 instancias: backtracking={simple}, branch and bound={podado}")
    assert podado < simple


def test_las_vegas_reinicia_y_sigue_siendo_optimo() -> None:
    tareas, eventos, conf = _instancia(3, 6, 12)
    optimo = resolver_branch_and_bound(tareas, eventos, conf).plan.costo
    nodos = set()
    for semilla in range(8):
        resultado = resolver_las_vegas(tareas, eventos, conf, semilla=semilla, limite_inicial=5)
        assert resultado.plan.estado == "OPTIMAL"
        assert resultado.plan.costo == optimo
        assert resultado.reinicios > 0
        nodos.add(resultado.nodos)
    assert len(nodos) > 1  # lo aleatorio es el esfuerzo, no la respuesta


def test_las_vegas_es_reproducible_con_la_misma_semilla() -> None:
    tareas, eventos, conf = _instancia(1, 5, 12)
    primera = resolver_las_vegas(tareas, eventos, conf, semilla=7)
    assert resolver_las_vegas(tareas, eventos, conf, semilla=7) == primera


@pytest.mark.parametrize("parametros", [{"limite_inicial": 0}, {"factor": 1.0}])
def test_las_vegas_rechaza_parametros_que_no_terminan(parametros: dict) -> None:
    with pytest.raises(ValueError):
        resolver_las_vegas([tarea("a")], [], **parametros)


@pytest.mark.parametrize("resolver", SOLVERS)
def test_el_limite_de_nodos_corta_la_busqueda(resolver) -> None:
    tareas = [tarea(f"t{i}", 1) for i in range(6)]
    conf = Configuracion(num_franjas=10)
    corto = resolver(tareas, [], conf, limite_nodos=1)
    assert (corto.plan.estado, corto.nodos) == ("UNKNOWN", 1)
    parcial = resolver(tareas, [], conf, limite_nodos=50)
    assert parcial.plan.estado == "FEASIBLE"
    assert parcial.nodos == 50
    assert "Límite" in parcial.plan.motivo


@pytest.mark.parametrize("resolver", SOLVERS)
def test_entrada_invalida(resolver) -> None:
    resultado = resolver([tarea("a", depende_de=["a"])], [])
    assert resultado.plan.estado == "INFEASIBLE"
    assert "circular" in resultado.plan.motivo
