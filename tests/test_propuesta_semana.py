"""La semana propuesta: aprobar, editar, rechazar y lo que se aprende de editar."""

from datetime import date, datetime, time, timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from planificador import dias_guardados
from planificador import propuesta_semana as ps
from planificador.almacen import Almacen, EventoSemanal, Hecha, Pendiente, TareaFrecuente
from planificador.rutina import armar_dia

APP = str(Path(__file__).parent.parent / "app.py")
HOY = date(2026, 12, 13)  # domingo
MARTES = date(2026, 12, 15)


@pytest.fixture(autouse=True)
def reloj(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dias_guardados, "reloj", lambda: datetime(2026, 12, 13, 9))


@pytest.fixture
def a() -> Almacen:
    almacen = Almacen()
    for k in range(1, 4):
        fecha = MARTES - timedelta(weeks=k)
        almacen.marcar_hecha(Hecha(fecha=fecha, id_tarea=f"g{k}", nombre="Gimnasio",
                                   categoria="salud", estimada=2, real=2))
    return almacen


def proponer(a: Almacen, hoy: date = HOY) -> list[ps.Elemento]:
    return ps.proponer(a, hoy, solver="edf")


def decidir(a: Almacen, aprobados=None, descartados=None, hoy: date = HOY) -> ps.Resultado:
    return ps.decidir(proponer(a, hoy), aprobados or {}, descartados or set(), a, hoy, solver="edf")


def test_propone_el_habito_con_su_explicacion(a: Almacen) -> None:
    (e,) = proponer(a)
    assert (e.nombre, e.fecha, e.duracion) == ("Gimnasio", MARTES, 2)
    assert "3 martes seguidos" in e.motivo


def test_sin_patron_ni_pendientes_no_propone_nada() -> None:
    assert proponer(Almacen()) == []


def test_propone_tambien_lo_que_hay_por_repartir(a: Almacen) -> None:
    a.guardar_pendiente(Pendiente(nombre="Informe", duracion=4, plazo=date(2026, 12, 19)))
    nombres = {e.nombre: e.motivo for e in proponer(a)}
    assert "por repartir (2 h en total)" in nombres["Informe"]


def test_la_misma_base_da_la_misma_propuesta(a: Almacen) -> None:
    a.guardar_pendiente(Pendiente(nombre="Informe", duracion=16))

    def sin_ids(elementos: list[ps.Elemento]):
        return [(e.clave, e.nombre, e.fecha, e.duracion, e.motivo) for e in elementos]

    assert sin_ids(proponer(a)) == sin_ids(proponer(a))


def test_proponer_no_escribe_nada(a: Almacen) -> None:
    proponer(a)
    assert armar_dia(MARTES, a)["tareas"] == [] and a.plan_guardado(MARTES) is None
    assert a.listar(TareaFrecuente) == []


def test_lo_que_no_se_contesta_no_aparece_en_ningun_plan(a: Almacen) -> None:
    decidir(a)
    assert armar_dia(MARTES, a)["tareas"] == [] and a.plan_guardado(MARTES) is None


def test_lo_rechazado_no_aparece_ni_se_vuelve_a_proponer(a: Almacen) -> None:
    (e,) = proponer(a)
    decidir(a, descartados={e.clave})
    assert armar_dia(MARTES, a)["tareas"] == [] and a.plan_guardado(MARTES) is None
    assert proponer(a) == []


def test_lo_aprobado_entra_a_su_dia_con_plan_guardado(a: Almacen) -> None:
    (e,) = proponer(a)
    r = decidir(a, {e.clave: ps.Aprobado(e.fecha, e.duracion)})
    assert r == ps.Resultado(["Gimnasio"], [])
    assert [t["nombre"] for t in armar_dia(MARTES, a)["tareas"]] == ["Gimnasio"]
    assert len(a.plan_guardado(MARTES).plan.asignaciones) == 1


def test_editado_entra_con_el_dia_y_la_duracion_elegidos(a: Almacen) -> None:
    (e,) = proponer(a)
    otro = date(2026, 12, 17)
    decidir(a, {e.clave: ps.Aprobado(otro, 3)})
    assert armar_dia(MARTES, a)["tareas"] == []
    assert [t["duracion"] for t in armar_dia(otro, a)["tareas"]] == [3]


