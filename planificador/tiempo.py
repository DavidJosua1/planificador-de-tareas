"""Conversión entre hora real y franja.

Es el único módulo que convierte entre ambas. La franja 0 empieza a la hora de
inicio del día y cada franja dura 30 minutos. Los intervalos son [inicio, fin).
"""

from datetime import date, datetime, time, timedelta
from typing import Literal

MINUTOS_POR_FRANJA = 30
FRANJAS_POR_DIA = 24 * 60 // MINUTOS_POR_FRANJA
INICIO_DIA_PREDETERMINADO = time(6, 0)

Redondeo = Literal["abajo", "arriba"]

_PASO = timedelta(minutes=MINUTOS_POR_FRANJA)
_FECHA_AUXILIAR = date(2000, 1, 1)


def fecha_hora_a_franja(
    momento: datetime,
    fecha_base: date,
    inicio_dia: time = INICIO_DIA_PREDETERMINADO,
    redondeo: Redondeo = "abajo",
) -> int:
    """Convierte una fecha y hora en franja, contando desde el día `fecha_base`.

    Un momento de un día posterior da una franja mayor o igual a 48.
    Usar "abajo" para inicios y plazos, y "arriba" para fines de eventos.
    """
    diferencia = momento - datetime.combine(fecha_base, inicio_dia)
    if redondeo == "abajo":
        return diferencia // _PASO
    if redondeo == "arriba":
        return -(-diferencia // _PASO)
    raise ValueError(f"redondeo desconocido: {redondeo!r}")


def franja_a_fecha_hora(
    franja: int,
    fecha_base: date,
    inicio_dia: time = INICIO_DIA_PREDETERMINADO,
) -> datetime:
    """Devuelve la fecha y hora en que empieza la franja."""
    return datetime.combine(fecha_base, inicio_dia) + franja * _PASO


def franja_a_momento(fecha: date, franja: int, inicio_dia: time = time(6)) -> datetime:
    """La fecha y hora en que empieza esa franja del día `fecha`."""
    return datetime.combine(fecha, inicio_dia) + timedelta(minutes=franja * MINUTOS_POR_FRANJA)


def franja_actual(
    momento: datetime,
    fecha: date,
    inicio_dia: time = INICIO_DIA_PREDETERMINADO,
    num_franjas: int = FRANJAS_POR_DIA,
) -> int:
    """La primera franja del día `fecha` que no ha empezado todavía en `momento`.

    Da 0 si ese día aún no llega y `num_franjas` si ya terminó.
    """
    franja = fecha_hora_a_franja(momento, fecha, inicio_dia, redondeo="arriba")
    return min(num_franjas, max(0, franja))


def hora_a_franja(
    hora: time,
    inicio_dia: time = INICIO_DIA_PREDETERMINADO,
    redondeo: Redondeo = "abajo",
) -> int:
    """Convierte una hora del mismo día en franja.

    Una hora anterior al inicio del día da una franja negativa. Para momentos
    posteriores a la medianoche se usa `fecha_hora_a_franja`.
    """
    momento = datetime.combine(_FECHA_AUXILIAR, hora)
    return fecha_hora_a_franja(momento, _FECHA_AUXILIAR, inicio_dia, redondeo)


def franja_a_hora(franja: int, inicio_dia: time = INICIO_DIA_PREDETERMINADO) -> time:
    """Devuelve la hora del reloj en que empieza la franja."""
    return franja_a_fecha_hora(franja, _FECHA_AUXILIAR, inicio_dia).time()


def franja_a_horas_decimales(franja: int, inicio_dia: time = INICIO_DIA_PREDETERMINADO) -> float:
    """Hora en que empieza la franja, en horas decimales.

    No vuelve a cero a medianoche: la 01:00 del día siguiente es 25.0.
    """
    momento = franja_a_fecha_hora(franja, _FECHA_AUXILIAR, inicio_dia)
    return (momento - datetime.combine(_FECHA_AUXILIAR, time())) / timedelta(hours=1)
