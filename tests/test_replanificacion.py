"""Replanificación estable."""

import itertools

import pytest

from planificador.modelos import Asignacion, Configuracion, Plan, cargar_dia
from planificador.replanificacion import replanificar, tareas_movidas
from planificador.solver_cpsat import resolver_cpsat
from utilidades import errores_del_plan, evento, inicios_de, instancia_aleatoria, tarea

DIA = Configuracion(num_franjas=16, limite_tiempo_s=10)


def _plan(tareas, inicios: dict[str, int]) -> Plan:
    por_id = {t.id: t for t in tareas}
    return Plan(
        estado="FEASIBLE",
        asignaciones=[
            Asignacion(id_tarea=i, inicio=s, fin=s + por_id[i].duracion)
            for i, s in inicios.items()
        ],
    )


def test_un_retraso_de_una_franja_mueve_solo_a_quien_choca() -> None:
    tareas = [tarea(i, 2) for i in "abcd"]
    anterior = _plan(tareas, {"a": 0, "b": 2, "c": 6, "d": 9})
    nuevo = replanificar(anterior, tareas, [], 2, DIA, duraciones={"a": 3})
    assert nuevo.estado == "OPTIMAL"
    assert tareas_movidas(anterior, nuevo) == ["b"]
    inicios = inicios_de(nuevo)
    assert inicios["a"] == 0 and inicios["b"] >= 3


def test_si_hay_holgura_no_mueve_nada() -> None:
    tareas = [tarea(i, 2) for i in "abc"]
    anterior = _plan(tareas, {"a": 0, "b": 4, "c": 8})
    nuevo = replanificar(anterior, tareas, [], 2, DIA, duraciones={"a": 3})
    assert tareas_movidas(anterior, nuevo) == []


def test_no_mueve_por_una_mejora_de_costo() -> None:
    """El plan anterior es malo en energía, pero cambiarlo no es replanificar."""
    tareas = [tarea("a", 2, energia="alta"), tarea("b", 2, energia="alta")]
    anterior = _plan(tareas, {"a": 0, "b": 2})
    nuevo = replanificar(anterior, tareas, [], 0, DIA)
    assert tareas_movidas(anterior, nuevo) == []
    assert tareas_movidas(anterior, resolver_cpsat(tareas, [], DIA)) != []


def test_prefiere_mover_antes_que_perder_una_tarea() -> None:
    conf = Configuracion(num_franjas=8, max_franjas_seguidas=None)
    tareas = [tarea("a", 2), tarea("b", 2), tarea("c", 2, prioridad=1)]
    anterior = _plan(tareas, {"a": 0, "b": 2, "c": 6})
    nuevo = replanificar(anterior, tareas, [], 2, conf, duraciones={"a": 4})
    assert nuevo.omitidas == {}
    assert inicios_de(nuevo) == {"a": 0, "b": 4, "c": 6}


def test_una_tarea_que_no_empezo_se_puede_mover() -> None:
    tareas = [tarea("a", 2), tarea("b", 2)]
    anterior = _plan(tareas, {"a": 0, "b": 4})
    nuevo = replanificar(anterior, tareas, [], 1, DIA, sin_empezar={"a"})
    assert tareas_movidas(anterior, nuevo) == ["a"]
    assert inicios_de(nuevo)["a"] >= 1


def test_lo_empezado_queda_aunque_choque_con_una_clase() -> None:
    tareas = [tarea("a", 2, obligatoria=True, plazo=4, plazo_duro=True), tarea("b", 2)]
    anterior = _plan(tareas, {"a": 2, "b": 8})
    nuevo = replanificar(anterior, tareas, [evento("clase", 4, 8)], 3, DIA, duraciones={"a": 4})
    assert nuevo.estado == "OPTIMAL"
    asignada = {a.id_tarea: (a.inicio, a.fin) for a in nuevo.asignaciones}
    # "b" ya no puede pegarse a la racha de la tarea en curso y la clase (06-10).
    assert asignada == {"a": (2, 6), "b": (9, 11)}


def test_la_dependencia_espera_a_la_tarea_alargada() -> None:
    tareas = [tarea("a", 2), tarea("b", 2, depende_de=["a"])]
    anterior = _plan(tareas, {"a": 0, "b": 2})
    nuevo = replanificar(anterior, tareas, [], 1, DIA, duraciones={"a": 5})
    assert inicios_de(nuevo)["b"] >= 5


