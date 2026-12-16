"""Las pestañas de datos guardados y la opción «Mi día», con `AppTest`."""

from datetime import date, time
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from planificador.almacen import Almacen, EventoSemanal, Hecha, TareaFrecuente

APP = str(Path(__file__).parent.parent / "app.py")
LUNES = date(2026, 12, 14)
MARTES = date(2026, 12, 15)


def abrir() -> AppTest:
    return AppTest.from_file(APP, default_timeout=120).run()


@pytest.fixture
def app() -> AppTest:
    return abrir()


def pulsar(app: AppTest, etiqueta: str) -> AppTest:
    app = next(b for b in app.button if b.label == etiqueta).click().run()
    assert not app.exception
    return app


def filas(app: AppTest, seccion: str) -> list[str]:
    """Los ids de las filas de la pestaña Día: cada una tiene su menú «⋯»."""
    prefijo = f"menu_dia_{seccion}_"
    claves = [m.key or "" for m in app.get("menu_button")]
    return [c.removeprefix(prefijo) for c in claves if c.startswith(prefijo)]


def nombres_de_eventos(app: AppTest) -> list[str]:
    """Los nombres de las filas de eventos y pausas de la pestaña Día."""
    datos = app.session_state["datos"]
    por_id = {e["id"]: e["nombre"] for e in [*datos["eventos"], *datos["tareas"]]}
    return [por_id[i] for i in filas(app, "eventos")]


def tabla(app: AppTest, columna: str):
    return next((d.value for d in app.dataframe if columna in d.value.columns), None)


def abrir_mi_dia(app: AppTest, fecha: date = LUNES) -> AppTest:
    app.selectbox(key="origen").set_value("Mi día").run()
    clave = f"fecha_{app.session_state['version']}"
    return app.date_input(key=clave).set_value(fecha).run()


def nombres(app: AppTest) -> list[str]:
    return [t["nombre"] for t in app.session_state["datos"]["tareas"]]


def recurrente(nombre: str = "Repaso", dia: int = 0) -> TareaFrecuente:
    return Almacen().guardar(TareaFrecuente(nombre=nombre, duracion=2, dias_semana={dia}))


def frecuente(**campos) -> TareaFrecuente:
    valores = {"nombre": "Leer paper", "duracion": 3, "horario": "opcional"}
    return Almacen().guardar(TareaFrecuente(**{**valores, **campos}))


def test_estan_las_pestanas_nuevas(app: AppTest) -> None:
    assert [t.label for t in app.tabs] == [
        "Día", "Plan", "Algoritmos del curso",
        "Tareas frecuentes", "Eventos fijos", "Historial",
    ]


def menu_de_tarea(app: AppTest, id_: int, accion: str) -> AppTest:
    caja = next(m for m in app.get("menu_button") if m.key == f"menu_tareas_{id_}")
    app = caja.click(accion).run()
    assert not app.exception
    return app


def campo(app: AppTest, nombre: str) -> str:
    return f"frecuente_{app.session_state['dialogo'][3]}_{nombre}"


def etiquetas_del_dialogo(app: AppTest) -> set[str]:
    """Etiquetas de los campos del formulario de tarea frecuente que se ven."""
    widgets = [*app.time_input, *app.checkbox, *app.multiselect]
    return {w.label for w in widgets if (w.key or "").startswith("frecuente_")}


def test_el_formulario_de_tarea_no_aparece_hasta_pedirlo(app: AppTest) -> None:
    assert not [t for t in app.text_input if (t.key or "").startswith("frecuente_")]
    app = pulsar(app, "Nueva tarea")
    assert [t for t in app.text_input if (t.key or "").startswith("frecuente_")]


def test_los_campos_opcionales_de_la_tarea_estan_ocultos(app: AppTest) -> None:
    app = pulsar(app, "Nueva tarea")
    assert etiquetas_del_dialogo(app) == {
        "Solo en un horario", "Tiene plazo", "La tarea es obligatoria"
    }


@pytest.mark.parametrize(
    ("casilla", "aparecen"),
    [
        ("con_ventana", {"Desde", "Hasta"}),
        ("con_plazo", {"Vence ese día a las", "El plazo es obligatorio (duro)"}),
    ],
)
def test_cada_casilla_muestra_solo_sus_campos(
    app: AppTest, casilla: str, aparecen: set[str]
) -> None:
    app = pulsar(app, "Nueva tarea")
    antes = etiquetas_del_dialogo(app)
    app.checkbox(key=campo(app, casilla)).check().run()
    assert etiquetas_del_dialogo(app) - antes == aparecen
    app.checkbox(key=campo(app, casilla)).uncheck().run()
    assert etiquetas_del_dialogo(app) == antes


