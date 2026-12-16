"""La pestaña «Día»: diálogos, «Solo este día» frente a «Todos los días» y restaurar."""

from datetime import date, time
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from planificador import rutina
from planificador.almacen import Almacen, EventoSemanal, TareaFrecuente

APP = str(Path(__file__).parent.parent / "app.py")
LUNES = date(2026, 12, 14)
OTRO_LUNES = date(2026, 12, 21)
TAREA = "recurrente-1"
EVENTO = "clase-1"


def mi_dia() -> AppTest:
    app = AppTest.from_file(APP, default_timeout=120).run()
    app.selectbox(key="origen").set_value("Mi día").run()
    return app.date_input(key=f"fecha_{app.session_state['version']}").set_value(LUNES).run()


def pulsar(app: AppTest, etiqueta: str) -> AppTest:
    app = next(b for b in app.button if b.label == etiqueta).click().run()
    assert not app.exception
    return app


def menu(app: AppTest, seccion: str, id_: str) -> list[str]:
    caja = next(m for m in app.get("menu_button") if m.key == f"menu_dia_{seccion}_{id_}")
    return list(caja.options)


def elegir(app: AppTest, seccion: str, id_: str, accion: str) -> AppTest:
    caja = next(m for m in app.get("menu_button") if m.key == f"menu_dia_{seccion}_{id_}")
    app = caja.click(accion).run()
    assert not app.exception
    return app


def campo(app: AppTest, nombre: str, tipo: str = "tarea") -> str:
    return f"dia_{tipo}_{app.session_state['dialogo'][3]}_{nombre}"


def renombrar_hoy(app: AppTest, nombre: str) -> AppTest:
    app = pulsar(elegir(app, "tareas", TAREA, "Editar"), "Solo este día")
    app.text_input(key=campo(app, "nombre")).set_value(nombre)
    return pulsar(app, "Guardar")


def marcas(app: AppTest) -> list[str]:
    return [m.value for m in app.markdown if "hoy" in m.value and m.value.startswith("**")]


@pytest.fixture
def repaso() -> TareaFrecuente:
    return Almacen().guardar(TareaFrecuente(nombre="Repaso", duracion=2, dias_semana={0}))


@pytest.fixture
def trabajo() -> EventoSemanal:
    return Almacen().guardar(
        EventoSemanal(
            nombre="Trabajo", dias_semana={0}, tipo="ocupado", inicio=time(9), fin=time(12)
        )
    )


@pytest.mark.parametrize("accion", ["Editar", "Eliminar"])
def test_lo_guardado_pregunta_el_alcance(repaso: TareaFrecuente, accion: str) -> None:
    app = elegir(mi_dia(), "tareas", TAREA, accion)
    botones = {b.label for b in app.button}
    assert {"Solo este día", "Todos los días", "Cancelar"} <= botones


def test_cancelar_no_cambia_nada(repaso: TareaFrecuente) -> None:
    app = pulsar(elegir(mi_dia(), "tareas", TAREA, "Eliminar"), "Cancelar")
    assert Almacen().listar(TareaFrecuente) == [repaso]
    assert Almacen().quitados(LUNES)["tareas"] == set()


def test_editar_solo_este_dia(repaso: TareaFrecuente) -> None:
    app = renombrar_hoy(mi_dia(), "Repaso corto")
    assert marcas(app) == ["**Repaso corto** · editada hoy"]
    assert Almacen().listar(TareaFrecuente) == [repaso]
    assert rutina.armar_dia(OTRO_LUNES, Almacen())["tareas"][0]["nombre"] == "Repaso"


def test_la_edicion_sobrevive_a_reiniciar(repaso: TareaFrecuente) -> None:
    renombrar_hoy(mi_dia(), "Repaso corto")
    assert marcas(mi_dia()) == ["**Repaso corto** · editada hoy"]


def test_guardar_sin_cambiar_nada_no_la_marca(repaso: TareaFrecuente) -> None:
    app = pulsar(elegir(mi_dia(), "tareas", TAREA, "Editar"), "Solo este día")
    pulsar(app, "Guardar")
    assert Almacen().editados(LUNES) == {}


def test_restaurar_solo_aparece_en_lo_editado(repaso: TareaFrecuente) -> None:
    app = mi_dia()
    assert menu(app, "tareas", TAREA) == ["Editar", "Eliminar"]
    app = renombrar_hoy(app, "Repaso corto")
    assert menu(app, "tareas", TAREA) == ["Editar", "Eliminar", "Restaurar original"]


