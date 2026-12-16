"""Nivel macro: bloques, reparto con CP-SAT y First Fit Decreasing."""

import random
from datetime import date, timedelta

import pytest

from planificador.algoritmos_curso.first_fit import resolver_first_fit
from planificador.macro import DiaMacro, Reparto, TareaMacro, partir, resolver_macro

INICIO = date(2026, 12, 21)
SOLVERS = [resolver_macro, resolver_first_fit]


def dia(n: int) -> date:
    return INICIO + timedelta(days=n)


def dias(*capacidades: int) -> list[DiaMacro]:
    return [DiaMacro(dia(i), c) for i, c in enumerate(capacidades)]


def t(id_: str, *bloques: int, **campos) -> TareaMacro:
    return TareaMacro(id_, id_.upper(), bloques, **campos)


# --- Partir ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("duracion", "esperado"),
    [(1, (1,)), (6, (6,)), (7, (4, 3)), (12, (6, 6)), (16, (6, 5, 5)), (20, (5, 5, 5, 5))],
)
def test_partir(duracion: int, esperado: tuple[int, ...]) -> None:
    assert partir(duracion, 6) == esperado


@pytest.mark.parametrize("duracion", range(1, 200))
def test_partir_suma_lo_mismo_y_respeta_el_maximo(duracion: int) -> None:
    bloques = partir(duracion, 6)
    assert sum(bloques) == duracion and max(bloques) <= 6 and max(bloques) - min(bloques) <= 1


@pytest.mark.parametrize(("duracion", "maximo"), [(0, 6), (5, 0)])
def test_partir_rechaza_valores_vacios(duracion: int, maximo: int) -> None:
    with pytest.raises(ValueError):
        partir(duracion, maximo)


# --- Lo que cumplen los dos --------------------------------------------------


def instancia(semilla: int) -> tuple[list[TareaMacro], list[DiaMacro]]:
    azar = random.Random(semilla)
    calendario = dias(*(azar.randint(4, 14) for _ in range(7)))
    tareas = []
    for i in range(12):
        previas = tuple(f"t{j}" for j in range(i) if azar.random() < 0.1)
        tareas.append(t(
            f"t{i}", *partir(azar.randint(2, 16), 6),
            prioridad=azar.randint(1, 5),
            plazo=dia(azar.randint(1, 6)) if azar.random() < 0.6 else None,
            plazo_duro=azar.random() < 0.7,
            depende_de=previas,
        ))
    return tareas, calendario


def comprobar(reparto: Reparto, tareas: list[TareaMacro], calendario: list[DiaMacro]) -> None:
    assert reparto.dias.keys() | reparto.fuera.keys() == {x.id for x in tareas}
    assert not reparto.dias.keys() & reparto.fuera.keys()
    assert all(reparto.fuera.values())
    carga = {d.fecha: 0 for d in calendario}
    for x in tareas:
        if x.id not in reparto.dias:
            continue
        fechas = reparto.dias[x.id]
        assert len(fechas) == len(x.bloques)
        assert list(fechas) == sorted(fechas)
        if x.plazo is not None and x.plazo_duro:
            assert fechas[-1] <= x.plazo
        for previa in x.depende_de:
            assert fechas[0] > reparto.dias[previa][-1]
        for fecha, bloque in zip(fechas, x.bloques):
            carga[fecha] += bloque
    for d in calendario:
        assert carga[d.fecha] <= d.capacidad


@pytest.mark.parametrize("resolver", SOLVERS)
@pytest.mark.parametrize("semilla", range(25))
def test_todo_reparto_es_valido(resolver, semilla: int) -> None:
    tareas, calendario = instancia(semilla)
    comprobar(resolver(tareas, calendario), tareas, calendario)


@pytest.mark.parametrize("semilla", range(15))
def test_cpsat_nunca_incluye_menos_prioridad_que_ffd(semilla: int) -> None:
    tareas, calendario = instancia(semilla)
    macro = resolver_macro(tareas, calendario)
    if macro.estado != "OPTIMAL":
        pytest.skip("sin prueba de optimalidad no hay garantía")
    valor = {x.id: x.prioridad for x in tareas}
    ffd = resolver_first_fit(tareas, calendario)
    assert sum(valor[i] for i in macro.dias) >= sum(valor[i] for i in ffd.dias)