def test_los_dias_solo_aparecen_si_se_repite(app: AppTest) -> None:
    app = pulsar(app, "Nueva tarea")
    app.radio(key=campo(app, "repetir")).set_value("Días de la semana").run()
    assert "Días de la semana" in etiquetas_del_dialogo(app)


def test_con_horario_fijo_solo_se_pide_la_hora(app: AppTest) -> None:
    app = pulsar(app, "Nueva tarea")
    app.selectbox(key=campo(app, "horario")).set_value("fijo").run()
    assert etiquetas_del_dialogo(app) == {"A las"}


def test_crear_una_tarea_frecuente_y_verla_tras_reiniciar(app: AppTest) -> None:
    app = pulsar(app, "Nueva tarea")
    app.text_input(key=campo(app, "nombre")).set_value("Gimnasio")
    app.radio(key=campo(app, "repetir")).set_value("Días de la semana").run()
    app.multiselect(key=campo(app, "dias")).set_value([0, 2])
    app = pulsar(app, "Guardar")
    (guardada,) = Almacen().listar(TareaFrecuente)
    assert (guardada.nombre, guardada.dias_semana, guardada.horario) == (
        "Gimnasio", {0, 2}, "flexible"
    )
    assert any(m.value == "**Gimnasio**" for m in abrir().markdown)


def test_una_tarea_sin_nombre_deja_el_dialogo_abierto(app: AppTest) -> None:
    app = pulsar(pulsar(app, "Nueva tarea"), "Guardar")
    assert any("ponle un nombre" in e.value for e in app.error)
    assert "dialogo" in app.session_state
    assert Almacen().listar(TareaFrecuente) == []


def test_editar_una_tarea_abre_el_dialogo_lleno_y_no_crea_otra() -> None:
    guardada = frecuente(horario="flexible", dias_semana={0}, desde=time(16), hasta=time(21))
    app = menu_de_tarea(abrir(), guardada.id, "Editar")
    assert app.text_input(key=campo(app, "nombre")).value == "Leer paper"
    assert app.time_input(key=campo(app, "desde")).value == time(16)
    app.text_input(key=campo(app, "nombre")).set_value("Leer libro")
    app.checkbox(key=campo(app, "activa")).uncheck()
    pulsar(app, "Guardar")
    assert Almacen().listar(TareaFrecuente) == [
        guardada.model_copy(update={"nombre": "Leer libro", "activa": False})
    ]


def test_el_menu_de_una_tarea_solo_tiene_editar_y_eliminar() -> None:
    frecuente()
    menus = [m for m in abrir().get("menu_button") if m.key.startswith("menu_tareas_")]
    assert [list(m.options) for m in menus] == [["Editar", "Eliminar"]]


def test_eliminar_una_tarea_pide_confirmacion_y_dice_que_afecta() -> None:
    guardada = frecuente(horario="flexible", dias_semana={1, 3})
    app = menu_de_tarea(abrir(), guardada.id, "Eliminar")
    assert any("se quita de todos los martes y jueves" in m.value for m in app.markdown)
    assert Almacen().listar(TareaFrecuente) == [guardada]
    pulsar(app, "Eliminar")
    assert Almacen().listar(TareaFrecuente) == []


def test_agregar_una_tarea_opcional_al_dia_abierto() -> None:
    frecuente()
    app = pulsar(pulsar(abrir(), "Agregar"), "Guardar")
    ultima = app.session_state["datos"]["tareas"][-1]
    assert (ultima["nombre"], ultima["duracion"]) == ("Leer paper", 3)


def test_una_tarea_que_se_repite_no_tiene_boton_de_agregar() -> None:
    frecuente(horario="flexible", dias_semana={0})
    assert not any(b.label == "Agregar al día" for b in abrir().button)


