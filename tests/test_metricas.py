"""Métricas de calidad del plan."""

import pytest

from planificador.energia import curva_energia
from planificador.metricas import calcular_metricas
from planificador.modelos import Asignacion, Configuracion, Plan, cargar_dia
from planificador.solver_cpsat import resolver_cpsat
from utilidades import evento, tarea


def _plan(tareas, inicios: dict[str, int]) -> Plan:
    por_id = {t.id: t for t in tareas}
    return Plan(
        estado="FEASIBLE",
        asignaciones=[
            Asignacion(id_tarea=i, inicio=s, fin=s + por_id[i].duracion)
            for i, s in inicios.items()
        ],
    )


@pytest.mark.parametrize("nombre", ["dia_universitario", "dia_con_holgura"])
def test_los_dias_de_ejemplo_son_factibles(nombre: str) -> None:
    dia = cargar_dia(f"datos/ejemplos/{nombre}.json")
    plan = resolver_cpsat(dia.tareas, dia.eventos, dia.configuracion)
    metricas = calcular_metricas(plan, dia.tareas, dia.eventos, dia.configuracion)
    assert metricas.factible, metricas.incumplimientos
    assert metricas.retraso_ponderado == 0
    assert 0 <= metricas.ajuste_energia <= 1


def test_la_energia_mejora_el_ajuste_en_el_dia_con_holgura() -> None:
    dia = cargar_dia("datos/ejemplos/dia_con_holgura.json")
    ajustes = []
    for w_energia in (0.0, dia.configuracion.w_energia):
        conf = dia.configuracion.model_copy(update={"w_energia": w_energia})
        plan = resolver_cpsat(dia.tareas, dia.eventos, conf)
        ajustes.append(calcular_metricas(plan, dia.tareas, dia.eventos, conf).ajuste_energia)
    assert ajustes[1] > ajustes[0] + 0.03


@pytest.mark.parametrize(
    ("tareas", "inicios", "esperado"),
    [
        ([tarea("a"), tarea("b")], {"a": 0, "b": 1}, "se solapan"),
        ([tarea("a")], {"a": 9}, "se solapan"),  # con el evento [10, 12)
        ([tarea("a", plazo=3, plazo_duro=True)], {"a": 2}, "plazo duro"),
        ([tarea("a", ventanas=[(4, 8)])], {"a": 0}, "ventanas"),
        ([tarea("a"), tarea("b", depende_de=["a"])], {"b": 0, "a": 2}, "dependencia"),
        ([tarea("a", obligatoria=True)], {}, "obligatoria"),
        ([tarea("a")], {"a": 31}, "fuera del día"),
    ],
)
def test_detecta_cada_incumplimiento(tareas, inicios, esperado: str) -> None:
    metricas = calcular_metricas(_plan(tareas, inicios), tareas, [evento("e", 10, 12)])
    assert not metricas.factible
    assert any(esperado in e for e in metricas.incumplimientos), metricas.incumplimientos


def test_un_plan_infactible_no_cuenta_como_factible() -> None:
    plan = Plan(estado="INFEASIBLE", motivo="no caben")
    metricas = calcular_metricas(plan, [tarea("a")], [])
    assert metricas.incumplimientos == ["no caben"]
    assert metricas.omitidas == 1


def test_retraso_ponderado_por_prioridad() -> None:
    tareas = [
        tarea("a", prioridad=5, plazo=3),  # termina en 4: 1 franja tarde
        tarea("b", prioridad=2, plazo=5),  # termina en 8: 3 franjas tarde
        tarea("c", prioridad=4, plazo=20),
        tarea("d"),
    ]
    plan = _plan(tareas, {"a": 2, "b": 6, "c": 10, "d": 14})
    assert calcular_metricas(plan, tareas, []).retraso_ponderado == 5 * 1 + 2 * 3


def test_ajuste_de_energia() -> None:
    conf = Configuracion()
    curva = curva_energia(conf)
    pesada = [tarea("a", 2, energia="alta")]
    metricas = calcular_metricas(_plan(pesada, {"a": 20}), pesada, [], conf)
    assert metricas.ajuste_energia == pytest.approx((curva[20] + curva[21]) / 1.8)
    liviana = [tarea("b", 2, energia="baja")]
    assert calcular_metricas(_plan(liviana, {"b": 8}), liviana, [], conf).ajuste_energia == 1


def test_racha_maxima_cuenta_eventos_y_corta_con_descanso() -> None:
    tareas = [tarea("a", 3), tarea("b", 2), tarea("almuerzo", 2, categoria="comida")]
    plan = _plan(tareas, {"a": 2, "almuerzo": 5, "b": 7})
    # Evento [0, 2) más "a" suman 5; el almuerzo corta y "b" son 2.
    assert calcular_metricas(plan, tareas, [evento("e", 0, 2)]).racha_maxima == 5


def test_pares_pesados() -> None:
    tareas = [tarea(i, 2, energia="alta") for i in "abc"]
    plan = _plan(tareas, {"a": 0, "b": 2, "c": 6})
    assert calcular_metricas(plan, tareas, []).pares_pesados == 1


def test_plan_vacio() -> None:
    metricas = calcular_metricas(Plan(estado="OPTIMAL"), [], [])
    assert metricas.factible
    assert (metricas.ajuste_energia, metricas.racha_maxima) == (1.0, 0)
