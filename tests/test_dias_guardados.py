"""Cambios sobre un plan guardado, sin interfaz."""

from datetime import date, datetime, time

import pytest

from planificador import dias_guardados as dg
from planificador.almacen import PlanGuardado
from planificador.modelos import Asignacion, Dia, Plan
from planificador.replanificacion import MovimientoRechazado
from planificador.tiempo import franja_actual

FECHA = date(2026, 12, 16)


@pytest.fixture(autouse=True)
def vispera(monkeypatch: pytest.MonkeyPatch) -> None:
    """Salvo que un test diga otra cosa, el día todavía no llega: todo se puede mover."""
    monkeypatch.setattr(dg, "reloj", lambda: datetime(2026, 12, 15, 12))


def a_las(monkeypatch: pytest.MonkeyPatch, hora: int) -> None:
    monkeypatch.setattr(dg, "reloj", lambda: datetime.combine(FECHA, time(hora)))


def _tarea(id_: str, **campos) -> dict:
    return {"id": id_, "nombre": id_.upper(), "duracion": 2, "prioridad": 3, **campos}


def guardado(tareas=None, inicios=None, eventos=(), **campos) -> PlanGuardado:
    datos = {
        "fecha": FECHA.isoformat(),
        "tareas": tareas or [_tarea("a"), _tarea("b"), _tarea("c")],
        "eventos": list(eventos),
    }
    inicios = inicios if inicios is not None else {"a": 4, "b": 10, "c": 16}
    return PlanGuardado(
        datos=datos,
        dia=Dia.model_validate(datos),
        plan=Plan(
            estado="OPTIMAL",
            asignaciones=[
                Asignacion(id_tarea=i, inicio=s, fin=s + 2) for i, s in inicios.items()
            ],
        ),
        riesgo={},
        solver="cpsat",
        segundos=0.1,
        **campos,
    )


def inicios(g: PlanGuardado) -> dict[str, int]:
    return {a.id_tarea: a.inicio for a in g.plan.asignaciones}


# --- La hora actual ----------------------------------------------------------


@pytest.mark.parametrize(
    ("momento", "esperada"),
    [
        (datetime(2026, 12, 15, 23, 0), 0),
        (datetime(2026, 12, 16, 5, 0), 0),
        (datetime(2026, 12, 16, 6, 0), 0),
        (datetime(2026, 12, 16, 6, 1), 1),
        (datetime(2026, 12, 16, 15, 0), 18),
        (datetime(2026, 12, 16, 15, 10), 19),
        (datetime(2026, 12, 16, 23, 30), 32),
        (datetime(2026, 12, 17, 9, 0), 32),
    ],
)
def test_franja_actual(momento: datetime, esperada: int) -> None:
    assert franja_actual(momento, FECHA, time(6), 32) == esperada


# --- Mover y soltar ----------------------------------------------------------


def test_mover_fija_la_tarea_y_deja_las_demas() -> None:
    nuevo = dg.mover(guardado(), "a", 22)
    assert inicios(nuevo) == {"a": 22, "b": 10, "c": 16}
    assert nuevo.fijadas == {"a": 22}


def test_mover_no_modifica_el_original() -> None:
    original = guardado()
    copia = original.model_copy(deep=True)
    dg.mover(original, "a", 22)
    assert original == copia


def test_las_fijadas_anteriores_se_respetan() -> None:
    nuevo = dg.mover(dg.mover(guardado(), "a", 22), "b", 26)
    assert inicios(nuevo) == {"a": 22, "b": 26, "c": 16}
    assert nuevo.fijadas == {"a": 22, "b": 26}


def test_mover_encima_de_otra_fijada_se_rechaza() -> None:
    with pytest.raises(MovimientoRechazado, match="choca con «A», que está fijada"):
        dg.mover(dg.mover(guardado(), "a", 22), "b", 23)


def test_volver_a_mover_una_fijada() -> None:
    nuevo = dg.mover(dg.mover(guardado(), "a", 22), "a", 26)
    assert nuevo.fijadas == {"a": 26}


def test_el_riesgo_se_recalcula() -> None:
    g = guardado([_tarea("a", plazo="2026-12-16T21:00")], {"a": 4})
    assert set(dg.mover(g, "a", 20).riesgo) == {"a"}


