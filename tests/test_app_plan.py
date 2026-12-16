"""La pestaña «Plan» con días guardados: guardar, reabrir y volver a planificar."""

from datetime import date, time
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from planificador import ejecucion, riesgo
from planificador.almacen import Almacen, EventoSemanal, TareaFrecuente

APP = str(Path(__file__).parent.parent / "app.py")
LUNES = date(2026, 12, 14)
MARTES = date(2026, 12, 15)


def mi_dia(fecha: date = LUNES) -> AppTest:
    app = AppTest.from_file(APP, default_timeout=120).run()
    app.selectbox(key="origen").set_value("Mi día").run()
    return app.date_input(key=f"fecha_{app.session_state['version']}").set_value(fecha).run()


def pulsar(app: AppTest, clave: str) -> AppTest:
    app = app.button(key=clave).click().run()
    assert not app.exception
    return app


def botones(app: AppTest) -> set[str]:
    return {b.label for b in app.button}


def avisos(app: AppTest) -> str:
    return "\n".join(w.value for w in app.warning)


def planificado_y_guardado() -> AppTest:
    return pulsar(pulsar(mi_dia(), "planificar"), "guardar_plan")


@pytest.fixture(autouse=True)
def repaso() -> TareaFrecuente:
    return Almacen().guardar(
        TareaFrecuente(nombre="Repaso", duracion=2, dias_semana={0, 1}, hora_plazo=time(21))
    )


def test_sin_planificar_no_hay_boton_de_guardar() -> None:
    assert "Guardar plan" not in botones(mi_dia())


def test_un_plan_recien_calculado_se_puede_guardar() -> None:
    app = pulsar(mi_dia(), "planificar")
    assert "Guardar plan" in botones(app)
    assert Almacen().plan_guardado(LUNES) is None


def test_fuera_de_mi_dia_no_se_guarda() -> None:
    app = AppTest.from_file(APP, default_timeout=120).run()
    app = pulsar(app, "planificar")
    assert "Guardar plan" not in botones(app)


def test_guardar_deja_el_plan_en_la_base() -> None:
    app = pulsar(mi_dia(), "planificar")
    calculado = app.session_state["resultado"]
    pulsar(app, "guardar_plan")
    guardado = Almacen().plan_guardado(LUNES)
    assert guardado.plan == calculado["ejecucion"].plan
    assert guardado.riesgo == calculado["riesgo"]
    assert guardado.dia == calculado["dia"]


def test_reabrir_no_resuelve_ni_simula(monkeypatch: pytest.MonkeyPatch) -> None:
    planificado_y_guardado()
    antes = Almacen().plan_guardado(LUNES)

    def prohibido(*_: object, **__: object) -> None:
        raise AssertionError("reabrir un plan guardado no debe calcular nada")

    monkeypatch.setattr(ejecucion, "resolver_dia", prohibido)
    monkeypatch.setattr(riesgo, "simular_riesgo", prohibido)
    app = mi_dia()
    assert not app.exception
    assert [m.label for m in app.metric][:1] == ["Tareas planificadas"]
    assert app.metric[0].value == "1 de 1"
    assert Almacen().plan_guardado(LUNES) == antes


def test_sin_cambios_no_hay_aviso_ni_boton_de_volver() -> None:
    planificado_y_guardado()
    app = mi_dia()
    assert "cambió después" not in avisos(app)
    assert "Volver a planificar" not in botones(app)


def test_otra_fecha_no_muestra_ese_plan() -> None:
    planificado_y_guardado()
    assert not mi_dia(MARTES).metric


def test_cambiar_de_solver_no_esconde_el_plan_guardado() -> None:
    planificado_y_guardado()
    app = mi_dia()
    app = app.selectbox(key="solver").set_value("edf").run()
    assert app.metric[0].value == "1 de 1"


def test_si_el_dia_cambia_el_plan_se_ve_con_aviso_y_boton() -> None:
    planificado_y_guardado()
    Almacen().guardar(
        EventoSemanal(nombre="Clase", dias_semana={0}, tipo="ocupado", inicio=time(9), fin=time(11))
    )
    app = mi_dia()
    assert "cambió después" in avisos(app)
    assert "Volver a planificar" in botones(app)
    assert app.metric[0].value == "1 de 1"


def test_volver_a_planificar_calcula_con_el_dia_nuevo_sin_pisar_el_guardado() -> None:
    planificado_y_guardado()
    antes = Almacen().plan_guardado(LUNES)
    Almacen().guardar(TareaFrecuente(nombre="Leer", duracion=1, dias_semana={0}))
    app = pulsar(mi_dia(), "volver_a_planificar")
    assert app.metric[0].value == "2 de 2"
    assert Almacen().plan_guardado(LUNES) == antes
    pulsar(app, "guardar_plan")
    assert len(Almacen().plan_guardado(LUNES).plan.asignaciones) == 2


def test_un_plan_guardado_que_no_se_puede_leer_no_rompe_la_app(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def roto(*_: object) -> None:
        raise ValueError("contenido dañado")

    monkeypatch.setattr(Almacen, "plan_guardado", roto)
    app = mi_dia()
    assert not app.exception
    assert "contenido dañado" in "\n".join(e.value for e in app.error)
