"""La interfaz de `app.py`, ejecutada sin navegador con `AppTest`."""

from datetime import time
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from planificador import presentacion as vista

RAIZ = Path(__file__).parent.parent
EJEMPLOS = sorted(r.name for r in (RAIZ / "datos" / "ejemplos").glob("*.json"))


@pytest.fixture
def app() -> AppTest:
    return AppTest.from_file(str(RAIZ / "app.py"), default_timeout=120).run()


def tabla(app: AppTest, columna: str):
    """La tabla que tiene esa columna, o None."""
    return next((d.value for d in app.dataframe if columna in d.value.columns), None)


def pulsar(app: AppTest, etiqueta: str) -> AppTest:
    return next(b for b in app.button if b.label == etiqueta).click().run()


def indicadores(app: AppTest) -> dict[str, str]:
    return {m.label: m.value for m in app.metric}


def filas(app: AppTest, seccion: str) -> list[str]:
    """Los ids de las filas de la pestaña Día: cada una tiene su menú «⋯»."""
    prefijo = f"menu_dia_{seccion}_"
    claves = [m.key or "" for m in app.get("menu_button")]
    return [c.removeprefix(prefijo) for c in claves if c.startswith(prefijo)]


def agregar_tarea(app: AppTest, nombre: str, **valores) -> AppTest:
    pulsar(app, "Agregar tarea")
    p = f"dia_tarea_{app.session_state['dialogo'][3]}"
    app.text_input(key=f"{p}_nombre").set_value(nombre)
    casillas = [campo for campo in valores if campo.startswith("con_")]
    for campo in casillas:  # sus campos solo existen después de marcarlas
        app.checkbox(key=f"{p}_{campo}").set_value(valores[campo])
    if casillas:
        app.run()
    for campo, valor in valores.items():
        clave = f"{p}_{campo}"
        if campo.startswith("con_") or campo in ("duro", "obligatoria"):
            app.checkbox(key=clave).set_value(valor)
        elif campo == "hora":
            app.time_input(key=clave).set_value(valor)
        elif campo == "horas":
            app.number_input(key=clave).set_value(valor)
    return pulsar(app, "Guardar")


def agregar_evento(app: AppTest, nombre: str, inicio: time, fin: time) -> AppTest:
    pulsar(app, "Agregar evento")
    p = f"dia_evento_{app.session_state['dialogo'][3]}"
    app.text_input(key=f"{p}_nombre").set_value(nombre)
    app.time_input(key=f"{p}_inicio").set_value(inicio)
    app.time_input(key=f"{p}_fin").set_value(fin)
    app.selectbox(key=f"{p}_tipo").set_value("ocupado")
    return pulsar(app, "Guardar")


def test_arranca_con_cpsat_y_el_dia_universitario(app: AppTest) -> None:
    assert not app.exception
    assert app.selectbox(key="solver").value == "cpsat"
    assert app.selectbox(key="origen").value == "dia_universitario.json"
    assert len(filas(app, "tareas")) == 10
    assert len(app.get("download_button")) == 1


@pytest.mark.parametrize("ejemplo", [e for e in EJEMPLOS if "infactible" not in e])
def test_cada_ejemplo_muestra_plan_riesgo_y_omitidas(app: AppTest, ejemplo: str) -> None:
    app.selectbox(key="origen").set_value(ejemplo).run()
    app.button(key="planificar").click().run()
    assert not app.exception
    assert app.caption[0].value.startswith("CP-SAT · OPTIMAL")
    assert list(tabla(app, "Probabilidad").columns) == ["Tarea", "Vence", "Probabilidad", "Estado"]
    subtitulos = [s.value for s in app.subheader]
    assert "Tareas que quedaron fuera" in subtitulos


def test_el_dia_infactible_se_explica_con_el_flujo_maximo(app: AppTest) -> None:
    app.selectbox(key="origen").set_value("dia_infactible.json").run()
    app.button(key="planificar").click().run()
    assert not app.exception
    assert "Causa: flujo máximo" in app.error[0].value
    assert "Faltan 2 franjas (1 h)" in app.error[0].value
    assert tabla(app, "Probabilidad") is None


