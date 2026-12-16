"""Las tareas frecuentes opcionales como sugerencias del día."""

from datetime import date, time
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from planificador import presentacion as vista
from planificador import rutina
from planificador.almacen import Almacen, Hecha, TareaFrecuente

APP = str(Path(__file__).parent.parent / "app.py")
LUNES = date(2026, 12, 14)
MARTES = date(2026, 12, 15)


def opcional(id_: int = 1, **campos) -> TareaFrecuente:
    valores = {"nombre": "Leer paper", "duracion": 2, "horario": "opcional"}
    return TareaFrecuente(id=id_, **{**valores, **campos})


def dia(*tareas: dict, eventos: tuple = ()) -> dict:
    return {"fecha": "2026-12-14", "eventos": list(eventos), "tareas": list(tareas)}


# --- Qué se sugiere ----------------------------------------------------------


@pytest.mark.parametrize(
    ("campos", "fecha", "aparece"),
    [
        ({}, LUNES, True),
        ({}, MARTES, True),
        ({"dias_semana": {0}}, LUNES, True),
        ({"dias_semana": {0}}, MARTES, False),
        ({"activa": False}, LUNES, False),
        ({"horario": "flexible"}, LUNES, False),
        ({"horario": "fijo", "hora": time(18)}, LUNES, False),
    ],
)
def test_solo_las_opcionales_activas_de_ese_dia(campos: dict, fecha: date, aparece: bool) -> None:
    assert bool(rutina.sugerencias([opcional(**campos)], fecha, dia())) is aparece


def test_salen_por_prioridad_y_despues_por_nombre() -> None:
    tareas = [
        opcional(1, nombre="Yoga", prioridad=2),
        opcional(2, nombre="Piano", prioridad=5),
        opcional(3, nombre="Ajedrez", prioridad=2),
    ]
    assert [t.nombre for t in rutina.sugerencias(tareas, LUNES, dia())] == [
        "Piano", "Ajedrez", "Yoga"
    ]


@pytest.mark.parametrize("id_en_el_dia", ["sugerida-1", "sugerida-1~ab12cd34"])
def test_la_que_ya_esta_en_el_dia_no_se_sugiere(id_en_el_dia: str) -> None:
    datos = dia({"id": id_en_el_dia})
    assert rutina.sugerencias([opcional(1)], LUNES, datos) == []
    assert rutina.sugerencias([opcional(11)], LUNES, datos) == [opcional(11)]


def test_la_que_se_hizo_ese_dia_no_se_sugiere() -> None:
    assert rutina.sugerencias([opcional()], LUNES, dia(), {"sugerida-1~ab12cd34"}) == []


# --- Cómo se agrega ----------------------------------------------------------


def test_sin_hora_la_ubica_el_solver_con_su_ventana_y_su_plazo() -> None:
    tarea = opcional(desde=time(16), hasta=time(21), hora_plazo=time(22), plazo_duro=True)
    (agregada,) = vista.agregar_sugerencia(dia(), tarea, 1.0, None)["tareas"]
    assert agregada["id"] == "sugerida-1"
    assert agregada["ventanas"] == [[20, 30]]
    assert (agregada["plazo"], agregada["plazo_duro"]) == ("2026-12-14T22:00", True)
    assert not agregada.get("obligatoria")


def test_con_hora_queda_como_una_tarea_de_horario_fijo() -> None:
    (agregada,) = vista.agregar_sugerencia(dia(), opcional(), 1.5, time(17))["tareas"]
    assert rutina.es_de_hora_fija(agregada)
    assert agregada["ventanas"] == [[22, 25]]
    assert vista.valores_de_tarea(dia(agregada), "sugerida-1")["hora"] == time(17)


def test_no_se_agrega_encima_de_un_evento() -> None:
    cita = {"id": "cita", "nombre": "Cita", "inicio": "17:00", "fin": "18:00"}
    with pytest.raises(ValueError, match="ya tienes «Cita»"):
        vista.agregar_sugerencia(dia(eventos=(cita,)), opcional(), 1.0, time(17, 30))


def test_no_se_agrega_encima_de_una_pausa() -> None:
    pausa = rutina.pausa_del_dia("pausa-fija-cafe", "Café", 22, 24)
    with pytest.raises(ValueError, match="ya tienes «Café»"):
        vista.agregar_sugerencia(dia(pausa), opcional(), 1.0, time(17))


def test_no_se_agrega_encima_de_otra_de_horario_fijo() -> None:
    con_piano = vista.agregar_sugerencia(dia(), opcional(2, nombre="Piano"), 1.0, time(17))
    with pytest.raises(ValueError, match="ya tienes «Piano»"):
        vista.agregar_sugerencia(con_piano, opcional(), 1.0, time(17, 30))


def test_no_se_agrega_si_rompe_el_tope() -> None:
    trabajo = {"id": "trabajo", "nombre": "Trabajo", "inicio": "14:00", "fin": "17:00"}
    with pytest.raises(ValueError, match="más de 3 h"):
        vista.agregar_sugerencia(dia(eventos=(trabajo,)), opcional(), 1.0, time(17))


