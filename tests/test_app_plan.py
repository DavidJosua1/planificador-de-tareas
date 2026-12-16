"""La pestaña «Plan» con días guardados: guardar, reabrir y volver a planificar."""

from datetime import date, datetime, time
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from planificador import dias_guardados, ejecucion, riesgo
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


# --- Editar el plan guardado -------------------------------------------------

TAREA = "recurrente-1"


@pytest.fixture(autouse=True)
def vispera(monkeypatch: pytest.MonkeyPatch) -> None:
    """Salvo que un test diga otra cosa, el lunes todavía no llega."""
    reloj_en(monkeypatch, datetime(2026, 12, 13, 12))


def reloj_en(monkeypatch: pytest.MonkeyPatch, momento: datetime) -> None:
    monkeypatch.setattr(dias_guardados, "reloj", lambda: momento)


def menus(app: AppTest) -> dict[str, list[str]]:
    return {
        m.key.removeprefix("menu_plan_"): list(m.options)
        for m in app.get("menu_button")
        if m.key.startswith("menu_plan_")
    }


def elegir(app: AppTest, accion: str, id_: str = TAREA) -> AppTest:
    caja = next(m for m in app.get("menu_button") if m.key == f"menu_plan_{id_}")
    app = caja.click(accion).run()
    assert not app.exception
    return app


def clave(app: AppTest, nombre: str) -> str:
    return f"plan_dialogo_{app.session_state['dialogo'][3]}_{nombre}"


def mover_a(app: AppTest, franja: int, id_: str = TAREA) -> AppTest:
    app = elegir(app, "Mover", id_)
    app = app.selectbox(key=clave(app, "hora")).set_value(franja).run()
    return pulsar(app, clave(app, "aceptar"))


def inicio_guardado(id_: str = TAREA) -> int | None:
    plan = Almacen().plan_guardado(LUNES).plan
    return next((a.inicio for a in plan.asignaciones if a.id_tarea == id_), None)


def test_el_plan_guardado_tiene_su_menu() -> None:
    assert menus(planificado_y_guardado()) == {TAREA: ["Mover", "Quitar del plan"]}


def test_un_plan_sin_guardar_no_se_edita() -> None:
    assert menus(pulsar(mi_dia(), "planificar")) == {}


def test_mover_fija_la_tarea_y_lo_guarda() -> None:
    app = mover_a(planificado_y_guardado(), 24)
    guardado = Almacen().plan_guardado(LUNES)
    assert guardado.fijadas == {TAREA: 24} and inicio_guardado() == 24
    assert menus(app) == {TAREA: ["Mover", "Quitar del plan", "Soltar"]}
    assert any("📌" in m.value for m in app.markdown)


def test_cancelar_no_cambia_nada() -> None:
    app = planificado_y_guardado()
    antes = Almacen().plan_guardado(LUNES)
    app = elegir(app, "Mover")
    pulsar(app, clave(app, "cancelar"))
    assert Almacen().plan_guardado(LUNES) == antes


def test_un_movimiento_rechazado_dice_por_que_y_no_guarda() -> None:
    Almacen().guardar(
        EventoSemanal(nombre="Clase", dias_semana={0}, tipo="ocupado", inicio=time(9), fin=time(11))
    )
    app = planificado_y_guardado()
    antes = Almacen().plan_guardado(LUNES)
    app = mover_a(app, 6)
    assert "choca con «Clase»" in "\n".join(e.value for e in app.error)
    assert Almacen().plan_guardado(LUNES) == antes


def test_fuera_de_la_ventana_avisa_antes_de_mover_y_deja_mover() -> None:
    Almacen().guardar(
        TareaFrecuente(
            nombre="Correr", duracion=1, dias_semana={0}, desde=time(7), hasta=time(9)
        )
    )
    app = elegir(planificado_y_guardado(), "Mover", "recurrente-2")
    app = app.selectbox(key=clave(app, "hora")).set_value(20).run()
    assert "fuera de su horario permitido" in avisos(app)
    app = pulsar(app, clave(app, "aceptar"))
    assert inicio_guardado("recurrente-2") == 20
    assert "fuera de su horario permitido" in avisos(app)


def test_si_dejaria_otra_tarea_fuera_pide_confirmacion() -> None:
    Almacen().guardar(
        TareaFrecuente(nombre="Gimnasio", duracion=2, dias_semana={0}, horario="fijo", hora=time(18))
    )
    app = planificado_y_guardado()
    antes = Almacen().plan_guardado(LUNES)
    app = mover_a(app, 24)  # las 18:00
    assert "Gimnasio" in avisos(app) and "queda fuera del plan" in avisos(app)
    assert Almacen().plan_guardado(LUNES) == antes
    pulsar(app, clave(app, "confirmar"))
    assert inicio_guardado() == 24 and inicio_guardado("recurrente-2") is None


def test_cancelar_la_confirmacion_no_guarda() -> None:
    Almacen().guardar(
        TareaFrecuente(nombre="Gimnasio", duracion=2, dias_semana={0}, horario="fijo", hora=time(18))
    )
    app = planificado_y_guardado()
    antes = Almacen().plan_guardado(LUNES)
    app = mover_a(app, 24)
    pulsar(app, clave(app, "cancelar"))
    assert Almacen().plan_guardado(LUNES) == antes


