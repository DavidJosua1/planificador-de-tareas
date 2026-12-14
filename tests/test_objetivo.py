"""Tests de la función de costo."""

from planificador.modelos import Configuracion, ParametrosEnergia
from planificador.objetivo import (
    contar_pares_pesados,
    costo_inicio,
    costo_plan,
    urgencia,
)
from utilidades import tarea

PLANA = ParametrosEnergia(
    base=0.5, amplitud_circadiana=0, amplitud_semicircadiana=0, caida_por_hora=0
)
DIA = Configuracion(num_franjas=11, energia=PLANA)


def test_urgencia_segun_dias_hasta_el_plazo() -> None:
    assert urgencia(tarea("a")) == 0
    assert urgencia(tarea("a", plazo=20)) == 1
    assert urgencia(tarea("a", plazo=4 * 48 + 10)) == 0.2


def test_costo_de_inicio() -> None:
    t = tarea("a", 2, prioridad=4, energia="alta", plazo=10)
    # (1.0*4 + 0.8*1) * 5/10 + 0.6 * (2 franjas * 0.4 de déficit) = 2.88
    assert costo_inicio(t, 5, [0.5] * 11, DIA) == 288


def test_pares_pesados_solo_cuenta_tareas_altas_pegadas() -> None:
    tareas = [
        tarea("a", energia="alta"),
        tarea("b", energia="alta"),
        tarea("c", energia="alta"),
        tarea("d", energia="media"),
    ]
    assert contar_pares_pesados(tareas, {"a": 0, "b": 2, "c": 5, "d": 7}) == 1


def test_costo_del_plan_incluye_omisiones_y_fatiga() -> None:
    tareas = [tarea("a", energia="alta"), tarea("b", energia="alta"), tarea("c")]
    curva = [0.5] * 11
    esperado = (
        costo_inicio(tareas[0], 0, curva, DIA)
        + costo_inicio(tareas[1], 2, curva, DIA)
        + 30  # un par pesado
        + 3000  # omitir "c": 10 * prioridad 3
    )
    assert costo_plan(tareas, {"a": 0, "b": 2}, DIA) == esperado
