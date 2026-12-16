"""Tope obligatorio de trabajo seguido."""

import random

import pytest

from planificador.algoritmos_curso.backtracking import resolver_backtracking
from planificador.algoritmos_curso.branch_and_bound import resolver_branch_and_bound
from planificador.algoritmos_curso.las_vegas import resolver_las_vegas
from planificador.generador_instancias import generar_candidata
from planificador.metricas import revisar_factibilidad
from planificador.modelos import Asignacion, Configuracion, Plan
from planificador.solver_cpsat import resolver_cpsat
from planificador.solver_edf import resolver_edf
from planificador.tope import cabe_sin_tope, pasa_al_agregar, rachas, rompe_el_tope
from planificador.validacion import analizar
from utilidades import errores_del_plan, evento, inicios_de, pasa_el_tope, tarea

DIA = Configuracion(num_franjas=16, limite_tiempo_s=10)


def _cpsat(*args):
    return resolver_cpsat(*args)


def _edf(*args):
    return resolver_edf(*args)


def _backtracking(*args):
    return resolver_backtracking(*args).plan


def _branch_and_bound(*args):
    return resolver_branch_and_bound(*args).plan


def _las_vegas(*args):
    return resolver_las_vegas(*args).plan


SOLVERS = (_cpsat, _edf, _backtracking, _branch_and_bound, _las_vegas)


def test_por_defecto_son_3_horas_con_pausa_de_30_minutos() -> None:
    conf = Configuracion()
    assert (conf.max_franjas_seguidas, conf.franjas_descanso) == (6, 1)


def test_rachas_une_los_huecos_cortos() -> None:
    assert rachas({0, 1, 3, 6}, 1) == [(0, 2), (3, 4), (6, 7)]
    assert rachas({0, 1, 3, 6}, 2) == [(0, 4), (6, 7)]
    assert rachas(set(), 1) == []


@pytest.mark.parametrize("semilla", range(300))
def test_rompe_el_tope_coincide_con_la_referencia(semilla: int) -> None:
    azar = random.Random(semilla)
    libres = list(range(16))
    de_tareas = set(azar.sample(libres, azar.randint(0, 8)))
    clases = set(azar.sample([f for f in libres if f not in de_tareas], azar.randint(0, 6)))
    conf = Configuracion(
        num_franjas=16,
        max_franjas_seguidas=azar.randint(1, 6),
        franjas_descanso=azar.randint(1, 3),
    )
    assert rompe_el_tope(de_tareas, clases, conf) == pasa_el_tope(
        de_tareas, clases, conf.max_franjas_seguidas, conf.franjas_descanso
    )


@pytest.mark.parametrize("semilla", range(300))
def test_la_version_incremental_coincide(semilla: int) -> None:
    """Se agregan tareas al azar mientras el plan respete el tope."""
    azar = random.Random(semilla)
    conf = Configuracion(
        num_franjas=24,
        max_franjas_seguidas=azar.randint(1, 6),
        franjas_descanso=azar.randint(1, 3),
    )
    clases = set(azar.sample(range(24), azar.randint(0, 8)))
    de_tareas: set[int] = set()
    for _ in range(20):
        inicio = azar.randrange(24)
        nuevas = set(range(inicio, inicio + azar.randint(1, 4)))
        if nuevas & (clases | de_tareas):
            continue
        rompe = rompe_el_tope(de_tareas | nuevas, clases, conf)
        fin = max(nuevas) + 1
        assert pasa_al_agregar(clases | de_tareas, inicio, fin, conf) == rompe
        if not rompe:
            de_tareas |= nuevas


@pytest.mark.parametrize("semilla", range(6))
def test_si_sin_tope_caben_todas_cada_omision_lo_dice(semilla: int) -> None:
    """Días de 15 tareas: la explicación no puede quedarse en "no cupo"."""
    sin = Configuracion(max_franjas_seguidas=None, limite_tiempo_s=10)
    dia = generar_candidata(semilla, 15, "justo", configuracion=sin)
    if resolver_cpsat(dia.tareas, dia.eventos, sin).omitidas:
        pytest.skip("tampoco caben todas sin el tope")
    plan = resolver_cpsat(dia.tareas, dia.eventos, sin.model_copy(
        update={"max_franjas_seguidas": 6}
    ))
    assert plan.estado == "OPTIMAL"
    assert all("tope" in motivo for motivo in plan.omitidas.values()), plan.omitidas


@pytest.mark.parametrize("resolver", SOLVERS)
def test_ningun_solver_junta_mas_de_3_horas(resolver) -> None:
    tareas = [tarea("a", 4), tarea("b", 4)]
    plan = resolver(tareas, [], DIA)
    assert len(plan.asignaciones) == 2
    primera, segunda = plan.asignaciones
    assert segunda.inicio - primera.fin >= 1


@pytest.mark.parametrize("resolver", SOLVERS)
def test_el_motivo_dice_que_fue_el_tope(resolver) -> None:
    """Caben las dos en 8 franjas, pero no con la pausa."""
    conf = Configuracion(num_franjas=8)
    plan = resolver([tarea("a", 4, prioridad=5), tarea("b", 4, prioridad=2)], [], conf)
    assert list(plan.omitidas) == ["b"]
    assert "tope de 3 h" in plan.omitidas["b"]
    libre = resolver(
        [tarea("a", 4, prioridad=5), tarea("b", 4, prioridad=2)],
        [],
        conf.model_copy(update={"max_franjas_seguidas": None}),
    )
    assert libre.omitidas == {}


