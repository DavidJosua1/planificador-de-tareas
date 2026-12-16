"""Preferencias aprendidas de las ediciones del plan."""

from datetime import date, datetime
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from planificador import dias_guardados as dg
from planificador import preferencias as pr
from planificador.almacen import Almacen, PlanGuardado, TareaFrecuente
from planificador.energia import curva_energia
from planificador.modelos import Asignacion, Configuracion, Dia, Plan, cargar_dia
from planificador.rutina import armar_dia

APP = str(Path(__file__).parent.parent / "app.py")
LUNES = date(2026, 12, 14)
CURVA = curva_energia(Configuracion())
PICO = max(range(len(CURVA)), key=CURVA.__getitem__)
VALLE = min(range(len(CURVA)), key=CURVA.__getitem__)


def guardado(inicio: int, energia: str = "alta", fijadas: dict | None = None,
             quitadas: list[str] | None = None, duracion: int = 1) -> PlanGuardado:
    datos = {"fecha": LUNES.isoformat(), "tareas": [
        {"id": "a", "nombre": "A", "duracion": duracion, "prioridad": 3, "energia": energia}
    ]}
    return PlanGuardado(
        datos=datos, dia=Dia.model_validate(datos),
        plan=Plan(estado="FEASIBLE", asignaciones=[Asignacion(id_tarea="a", inicio=inicio, fin=inicio + duracion)]),
        riesgo={}, solver="edf", segundos=0, fijadas=fijadas or {}, quitadas=quitadas or [],
    )


def mover(desde: int, hasta: int, energia: str = "alta") -> dict[str, float]:
    return dict(pr.senales(guardado(desde, energia), guardado(hasta, energia, {"a": hasta})))


def test_mover_a_mas_energia_sube_el_peso_de_la_energia() -> None:
    assert mover(VALLE, PICO)["w_energia"] == pr.SUBIR


def test_mover_a_menos_energia_lo_baja() -> None:
    assert mover(PICO, VALLE)["w_energia"] == pr.BAJAR


def test_una_tarea_de_energia_baja_no_dice_nada_de_la_energia() -> None:
    assert "w_energia" not in mover(VALLE, PICO, "baja")


@pytest.mark.parametrize(("desde", "hasta", "esperado"), [(20, 4, pr.SUBIR), (4, 20, pr.BAJAR)])
def test_mover_antes_o_despues_mueve_el_peso_de_la_prioridad(desde, hasta, esperado) -> None:
    assert mover(desde, hasta)["w_prioridad"] == esperado


def test_un_plan_que_no_cambio_no_ensena_nada() -> None:
    assert pr.senales(guardado(4), guardado(4)) == []


@pytest.mark.parametrize(("duracion", "ensena"), [(2, False), (4, True), (6, True)])
def test_quitar_algo_de_una_racha_larga_sube_el_descanso(duracion: int, ensena: bool) -> None:
    senales = pr.senales(guardado(4, duracion=duracion), guardado(4, quitadas=["a"], duracion=duracion))
    assert (senales == [("w_descanso", pr.SUBIR)]) == ensena


def test_media_movil() -> None:
    assert pr.actualizar(pr.neutras(), "w_energia", 1.5)["w_energia"] == pytest.approx(1.075)


@pytest.mark.parametrize(("objetivo", "limite"), [(100.0, pr.MAXIMO), (0.0, pr.MINIMO)])
def test_por_mas_que_se_repita_no_sale_de_los_limites(objetivo: float, limite: float) -> None:
    m = pr.neutras()
    for _ in range(500):
        m = pr.actualizar(m, "w_descanso", objetivo)
    assert m["w_descanso"] == pytest.approx(limite)


@pytest.mark.parametrize("ruta", sorted((Path(APP).parent / "datos/ejemplos").glob("*.json")), ids=lambda r: r.stem)
def test_sin_nada_aprendido_el_dia_es_el_mismo(ruta: Path) -> None:
    dia = cargar_dia(ruta)
    assert pr.aplicar(dia, pr.vigentes(Almacen())) is dia


def test_aplicar_escala_los_pesos() -> None:
    conf = pr.aplicar(guardado(4).dia, {"w_energia": 1.2, "w_prioridad": 1.0, "w_descanso": 2.0}).configuracion
    assert (conf.w_energia, conf.w_prioridad, conf.w_descanso) == pytest.approx((3.6, 0.3, 0.4))


def test_la_energia_nunca_pesa_menos_que_la_prioridad() -> None:
    dia = guardado(4).dia
    dia = dia.model_copy(update={"configuracion": dia.configuracion.model_copy(update={"w_energia": 0.4})})
    conf = pr.aplicar(dia, {"w_energia": 0.5, "w_prioridad": 2.0, "w_descanso": 1.0}).configuracion
    assert conf.w_energia >= conf.w_prioridad


def test_aprender_persiste_y_se_puede_olvidar() -> None:
    a = Almacen()
    pr.aprender(a, guardado(VALLE), guardado(PICO, fijadas={"a": PICO}))
    assert pr.leer(a)["w_energia"] > 1
    pr.olvidar(a)
    assert pr.leer(a) == pr.neutras()


def test_apagadas_no_se_usan() -> None:
    a = Almacen()
    pr.aprender(a, guardado(VALLE), guardado(PICO, fijadas={"a": PICO}))
    pr.usar(a, False)
    assert pr.vigentes(a) == pr.neutras() != pr.leer(a)


def test_descripcion() -> None:
    assert pr.descripcion({"w_energia": 1.15, "w_prioridad": 1.0, "w_descanso": 0.8}) == [
        "Le doy más peso a la hora de más energía (+15%).",
        "Le doy menos peso a no juntar mucho trabajo seguido (-20%).",
    ]


# --- En la interfaz ----------------------------------------------------------


@pytest.fixture
def con_plan(monkeypatch: pytest.MonkeyPatch) -> Almacen:
    monkeypatch.setattr(dg, "reloj", lambda: datetime(2026, 12, 12, 7))
    a = Almacen()
    a.guardar(TareaFrecuente(nombre="Leer", duracion=2, dias_semana={0}, energia="alta"))
    datos = armar_dia(LUNES, a)
    a.guardar_plan(PlanGuardado(
        datos=datos, dia=Dia.model_validate(datos),
        plan=Plan(estado="FEASIBLE", asignaciones=[Asignacion(id_tarea="recurrente-1", inicio=VALLE, fin=VALLE + 2)]),
        riesgo={}, solver="edf", segundos=0,
    ))
    return a


def abrir_mover() -> AppTest:
    app = AppTest.from_file(APP, default_timeout=120).run()
    app.selectbox(key="origen").set_value("Mi día").run()
    app.date_input(key=f"fecha_{app.session_state['version']}").set_value(LUNES).run()
    menu = next(m for m in app.get("menu_button") if m.key == "menu_plan_recurrente-1")
    app = menu.click("Mover").run()
    n = app.session_state["dialogo"][3]
    return app.selectbox(key=f"plan_dialogo_{n}_hora").set_value(PICO).run()


def test_un_movimiento_guardado_se_aprende(con_plan: Almacen) -> None:
    app = abrir_mover()
    app.button(key=f"plan_dialogo_{app.session_state['dialogo'][3]}_aceptar").click().run()
    assert pr.leer(con_plan) != pr.neutras()


def test_un_movimiento_cancelado_no_se_aprende(con_plan: Almacen) -> None:
    app = abrir_mover()
    app.button(key=f"plan_dialogo_{app.session_state['dialogo'][3]}_cancelar").click().run()
    assert pr.leer(con_plan) == pr.neutras()