def test_restaurar_original(repaso: TareaFrecuente) -> None:
    app = renombrar_hoy(mi_dia(), "Repaso corto")
    app = pulsar(elegir(app, "tareas", TAREA, "Restaurar original"), "Restaurar original")
    assert [t["nombre"] for t in app.session_state["datos"]["tareas"]] == ["Repaso"]
    assert marcas(app) == []


def test_volver_a_armar_no_toca_lo_editado(repaso: TareaFrecuente) -> None:
    Almacen().guardar(TareaFrecuente(nombre="Gimnasio", duracion=2, dias_semana={0}))
    app = renombrar_hoy(mi_dia(), "Repaso corto")
    app = pulsar(elegir(app, "tareas", "recurrente-2", "Eliminar"), "Solo este día")
    app = pulsar(app, "Volver a armar")
    nombres = sorted(t["nombre"] for t in app.session_state["datos"]["tareas"])
    assert nombres == ["Gimnasio", "Repaso corto"]


def test_editar_todos_los_dias_cambia_la_tarea_frecuente(repaso: TareaFrecuente) -> None:
    app = pulsar(elegir(mi_dia(), "tareas", TAREA, "Editar"), "Todos los días")
    clave = f"frecuente_{app.session_state['dialogo'][3]}_nombre"
    assert app.text_input(key=clave).value == "Repaso"
    app.text_input(key=clave).set_value("Repaso general")
    app = pulsar(app, "Guardar")
    assert Almacen().listar(TareaFrecuente) == [
        repaso.model_copy(update={"nombre": "Repaso general"})
    ]
    assert Almacen().editados(LUNES) == {}


def test_editar_todos_descarta_lo_de_hoy_solo_al_guardar(repaso: TareaFrecuente) -> None:
    app = renombrar_hoy(mi_dia(), "Repaso corto")
    app = pulsar(elegir(app, "tareas", TAREA, "Editar"), "Todos los días")
    app = pulsar(app, "Cancelar")
    assert TAREA in Almacen().editados(LUNES)
    app = pulsar(elegir(app, "tareas", TAREA, "Editar"), "Todos los días")
    app = pulsar(app, "Guardar")
    assert Almacen().editados(LUNES) == {}


def test_eliminar_solo_este_dia(repaso: TareaFrecuente) -> None:
    app = pulsar(elegir(mi_dia(), "tareas", TAREA, "Eliminar"), "Solo este día")
    assert app.session_state["datos"]["tareas"] == []
    assert Almacen().listar(TareaFrecuente) == [repaso]


def test_eliminar_todos_los_dias(repaso: TareaFrecuente) -> None:
    app = renombrar_hoy(mi_dia(), "Repaso corto")
    app = pulsar(elegir(app, "tareas", TAREA, "Eliminar"), "Todos los días")
    assert app.session_state["datos"]["tareas"] == []
    assert Almacen().listar(TareaFrecuente) == []
    assert Almacen().editados(LUNES) == {}


def test_eliminar_todos_los_dias_borra_lo_editado_en_otras_fechas(repaso: TareaFrecuente) -> None:
    almacen = Almacen()
    antes = rutina.armar_dia(OTRO_LUNES, almacen)
    despues = {**antes, "tareas": [{**antes["tareas"][0], "nombre": "Repaso del 21"}]}
    almacen.registrar_cambios(OTRO_LUNES, antes, despues)
    pulsar(elegir(mi_dia(), "tareas", TAREA, "Eliminar"), "Todos los días")
    assert almacen.editados(OTRO_LUNES) == {}
    assert rutina.armar_dia(OTRO_LUNES, almacen)["tareas"] == []


def test_editar_un_evento_solo_hoy(trabajo: EventoSemanal) -> None:
    app = pulsar(elegir(mi_dia(), "eventos", EVENTO, "Editar"), "Solo este día")
    app.time_input(key=campo(app, "fin", "evento")).set_value(time(11))
    app = pulsar(app, "Guardar")
    assert app.session_state["datos"]["eventos"][0]["fin"] == "11:00"
    assert marcas(app) == ["**Trabajo** · editado hoy"]
    assert Almacen().listar(EventoSemanal) == [trabajo]


def test_un_evento_puede_ser_pausa_solo_hoy_y_restaurarse(trabajo: EventoSemanal) -> None:
    app = pulsar(elegir(mi_dia(), "eventos", EVENTO, "Editar"), "Solo este día")
    app.selectbox(key=campo(app, "tipo", "evento")).set_value("pausa")
    app = pulsar(app, "Guardar")
    assert marcas(app) == ["**Trabajo** · pausa · editado hoy"]
    app = pulsar(elegir(app, "eventos", EVENTO, "Restaurar original"), "Restaurar original")
    assert [e["id"] for e in app.session_state["datos"]["eventos"]] == [EVENTO]