@pytest.mark.parametrize("resolver", SOLVERS)
def test_si_no_cabe_ni_sin_tope_el_motivo_no_lo_culpa(resolver) -> None:
    conf = Configuracion(num_franjas=8)
    plan = resolver([tarea("a", 6, prioridad=5), tarea("b", 4, prioridad=2)], [], conf)
    assert list(plan.omitidas) == ["b"]
    assert plan.omitidas["b"] == "no cupo junto con las demás tareas elegidas"


def test_motivo_de_una_tarea_mas_larga_que_el_tope() -> None:
    plan = resolver_cpsat([tarea("a", 7)], [], DIA)
    assert plan.omitidas["a"] == (
        "dura más que el tope de 3 h de trabajo seguido; divídela en bloques de máximo 3 h"
    )


@pytest.mark.parametrize("resolver", SOLVERS)
def test_todos_los_solvers_piden_dividir_una_tarea_larga(resolver) -> None:
    plan = resolver([tarea("a", 7), tarea("b", 2)], [], DIA)
    assert plan.omitidas["a"].endswith("divídela en bloques de máximo 3 h")


def test_una_obligatoria_larga_tambien_pide_dividirla() -> None:
    plan = resolver_cpsat([tarea("a", 8, obligatoria=True)], [], DIA)
    assert plan.estado == "INFEASIBLE"
    assert "divídela en bloques de máximo 3 h" in plan.motivo


def test_el_consejo_usa_el_tope_configurado() -> None:
    conf = Configuracion(max_franjas_seguidas=3)
    plan = resolver_cpsat([tarea("a", 4)], [], conf)
    assert plan.omitidas["a"].endswith("divídela en bloques de máximo 1.5 h")


def test_pide_dividir_aunque_tampoco_haya_hueco_entre_eventos() -> None:
    conf = Configuracion(num_franjas=10)
    plan = resolver_cpsat([tarea("a", 8)], [evento("x", 4, 6)], conf)
    assert "divídela" in plan.omitidas["a"]


def test_motivo_cuando_las_clases_no_dejan_sitio() -> None:
    """El único hueco está pegado a 3 h de clase por ambos lados."""
    conf = Configuracion(num_franjas=14)
    plan = resolver_cpsat([tarea("a", 2)], [evento("x", 0, 6), evento("y", 8, 14)], conf)
    assert plan.omitidas["a"] == (
        "junto a los eventos fijos superaría el tope de 3 h de trabajo seguido"
    )


def test_las_clases_solas_pueden_pasar_el_tope() -> None:
    conf = Configuracion(num_franjas=16)
    clases = [evento("larga", 0, 10)]
    plan = resolver_cpsat([tarea("a", 2, obligatoria=True)], clases, conf)
    assert plan.estado == "OPTIMAL"
    assert inicios_de(plan)["a"] >= 11  # no se pega a la clase
    assert revisar_factibilidad(plan, [tarea("a", 2)], clases, conf) == []


def test_las_tareas_de_descanso_son_pausa() -> None:
    conf = Configuracion(num_franjas=9)
    tareas = [
        tarea("a", 4, obligatoria=True),
        tarea("almuerzo", 1, categoria="comida", obligatoria=True),
        tarea("b", 4, obligatoria=True),
    ]
    plan = resolver_cpsat(tareas, [], conf)
    assert plan.estado == "OPTIMAL"
    assert inicios_de(plan)["almuerzo"] == 4


def test_una_pausa_mas_larga_se_respeta() -> None:
    conf = Configuracion(num_franjas=16, franjas_descanso=2)
    primera, segunda = resolver_cpsat([tarea("a", 4), tarea("b", 4)], [], conf).asignaciones
    assert segunda.inicio - primera.fin >= 2


def test_obligatorias_que_solo_el_tope_impide() -> None:
    conf = Configuracion(num_franjas=8)
    tareas = [tarea("a", 4, obligatoria=True), tarea("b", 4, obligatoria=True)]
    plan = resolver_cpsat(tareas, [], conf)
    assert plan.estado == "INFEASIBLE"
    assert "tope de 3 h" in plan.motivo


def test_las_metricas_detectan_el_tope_roto() -> None:
    tareas = [tarea("a", 4), tarea("b", 4)]
    plan = Plan(
        estado="FEASIBLE",
        asignaciones=[
            Asignacion(id_tarea="a", inicio=0, fin=4),
            Asignacion(id_tarea="b", inicio=4, fin=8),
        ],
    )
    assert revisar_factibilidad(plan, tareas, [], DIA) == [
        "se supera el tope de 3 h de trabajo seguido"
    ]


@pytest.mark.parametrize("semilla", range(40))
def test_edf_nunca_rompe_el_tope(semilla: int) -> None:
    azar = random.Random(semilla)
    tareas = [tarea(f"t{i}", azar.randint(1, 4)) for i in range(8)]
    eventos = [evento("c", 8, 8 + azar.randint(1, 7))]
    plan = resolver_edf(tareas, eventos, Configuracion())
    assert errores_del_plan(inicios_de(plan), tareas, eventos, 32) == []


def test_cabe_sin_tope_respeta_solapes_dependencias_y_limite() -> None:
    tareas = [tarea("a", 4), tarea("b", 4, depende_de=["a"])]
    conf = Configuracion(num_franjas=8, max_franjas_seguidas=None)
    dominios = analizar(tareas, [], conf).dominios
    assert cabe_sin_tope(tareas, dominios, 8)
    assert not cabe_sin_tope(tareas, dominios, 7)
    assert not cabe_sin_tope(tareas, dominios, 8, limite_nodos=1)
    assert not cabe_sin_tope(tareas[1:], dominios, 8)  # falta su dependencia