def test_soltar_quita_la_marca() -> None:
    nuevo = dg.soltar(dg.mover(guardado(), "a", 22), "a")
    assert nuevo.fijadas == {}
    assert inicios(nuevo) == {"a": 22, "b": 10, "c": 16}


def test_soltar_devuelve_la_tarea_a_su_ventana() -> None:
    g = guardado([_tarea("a", ventanas=[[4, 10]])], {"a": 4})
    nuevo = dg.soltar(dg.mover(g, "a", 22), "a")
    assert 4 <= inicios(nuevo)["a"] <= 8


def test_una_tarea_de_horario_fijo_se_puede_fijar_a_otra_hora() -> None:
    fija = _tarea(
        "recurrente-1", obligatoria=True, ventanas=[[8, 10]], plazo=10, plazo_duro=True
    )
    nuevo = dg.mover(guardado([fija], {"recurrente-1": 8}), "recurrente-1", 20)
    assert inicios(nuevo) == {"recurrente-1": 20}
    assert "fuera de su horario permitido" in nuevo.plan.avisos[-1]


# --- Quitar y devolver -------------------------------------------------------


def test_quitar_saca_la_tarea_sin_borrarla_del_dia() -> None:
    nuevo = dg.quitar(guardado(), "b")
    assert inicios(nuevo) == {"a": 4, "c": 16}
    assert nuevo.quitadas == ["b"]
    assert nuevo.plan.omitidas["b"] == dg.MOTIVO_QUITADA
    assert [t.id for t in nuevo.dia.tareas] == ["a", "b", "c"]


def test_una_quitada_sigue_fuera_tras_otro_cambio() -> None:
    nuevo = dg.mover(dg.quitar(guardado(), "b"), "a", 22)
    assert inicios(nuevo) == {"a": 22, "c": 16}


def test_quitar_una_fijada_le_quita_la_marca() -> None:
    nuevo = dg.quitar(dg.mover(guardado(), "a", 22), "a")
    assert nuevo.fijadas == {}


def test_quitar_se_lleva_a_lo_que_depende_de_ella() -> None:
    g = guardado([_tarea("a"), _tarea("b", depende_de=["a"]), _tarea("c", depende_de=["b"])])
    nuevo = dg.quitar(g, "a")
    assert inicios(nuevo) == {}
    assert "«A»" in nuevo.plan.omitidas["b"] and "«B»" in nuevo.plan.omitidas["c"]
    assert set(dg.recien_fuera(g, nuevo)) == {"B", "C"}


def test_devolver_la_vuelve_a_programar() -> None:
    nuevo = dg.devolver(dg.quitar(guardado(), "b"), "b")
    assert set(inicios(nuevo)) == {"a", "b", "c"}
    assert nuevo.quitadas == []


# --- Qué quedaría fuera ------------------------------------------------------


def test_un_movimiento_inocuo_no_deja_nada_fuera() -> None:
    g = guardado()
    assert dg.recien_fuera(g, dg.mover(g, "a", 22)) == {}


def test_quitar_sin_dependientes_no_deja_nada_mas_fuera() -> None:
    g = guardado()
    assert dg.recien_fuera(g, dg.quitar(g, "b")) == {}


def test_se_informa_de_lo_que_el_movimiento_dejaria_fuera() -> None:
    g = guardado([_tarea("a"), _tarea("b", ventanas=[[10, 12]])], {"a": 4, "b": 10})
    fuera = dg.recien_fuera(g, dg.mover(g, "a", 10))
    assert list(fuera) == ["B"] and fuera["B"]


# --- Hoy y días pasados ------------------------------------------------------


@pytest.mark.parametrize("accion", [lambda g: dg.mover(g, "a", 26), lambda g: dg.quitar(g, "a")])
def test_hoy_no_se_toca_lo_que_ya_empezo(monkeypatch: pytest.MonkeyPatch, accion) -> None:
    a_las(monkeypatch, 9)  # franja 6: "a" empezó en la 4
    with pytest.raises(MovimientoRechazado, match="ya empezó"):
        accion(guardado())


