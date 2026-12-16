"""Monte Carlo de varios días."""

from datetime import date, timedelta

import numpy as np
import pytest

from planificador import reparto_semanal as rs
from planificador import riesgo_semana as mc
from planificador.almacen import Almacen, Pendiente, PlanGuardado
from planificador.modelos import Asignacion, Dia, Plan

LUNES = date(2026, 12, 14)
MARTES = LUNES + timedelta(days=1)


def plan(fecha: date, *tareas: tuple[str, int, int], factor: float = 1.0, sigma: float = 0.0,
         eventos: list[dict] | None = None) -> PlanGuardado:
    """Un plan con tareas (id, inicio, duración), sin ruido salvo que se pida."""
    datos = {
        "fecha": fecha.isoformat(),
        "eventos": eventos or [],
        "tareas": [{"id": i, "nombre": i, "duracion": d, "prioridad": 3} for i, _, d in tareas],
        "configuracion": {"sigma_duracion": sigma, "max_franjas_seguidas": None},
    }
    return PlanGuardado(
        datos=datos, dia=Dia.model_validate(datos),
        plan=Plan(estado="FEASIBLE", asignaciones=[
            Asignacion(id_tarea=i, inicio=s, fin=s + d) for i, s, d in tareas
        ]),
        riesgo={}, solver="edf", segundos=0, factores={"general": factor},
    )


def dias(planes: dict[date, PlanGuardado], fecha: date, id_: str) -> set[int]:
    return set(mc.dias_hasta_terminar(planes, 200)[fecha, id_].tolist())


def test_lo_que_cabe_termina_el_mismo_dia() -> None:
    assert dias({LUNES: plan(LUNES, ("a", 0, 4))}, LUNES, "a") == {0}


def test_justo_al_final_del_dia_es_el_mismo_dia() -> None:
    assert dias({LUNES: plan(LUNES, ("a", 28, 4))}, LUNES, "a") == {0}


def test_lo_que_se_pasa_termina_al_dia_siguiente() -> None:
    assert dias({LUNES: plan(LUNES, ("a", 28, 4), factor=2)}, LUNES, "a") == {1}


@pytest.mark.parametrize(("inicio_lunes", "esperado"), [(10, {0}), (28, {1})])
def test_un_atraso_del_lunes_empuja_lo_del_martes(inicio_lunes: int, esperado: set[int]) -> None:
    # En el martes, "b" cabe justo al final del día... salvo que herede trabajo del lunes.
    planes = {
        LUNES: plan(LUNES, ("a", inicio_lunes, 4), factor=4),
        MARTES: plan(MARTES, ("c", 0, 24), ("b", 24, 8)),
    }
    assert dias(planes, MARTES, "b") == esperado


def test_un_dia_sin_plan_en_medio_absorbe_el_atraso() -> None:
    miercoles = LUNES + timedelta(days=2)
    planes = {
        LUNES: plan(LUNES, ("a", 28, 4), factor=4),
        miercoles: plan(miercoles, ("b", 24, 8)),
    }
    assert dias(planes, miercoles, "b") == {0}


def test_los_eventos_interrumpen() -> None:
    evento = [{"id": "e", "nombre": "e", "inicio": 28, "fin": 32}]
    assert dias({LUNES: plan(LUNES, ("a", 26, 4), eventos=evento)}, LUNES, "a") == {1}


def test_con_ruido_la_probabilidad_queda_entre_cero_y_uno() -> None:
    terminos = mc.dias_hasta_terminar({LUNES: plan(LUNES, ("a", 28, 4), sigma=0.3)}, 4000)
    p = mc.probabilidad_de_terminar(terminos, {LUNES: ["a"]}, LUNES)
    assert 0.4 < p < 0.6


def test_misma_semilla_mismo_resultado() -> None:
    planes = {LUNES: plan(LUNES, ("a", 20, 6), sigma=0.3)}
    x, y = mc.dias_hasta_terminar(planes, 500), mc.dias_hasta_terminar(planes, 500)
    assert np.array_equal(x[LUNES, "a"], y[LUNES, "a"])


def test_la_probabilidad_exige_todos_los_bloques() -> None:
    terminos = {(LUNES, "a"): np.array([0, 0, 1, 0]), (MARTES, "b"): np.array([0, 1, 0, 0])}
    assert mc.probabilidad_de_terminar(terminos, {LUNES: ["a"], MARTES: ["b"]}, MARTES) == 0.75


def test_un_bloque_partido_cuenta_con_sus_partes() -> None:
    terminos = {(LUNES, "a~parte1"): np.array([0, 0]), (LUNES, "a~parte2"): np.array([0, 1])}
    assert mc.probabilidad_de_terminar(terminos, {LUNES: ["a"]}, LUNES) == 0.5


def test_un_bloque_sin_plan_es_probabilidad_cero() -> None:
    assert mc.probabilidad_de_terminar({}, {LUNES: ["a"]}, LUNES) == 0.0


def test_sin_planes() -> None:
    assert mc.dias_hasta_terminar({}) == {}


# --- En la propuesta ---------------------------------------------------------


def test_la_propuesta_trae_la_probabilidad_de_lo_que_tiene_fecha_limite() -> None:
    a = Almacen()
    a.guardar_pendiente(Pendiente(nombre="Informe", duracion=8, plazo=date(2026, 12, 19)))
    a.guardar_pendiente(Pendiente(nombre="Sin fecha", duracion=2))
    p = rs.proponer(a, date(2026, 12, 13), solver="edf", horizonte=7)
    assert p.probabilidades.keys() == {"Informe"}
    assert 0 < p.probabilidades["Informe"] <= 1


def test_mas_alla_del_detalle_no_se_inventa_una_probabilidad() -> None:
    a = Almacen()
    previa = a.guardar_pendiente(Pendiente(nombre="Antes", duracion=2))
    a.guardar_pendiente(Pendiente(nombre="Después", duracion=2, plazo=date(2026, 12, 25), depende_de=[previa.id]))
    p = rs.proponer(a, date(2026, 12, 13), solver="edf", horizonte=10, detalle=1)
    assert "Después" not in p.probabilidades
