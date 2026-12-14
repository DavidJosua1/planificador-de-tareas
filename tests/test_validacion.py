"""Tests de detección de ciclos, orden, ruta crítica y poda de dominios."""

import itertools
import random

import pytest

from planificador.modelos import Configuracion, EventoFijo, Tarea
from planificador.validacion import (
    ErrorDependencias,
    analizar,
    calcular_ruta_critica,
    detectar_ciclo,
    obligatorias_efectivas,
    orden_topologico,
    podar_dominios,
)


def tarea(id: str, duracion: int = 2, **campos) -> Tarea:
    return Tarea(id=id, nombre=id.upper(), duracion=duracion, prioridad=3, **campos)


def evento(id: str, inicio: int, fin: int) -> EventoFijo:
    return EventoFijo(id=id, nombre=id, inicio=inicio, fin=fin)


DIA = Configuracion(num_franjas=10)


# --- Ciclos y orden ---------------------------------------------------------


def test_sin_ciclo_en_un_rombo() -> None:
    tareas = [
        tarea("d", depende_de=["b", "c"]),
        tarea("b", depende_de=["a"]),
        tarea("c", depende_de=["a"]),
        tarea("a"),
    ]
    assert detectar_ciclo(tareas) is None
    orden = orden_topologico(tareas)
    assert orden[0] == "a" and orden[-1] == "d"


def test_autociclo() -> None:
    assert detectar_ciclo([tarea("a", depende_de=["a"])]) == ["a", "a"]


def test_ciclo_devuelto_en_orden_de_dependencia() -> None:
    tareas = [
        tarea("previa"),
        tarea("a", depende_de=["previa", "c"]),
        tarea("b", depende_de=["a"]),
        tarea("c", depende_de=["b"]),
    ]
    ciclo = detectar_ciclo(tareas)
    assert ciclo is not None and ciclo[0] == ciclo[-1]
    assert set(ciclo) == {"a", "b", "c"} and len(ciclo) == 4
    por_id = {t.id: t for t in tareas}
    for antes, despues in itertools.pairwise(ciclo):
        assert antes in por_id[despues].depende_de
    with pytest.raises(ErrorDependencias):
        orden_topologico(tareas)


def test_cadena_larga_no_desborda_la_recursion() -> None:
    cadena = [tarea("t0")] + [tarea(f"t{i}", depende_de=[f"t{i - 1}"]) for i in range(1, 5000)]
    assert detectar_ciclo(cadena) is None


# --- Ruta crítica -----------------------------------------------------------


def test_ruta_critica() -> None:
    tareas = [
        tarea("a", 2),
        tarea("b", 5, depende_de=["a"]),
        tarea("c", 1, depende_de=["a"]),
        tarea("d", 3, depende_de=["b", "c"]),
    ]
    ruta = calcular_ruta_critica(tareas)
    assert ruta.inicio_mas_temprano == {"a": 0, "b": 2, "c": 2, "d": 7}
    assert ruta.camino == ["a", "b", "d"]
    assert ruta.longitud == 10


def test_ruta_critica_sin_tareas() -> None:
    assert calcular_ruta_critica([]).longitud == 0


def test_obligatoriedad_se_propaga_hacia_atras() -> None:
    tareas = [
        tarea("a"),
        tarea("b", depende_de=["a"]),
        tarea("c", depende_de=["b"], obligatoria=True),
        tarea("d", depende_de=["a"]),
    ]
    assert obligatorias_efectivas(tareas) == {"a", "b", "c"}


# --- Poda -------------------------------------------------------------------


def test_poda_por_duracion_del_dia() -> None:
    dominios, sin_hueco = podar_dominios([tarea("a", 4), tarea("b", 11)], [], DIA)
    assert dominios["a"] == list(range(7))
    assert dominios["b"] == []
    assert "solo tiene 10" in sin_hueco["b"]


def test_poda_por_ventanas() -> None:
    dominios, _ = podar_dominios([tarea("a", ventanas=[(1, 4), (8, 20)])], [], DIA)
    assert dominios["a"] == [1, 2, 8]


def test_poda_por_eventos_fijos() -> None:
    dominios, _ = podar_dominios([tarea("a")], [evento("clase", 3, 6)], DIA)
    assert dominios["a"] == [0, 1, 6, 7, 8]


def test_poda_por_plazo_duro_pero_no_blando() -> None:
    tareas = [tarea("dura", plazo=5, plazo_duro=True), tarea("blanda", plazo=5)]
    dominios, _ = podar_dominios(tareas, [], DIA)
    assert dominios["dura"] == [0, 1, 2, 3]
    assert dominios["blanda"] == list(range(9))


def test_poda_por_dependencias_en_ambos_sentidos() -> None:
    tareas = [tarea("a", 3), tarea("b", 4, depende_de=["a"], obligatoria=True)]
    dominios, _ = podar_dominios(tareas, [], DIA)
    assert dominios["a"] == [0, 1, 2, 3]
    assert dominios["b"] == [3, 4, 5, 6]