def test_editar_un_evento_en_todos_los_dias(trabajo: EventoSemanal) -> None:
    app = pulsar(elegir(mi_dia(), "eventos", EVENTO, "Editar"), "Todos los días")
    clave = f"evento_guardado_{app.session_state['dialogo'][3]}_nombre"
    app.text_input(key=clave).set_value("Oficina")
    pulsar(app, "Guardar")
    assert Almacen().listar(EventoSemanal) == [trabajo.model_copy(update={"nombre": "Oficina"})]


@pytest.mark.parametrize(
    ("boton", "quedan"), [("Solo este día", 1), ("Todos los días", 0)]
)
def test_eliminar_un_evento(trabajo: EventoSemanal, boton: str, quedan: int) -> None:
    app = pulsar(elegir(mi_dia(), "eventos", EVENTO, "Eliminar"), boton)
    assert app.session_state["datos"]["eventos"] == []
    assert len(Almacen().listar(EventoSemanal)) == quedan


def test_agregar_una_pausa_al_dia() -> None:
    app = pulsar(mi_dia(), "Agregar evento")
    app.text_input(key=campo(app, "nombre", "evento")).set_value("Siesta")
    app.selectbox(key=campo(app, "tipo", "evento")).set_value("pausa")
    app = pulsar(app, "Guardar")
    (pausa,) = app.session_state["datos"]["tareas"]
    assert rutina.es_pausa(pausa)
    assert any(m.value == "**Siesta** · pausa" for m in app.markdown)


def test_el_tipo_es_obligatorio_al_agregar() -> None:
    app = pulsar(mi_dia(), "Agregar evento")
    app.text_input(key=campo(app, "nombre", "evento")).set_value("Cita")
    app = pulsar(app, "Guardar")
    assert any("elige el tipo de evento" in e.value for e in app.error)
    assert "dialogo" in app.session_state


def test_lo_agregado_a_mano_no_pregunta_el_alcance() -> None:
    app = pulsar(mi_dia(), "Agregar tarea")
    app.text_input(key=campo(app, "nombre")).set_value("Comprar libro")
    app = pulsar(app, "Guardar")
    id_ = app.session_state["datos"]["tareas"][0]["id"]
    app = elegir(app, "tareas", id_, "Editar")
    assert "Todos los días" not in {b.label for b in app.button}
    app.text_input(key=campo(app, "nombre")).set_value("Comprar cuaderno")
    app = pulsar(app, "Guardar")
    assert [t["nombre"] for t in app.session_state["datos"]["tareas"]] == ["Comprar cuaderno"]
    assert Almacen().editados(LUNES) == {}


def test_en_un_ejemplo_se_edita_sin_preguntar_ni_guardar() -> None:
    app = AppTest.from_file(APP, default_timeout=120).run()
    app = elegir(app, "tareas", "ordenar", "Editar")
    app.text_input(key=campo(app, "nombre")).set_value("Ordenar todo")
    app = pulsar(app, "Guardar")
    tarea = next(t for t in app.session_state["datos"]["tareas"] if t["id"] == "ordenar")
    assert tarea["nombre"] == "Ordenar todo"
    assert Almacen().editados(date.fromisoformat(app.session_state["datos"]["fecha"])) == {}


def test_partir_de_una_tarea_frecuente_llena_el_formulario() -> None:
    Almacen().guardar(
        TareaFrecuente(nombre="Leer paper", duracion=3, prioridad=5, horario="opcional",
                       desde=time(16), hasta=time(21))
    )
    app = pulsar(mi_dia(), "Agregar tarea")
    app.checkbox(key=campo(app, "partir")).check().run()
    p = f"{campo(app, 'de')}_1"
    assert app.text_input(key=f"{p}_nombre").value == "Leer paper"
    assert app.time_input(key=f"{p}_desde").value == time(16)
    app = pulsar(app, "Guardar")
    (tarea,) = app.session_state["datos"]["tareas"]
    assert (tarea["duracion"], tarea["prioridad"]) == (3, 5)


def test_sin_tareas_frecuentes_no_se_ofrece_partir_de_una() -> None:
    app = pulsar(mi_dia(), "Agregar tarea")
    assert "Partir de una tarea frecuente" not in {c.label for c in app.checkbox}


def test_una_fija_muestra_su_hora_y_no_su_plazo_interno() -> None:
    Almacen().guardar(
        TareaFrecuente(nombre="Gimnasio", duracion=2, dias_semana={0}, horario="fijo", hora=time(19))
    )
    textos = [m.value for m in mi_dia().markdown]
    assert any("a las 19:00" in t for t in textos)
    assert not any("vence" in t for t in textos)
