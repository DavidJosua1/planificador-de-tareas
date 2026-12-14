"""Tests de conversión entre hora y franja."""

from datetime import date, datetime, time

import pytest

from planificador.tiempo import (
    fecha_hora_a_franja,
    franja_a_fecha_hora,
    franja_a_hora,
    hora_a_franja,
)

HOY = date(2026, 12, 14)


def test_franja_cero_es_el_inicio_del_dia() -> None:
    assert hora_a_franja(time(6, 0)) == 0
    assert franja_a_hora(0) == time(6, 0)


@pytest.mark.parametrize("franja", range(48))
def test_ida_y_vuelta(franja: int) -> None:
    # Desde la franja 36 (medianoche) la hora cae antes del inicio del día.
    esperada = franja if franja < 36 else franja - 48
    assert hora_a_franja(franja_a_hora(franja)) == esperada


def test_redondeo() -> None:
    assert hora_a_franja(time(7, 15)) == 2
    assert hora_a_franja(time(7, 15), redondeo="arriba") == 3
    assert hora_a_franja(time(7, 30), redondeo="arriba") == 3
    assert hora_a_franja(time(7, 30, 1), redondeo="arriba") == 4


def test_hora_anterior_al_inicio_es_negativa() -> None:
    assert hora_a_franja(time(5, 0)) == -2


def test_inicio_de_dia_configurable() -> None:
    assert hora_a_franja(time(9, 0), inicio_dia=time(8, 0)) == 2
    assert franja_a_hora(2, inicio_dia=time(8, 0)) == time(9, 0)


def test_plazo_en_dias_futuros() -> None:
    plazo = datetime(2026, 12, 18, 23, 59)
    franja = fecha_hora_a_franja(plazo, HOY)
    assert franja == 4 * 48 + 35
    assert franja_a_fecha_hora(franja, HOY) == datetime(2026, 12, 18, 23, 30)


def test_redondeo_desconocido() -> None:
    with pytest.raises(ValueError):
        hora_a_franja(time(7, 0), redondeo="cercano")  # type: ignore[arg-type]