def test_sucesora_opcional_no_limita_a_su_dependencia() -> None:
    tareas = [tarea("a", 3), tarea("b", 4, depende_de=["a"])]
    dominios, _ = podar_dominios(tareas, [], DIA)
    assert dominios["a"] == list(range(8))


@pytest.mark.parametrize(
    ("campos", "fragmento"),
    [
        ({"ventanas": [(0, 1)]}, "ventanas"),
        ({"ventanas": [(3, 6)]}, "eventos fijos"),
        ({"plazo": 1, "plazo_duro": True}, "plazo"),
    ],
)
def test_motivo_de_exclusion(campos: dict, fragmento: str) -> None:
    _, sin_hueco = podar_dominios([tarea("a", **campos)], [evento("clase", 3, 6)], DIA)
    assert fragmento in sin_hueco["a"]


def test_dependencia_imposible_arrastra_a_la_sucesora() -> None:
    tareas = [tarea("a", 11), tarea("b", depende_de=["a"])]
    _, sin_hueco = podar_dominios(tareas, [], DIA)
    assert "depende de 'a'" in sin_hueco["b"]


def test_sin_tiempo_despues_de_las_dependencias() -> None:
    tareas = [tarea("a", 6), tarea("b", 5, depende_de=["a"])]
    _, sin_hueco = podar_dominios(tareas, [], DIA)
    assert "después de sus dependencias" in sin_hueco["b"]


def _planes_validos(tareas, eventos, num_franjas):
    """Fuerza bruta: todos los planes válidos (None significa tarea omitida)."""
    opciones = [[None, *range(num_franjas - t.duracion + 1)] for t in tareas]
    for combinacion in itertools.product(*opciones):
        plan = {t.id: s for t, s in zip(tareas, combinacion) if s is not None}
        por_id = {t.id: t for t in tareas}
        ocupado = [f for e in eventos for f in range(e.inicio, e.fin)]
        ocupado += [f for i, s in plan.items() for f in range(s, s + por_id[i].duracion)]
        if len(ocupado) != len(set(ocupado)):
            continue
        if all(_cumple(t, plan, por_id) for t in tareas):
            yield plan


def _cumple(t: Tarea, plan: dict[str, int], por_id: dict[str, Tarea]) -> bool:
    if t.id not in plan:
        return not t.obligatoria
    inicio, fin = plan[t.id], plan[t.id] + t.duracion
    if t.ventanas and not any(a <= inicio and fin <= b for a, b in t.ventanas):
        return False
    if t.plazo_duro and t.plazo is not None and fin > t.plazo:
        return False
    return all(d in plan and plan[d] + por_id[d].duracion <= inicio for d in t.depende_de)


@pytest.mark.parametrize("semilla", range(150))
def test_la_poda_no_descarta_inicios_validos(semilla: int) -> None:
    azar = random.Random(semilla)
    tareas = [
        tarea(
            f"t{i}",
            azar.randint(1, 3),
            depende_de=[f"t{j}" for j in range(i) if azar.random() < 0.3],
            obligatoria=azar.random() < 0.4,
            plazo=azar.randint(2, 10),
            plazo_duro=azar.random() < 0.4,
            ventanas=[(azar.randint(0, 3), azar.randint(6, 10))] if azar.random() < 0.3 else None,
        )
        for i in range(4)
    ]
    inicio = azar.randint(0, 8)
    eventos = [evento("clase", inicio, inicio + azar.randint(1, 2))]
    dominios, _ = podar_dominios(tareas, eventos, DIA)
    for plan in _planes_validos(tareas, eventos, DIA.num_franjas):
        for id_tarea, s in plan.items():
            assert s in dominios[id_tarea]


# --- Análisis completo ------------------------------------------------------


def test_analizar_dia_valido() -> None:
    tareas = [tarea("a"), tarea("b", depende_de=["a"], obligatoria=True)]
    resultado = analizar(tareas, [evento("clase", 4, 6)], DIA)
    assert resultado.es_valido
    assert resultado.orden == ["a", "b"]
    assert resultado.obligatorias == {"a", "b"}


def test_analizar_informa_el_ciclo() -> None:
    resultado = analizar([tarea("a", depende_de=["b"]), tarea("b", depende_de=["a"])], [], DIA)
    assert not resultado.es_valido
    assert resultado.ciclo == ["a", "b", "a"]


def test_analizar_referencias_invalidas() -> None:
    tareas = [tarea("a"), tarea("a"), tarea("b", depende_de=["x"])]
    eventos = [evento("larga", 0, 9), evento("c1", 1, 2), evento("c2", 3, 4)]
    errores = analizar(tareas, eventos, DIA).errores
    assert any("repetido" in e for e in errores)
    assert any("'x'" in e for e in errores)
    assert sum("se solapan" in e for e in errores) == 2


def test_eventos_contiguos_no_se_solapan() -> None:
    assert analizar([], [evento("c1", 0, 2), evento("c2", 2, 4)], DIA).es_valido


def test_solo_las_obligatorias_sin_hueco_invalidan_el_dia() -> None:
    assert analizar([tarea("a", 11)], [], DIA).es_valido
    assert not analizar([tarea("a", 11, obligatoria=True)], [], DIA).es_valido
