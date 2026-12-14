"""Tests de los modelos de datos."""

import pytest
from pydantic import ValidationError

from planificador.modelos import Configuracion, EventoFijo, Tarea

BASE = {"id": "a", "nombre": "A", "duracion": 2, "prioridad": 3}


def test_tarea_desde_json() -> None:
    tarea = Tarea.model_validate_json(
        '{"id": "ada", "nombre": "Estudiar ADA", "duracion": 4, "prioridad": 5,'
        ' "plazo": 36, "energia": "alta", "ventanas": [[0, 8], [20, 30]]}'
    )
    assert tarea.ventanas == [(0, 8), (20, 30)]
    assert tarea.depende_de == []
    assert not tarea.plazo_duro


@pytest.mark.parametrize(
    "cambio",
    [
        {"duracion": 0},
        {"duracion": 1.5},
        {"prioridad": 6},
        {"energia": "extrema"},
        {"plazo": -1},
        {"ventanas": []},
        {"ventanas": [(5, 5)]},
        {"duracon": 3},
    ],
)
def test_tarea_invalida(cambio: dict) -> None:
    with pytest.raises(ValidationError):
        Tarea(**(BASE | cambio))


def test_evento_con_fin_anterior_al_inicio() -> None:
    with pytest.raises(ValidationError):
        EventoFijo(id="c", nombre="Clase", inicio=4, fin=4)


def test_pesos_predeterminados_respetan_el_orden() -> None:
    c = Configuracion()
    assert c.w_omitir > c.w_prioridad > c.w_urgencia >= c.w_energia > c.w_fatiga
