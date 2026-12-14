"""Generador de instancias de los experimentos."""

import pytest

from planificador.generador_instancias import (
    CARGA_LIBRE,
    DURACION_MAXIMA,
    generar_candidata,
    generar_instancias,
    motivo_infactible,
)
from planificador.solver_cpsat import resolver_cpsat
from planificador.validacion import detectar_ciclo, revisar_referencias
from utilidades import evento, tarea


def test_la_misma_semilla_da_la_misma_instancia() -> None:
    assert generar_candidata(3, 10, "justo") == generar_candidata(3, 10, "justo")
    assert generar_candidata(3, 10, "justo") != generar_candidata(4, 10, "justo")


@pytest.mark.parametrize("semilla", range(20))
@pytest.mark.parametrize("num_tareas", [5, 15, 20])
def test_instancias_bien_formadas(semilla: int, num_tareas: int) -> None:
    for carga in ("justo", "sobrecargado", CARGA_LIBRE):
        i = generar_candidata(semilla, num_tareas, carga)
        assert i.num_tareas == num_tareas
        assert revisar_referencias(i.tareas, i.eventos) == []
        assert detectar_ciclo(i.tareas) is None
        assert all(1 <= t.duracion <= DURACION_MAXIMA for t in i.tareas)
        assert all(e.fin <= i.configuracion.num_franjas for e in i.eventos)
        assert set(i.factores_aprendidos()) == set(i.factores_reales)


def test_la_carga_ordena_la_ocupacion() -> None:
    holgado, justo, sobrecargado = (
        generar_candidata(1, 10, carga).ocupacion
        for carga in ("holgado", "justo", "sobrecargado")
    )
    assert holgado < justo < 1 < sobrecargado


def test_con_muchas_tareas_cada_una_dura_al_menos_una_franja() -> None:
    for semilla in range(30):
        i = generar_candidata(semilla, 20, "justo")
        assert i.ocupacion >= 0.9


@pytest.mark.parametrize(
    "num_tareas, carga", [(0, "justo"), (5, "enorme"), (40, "holgado")]
)
def test_parametros_invalidos(num_tareas: int, carga: str) -> None:
    with pytest.raises(ValueError):
        generar_candidata(0, num_tareas, carga)


def test_motivo_de_infactibilidad() -> None:
    conf = generar_candidata(0, 5, "justo").configuracion.model_copy(update={"num_franjas": 6})
    larga = [tarea("a", 7, obligatoria=True)]
    assert motivo_infactible(larga, [], conf) == "validacion"
    juntas = [tarea("a", 4, obligatoria=True), tarea("b", 4, obligatoria=True)]
    assert motivo_infactible(juntas, [], conf) == "flujo"
    # Hay 6 franjas libres para 6, pero en dos huecos de 3 solo entra una de 2 en cada uno.
    partidas = [tarea(i, 2, obligatoria=True) for i in "abc"]
    dia_partido = conf.model_copy(update={"num_franjas": 7})
    assert motivo_infactible(partidas, [evento("c", 3, 4)], dia_partido) == "cpsat"
    assert motivo_infactible([tarea("a", 3, obligatoria=True)], [], conf) is None


def test_las_aceptadas_tienen_plan_con_ambas_duraciones() -> None:
    aceptadas, rechazadas = generar_instancias(5, 4, "justo", proporcion_obligatorias=0.7)
    assert len(aceptadas) == 4
    assert rechazadas  # con tantas obligatorias alguna no cabe
    for i in aceptadas:
        for tareas in (i.tareas, i.tareas_corregidas()):
            assert resolver_cpsat(tareas, i.eventos, i.configuracion).estado != "INFEASIBLE"
    for r in rechazadas:
        tareas = r.instancia.tareas_corregidas() if r.corregida else r.instancia.tareas
        plan = resolver_cpsat(tareas, r.instancia.eventos, r.instancia.configuracion)
        assert plan.estado == "INFEASIBLE"