def test_flujo_completo_desde_un_dia_vacio(app: AppTest) -> None:
    app.selectbox(key="origen").set_value("Día nuevo (vacío)").run()
    agregar_evento(app, "Clase de Cálculo", time(8, 0), time(10, 0))
    # Vence a las 07:00 y, con el sesgo, lo normal es que tarde más de una hora.
    agregar_tarea(app, "Informe", con_plazo=True, hora=time(7, 0), duro=True)
    assert not app.exception
    assert len(filas(app, "tareas")) == 1
    assert len(filas(app, "eventos")) == 1

    app.button(key="planificar").click().run()
    assert not app.exception
    riesgo = tabla(app, "Probabilidad")
    assert list(riesgo["Estado"]) == [vista.EN_RIESGO]
    assert any("en riesgo" in w.value for w in app.warning)
    assert indicadores(app)["Tareas en riesgo"] == "1"


def test_los_tres_indicadores_del_plan(app: AppTest) -> None:
    assert not app.metric  # sin plan no hay cifras
    app.button(key="planificar").click().run()
    ejecucion = app.session_state["resultado"]["ejecucion"]
    assert indicadores(app) == {
        "Tareas planificadas": f"{len(ejecucion.plan.asignaciones)} de 10",
        "Tareas en riesgo": "0",
        "Tiempo del solver": f"{ejecucion.segundos:.2f} s",
    }


def test_un_dia_sin_plan_no_muestra_indicadores(app: AppTest) -> None:
    app.selectbox(key="origen").set_value("dia_infactible.json").run()
    app.button(key="planificar").click().run()
    assert not app.metric


def test_los_errores_del_formulario_no_cambian_el_dia(app: AppTest) -> None:
    agregar_evento(app, "Choca", time(9, 0), time(11, 0))
    assert "se solapan" in app.error[0].value
    assert len(filas(app, "eventos")) == 3
    agregar_tarea(app, "")
    assert any("necesita un nombre" in e.value for e in app.error)
    assert len(filas(app, "tareas")) == 10


def test_dos_clics_en_planificar_dan_el_mismo_plan(app: AppTest) -> None:
    assert app.toggle(key="reproducible").value is True
    app.button(key="planificar").click().run()
    primero = app.session_state["resultado"]
    app.button(key="planificar").click().run()
    segundo = app.session_state["resultado"]

    assert segundo["ejecucion"] is not primero["ejecucion"]  # se resolvió de nuevo
    assert segundo["dia"].configuracion.reproducible
    assert segundo["ejecucion"].plan.estado == "OPTIMAL"
    assert segundo["ejecucion"].plan == primero["ejecucion"].plan
    assert segundo["riesgo"] == primero["riesgo"]


def test_apagar_el_modo_reproducible_descarta_el_plan(app: AppTest) -> None:
    app.button(key="planificar").click().run()
    app.toggle(key="reproducible").set_value(False).run()
    assert tabla(app, "Probabilidad") is None
    app.button(key="planificar").click().run()
    assert not app.session_state["resultado"]["dia"].configuracion.reproducible


def test_quitar_una_tarea_descarta_el_plan_anterior(app: AppTest) -> None:
    app.button(key="planificar").click().run()
    assert tabla(app, "Probabilidad") is not None
    menu = next(m for m in app.get("menu_button") if m.key == "menu_dia_tareas_ordenar")
    pulsar(menu.click("Eliminar").run(), "Eliminar")
    assert not app.exception
    assert len(filas(app, "tareas")) == 9
    assert tabla(app, "Probabilidad") is None


def test_cambiar_de_solver_descarta_el_plan_anterior(app: AppTest) -> None:
    app.button(key="planificar").click().run()
    app.selectbox(key="solver").set_value("edf").run()
    assert tabla(app, "Probabilidad") is None


def test_un_solver_del_curso_no_se_ejecuta_con_demasiadas_tareas(app: AppTest) -> None:
    agregar_tarea(app, "La undécima")
    app.selectbox(key="solver").set_value("backtracking").run()
    app.button(key="planificar").click().run()
    assert "hasta 10 tareas" in app.error[0].value
    assert any("La comparación se limita a 10" in i.value for i in app.info)


def test_la_comparacion_marca_las_corridas_cortadas(app: AppTest) -> None:
    assert app.number_input(key="limite_nodos").value == 200_000
    app.number_input(key="limite_nodos").set_value(1000).run()
    app.button(key="comparar").click().run()
    assert not app.exception
    filas = tabla(app, "Corrida")
    assert len(filas) == 5
    assert list(filas["Corrida"]).count(vista.CORTADA_POR_NODOS) == 3
    assert any("CORTADAS a los 1000 nodos" in w.value for w in app.warning)
