"""Planificar con las duraciones aprendidas."""

from datetime import date, datetime, time
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from planificador import dias_guardados as dg
from planificador import duraciones
from planificador.almacen import Almacen, Hecha, TareaFrecuente
from planificador.ejecucion import con_modo_reproducible, resolver_dia
from planificador.modelos import Dia, cargar_dia
from planificador.riesgo import simular_riesgo

APP = str(Path(__file__).parent.parent / "app.py")
EJEMPLOS = sorted((Path(__file__).parent.parent / "datos" / "ejemplos").glob("*.json"))
LUNES = date(2026, 12, 14)


def dia_con(*tareas: dict, **campos) -> Dia:
    return Dia.model_validate({"fecha": LUNES.isoformat(), "tareas": list(tareas), **campos})


def t(id_: str = "a", duracion: int = 2, **campos) -> dict:
    return {"id": id_, "nombre": id_.upper(), "duracion": duracion, "prioridad": 3,
            "categoria": "estudio", **campos}


@pytest.mark.parametrize("ruta", EJEMPLOS, ids=lambda r: r.stem)
def test_con_la_base_vacia_los_ejemplos_dan_el_mismo_plan_y_riesgo(ruta: Path) -> None:
    dia = con_modo_reproducible(cargar_dia(ruta), True)
    factores = duraciones.factores_del_historial(Almacen())
    assert factores == {}
    esperado = resolver_dia(dia, "edf").plan
    riesgo = (
        simular_riesgo(esperado, dia.tareas, dia.eventos, dia.configuracion)
        if esperado.estado in ("OPTIMAL", "FEASIBLE") else {}
    )
    obtenido = duraciones.resolver(dia, factores, "edf", 1000)
    assert obtenido.dia == dia
    assert obtenido.ejecucion.plan == esperado
    assert obtenido.riesgo == riesgo


def test_con_cpsat_reproducible_tambien() -> None:
    dia = con_modo_reproducible(cargar_dia(EJEMPLOS[0].parent / "dia_pequeno.json"), True)
    assert duraciones.resolver(dia, {}, "cpsat", 1000).ejecucion.plan == resolver_dia(dia).plan


def test_corrige_la_categoria_con_factor() -> None:
    p = duraciones.preparar(dia_con(t(), t("b", categoria="otra")), {"estudio": 1.5})
    assert [x.duracion for x in p.dia.tareas] == [3, 2]
    assert p.estimadas == {"a": 2} and p.avisos == []


@pytest.mark.parametrize(
    ("tarea", "motivo"),
    [
        (t(duracion=5), "pasaría el tope de 3 h"),
        (t(ventanas=[[4, 6]]), "no cabría en su horario permitido"),
        (t(plazo=2, plazo_duro=True), "plazo obligatorio"),
    ],
    ids=["tope", "ventana", "plazo"],
)
def test_si_la_correccion_no_cabe_se_usa_la_estimacion_y_se_avisa(tarea: dict, motivo: str) -> None:
    dia = dia_con(tarea)
    p = duraciones.preparar(dia, {"estudio": 1.5})
    assert p.dia.tareas == dia.tareas and p.estimadas == {}
    assert motivo in p.avisos[0] and "tu estimación" in p.avisos[0]


def test_las_pausas_y_las_de_horario_fijo_no_se_corrigen() -> None:
    pausa = t("pausa-fija-1", categoria="descanso", obligatoria=True, ventanas=[[10, 12]],
              plazo=12, plazo_duro=True)
    fija = t("recurrente-1", obligatoria=True, ventanas=[[20, 22]], plazo=22, plazo_duro=True)
    p = duraciones.preparar(dia_con(pausa, fija), {"estudio": 2.0, "descanso": 2.0})
    assert [x.duracion for x in p.dia.tareas] == [2, 2]


def test_el_riesgo_usa_la_estimada_original_con_el_factor() -> None:
    dia = dia_con(t(plazo=10), configuracion={"sigma_duracion": 0})
    r = duraciones.resolver(dia, {"estudio": 2.0}, "edf", 1000)
    (a,) = r.ejecucion.plan.asignaciones
    assert a.fin - a.inicio == 4
    esperado = simular_riesgo(r.ejecucion.plan, dia.tareas, [], dia.configuracion, {"estudio": 2.0})
    assert r.riesgo == esperado


def test_si_corregidas_no_hay_plan_se_entrega_el_de_las_estimadas() -> None:
    conf = {"num_franjas": 9, "max_franjas_seguidas": None}
    dia = dia_con(t("a", 4, obligatoria=True), t("b", 4, obligatoria=True), configuracion=conf)
    r = duraciones.resolver(dia, {"estudio": 1.5}, "cpsat", 1000)
    assert r.ejecucion.plan.estado == "OPTIMAL"
    assert r.estimadas == {}
    assert "usa tus estimaciones" in r.ejecucion.plan.avisos[-1]


# --- En la interfaz ----------------------------------------------------------


@pytest.fixture
def historial() -> Almacen:
    a = Almacen()
    a.guardar(TareaFrecuente(nombre="Repaso", duracion=2, dias_semana={0}, categoria="estudio"))
    for i in range(3):
        a.marcar_hecha(Hecha(fecha=date(2026, 12, 7), id_tarea=f"h{i}", nombre="x",
                             categoria="estudio", estimada=2, real=4))
    return a


def mi_dia() -> AppTest:
    app = AppTest.from_file(APP, default_timeout=120).run()
    app.selectbox(key="origen").set_value("Mi día").run()
    return app.date_input(key=f"fecha_{app.session_state['version']}").set_value(LUNES).run()


def pulsar(app: AppTest, clave: str) -> AppTest:
    app = app.button(key=clave).click().run()
    assert not app.exception
    return app


def test_el_interruptor_esta_encendido(historial: Almacen) -> None:
    assert mi_dia().toggle(key="usar_aprendidas").value


def test_el_plan_usa_la_duracion_aprendida(historial: Almacen) -> None:
    resultado = pulsar(mi_dia(), "planificar").session_state["resultado"]
    (a,) = resultado["ejecucion"].plan.asignaciones
    assert a.fin - a.inicio == 4


def test_apagado_usa_la_estimacion(historial: Almacen) -> None:
    app = mi_dia().toggle(key="usar_aprendidas").set_value(False).run()
    (a,) = pulsar(app, "planificar").session_state["resultado"]["ejecucion"].plan.asignaciones
    assert a.fin - a.inicio == 2


def test_con_menos_registros_no_cambia_nada() -> None:
    a = Almacen()
    a.guardar(TareaFrecuente(nombre="Repaso", duracion=2, dias_semana={0}, categoria="estudio"))
    a.marcar_hecha(Hecha(fecha=date(2026, 12, 7), id_tarea="h", nombre="x",
                         categoria="estudio", estimada=2, real=8))
    (x,) = pulsar(mi_dia(), "planificar").session_state["resultado"]["ejecucion"].plan.asignaciones
    assert x.fin - x.inicio == 2


def test_al_guardar_y_mover_se_conservan_estimadas_y_factores(
    historial: Almacen, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(dg, "reloj", lambda: datetime(2026, 12, 12, 7))
    pulsar(pulsar(mi_dia(), "planificar"), "guardar_plan")
    guardado = historial.plan_guardado(LUNES)
    assert guardado.estimadas == {"recurrente-1": 2} and guardado.factores == {"estudio": 2.0}
    nuevo = dg.mover(guardado, "recurrente-1", 20)
    assert nuevo.estimadas == guardado.estimadas and nuevo.factores == guardado.factores
    assert nuevo.plan.asignaciones[0].fin == 24