def test_hoy_no_se_mueve_nada_hacia_el_pasado(monkeypatch: pytest.MonkeyPatch) -> None:
    a_las(monkeypatch, 9)
    with pytest.raises(MovimientoRechazado, match="antes de las 09:00"):
        dg.mover(guardado(), "b", 2)


def test_hoy_lo_pendiente_si_se_mueve(monkeypatch: pytest.MonkeyPatch) -> None:
    a_las(monkeypatch, 9)
    assert inicios(dg.mover(guardado(), "b", 22)) == {"a": 4, "b": 22, "c": 16}


# --- Volver a planificar -----------------------------------------------------


def _con(g: PlanGuardado, **cambios) -> tuple[Dia, dict]:
    datos = {**g.datos, **cambios}
    return Dia.model_validate(datos), datos


def test_volver_conserva_fijadas_y_quitadas() -> None:
    g = dg.quitar(dg.mover(guardado(), "a", 22), "b")
    dia, datos = _con(g, tareas=[*g.datos["tareas"], _tarea("d")])
    nuevo = dg.volver_a_planificar(g, dia, datos)
    assert inicios(nuevo)["a"] == 22
    assert set(inicios(nuevo)) == {"a", "c", "d"}
    assert nuevo.fijadas == {"a": 22} and nuevo.quitadas == ["b"]
    assert nuevo.datos == datos


def test_una_fijada_que_choca_con_un_evento_nuevo_se_suelta_con_aviso() -> None:
    g = dg.mover(guardado(), "a", 22)
    clase = {"id": "clase", "nombre": "Cálculo", "inicio": 22, "fin": 24}
    nuevo = dg.volver_a_planificar(g, *_con(g, eventos=[clase]))
    assert nuevo.fijadas == {}
    assert "a" in inicios(nuevo) and inicios(nuevo)["a"] != 22
    aviso = "\n".join(nuevo.plan.avisos)
    assert "choca con «Cálculo»" in aviso and "Se soltó." in aviso


def test_solo_se_suelta_la_que_no_cabe() -> None:
    g = dg.mover(dg.mover(guardado(), "a", 22), "b", 26)
    clase = {"id": "clase", "nombre": "Cálculo", "inicio": 22, "fin": 24}
    nuevo = dg.volver_a_planificar(g, *_con(g, eventos=[clase]))
    assert nuevo.fijadas == {"b": 26}


def test_una_fijada_borrada_del_dia_se_avisa() -> None:
    g = dg.mover(guardado(), "a", 22)
    nuevo = dg.volver_a_planificar(g, *_con(g, tareas=[_tarea("b"), _tarea("c")]))
    assert nuevo.fijadas == {}
    assert "«A» estaba fijada, pero ya no está en este día." in nuevo.plan.avisos


def test_una_fijada_cuya_predecesora_esta_quitada_se_suelta() -> None:
    g = guardado([_tarea("a"), _tarea("b"), _tarea("c")], quitadas=["a"], fijadas={"b": 20})
    tareas = [_tarea("a"), _tarea("b", depende_de=["a"]), _tarea("c")]
    nuevo = dg.volver_a_planificar(g, *_con(g, tareas=tareas))
    assert nuevo.fijadas == {}
    assert "estaba fijada y se soltó" in "\n".join(nuevo.plan.avisos)


def test_volver_hoy_deja_lo_empezado_donde_estaba(monkeypatch: pytest.MonkeyPatch) -> None:
    g = dg.mover(guardado(), "c", 26)
    a_las(monkeypatch, 9)
    nuevo = dg.volver_a_planificar(g, *_con(g))
    assert inicios(nuevo)["a"] == 4
    assert inicios(nuevo)["b"] >= 6 and inicios(nuevo)["c"] == 26


def test_volver_en_un_dia_pasado_replanifica_entero(monkeypatch: pytest.MonkeyPatch) -> None:
    g = dg.mover(guardado(), "a", 22)
    monkeypatch.setattr(dg, "reloj", lambda: datetime(2026, 12, 20, 9))
    nuevo = dg.volver_a_planificar(g, *_con(g))
    assert set(inicios(nuevo)) == {"a", "b", "c"} and inicios(nuevo)["a"] == 22