def test_no_se_agrega_si_termina_despues_de_su_plazo_duro() -> None:
    tarea = opcional(hora_plazo=time(18), plazo_duro=True)
    with pytest.raises(ValueError, match="después de su plazo"):
        vista.agregar_sugerencia(dia(), tarea, 1.0, time(17, 30))


def test_una_fija_guardada_despues_cede_su_hora() -> None:
    almacen = Almacen()
    antes = rutina.armar_dia(LUNES, almacen)
    almacen.registrar_cambios(
        LUNES, antes, vista.agregar_sugerencia(antes, opcional(), 1.0, time(17))
    )
    almacen.guardar(TareaFrecuente(nombre="Gimnasio", duracion=2, dias_semana={0},
                                   horario="fijo", hora=time(17)))
    datos, avisos = rutina.armar_con_avisos(LUNES, almacen)
    assert [t["nombre"] for t in datos["tareas"]] == ["Leer paper"]
    assert any("«Gimnasio» no entra" in a for a in avisos)


# --- La interfaz -------------------------------------------------------------


def mi_dia() -> AppTest:
    app = AppTest.from_file(APP, default_timeout=120).run()
    app.selectbox(key="origen").set_value("Mi día").run()
    return app.date_input(key=f"fecha_{app.session_state['version']}").set_value(LUNES).run()


def pulsar(app: AppTest, etiqueta: str) -> AppTest:
    app = next(b for b in app.button if b.label == etiqueta).click().run()
    assert not app.exception
    return app


def sugeridas(app: AppTest) -> list[str]:
    return [b.key for b in app.button if (b.key or "").startswith("sugerencia_")]


def guardar_opcionales(cuantas: int) -> None:
    for n in range(1, cuantas + 1):
        Almacen().guardar(
            TareaFrecuente(nombre=f"Opcional {n}", duracion=2, horario="opcional",
                           prioridad=min(n, 5))
        )


def test_sin_opcionales_no_hay_seccion() -> None:
    assert "Sugerencias" not in [s.value for s in mi_dia().subheader]


@pytest.mark.parametrize("cuantas", [1, 5])
def test_hasta_cinco_salen_todas_y_sin_ver_todas(cuantas: int) -> None:
    guardar_opcionales(cuantas)
    app = mi_dia()
    assert len(sugeridas(app)) == cuantas
    assert not [b for b in app.button if b.key == "ver_sugerencias"]


def test_con_mas_de_cinco_salen_las_de_mas_prioridad_y_un_ver_todas() -> None:
    guardar_opcionales(7)
    app = mi_dia()
    assert sugeridas(app) == [f"sugerencia_{i}" for i in (5, 6, 7, 4, 3)]
    app = pulsar(app, "Ver todas (7)")
    assert len(sugeridas(app)) == 7
    assert len(sugeridas(pulsar(app, "Ver menos"))) == 5


def test_agregar_dejando_que_elija_el_planificador() -> None:
    guardar_opcionales(1)
    app = pulsar(pulsar(mi_dia(), "Agregar"), "Guardar")
    (tarea,) = app.session_state["datos"]["tareas"]
    assert tarea["nombre"] == "Opcional 1" and "ventanas" not in tarea
    assert sugeridas(app) == []


def test_agregar_a_una_hora() -> None:
    guardar_opcionales(1)
    app = pulsar(mi_dia(), "Agregar")
    p = f"dia_sugerencia_{app.session_state['dialogo'][3]}"
    assert not [t for t in app.time_input if t.key == f"{p}_a_las"]
    app.radio(key=f"{p}_horario").set_value("Elegir yo la hora").run()
    app.time_input(key=f"{p}_a_las").set_value(time(17))
    app = pulsar(app, "Guardar")
    (tarea,) = app.session_state["datos"]["tareas"]
    assert tarea["ventanas"] == [[22, 24]]
    textos = [m.value for m in app.markdown]
    assert any("a las 17:00" in t for t in textos)
    assert not any("vence" in t for t in textos)


def test_si_se_elimina_del_dia_vuelve_a_sugerirse() -> None:
    guardar_opcionales(1)
    app = pulsar(pulsar(mi_dia(), "Agregar"), "Guardar")
    id_ = app.session_state["datos"]["tareas"][0]["id"]
    caja = next(m for m in app.get("menu_button") if m.key == f"menu_dia_tareas_{id_}")
    app = pulsar(caja.click("Eliminar").run(), "Eliminar")
    assert sugeridas(app) == ["sugerencia_1"]


def test_lo_agregado_es_solo_de_esa_fecha() -> None:
    guardar_opcionales(1)
    app = pulsar(pulsar(mi_dia(), "Agregar"), "Guardar")
    app.date_input(key=f"fecha_{app.session_state['version']}").set_value(MARTES).run()
    assert app.session_state["datos"]["tareas"] == []
    assert sugeridas(app) == ["sugerencia_1"]


def test_una_hecha_hoy_no_se_sugiere() -> None:
    guardar_opcionales(1)
    Almacen().marcar_hecha(Hecha(fecha=LUNES, id_tarea="sugerida-1~ab12cd34", nombre="Opcional 1",
                                 categoria="general", estimada=2, real=2))
    assert sugeridas(mi_dia()) == []


def test_ya_no_existe_el_boton_temporal() -> None:
    guardar_opcionales(1)
    assert "Agregar al día" not in {b.label for b in mi_dia().button}