def test_lo_que_no_cabe_no_se_guarda_y_se_explica(a: Almacen) -> None:
    a.guardar(EventoSemanal(nombre="Todo", dias_semana={3}, tipo="ocupado", inicio=time(6), fin=time(22)))
    (e,) = proponer(a)
    r = decidir(a, {e.clave: ps.Aprobado(date(2026, 12, 17), 2)})
    assert r.guardados == []
    assert r.no_entraron[0][1].startswith("el 17/12 no cabe:")
    assert armar_dia(date(2026, 12, 17), a)["tareas"] == []


@pytest.mark.parametrize(("aprobado", "mensaje"), [
    (ps.Aprobado(HOY, 2), "de mañana en adelante"),
    (ps.Aprobado(MARTES, 8), "entre 30 minutos y 3 horas"),
])
def test_valores_invalidos(a: Almacen, aprobado: ps.Aprobado, mensaje: str) -> None:
    (e,) = proponer(a)
    with pytest.raises(ValueError, match=mensaje):
        decidir(a, {e.clave: aprobado})


def editar_dos_veces(a: Almacen, aprobado_para) -> None:
    for _ in range(2):
        e = next(x for x in proponer(a) if x.nombre == "Gimnasio")
        ps._anotar_edicion(a, e if _ == 0 else ps.Elemento(**{**e.__dict__, "duracion": 2, "fecha": MARTES}), aprobado_para(e))


def test_tras_editar_dos_veces_la_duracion_la_propuesta_la_usa(a: Almacen) -> None:
    editar_dos_veces(a, lambda e: ps.Aprobado(MARTES, 4))
    assert [e.duracion for e in proponer(a)] == [4]


def test_una_sola_edicion_no_cambia_la_propuesta(a: Almacen) -> None:
    (e,) = proponer(a)
    ps._anotar_edicion(a, e, ps.Aprobado(MARTES, 4))
    assert [e.duracion for e in proponer(a)] == [2]


def test_tras_moverla_dos_veces_al_jueves_la_propone_el_jueves(a: Almacen) -> None:
    editar_dos_veces(a, lambda e: ps.Aprobado(date(2026, 12, 17), 2))
    (e,) = proponer(a)
    assert e.fecha == date(2026, 12, 17) and "así lo cambiaste" in e.motivo


# --- En la interfaz ----------------------------------------------------------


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


def campo(app: AppTest, nombre: str, prefijo: str = "propuesta") -> str:
    return f"{prefijo}_dialogo_{app.session_state['dialogo'][3]}_{nombre}"


def test_nada_viene_aprobado(a: Almacen) -> None:
    app = pulsar(semana(), "proponer_mi_semana")
    assert app.radio(key=campo(app, "decision_0")).value is None
    assert app.button(key=campo(app, "guardar")).disabled


def test_aprobar_desde_la_interfaz(a: Almacen) -> None:
    app = pulsar(semana(), "proponer_mi_semana")
    app = app.radio(key=campo(app, "decision_0")).set_value("Aprobar").run()
    pulsar(app, campo(app, "guardar"))
    assert [t["nombre"] for t in armar_dia(MARTES, a)["tareas"]] == ["Gimnasio"]


def test_los_campos_de_edicion_solo_aparecen_al_elegir_editar(a: Almacen) -> None:
    app = pulsar(semana(), "proponer_mi_semana")
    assert not [n for n in app.number_input if n.label == "Duración (horas)"]
    app = app.radio(key=campo(app, "decision_0")).set_value("Editar").run()
    assert [n for n in app.number_input if n.label == "Duración (horas)"]


def test_convertir_un_habito_pide_confirmacion(a: Almacen) -> None:
    app = pulsar(semana(), "habito_si_gimnasio")
    assert a.listar(TareaFrecuente) == []
    pulsar(app, campo(app, "crear", "habito"))
    assert [f.nombre for f in a.listar(TareaFrecuente)] == ["Gimnasio"]


def test_no_sugerir(a: Almacen) -> None:
    app = pulsar(semana(), "habito_no_gimnasio")
    assert not [b for b in app.button if b.key == "habito_si_gimnasio"]