def test_los_campos_opcionales_de_agregar_tarea_estan_ocultos(app: AppTest) -> None:
    app = pulsar(app, "Agregar tarea")
    p = f"dia_tarea_{app.session_state['dialogo'][3]}"
    ocultos = {f"{p}_{c}" for c in ("fecha", "hora", "duro", "desde", "hasta")}

    def visibles() -> set[str]:
        return {w.key for w in [*app.time_input, *app.date_input, *app.checkbox]} & ocultos

    assert visibles() == set()
    app.checkbox(key=f"{p}_con_plazo").check().run()
    assert visibles() == {f"{p}_{c}" for c in ("fecha", "hora", "duro")}
    app.checkbox(key=f"{p}_con_plazo").uncheck().run()
    app.checkbox(key=f"{p}_con_ventana").check().run()
    assert visibles() == {f"{p}_{c}" for c in ("desde", "hasta")}


def evento_guardado(**campos) -> EventoSemanal:
    valores = {
        "nombre": "Trabajo", "dias_semana": {1}, "tipo": "ocupado",
        "inicio": time(9), "fin": time(12),
    }
    return Almacen().guardar(EventoSemanal(**{**valores, **campos}))


def menu(app: AppTest, id_: int, accion: str) -> AppTest:
    caja = next(m for m in app.get("menu_button") if m.key == f"menu_eventos_{id_}")
    app = caja.click(accion).run()
    assert not app.exception
    return app


def campo_de_evento(app: AppTest, campo: str) -> str:
    return f"evento_guardado_{app.session_state['dialogo'][3]}_{campo}"


def etiquetas(app: AppTest) -> set[str]:
    return {b.label for b in app.button}


def test_el_formulario_de_evento_no_aparece_hasta_pedirlo(app: AppTest) -> None:
    assert "dialogo" not in app.session_state
    assert not [t for t in app.text_input if (t.key or "").startswith("evento_guardado_")]
    app = pulsar(app, "Nuevo evento")
    assert [t for t in app.text_input if (t.key or "").startswith("evento_guardado_")]


def llenar_evento(app: AppTest, nombre: str, dias: list[int], tipo: str | None) -> AppTest:
    app.text_input(key=campo_de_evento(app, "nombre")).set_value(nombre)
    app.multiselect(key=campo_de_evento(app, "dias")).set_value(dias)
    if tipo:
        app.selectbox(key=campo_de_evento(app, "tipo")).set_value(tipo)
    return pulsar(app, "Guardar")


def test_crear_un_evento_sin_vigencia(app: AppTest) -> None:
    app = llenar_evento(pulsar(app, "Nuevo evento"), "Trabajo", [0], "ocupado")
    (guardado,) = Almacen().listar(EventoSemanal)
    assert guardado.nombre == "Trabajo"
    assert (guardado.vigente_desde, guardado.vigente_hasta) == (None, None)
    assert "dialogo" not in app.session_state


def test_crear_un_evento_de_varios_dias(app: AppTest) -> None:
    llenar_evento(pulsar(app, "Nuevo evento"), "Almuerzo", [0, 1, 2, 3, 4], "pausa")
    (guardado,) = Almacen().listar(EventoSemanal)
    assert (guardado.dias_semana, guardado.tipo) == ({0, 1, 2, 3, 4}, "pausa")


@pytest.mark.parametrize(
    ("dias", "tipo", "mensaje"),
    [([0], None, "elige el tipo de evento"), ([], "ocupado", "elige al menos un día")],
)
def test_el_tipo_y_los_dias_son_obligatorios(
    app: AppTest, dias: list[int], tipo: str | None, mensaje: str
) -> None:
    app = llenar_evento(pulsar(app, "Nuevo evento"), "Trabajo", dias, tipo)
    assert any(mensaje in e.value for e in app.error)
    assert Almacen().listar(EventoSemanal) == []


def test_las_fechas_de_vigencia_solo_aparecen_con_su_casilla(app: AppTest) -> None:
    app = pulsar(app, "Nuevo evento")
    assert "Vigente hasta" not in {d.label for d in app.date_input}
    app.checkbox(key=campo_de_evento(app, "con_hasta")).check().run()
    assert "Vigente hasta" in {d.label for d in app.date_input}
    assert "Vigente desde" not in {d.label for d in app.date_input}


def test_un_evento_que_se_solapa_deja_el_dialogo_abierto() -> None:
    evento_guardado(dias_semana={1}, inicio=time(8), fin=time(10))
    app = llenar_evento(pulsar(abrir(), "Nuevo evento"), "Cita", [1], "ocupado")
    assert any("se solapa con 'Trabajo'" in e.value for e in app.error)
    assert "dialogo" in app.session_state
    assert len(Almacen().listar(EventoSemanal)) == 1