def test_una_tarea_nueva_entra_sin_mover_las_demas() -> None:
    tareas = [tarea("a", 2), tarea("b", 2)]
    anterior = _plan(tareas, {"a": 0, "b": 4})
    nuevas = [*tareas, tarea("urgente", 2, prioridad=5, obligatoria=True)]
    nuevo = replanificar(anterior, nuevas, [], 1, DIA)
    assert tareas_movidas(anterior, nuevo) == []
    assert "urgente" in inicios_de(nuevo)


def test_si_las_obligatorias_no_caben_planifica_el_resto_y_avisa() -> None:
    conf = Configuracion(num_franjas=8, max_franjas_seguidas=None)
    tareas = [
        tarea("a", 2, obligatoria=True),
        tarea("b", 2, obligatoria=True, prioridad=2),
        tarea("c", 2, obligatoria=True, prioridad=4),
        tarea("d", 1, prioridad=5),
    ]
    anterior = _plan(tareas, {"a": 0, "b": 2, "c": 4, "d": 6})
    nuevo = replanificar(anterior, tareas, [], 2, conf, duraciones={"a": 5})
    assert nuevo.estado == "OPTIMAL"
    assert set(inicios_de(nuevo)) == {"a", "c", "d"}  # sale la de menor prioridad
    assert "no cupo" in nuevo.omitidas["b"]
    assert nuevo.avisos[0].startswith("La tarea obligatoria 'B' quedó fuera")
    assert "'B', 'C' necesitan 4 franjas" in nuevo.avisos[1]


def test_una_obligatoria_sin_hueco_no_vacia_el_plan() -> None:
    tareas = [tarea("a", 2), tarea("almuerzo", 2, obligatoria=True, ventanas=[(2, 5)])]
    tareas.append(tarea("c", 2))
    anterior = _plan(tareas, {"a": 0, "almuerzo": 2, "c": 6})
    nuevo = replanificar(anterior, tareas, [], 1, DIA, duraciones={"a": 4})
    assert nuevo.estado == "OPTIMAL"
    assert inicios_de(nuevo) == {"a": 0, "c": 6}
    assert len(nuevo.avisos) == 1
    assert "'ALMUERZO' quedó fuera: desde las 06:30" in nuevo.avisos[0]


def test_una_obligatoria_pesa_mas_que_una_opcional_importante() -> None:
    conf = Configuracion(num_franjas=6)
    tareas = [tarea("a", 2), tarea("o", 2, prioridad=1, obligatoria=True), tarea("p", 2, prioridad=5)]
    anterior = _plan(tareas, {"a": 0, "p": 2, "o": 4})
    nuevo = replanificar(anterior, tareas, [], 1, conf, duraciones={"a": 4})
    assert set(inicios_de(nuevo)) == {"a", "o"}
    assert nuevo.avisos == []


def test_avisa_si_cae_la_dependencia_de_una_obligatoria() -> None:
    tareas = [
        tarea("a", 2),
        tarea("base", 2, ventanas=[(2, 4)]),
        tarea("entrega", 2, obligatoria=True, depende_de=["base"]),
    ]
    anterior = _plan(tareas, {"a": 0, "base": 2, "entrega": 4})
    nuevo = replanificar(anterior, tareas, [], 1, DIA, duraciones={"a": 3})
    assert set(inicios_de(nuevo)) == {"a"}
    assert [aviso.split("'")[1] for aviso in nuevo.avisos] == ["BASE", "ENTREGA"]


@pytest.mark.parametrize("parametros", [{"ahora": -1}, {"ahora": 0, "duraciones": {"a": 0}}])
def test_rechaza_parametros_invalidos(parametros: dict) -> None:
    with pytest.raises(ValueError):
        replanificar(Plan(estado="OPTIMAL"), [tarea("a")], [], **parametros)


def _clave(plan: dict, libres: list, exigidas: set, previos: dict) -> tuple[int, int, int]:
    """(prioridad obligatoria perdida, prioridad opcional perdida, tareas movidas)."""
    perdidas = [t for t in libres if t.id not in plan]
    return (
        sum(t.prioridad for t in perdidas if t.id in exigidas),
        sum(t.prioridad for t in perdidas if t.id not in exigidas),
        sum(t.id in plan and t.id in previos and plan[t.id] != previos[t.id] for t in libres),
    )