@pytest.mark.parametrize("resolver", SOLVERS)
def test_una_tarea_de_8_horas_entra_en_bloques_de_3_o_menos(resolver) -> None:
    tarea = t("tesis", *partir(16, 6))
    reparto = resolver([tarea], dias(6, 6, 6))
    assert len(reparto.dias["tesis"]) == 3 and sum(tarea.bloques) == 16


@pytest.mark.parametrize("resolver", SOLVERS)
def test_la_dependiente_va_en_un_dia_posterior(resolver) -> None:
    reparto = resolver([t("b", 2, depende_de=("a",)), t("a", 2)], dias(12, 12))
    assert reparto.dias == {"a": (dia(0),), "b": (dia(1),)}


@pytest.mark.parametrize("resolver", SOLVERS)
def test_una_tarea_entra_entera_o_no_entra(resolver) -> None:
    reparto = resolver([t("a", 6, 6, 6)], dias(6, 6))
    assert reparto.dias == {} and "necesita 9 h y solo hay 6 h libres" in reparto.fuera["a"]


@pytest.mark.parametrize("resolver", SOLVERS)
def test_motivo_plazo_anterior_al_horizonte(resolver) -> None:
    reparto = resolver([t("a", 2, plazo=dia(-1))], dias(6))
    assert "vence el 20/12" in reparto.fuera["a"]


@pytest.mark.parametrize("resolver", SOLVERS)
def test_motivo_bloque_mayor_que_cualquier_dia(resolver) -> None:
    reparto = resolver([t("a", 6)], dias(4, 4, 4))
    assert "ningún día disponible tiene tanto tiempo libre" in reparto.fuera["a"]


@pytest.mark.parametrize("resolver", SOLVERS)
def test_motivo_dependencia_fuera(resolver) -> None:
    reparto = resolver([t("a", 6), t("b", 2, depende_de=("a",))], dias(4, 4))
    assert reparto.fuera["b"] == "depende de «A», que no cupo"


@pytest.mark.parametrize("resolver", SOLVERS)
def test_un_par_prohibido_no_se_usa(resolver) -> None:
    reparto = resolver([t("a", 2)], dias(6, 6), prohibidos={("a", dia(0))})
    assert reparto.dias["a"] == (dia(1),)


@pytest.mark.parametrize("resolver", SOLVERS)
def test_sin_tareas(resolver) -> None:
    assert resolver([], dias(6)).dias == {}


@pytest.mark.parametrize("resolver", SOLVERS)
def test_sin_dias(resolver) -> None:
    assert resolver([t("a", 2)], []).fuera.keys() == {"a"}


# --- Lo propio de CP-SAT -----------------------------------------------------


def test_reparte_la_carga() -> None:
    tareas = [t(f"t{i}", 4) for i in range(3)]
    reparto = resolver_macro(tareas, dias(12, 12, 12))
    assert sorted(f[0] for f in reparto.dias.values()) == [dia(0), dia(1), dia(2)]


def test_ffd_llena_el_primer_dia() -> None:
    reparto = resolver_first_fit([t(f"t{i}", 4) for i in range(3)], dias(12, 12, 12))
    assert {f[0] for f in reparto.dias.values()} == {dia(0)}


def test_la_prioridad_decide_que_entra() -> None:
    tareas = [t("larga", 6, prioridad=2), t("importante", 4, prioridad=5)]
    assert resolver_macro(tareas, dias(6)).dias.keys() == {"importante"}
    assert resolver_first_fit(tareas, dias(6)).dias.keys() == {"larga"}


def test_un_plazo_blando_se_puede_pasar_si_no_hay_otro_sitio() -> None:
    reparto = resolver_macro([t("a", 4, plazo=dia(0), plazo_duro=False)], dias(2, 6))
    assert reparto.dias["a"] == (dia(1),)


def test_un_plazo_blando_se_respeta_si_cabe_aunque_descompense() -> None:
    tareas = [t("a", 6, plazo=dia(0), plazo_duro=False), t("b", 6, plazo=dia(0), plazo_duro=False)]
    reparto = resolver_macro(tareas, dias(12, 12))
    assert {f[0] for f in reparto.dias.values()} == {dia(0)}


def test_es_determinista() -> None:
    tareas, calendario = instancia(7)
    assert resolver_macro(tareas, calendario) == resolver_macro(tareas, calendario)


def test_first_fit_con_un_ciclo_no_se_cuelga() -> None:
    reparto = resolver_first_fit([t("a", 2, depende_de=("b",)), t("b", 2, depende_de=("a",))], dias(6))
    assert reparto.fuera.keys() == {"a", "b"}
