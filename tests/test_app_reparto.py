"""Tareas para repartir y «Planificar la semana», en la interfaz."""

from datetime import date, datetime
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from planificador import dias_guardados
from planificador import reparto_semanal as rs
from planificador.almacen import Almacen, Pendiente

APP = str(Path(__file__).parent.parent / "app.py")


@pytest.fixture(autouse=True)
def reloj(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dias_guardados, "reloj", lambda: datetime(2026, 12, 13, 9))


def semana() -> AppTest:
    app = AppTest.from_file(APP, default_timeout=180)
    app.session_state["vista_plan"] = "Semana"
    app.run()
    assert not app.exception
    return app


def pulsar(app: AppTest, clave: str) -> AppTest:
    app = app.button(key=clave).click().run()
    assert not app.exception
    return app


def campo(app: AppTest, nombre: str, prefijo: str = "repartir") -> str:
    return f"{prefijo}_dialogo_{app.session_state['dialogo'][3]}_{nombre}"


def menu(app: AppTest, id_: int, accion: str) -> AppTest:
    caja = next(m for m in app.get("menu_button") if m.key == f"menu_repartir_{id_}")
    app = caja.click(accion).run()
    assert not app.exception
    return app


@pytest.fixture
def informe() -> Pendiente:
    return Almacen().guardar_pendiente(Pendiente(nombre="Informe", duracion=8))


def test_el_formulario_no_aparece_por_defecto() -> None:
    assert not [t for t in semana().text_input if t.label == "Nombre"]


def test_crear() -> None:
    app = pulsar(semana(), "nueva_para_repartir")
    app.text_input(key=campo(app, "nombre")).set_value("Tesis")
    app.number_input(key=campo(app, "horas")).set_value(8.0)
    pulsar(app, campo(app, "guardar"))
    assert [(p.nombre, p.duracion, p.plazo) for p in Almacen().pendientes()] == [("Tesis", 16, None)]


def test_sin_nombre_lo_dice() -> None:
    app = pulsar(semana(), "nueva_para_repartir")
    app = pulsar(app, campo(app, "guardar"))
    assert any("nombre" in e.value for e in app.error)


def test_la_fecha_solo_aparece_con_su_casilla() -> None:
    app = pulsar(semana(), "nueva_para_repartir")
    assert not [d for d in app.date_input if d.label == "Fecha límite"]
    app = app.checkbox(key=campo(app, "con_plazo")).check().run()
    assert [d for d in app.date_input if d.label == "Fecha límite"]


def test_editar(informe: Pendiente) -> None:
    app = menu(semana(), informe.id, "Editar")
    app.number_input(key=campo(app, "horas")).set_value(6.0)
    pulsar(app, campo(app, "guardar"))
    assert Almacen().pendientes()[0].duracion == 12


def test_eliminar_pide_confirmacion(informe: Pendiente) -> None:
    app = menu(semana(), informe.id, "Eliminar")
    assert Almacen().pendientes()
    pulsar(app, campo(app, "eliminar"))
    assert Almacen().pendientes() == []


def test_sin_tareas_no_hay_boton_de_planificar() -> None:
    assert not [b for b in semana().button if b.key == "planificar_semana"]


def test_la_propuesta_no_guarda_nada_hasta_aprobar(informe: Pendiente) -> None:
    app = pulsar(semana(), "planificar_semana")
    assert app.session_state["propuesta_semana"].bloques
    assert Almacen().bloques_agregados(rs.PREFIJO) == []


def test_cancelar(informe: Pendiente) -> None:
    app = pulsar(semana(), "planificar_semana")
    pulsar(app, campo(app, "cancelar", "semana"))
    assert Almacen().bloques_agregados(rs.PREFIJO) == []


def test_aprobar_guarda_bloques_y_planes(informe: Pendiente) -> None:
    app = pulsar(semana(), "planificar_semana")
    fechas = set(app.session_state["propuesta_semana"].bloques)
    pulsar(app, campo(app, "aprobar", "semana"))
    a = Almacen()
    assert {f for f, _ in a.bloques_agregados(rs.PREFIJO)} == fechas
    assert all(a.plan_guardado(f) is not None for f in fechas)


def test_lo_que_no_cabe_se_explica() -> None:
    Almacen().guardar_pendiente(Pendiente(nombre="Imposible", duracion=200, plazo=date(2026, 12, 14), plazo_duro=True))
    app = pulsar(semana(), "planificar_semana")
    assert any("Imposible: necesita" in t.value for t in app.text)