def test_editar_abre_el_dialogo_lleno_y_no_crea_otro() -> None:
    guardado = evento_guardado(tipo="pausa", vigente_hasta=date(2030, 1, 31))
    app = menu(abrir(), guardado.id, "Editar")
    assert app.text_input(key=campo_de_evento(app, "nombre")).value == "Trabajo"
    assert app.selectbox(key=campo_de_evento(app, "tipo")).value == "pausa"
    assert app.date_input(key=campo_de_evento(app, "hasta")).value == date(2030, 1, 31)
    app.text_input(key=campo_de_evento(app, "nombre")).set_value("Oficina")
    pulsar(app, "Guardar")
    assert Almacen().listar(EventoSemanal) == [guardado.model_copy(update={"nombre": "Oficina"})]


def test_el_menu_solo_tiene_editar_y_eliminar() -> None:
    evento_guardado()
    menus = [m for m in abrir().get("menu_button") if m.key.startswith("menu_eventos_")]
    assert [list(m.options) for m in menus] == [["Editar", "Eliminar"]]


def test_eliminar_pide_confirmacion_y_dice_que_afecta() -> None:
    guardado = evento_guardado()
    app = menu(abrir(), guardado.id, "Eliminar")
    assert any("se quita de todos los martes" in m.value for m in app.markdown)
    assert Almacen().listar(EventoSemanal) == [guardado]
    pulsar(app, "Eliminar")
    assert Almacen().listar(EventoSemanal) == []


def test_cancelar_no_elimina() -> None:
    guardado = evento_guardado()
    app = pulsar(menu(abrir(), guardado.id, "Eliminar"), "Cancelar")
    assert Almacen().listar(EventoSemanal) == [guardado]
    assert "dialogo" not in app.session_state


def test_no_hay_selector_de_que_hacer_con_los_eventos() -> None:
    evento_guardado()
    app = abrir()
    assert not [s for s in app.selectbox if (s.key or "").startswith("elegir_horario")]


def test_un_descanso_se_ve_como_evento_y_no_como_tarea() -> None:
    evento_guardado(nombre="Almuerzo", dias_semana={0}, inicio=time(13), fin=time(14), tipo="pausa")
    recurrente()
    app = abrir_mi_dia(abrir())
    assert nombres_de_eventos(app) == ["Almuerzo"]
    assert len(filas(app, "tareas")) == 1
    app.button(key="planificar").click().run()
    assert not app.exception
    assert {m.label: m.value for m in app.metric}["Tareas planificadas"] == "1 de 1"


def test_el_historial_lista_y_deshace() -> None:
    Almacen().marcar_hecha(Hecha(fecha=LUNES, id_tarea="informe", nombre="Informe",
                                 categoria="estudio", estimada=2, real=3))
    app = abrir()
    assert list(tabla(app, "Tarea hecha")["Real (h)"]) == [1.5]
    caja = next(s for s in app.selectbox if (s.key or "").startswith("elegir_historial_"))
    pulsar(caja.set_value(0).run(), "Deshacer")
    assert Almacen().hechas() == []


def test_mi_dia_trae_lo_de_esa_fecha() -> None:
    recurrente("Repaso", dia=0)
    recurrente("Gimnasio", dia=1)
    app = abrir_mi_dia(abrir(), LUNES)
    assert nombres(app) == ["Repaso"]
    clave = f"fecha_{app.session_state['version']}"
    app.date_input(key=clave).set_value(MARTES).run()
    assert nombres(app) == ["Gimnasio"]


def test_mi_dia_se_actualiza_si_no_se_edito() -> None:
    app = abrir_mi_dia(abrir())
    assert nombres(app) == []
    recurrente()
    assert nombres(app.run()) == ["Repaso"]


def agregar_a_mano(app: AppTest, nombre: str) -> AppTest:
    app = pulsar(app, "Agregar tarea")
    app.text_input(key=f"dia_tarea_{app.session_state['dialogo'][3]}_nombre").set_value(nombre)
    return pulsar(app, "Guardar")


def menu_del_dia(app: AppTest, seccion: str, id_: str, accion: str) -> AppTest:
    caja = next(m for m in app.get("menu_button") if m.key == f"menu_dia_{seccion}_{id_}")
    app = caja.click(accion).run()
    assert not app.exception
    return app


def quitar_del_dia(app: AppTest, nombre: str) -> AppTest:
    id_ = next(t["id"] for t in app.session_state["datos"]["tareas"] if t["nombre"] == nombre)
    app = menu_del_dia(app, "tareas", id_, "Eliminar")
    return pulsar(app, "Solo este día" if id_.startswith("recurrente-") else "Eliminar")


