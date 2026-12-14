"""Tests de los modelos de datos."""

import pytest
from pydantic import ValidationError

from planificador.modelos import Configuracion, Dia, EventoFijo, Tarea, cargar_dia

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
    assert c.w_omitir > c.w_energia >= c.w_prioridad >= c.w_urgencia > 0
    assert c.w_energia > c.w_fatiga > c.w_descanso
    assert c.w_energia > c.w_descanso_fuerte > c.w_descanso
    assert c.max_franjas_sin_descanso < c.max_franjas_sin_descanso_fuerte
    assert (c.sigma_duracion, c.factor_sesgo_inicial) == (0.3, 1.25)


@pytest.mark.parametrize("cambio", [{"sigma_duracion": -0.1}, {"factor_sesgo_inicial": 0}])
def test_parametros_de_riesgo_invalidos(cambio: dict) -> None:
    with pytest.raises(ValidationError):
        Configuracion(**cambio)


def _dia(**tarea: object) -> Dia:
    return Dia.model_validate({"fecha": "2026-12-14", "tareas": [BASE | tarea]})


def test_plazo_iso_se_convierte_a_franja() -> None:
    assert _dia(plazo="2026-12-14T16:00").tareas[0].plazo == 20
    assert _dia(plazo="2026-12-18T23:59").tareas[0].plazo == 4 * 48 + 35


def test_plazo_vencido_queda_en_cero() -> None:
    assert _dia(plazo="2026-12-10T12:00").tareas[0].plazo == 0


@pytest.mark.parametrize("plazo", ["2026-12-18", "2026-12-18T10:00+05:00", "manana"])
def test_plazo_iso_invalido(plazo: str) -> None:
    with pytest.raises(ValidationError):
        _dia(plazo=plazo)


def test_horas_de_eventos_y_configuracion_propia() -> None:
    dia = Dia.model_validate(
        {
            "fecha": "2026-12-14",
            "configuracion": {"inicio_dia": "08:00"},
            "eventos": [{"id": "c", "nombre": "Clase", "inicio": "09:15", "fin": "10:15"}],
        }
    )
    assert (dia.eventos[0].inicio, dia.eventos[0].fin) == (2, 5)


def test_cargar_dia_de_ejemplo() -> None:
    dia = cargar_dia("datos/ejemplos/dia_universitario.json")
    assert len(dia.tareas) == 10
    assert len(dia.eventos) == 3