def test_soltar() -> None:
    app = elegir(mover_a(planificado_y_guardado(), 24), "Soltar")
    app = pulsar(app, clave(app, "aceptar"))
    assert Almacen().plan_guardado(LUNES).fijadas == {}
    assert menus(app) == {TAREA: ["Mover", "Quitar del plan"]}


def test_quitar_del_plan_y_devolver() -> None:
    app = elegir(planificado_y_guardado(), "Quitar del plan")
    app = pulsar(app, clave(app, "aceptar"))
    assert Almacen().plan_guardado(LUNES).quitadas == [TAREA]
    assert inicio_guardado() is None
    assert [t["id"] for t in app.session_state["datos"]["tareas"]] == [TAREA]
    app = pulsar(app, f"devolver_{TAREA}")
    app = pulsar(app, clave(app, "aceptar"))
    assert Almacen().plan_guardado(LUNES).quitadas == []
    assert inicio_guardado() is not None


def test_con_el_plan_desactualizado_no_hay_menus() -> None:
    planificado_y_guardado()
    Almacen().guardar(TareaFrecuente(nombre="Leer", duracion=1, dias_semana={0}))
    app = mi_dia()
    assert menus(app) == {}
    assert any("primero vuelve a planificar" in c.value for c in app.caption)


def test_un_dia_que_ya_termino_no_se_edita(monkeypatch: pytest.MonkeyPatch) -> None:
    planificado_y_guardado()
    reloj_en(monkeypatch, datetime(2026, 12, 16, 9))
    app = mi_dia()
    assert menus(app) == {}
    assert any("ya terminó" in c.value for c in app.caption)


def test_hoy_lo_que_ya_empezo_no_tiene_menu(monkeypatch: pytest.MonkeyPatch) -> None:
    app = mover_a(planificado_y_guardado(), 4)  # las 08:00
    reloj_en(monkeypatch, datetime(2026, 12, 14, 12))
    app = mi_dia()
    assert menus(app) == {}
    assert any("ya empezó" in m.value for m in app.markdown)


def test_volver_a_planificar_conserva_la_fijada() -> None:
    mover_a(planificado_y_guardado(), 24)
    Almacen().guardar(TareaFrecuente(nombre="Leer", duracion=1, dias_semana={0}))
    app = pulsar(mi_dia(), "volver_a_planificar")
    pulsar(app, "guardar_plan")
    guardado = Almacen().plan_guardado(LUNES)
    assert guardado.fijadas == {TAREA: 24} and inicio_guardado() == 24
    assert inicio_guardado("recurrente-2") is not None


def test_volver_a_planificar_conserva_la_quitada() -> None:
    app = elegir(planificado_y_guardado(), "Quitar del plan")
    pulsar(app, clave(app, "aceptar"))
    Almacen().guardar(TareaFrecuente(nombre="Leer", duracion=1, dias_semana={0}))
    app = pulsar(mi_dia(), "volver_a_planificar")
    pulsar(app, "guardar_plan")
    assert Almacen().plan_guardado(LUNES).quitadas == [TAREA]
    assert inicio_guardado() is None


def test_volver_a_planificar_suelta_la_que_ya_no_cabe() -> None:
    mover_a(planificado_y_guardado(), 24)
    Almacen().guardar(
        EventoSemanal(nombre="Cita", dias_semana={0}, tipo="ocupado", inicio=time(18), fin=time(19))
    )
    app = pulsar(mi_dia(), "volver_a_planificar")
    assert "choca con «Cita»" in avisos(app) and "Se soltó" in avisos(app)


def test_planificar_de_la_barra_lateral_sigue_siendo_desde_cero() -> None:
    mover_a(planificado_y_guardado(), 24)
    app = pulsar(pulsar(mi_dia(), "planificar"), "guardar_plan")
    assert Almacen().plan_guardado(LUNES).fijadas == {}


# --- De punta a punta --------------------------------------------------------


def test_planificar_guardar_mover_reiniciar_y_reabrir(monkeypatch: pytest.MonkeyPatch) -> None:
    almacen = Almacen()
    informe = {
        "id": "informe", "nombre": "Informe", "duracion": 3, "prioridad": 4,
        "plazo": "2026-12-14T20:00", "ventanas": [[4, 28]],
    }
    almacen.registrar_cambios(LUNES, {}, {"tareas": [informe]})

    app = mover_a(planificado_y_guardado(), 24)
    antes = Almacen().plan_guardado(LUNES)
    assert antes.fijadas == {TAREA: 24}
    assert len(antes.plan.asignaciones) == 2

    def prohibido(*_: object, **__: object) -> None:
        raise AssertionError("reabrir un plan guardado no debe calcular nada")

    monkeypatch.setattr(ejecucion, "resolver_dia", prohibido)
    monkeypatch.setattr(riesgo, "simular_riesgo", prohibido)
    monkeypatch.setattr(dias_guardados, "replanificar", prohibido)
    app = mi_dia()  # una app nueva: solo queda lo que está en la base
    assert not app.exception
    assert "resultado" not in app.session_state
    assert Almacen().plan_guardado(LUNES) == antes
    assert "cambió después" not in avisos(app)
    assert app.metric[0].value == "2 de 2"
    assert any("Repaso" in m.value and "📌" in m.value for m in app.markdown)
    assert menus(app)[TAREA] == ["Mover", "Quitar del plan", "Soltar"]
