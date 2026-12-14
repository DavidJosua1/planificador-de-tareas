"""Tests de la función de costo."""

import pytest

from planificador.modelos import Configuracion, ParametrosEnergia
from planificador.objetivo import (
    contar_franjas_sin_descanso,
    contar_pares_pesados,
    costo_descanso,
    costo_inicio,
    costo_omision,
    costo_plan,
    duracion_pesimista,
    falta_de_margen,
    franjas_de_trabajo,
    urgencia,
)
from utilidades import evento, tarea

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
    # (0.3 * 4/5 + 0.2 * 1) * 5/10 + 3.0 * (0.4 de déficit / 0.9 requerido) = 1.55
    assert costo_inicio(t, 5, [0.5] * 11, DIA) == 155


def test_duracion_pesimista_es_el_percentil_90() -> None:
    conf = Configuracion()
    # 4 · 1.25 · exp(1.2816 · 0.3) = 7.34 franjas
    assert duracion_pesimista(tarea("a", 4), conf) == pytest.approx(7.344, abs=1e-3)
    corregida = tarea("a", 4, duracion_corregida=True)  # ya incluye su factor
    assert duracion_pesimista(corregida, conf) == pytest.approx(7.344 / 1.25, abs=1e-3)


@pytest.mark.parametrize(("inicio", "esperada"), [(0, 0), (2, 0), (6, 3.344 / 7.344), (10, 1)])
def test_falta_de_margen(inicio: int, esperada: float) -> None:
    t = tarea("a", 4, plazo=10)
    assert falta_de_margen(t, inicio, Configuracion()) == pytest.approx(esperada, abs=1e-3)
    assert falta_de_margen(tarea("b", 4), inicio, Configuracion()) == 0


def test_sin_varianza_ni_sesgo_solo_penaliza_llegar_tarde() -> None:
    conf = Configuracion(sigma_duracion=0, factor_sesgo_inicial=1)
    t = tarea("a", 4, plazo=10)
    assert falta_de_margen(t, 6, conf) == 0
    assert falta_de_margen(t, 7, conf) == pytest.approx(0.25)


def test_omitir_una_tarea_de_hoy_tambien_paga_el_margen() -> None:
    conf = Configuracion()
    assert costo_omision(tarea("a", plazo=0), conf) == costo_omision(tarea("b"), conf) + 300
    assert costo_omision(tarea("c", plazo=200), conf) == costo_omision(tarea("b"), conf)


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
        + 3000  # omitir "c": 50 * prioridad 3 / 5
    )
    assert costo_plan(tareas, [], {"a": 0, "b": 2}, DIA) == esperado


@pytest.mark.parametrize(
    ("trabajo", "minimo_descanso", "exceso"),
    [
        (set(), 1, 0),
        ({0, 1, 2, 3}, 1, 0),
        ({0, 1, 2, 3, 4, 5}, 1, 2),
        ({0, 1, 2, 4, 5, 6}, 1, 0),  # una franja libre corta la racha
        ({0, 1, 2, 4, 5, 6}, 2, 3),  # con descanso de 2, no la corta
        ({0, 1, 2, 5, 6, 7}, 2, 0),
        ({3, 4, 5, 6}, 3, 0),  # lo anterior al día no cuenta
    ],
)
def test_franjas_sin_descanso(trabajo: set[int], minimo_descanso: int, exceso: int) -> None:
    conf = Configuracion(max_franjas_sin_descanso=4, franjas_descanso=minimo_descanso)
    assert contar_franjas_sin_descanso(trabajo, conf) == exceso


@pytest.mark.parametrize(
    ("franjas_seguidas", "costo"),
    [
        (4, 0),  # 2 h: gratis
        (5, 20),  # pasadas las 2 h, leve
        (6, 40),  # 3 h: todavía leve
        (7, 3 * 20 + 100),  # pasadas las 3 h, se suma la fuerte
        (8, 4 * 20 + 2 * 100),
    ],
)
def test_el_descanso_es_escalonado(franjas_seguidas: int, costo: int) -> None:
    assert costo_descanso(set(range(franjas_seguidas)), Configuracion()) == costo


def test_el_almuerzo_no_es_trabajo_y_las_clases_si() -> None:
    tareas = [tarea("comer", categoria="comida"), tarea("leer")]
    trabajo = franjas_de_trabajo(tareas, [evento("clase", 0, 2)], {"comer": 2, "leer": 4}, DIA)
    assert trabajo == {0, 1, 4, 5}
