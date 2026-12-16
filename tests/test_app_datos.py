"""Las pestañas de datos guardados y la opción «Mi día», con `AppTest`."""

from datetime import date, time
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from planificador.almacen import Almacen, EventoSemanal, Hecha, Plantilla, Recurrente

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


def tabla(app: AppTest, columna: str):
    return next((d.value for d in app.dataframe if columna in d.value.columns), None)


def prefijo(app: AppTest, seccion: str, id: int | None = None) -> str:
    version = app.session_state["version_datos"] if "version_datos" in app.session_state else 0
    return f"{seccion}_{id or 'nuevo'}_{version}"


def elegir(app: AppTest, seccion: str, id: int) -> AppTest:
    caja = next(s for s in app.selectbox if (s.key or "").startswith(f"elegir_{seccion}_"))
    return caja.set_value(id).run()


def abrir_mi_dia(app: AppTest, fecha: date = LUNES) -> AppTest:
    app.selectbox(key="origen").set_value("Mi día").run()
    clave = f"fecha_{app.session_state['version']}"
    return app.date_input(key=clave).set_value(fecha).run()


def nombres(app: AppTest) -> list[str]:
    return [t["nombre"] for t in app.session_state["datos"]["tareas"]]


def recurrente(nombre: str = "Repaso", dia: int = 0) -> Recurrente:
    return Almacen().guardar(Recurrente(nombre=nombre, duracion=2, dias_semana={dia}))


def test_estan_las_pestanas_nuevas(app: AppTest) -> None:
    assert [t.label for t in app.tabs] == [
        "Día", "Plan", "Algoritmos del curso",
        "Plantillas", "Recurrentes", "Eventos fijos", "Historial",
    ]


def test_crear_una_plantilla_y_verla_tras_reiniciar(app: AppTest) -> None:
    app.text_input(key=f"{prefijo(app, 'plantillas')}_nombre").set_value("Leer paper")
    pulsar(app, "Guardar plantilla")
    assert list(tabla(abrir(), "Plantilla")["Plantilla"]) == ["Leer paper"]


def test_una_plantilla_sin_nombre_muestra_el_error(app: AppTest) -> None:
    app = pulsar(app, "Guardar plantilla")
    assert any("nombre" in e.value for e in app.error)
    assert Almacen().listar(Plantilla) == []


def test_agregar_una_plantilla_al_dia_abierto() -> None:
    guardada = Almacen().guardar(Plantilla(nombre="Leer paper", duracion=3))
    app = pulsar(elegir(abrir(), "plantillas", guardada.id), "Agregar al día abierto")
    ultima = app.session_state["datos"]["tareas"][-1]
    assert (ultima["nombre"], ultima["duracion"]) == ("Leer paper", 3)


def test_crear_una_recurrente(app: AppTest) -> None:
    p = prefijo(app, "recurrentes")
    app.text_input(key=f"{p}_nombre").set_value("Gimnasio")
    app.multiselect(key=f"{p}_dias").set_value([0, 2])
    pulsar(app, "Guardar recurrente")
    (guardada,) = Almacen().listar(Recurrente)
    assert (guardada.nombre, guardada.dias_semana) == ("Gimnasio", {0, 2})


def test_editar_una_recurrente_no_crea_otra() -> None:
    guardada = recurrente()
    app = elegir(abrir(), "recurrentes", guardada.id)
    p = prefijo(app, "recurrentes", guardada.id)
    app.text_input(key=f"{p}_nombre").set_value("Repaso de cálculo")
    app.checkbox(key=f"{p}_activa").set_value(False)
    pulsar(app, "Guardar recurrente")
    assert Almacen().listar(Recurrente) == [
        guardada.model_copy(update={"nombre": "Repaso de cálculo", "activa": False})
    ]


@pytest.mark.parametrize(
    ("seccion", "elemento"),
    [
        ("plantillas", Plantilla(nombre="x", duracion=1)),
        ("recurrentes", Recurrente(nombre="x", duracion=1, dias_semana={0})),
    ],
)
def test_borrar(seccion: str, elemento) -> None:
    guardado = Almacen().guardar(elemento)
    pulsar(elegir(abrir(), seccion, guardado.id), "Sí, borrar")
    assert Almacen().listar(type(elemento)) == []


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
    menus = abrir().get("menu_button")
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
    assert list(tabla(app, "Evento fijo")["Evento fijo"]) == ["Almuerzo"]
    assert len(tabla(app, "Duración (h)")) == 1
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
    p = f"tarea_{app.session_state['version']}"
    app.text_input(key=f"{p}_nombre").set_value(nombre)
    return pulsar(app, "Agregar tarea")


def quitar_del_dia(app: AppTest, nombre: str) -> AppTest:
    id_ = next(t["id"] for t in app.session_state["datos"]["tareas"] if t["nombre"] == nombre)
    app.selectbox(key=f"quitar_tarea_{app.session_state['version']}").set_value(id_).run()
    return pulsar(app, "Quitar tarea")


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
    guardada = Almacen().guardar(Plantilla(nombre="Leer paper", duracion=2))
    app = elegir(abrir_mi_dia(abrir()), "plantillas", guardada.id)
    pulsar(app, "Agregar al día abierto")
    assert nombres(abrir_mi_dia(abrir())) == ["Leer paper"]


def test_avisa_si_un_evento_a_mano_choca_con_una_clase() -> None:
    app = abrir_mi_dia(abrir())
    p = f"evento_{app.session_state['version']}"
    app.text_input(key=f"{p}_nombre").set_value("Dentista")
    app.time_input(key=f"{p}_inicio").set_value(time(9))
    app.time_input(key=f"{p}_fin").set_value(time(11))
    app = pulsar(app, "Agregar evento")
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
