"""Agregar y editar tareas, eventos y pausas de un día, sin Streamlit."""

from datetime import date, datetime, time

import pytest

from planificador import presentacion as vista
from planificador import rutina


def _dia(*tareas: dict, eventos: tuple = ()) -> dict:
    return {"fecha": "2026-12-14", "eventos": list(eventos), "tareas": list(tareas)}


INFORME = {"id": "informe", "nombre": "Informe", "duracion": 2, "prioridad": 3,
           "plazo": "2026-12-14T21:45", "plazo_duro": True,
           "ventanas": [[0, 10], [20, 32]]}
FIJA = {"id": "recurrente-1", "nombre": "Gimnasio", "duracion": 2, "prioridad": 3,
        "obligatoria": True, "ventanas": [[24, 26]], "plazo": 26, "plazo_duro": True}


def test_lo_que_no_se_toca_se_conserva_tal_cual() -> None:
    nuevos = vista.editar_tarea(_dia(INFORME), "informe", {"prioridad": 5})
    assert nuevos["tareas"] == [{**INFORME, "prioridad": 5}]


def test_quitar_el_plazo_y_el_horario() -> None:
    nuevos = vista.editar_tarea(_dia(INFORME), "informe", {"plazo": None, "ventana": None})
    assert not {"plazo", "plazo_duro", "ventanas"} & nuevos["tareas"][0].keys()


def test_cambiar_el_plazo() -> None:
    plazo = (datetime.combine(date(2026, 12, 14), time(20)), False)
    tarea = vista.editar_tarea(_dia(INFORME), "informe", {"plazo": plazo})["tareas"][0]
    assert (tarea["plazo"], tarea["plazo_duro"]) == ("2026-12-14T20:00", False)


def test_una_fija_se_lee_con_su_hora_y_sin_plazo() -> None:
    valores = vista.valores_de_tarea(_dia(FIJA), "recurrente-1")
    assert (valores["hora"], valores["plazo"], valores["ventana"]) == (time(18), None, None)


@pytest.mark.parametrize(
    ("cambios", "ventana"),
    [({"hora": time(19)}, [26, 28]), ({"horas": 1.5}, [24, 27])],
)
def test_una_fija_sigue_clavada_al_cambiar_su_hora_o_su_duracion(cambios, ventana) -> None:
    tarea = vista.editar_tarea(_dia(FIJA), "recurrente-1", cambios)["tareas"][0]
    assert rutina.es_de_hora_fija(tarea)
    assert tarea["ventanas"] == [ventana]


def test_una_fija_no_se_mueve_encima_de_un_evento() -> None:
    cita = {"id": "cita", "nombre": "Cita", "inicio": "19:00", "fin": "20:00"}
    with pytest.raises(ValueError, match="ya tienes «Cita»"):
        vista.editar_tarea(_dia(FIJA, eventos=(cita,)), "recurrente-1", {"hora": time(19)})


def test_una_dependencia_circular_se_rechaza() -> None:
    a = {"id": "a", "nombre": "A", "duracion": 1, "prioridad": 3}
    b = {"id": "b", "nombre": "B", "duracion": 1, "prioridad": 3, "depende_de": ["a"]}
    with pytest.raises(ValueError, match="ciclo"):
        vista.editar_tarea(_dia(a, b), "a", {"depende_de": ["b"]})


def test_agregar_una_pausa() -> None:
    nuevos = vista.guardar_evento_del_dia(_dia(), None, "Siesta", time(13), time(14), "pausa")
    (pausa,) = nuevos["tareas"]
    assert pausa == rutina.pausa_del_dia("pausa-fija-siesta", "Siesta", 14, 16)
    assert nuevos["eventos"] == []


def test_una_pausa_no_puede_pisar_un_evento_ni_al_reves() -> None:
    con_pausa = vista.guardar_evento_del_dia(_dia(), None, "Siesta", time(13), time(14), "pausa")
    with pytest.raises(ValueError, match="se solapan"):
        vista.guardar_evento_del_dia(con_pausa, None, "Cita", time(13, 30), time(15), "ocupado")
    with pytest.raises(ValueError, match="se solapan"):
        vista.guardar_evento_del_dia(con_pausa, None, "Café", time(12), time(13, 30), "pausa")


def test_el_tipo_es_obligatorio() -> None:
    with pytest.raises(ValueError, match="elige el tipo"):
        vista.guardar_evento_del_dia(_dia(), None, "Cita", time(13), time(14), None)


@pytest.mark.parametrize(
    ("id_", "conserva"), [("clase-4", True), ("cita~ab12cd34", False)]
)
def test_un_evento_que_pasa_a_pausa(id_: str, conserva: bool) -> None:
    datos = _dia(eventos=({"id": id_, "nombre": "Cita", "inicio": "13:00", "fin": "14:00"},))
    nuevos = vista.guardar_evento_del_dia(datos, id_, "Cita", time(13), time(14), "pausa")
    (pausa,) = nuevos["tareas"]
    assert rutina.es_pausa(pausa)
    assert (pausa["id"] == id_) is conserva


def test_una_pausa_que_pasa_a_evento() -> None:
    datos = _dia(rutina.pausa_del_dia("clase-4", "Café", 14, 16))
    nuevos = vista.guardar_evento_del_dia(datos, "clase-4", "Café", time(13), time(14), "ocupado")
    assert nuevos["tareas"] == []
    assert [e["id"] for e in nuevos["eventos"]] == ["clase-4"]
