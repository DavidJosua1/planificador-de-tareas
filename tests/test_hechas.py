"""Marcar como hecha: el registro, el plan guardado y la interfaz."""

import sqlite3
from contextlib import closing
from datetime import date, datetime, time
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from planificador import almacen as modulo
from planificador import dias_guardados as dg
from planificador import hechas, semana
from planificador.almacen import Almacen, Hecha, PlanGuardado, TareaFrecuente
from planificador.modelos import Asignacion, Dia, Plan
from planificador.rutina import armar_dia

APP = str(Path(__file__).parent.parent / "app.py")
LUNES = date(2026, 12, 14)
REPASO = "recurrente-1"


@pytest.fixture(autouse=True)
def reloj(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dg, "reloj", lambda: datetime(2026, 12, 14, 7))


@pytest.fixture
def base() -> Almacen:
    a = Almacen()
    a.guardar(TareaFrecuente(nombre="Repaso", duracion=2, dias_semana={0}, categoria="estudio"))
    a.guardar(TareaFrecuente(nombre="Leer", duracion=2, dias_semana={0}))
    return a


@pytest.fixture
def con_plan(base: Almacen) -> Almacen:
    datos = armar_dia(LUNES, base)
    plan = Plan(estado="OPTIMAL", asignaciones=[
        Asignacion(id_tarea=REPASO, inicio=12, fin=14),
        Asignacion(id_tarea="recurrente-2", inicio=20, fin=22),
    ])
    base.guardar_plan(PlanGuardado(
        datos=datos, dia=Dia.model_validate(datos), plan=plan, riesgo={}, solver="cpsat", segundos=0
    ))
    return base


# --- El registro -------------------------------------------------------------


@pytest.mark.parametrize(("minutos", "franjas"), [(30, 1.0), (45, 1.5), (90, 3.0)])
def test_los_minutos_se_guardan_en_franjas(base: Almacen, minutos: int, franjas: float) -> None:
    hechas.marcar(base, LUNES, REPASO, minutos)
    (registro,) = base.hechas()
    assert registro.real == franjas
    assert (registro.nombre, registro.categoria, registro.estimada) == ("Repaso", "estudio", 2)


@pytest.mark.parametrize("minutos", [None, 0, -5])
def test_sin_minutos_no_se_registra(base: Almacen, minutos) -> None:
    with pytest.raises(ValueError, match="minutos"):
        hechas.marcar(base, LUNES, REPASO, minutos)
    assert base.hechas() == []


def test_guarda_la_hora_del_plan(con_plan: Almacen) -> None:
    assert hechas.marcar(con_plan, LUNES, REPASO, 60).inicio == time(12)
    assert con_plan.hechas()[0].inicio == time(12)


def test_sin_plan_no_hay_hora(base: Almacen) -> None:
    assert hechas.marcar(base, LUNES, REPASO, 60).inicio is None


def test_una_tarea_que_no_esta(base: Almacen) -> None:
    with pytest.raises(ValueError, match="ya no está pendiente"):
        hechas.marcar(base, LUNES, "fantasma", 60)


def test_la_hecha_sale_del_dia_y_vuelve_al_deshacer(base: Almacen) -> None:
    hechas.marcar(base, LUNES, REPASO, 60)
    assert [t["nombre"] for t in armar_dia(LUNES, base)["tareas"]] == ["Leer"]
    base.deshacer_hecha(LUNES, REPASO)
    assert [t["nombre"] for t in armar_dia(LUNES, base)["tareas"]] == ["Repaso", "Leer"]


def test_pendientes_de_la_semana(base: Almacen) -> None:
    hechas.marcar(base, LUNES, REPASO, 60)
    assert hechas.pendientes_de_la_semana(LUNES, base) == [(LUNES, "recurrente-2", "Leer")]


# --- Migración ---------------------------------------------------------------


def test_la_migracion_al_esquema_5_conserva_el_historial(tmp_path: Path) -> None:
    ruta = tmp_path / "v4.db"
    with closing(sqlite3.connect(ruta, isolation_level=None)) as c:
        c.executescript(modulo._ESQUEMA_V1)
        for s in (*modulo._MIGRACION_V2, *modulo._MIGRACION_V3, *modulo._MIGRACION_V4):
            c.execute(s)
        c.execute("INSERT INTO hechas VALUES ('2026-12-14', 'x', 'X', 'estudio', 2, 3.0, 'manual')")
    assert Almacen(ruta).hechas() == [
        Hecha(fecha=LUNES, id_tarea="x", nombre="X", categoria="estudio", estimada=2, real=3.0)
    ]
    assert (tmp_path / "v4.db.v4.bak").exists()


# --- Con un plan guardado ----------------------------------------------------


def test_marcar_hecha_no_desactualiza_el_plan(con_plan: Almacen) -> None:
    hechas.marcar(con_plan, LUNES, REPASO, 60)
    guardado = con_plan.plan_guardado(LUNES)
    assert not dg.desactualizado(guardado, armar_dia(LUNES, con_plan), {REPASO})


