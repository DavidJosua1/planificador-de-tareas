"""Curva de energía E(t) y déficit de energía.

E(t) es un modelo de ingeniería inspirado en la cronobiología, no una ley
científica: un ritmo de 24 h, un armónico de 12 h y una caída por las horas
despierto. Se recorta al intervalo [0, 1].
"""

from math import cos, pi

from planificador.modelos import Configuracion, ParametrosEnergia
from planificador.tiempo import MINUTOS_POR_FRANJA, franja_a_horas_decimales

_MEDIA_FRANJA_EN_HORAS = MINUTOS_POR_FRANJA / 60 / 2


def energia_en_hora(hora: float, parametros: ParametrosEnergia) -> float:
    """Energía en [0, 1] a una hora decimal (25.0 es la 01:00 del día siguiente)."""
    p = parametros
    valor = (
        p.base
        + p.amplitud_circadiana * cos(2 * pi * (hora - p.fase_circadiana) / 24)
        + p.amplitud_semicircadiana * cos(4 * pi * (hora - p.fase_semicircadiana) / 24)
        - p.caida_por_hora * (hora - p.hora_despertar)
    )
    return min(1.0, max(0.0, valor))


def curva_energia(configuracion: Configuracion) -> list[float]:
    """Energía de cada franja del día, evaluada a la mitad de la franja."""
    return [
        energia_en_hora(
            franja_a_horas_decimales(f, configuracion.inicio_dia) + _MEDIA_FRANJA_EN_HORAS,
            configuracion.energia,
        )
        for f in range(configuracion.num_franjas)
    ]


def deficit_energia(requerida: float, curva: list[float], inicio: int, duracion: int) -> float:
    """Suma de la energía que falta en las franjas [inicio, inicio + duracion)."""
    return sum(max(0.0, requerida - e) for e in curva[inicio : inicio + duracion])
