"""Tests del respaldo voraz EDF."""

import pytest

from planificador.modelos import Configuracion, cargar_dia
from planificador.objetivo import costo_plan
from planificador.solver_edf import resolver_edf
from utilidades import errores_del_plan, evento, inicios_de, instancia_aleatoria, tarea

DIA = Configuracion(num_franjas=10)


def test_dia_de_ejemplo_es_factible() -> None:
    dia = cargar_dia("datos/ejemplos/dia_universitario.json")
    plan = resolver_edf(dia.tareas, dia.eventos, dia.configuracion)
    assert plan.estado == "FEASIBLE"
    n = dia.configuracion.num_franjas
    assert errores_del_plan(inicios_de(plan), dia.tareas, dia.eventos, n) == []


def test_primero_el_plazo_mas_cercano() -> None:
    tareas = [tarea("sin"), tarea("lejano", plazo=9), tarea("cercano", plazo=4)]
    assert inicios_de(resolver_edf(tareas, [], DIA)) == {"cercano": 0, "lejano": 2, "sin": 4}


def test_salta_los_eventos_fijos() -> None:
    plan = resolver_edf([tarea("a", 3), tarea("b", 1)], [evento("c", 2, 5)], DIA)
    assert inicios_de(plan) == {"a": 5, "b": 0}


def test_la_dependencia_hereda_el_plazo() -> None:
    tareas = [
        tarea("otra", plazo=8),
        tarea("previa"),
        tarea("urgente", plazo=4, depende_de=["previa"]),
    ]
    assert inicios_de(resolver_edf(tareas, [], DIA)) == {"previa": 0, "urgente": 2, "otra": 4}


def test_el_fin_de_la_ventana_cuenta_como_limite() -> None:
    tareas = [tarea("libre", 3), tarea("temprana", 3, ventanas=[(0, 4)])]
    assert inicios_de(resolver_edf(tareas, [], DIA)) == {"temprana": 0, "libre": 3}


def test_segunda_pasada_prioriza_las_obligatorias() -> None:
    tareas = [tarea("opcional", 6, plazo=6), tarea("obligatoria", 6, obligatoria=True)]
    plan = resolver_edf(tareas, [], DIA)
    assert inicios_de(plan) == {"obligatoria": 0}
    assert "opcional" in plan.omitidas


def test_obligatorias_que_no_logra_ubicar() -> None:
    tareas = [tarea("a", 6, obligatoria=True), tarea("b", 6, obligatoria=True)]
    plan = resolver_edf(tareas, [], DIA)
    assert plan.estado == "UNKNOWN"
    assert plan.asignaciones == []
    assert "b" in plan.motivo


@pytest.mark.parametrize("semilla", range(200))
def test_todo_plan_es_valido(semilla: int) -> None:
    tareas, eventos = instancia_aleatoria(semilla)
    plan = resolver_edf(tareas, eventos, DIA)
    if plan.estado != "FEASIBLE":
        assert plan.asignaciones == [] and plan.motivo
        return
    assert errores_del_plan(inicios_de(plan), tareas, eventos, 10) == []
    assert plan.costo == costo_plan(tareas, eventos, inicios_de(plan), DIA)