def test_lo_agregado_a_mano_sobrevive_a_cambiar_de_origen() -> None:
    app = agregar_a_mano(abrir_mi_dia(abrir()), "Comprar libro")
    app.selectbox(key="origen").set_value("dia_pequeno.json").run()
    app.selectbox(key="origen").set_value("Mi día").run()
    assert nombres(app) == ["Comprar libro"]


def test_lo_agregado_a_mano_sobrevive_a_reiniciar_la_app() -> None:
    agregar_a_mano(abrir_mi_dia(abrir()), "Comprar libro")
    assert nombres(abrir_mi_dia(abrir())) == ["Comprar libro"]


def test_lo_agregado_a_mano_es_de_su_fecha() -> None:
    app = agregar_a_mano(abrir_mi_dia(abrir(), LUNES), "Comprar libro")
    app.date_input(key=f"fecha_{app.session_state['version']}").set_value(MARTES).run()
    assert nombres(app) == []
    app.date_input(key=f"fecha_{app.session_state['version']}").set_value(LUNES).run()
    assert nombres(app) == ["Comprar libro"]


def test_lo_agregado_a_un_ejemplo_no_se_guarda(app: AppTest) -> None:
    agregar_a_mano(app, "Comprar libro")
    assert Almacen().agregados(date(2026, 12, 14)) == {"tareas": [], "eventos": []}
    assert "Comprar libro" not in nombres(abrir_mi_dia(app))


def test_quitar_a_mano_lo_agregado_a_mano() -> None:
    app = agregar_a_mano(abrir_mi_dia(abrir()), "Comprar libro")
    app = quitar_del_dia(app, "Comprar libro")
    assert nombres(app) == []
    assert Almacen().agregados(LUNES)["tareas"] == []


def test_volver_a_armar_trae_lo_quitado_y_conserva_lo_agregado() -> None:
    recurrente()
    app = agregar_a_mano(abrir_mi_dia(abrir()), "Comprar libro")
    app = quitar_del_dia(app, "Repaso")
    assert nombres(app) == ["Comprar libro"]
    assert nombres(app.run()) == ["Comprar libro"]  # sigue quitada tras otra ejecución
    app = pulsar(app, "Volver a armar")
    assert nombres(app) == ["Repaso", "Comprar libro"]
    assert not any(b.label == "Volver a armar" for b in app.button)


def test_una_plantilla_agregada_a_mi_dia_se_guarda() -> None:
    frecuente()
    pulsar(pulsar(abrir_mi_dia(abrir()), "Agregar"), "Guardar")
    assert nombres(abrir_mi_dia(abrir())) == ["Leer paper"]


def test_avisa_si_un_evento_a_mano_choca_con_una_clase() -> None:
    app = abrir_mi_dia(abrir())
    app = pulsar(app, "Agregar evento")
    p = f"dia_evento_{app.session_state['dialogo'][3]}"
    app.text_input(key=f"{p}_nombre").set_value("Dentista")
    app.selectbox(key=f"{p}_tipo").set_value("ocupado")
    app.time_input(key=f"{p}_inicio").set_value(time(9))
    app.time_input(key=f"{p}_fin").set_value(time(11))
    app = pulsar(app, "Guardar")
    Almacen().guardar(EventoSemanal(nombre="Cálculo", dias_semana={0}, tipo="ocupado", inicio=time(8), fin=time(10),
                            vigente_desde=date(2026, 8, 1), vigente_hasta=date(2026, 12, 31)))
    app.run()
    assert not app.exception
    assert [e["nombre"] for e in app.session_state["datos"]["eventos"]] == ["Dentista"]
    assert any("«Cálculo» no aparece este día" in w.value for w in app.warning)


def test_mi_dia_se_planifica() -> None:
    recurrente()
    app = abrir_mi_dia(abrir())
    app.button(key="planificar").click().run()
    assert not app.exception
    assert len(app.session_state["resultado"]["ejecucion"].plan.asignaciones) == 1


def test_una_base_danada_no_impide_planificar_un_ejemplo(base_temporal: Path) -> None:
    base_temporal.write_bytes(b"esto no es sqlite" * 200)
    app = abrir()
    assert not app.exception
    assert any("No se pudieron leer tus datos guardados" in e.value for e in app.error)
    app.button(key="planificar").click().run()
    assert app.session_state["resultado"]["ejecucion"].plan.asignaciones