def test_otro_cambio_si_lo_desactualiza(con_plan: Almacen) -> None:
    hechas.marcar(con_plan, LUNES, REPASO, 60)
    con_plan.guardar(TareaFrecuente(nombre="Nueva", duracion=1, dias_semana={0}))
    guardado = con_plan.plan_guardado(LUNES)
    assert dg.desactualizado(guardado, armar_dia(LUNES, con_plan), {REPASO})


def test_al_mover_otra_la_hecha_se_queda_donde_estaba(con_plan: Almacen) -> None:
    guardado = con_plan.plan_guardado(LUNES)
    nuevo = dg.mover(guardado, "recurrente-2", 26, hechas={REPASO})
    inicios = {a.id_tarea: a.inicio for a in nuevo.plan.asignaciones}
    assert inicios == {REPASO: 12, "recurrente-2": 26}
    assert nuevo.fijadas == {"recurrente-2": 26}


def test_una_hecha_sin_hora_no_se_programa(con_plan: Almacen) -> None:
    guardado = con_plan.plan_guardado(LUNES)
    sin_hora = guardado.model_copy(update={"plan": Plan(estado="OPTIMAL", asignaciones=[
        Asignacion(id_tarea="recurrente-2", inicio=20, fin=22)])})
    nuevo = dg.mover(sin_hora, "recurrente-2", 26, hechas={REPASO})
    assert [a.id_tarea for a in nuevo.plan.asignaciones] == ["recurrente-2"]


def test_la_semana_la_muestra_aunque_el_plan_se_rehaga(con_plan: Almacen) -> None:
    hechas.marcar(con_plan, LUNES, REPASO, 60)
    datos = armar_dia(LUNES, con_plan)
    con_plan.guardar_plan(PlanGuardado(
        datos=datos, dia=Dia.model_validate(datos), plan=Plan(estado="OPTIMAL"),
        riesgo={}, solver="cpsat", segundos=0,
    ))
    bloques = semana.leer_dia(LUNES, con_plan).bloques
    assert [(b.nombre, b.tipo, b.inicio, b.fin) for b in bloques] == [("Repaso", semana.HECHA, 12, 14)]


# --- La interfaz -------------------------------------------------------------


def mi_dia() -> AppTest:
    app = AppTest.from_file(APP, default_timeout=120).run()
    app.selectbox(key="origen").set_value("Mi día").run()
    return app.date_input(key=f"fecha_{app.session_state['version']}").set_value(LUNES).run()


def pulsar(app: AppTest, clave: str) -> AppTest:
    app = app.button(key=clave).click().run()
    assert not app.exception
    return app


def campo(app: AppTest, nombre: str) -> str:
    return f"hecha_dialogo_{app.session_state['dialogo'][3]}_{nombre}"


def test_los_minutos_no_vienen_prellenados(base: Almacen) -> None:
    app = pulsar(mi_dia(), f"hecha_{REPASO}")
    assert app.number_input(key=campo(app, "minutos")).value is None


def test_marcar_desde_el_dia(base: Almacen) -> None:
    app = pulsar(mi_dia(), f"hecha_{REPASO}")
    app.number_input(key=campo(app, "minutos")).set_value(75)
    app = pulsar(app, campo(app, "guardar"))
    assert [(h.nombre, h.real) for h in Almacen().hechas()] == [("Repaso", 2.5)]
    assert [t["nombre"] for t in app.session_state["datos"]["tareas"]] == ["Leer"]


def test_sin_minutos_el_dialogo_lo_dice(base: Almacen) -> None:
    app = pulsar(mi_dia(), f"hecha_{REPASO}")
    app = pulsar(app, campo(app, "guardar"))
    assert any("minutos" in e.value for e in app.error)
    assert Almacen().hechas() == []


def test_cancelar(base: Almacen) -> None:
    app = pulsar(mi_dia(), f"hecha_{REPASO}")
    pulsar(app, campo(app, "cancelar"))
    assert Almacen().hechas() == []


def test_en_un_dia_futuro_no_hay_boton(base: Almacen, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dg, "reloj", lambda: datetime(2026, 12, 12, 7))
    assert not [b for b in mi_dia().button if b.label == "Marcar como hecha"]


def test_marcar_desde_la_semana(base: Almacen) -> None:
    app = mi_dia()
    app.session_state["vista_plan"] = "Semana"
    app = pulsar(app.run(), "hecha_de_la_semana")
    app.selectbox(key=campo(app, "tarea")).set_value((LUNES, "recurrente-2", "Leer"))
    app.number_input(key=campo(app, "minutos")).set_value(40)
    pulsar(app, campo(app, "guardar"))
    assert [h.nombre for h in Almacen().hechas()] == ["Leer"]