def _mejor_por_fuerza_bruta(anterior, tareas, eventos, ahora: int, num_franjas: int):
    """La mejor clave entre todos los replanes válidos, y el conjunto exigido."""
    previos = inicios_de(anterior)
    fijas = {i: s for i, s in previos.items() if s < ahora}
    por_id = {t.id: t for t in tareas}
    libres = [t for t in tareas if t.id not in fijas]
    # Unión de franjas: lo ya empezado puede pisar una clase sin ser un error del replan.
    ocupadas = {f for e in eventos for f in range(e.inicio, e.fin)}
    ocupadas |= {f for i, s in fijas.items() for f in range(s, s + por_id[i].duracion)}
    bloqueos = [evento(f"f{f}", f, f + 1) for f in sorted(ocupadas)]
    reducidas = [
        t.model_copy(
            update={"depende_de": [d for d in t.depende_de if d not in fijas], "obligatoria": False}
        )
        for t in libres
    ]
    opciones = [[None, *range(ahora, num_franjas - t.duracion + 1)] for t in libres]
    validos = []
    for combinacion in itertools.product(*opciones):
        plan = {t.id: s for t, s in zip(libres, combinacion) if s is not None}
        if errores_del_plan(plan, reducidas, bloqueos, num_franjas):
            continue
        if any(
            s < fijas[d] + por_id[d].duracion
            for i, s in plan.items()
            for d in por_id[i].depende_de
            if d in fijas
        ):
            continue
        validos.append(plan)

    # Exigidas: las obligatorias que aparecen en algún plan, y sus dependencias.
    exigidas = {t.id for t in libres if t.obligatoria and any(t.id in p for p in validos)}
    for t in reversed(libres):  # en `instancia_aleatoria` se depende de anteriores
        if t.id in exigidas:
            exigidas |= {d for d in t.depende_de if d not in fijas}
    exigidas &= {i for p in validos for i in p}
    return min(_clave(p, libres, exigidas, previos) for p in validos), exigidas


@pytest.mark.parametrize("retraso", [1, 3])
@pytest.mark.parametrize("semilla", range(80))
def test_coincide_con_la_fuerza_bruta_tras_un_retraso(semilla: int, retraso: int) -> None:
    """La primera tarea se alarga: se pierde y se mueve lo mínimo."""
    conf = Configuracion(num_franjas=10, limite_tiempo_s=10)
    tareas, eventos = instancia_aleatoria(semilla)
    anterior = resolver_cpsat(tareas, eventos, conf)
    if not anterior.asignaciones:
        pytest.skip("día sin plan")
    primera = anterior.asignaciones[0]
    ahora = primera.fin
    duracion = primera.fin - primera.inicio + retraso
    alargadas = [
        t.model_copy(update={"duracion": duracion}) if t.id == primera.id_tarea else t
        for t in tareas
    ]

    nuevo = replanificar(
        anterior, tareas, eventos, ahora, conf, duraciones={primera.id_tarea: duracion}
    )
    esperado, exigidas = _mejor_por_fuerza_bruta(anterior, alargadas, eventos, ahora, 10)

    assert nuevo.estado == "OPTIMAL"
    previos = inicios_de(anterior)
    libres = [t for t in alargadas if previos.get(t.id, ahora) >= ahora]
    assert _clave(inicios_de(nuevo), libres, exigidas, previos) == esperado


def test_dia_de_ejemplo_con_un_retraso() -> None:
    dia = cargar_dia("datos/ejemplos/dia_con_holgura.json")
    anterior = resolver_cpsat(dia.tareas, dia.eventos, dia.configuracion)
    en_curso = next(a for a in anterior.asignaciones if a.id_tarea == "estudiar-ada")
    nuevo = replanificar(
        anterior,
        dia.tareas,
        dia.eventos,
        en_curso.fin,
        dia.configuracion,
        duraciones={en_curso.id_tarea: en_curso.fin - en_curso.inicio + 1},
    )
    assert nuevo.estado == "OPTIMAL"
    assert nuevo.omitidas == {}
    assert len(tareas_movidas(anterior, nuevo)) <= 1
