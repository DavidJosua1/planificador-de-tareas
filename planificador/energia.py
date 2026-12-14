"""Curva de energía E(t) y déficit de energía.

E(t) es un modelo de ingeniería inspirado en la cronobiología, no una ley
científica: un ritmo de 24 h, un armónico de 12 h y una caída por las horas
despierto. Se recorta al intervalo [0, 1].

Los parámetros se pueden ajustar a cada persona con autorreportes de 1 a 5.
"""

from datetime import time
from math import atan2, cos, hypot, pi, sin, sqrt
from typing import Annotated

import numpy as np
from pydantic import Field
from scipy.optimize import curve_fit

from planificador.modelos import Configuracion, ModeloBase, ParametrosEnergia
from planificador.tiempo import MINUTOS_POR_FRANJA, franja_a_horas_decimales

_MEDIA_FRANJA_EN_HORAS = MINUTOS_POR_FRANJA / 60 / 2
_HORAS_PREVIAS = 17  # puntos de la curva inicial: uno por hora despierto


class Autorreporte(ModeloBase):
    """Energía que la persona declara a una hora, de 1 (agotada) a 5 (al máximo)."""

    hora: time
    nivel: Annotated[int, Field(ge=1, le=5)]


def _modelo_lineal(
    horas: np.ndarray, despertar: float, base, coseno1, seno1, coseno2, seno2, caida
) -> np.ndarray:
    """La misma curva sin recortar, escrita como combinación lineal.

    A · cos(w·(t - fase)) = a · cos(w·t) + b · sin(w·t), así que el ajuste no
    tiene mínimos locales ni problemas con las fases cerca de las 0 h.
    """
    w = 2 * pi * horas / 24
    return (
        base
        + coseno1 * np.cos(w)
        + seno1 * np.sin(w)
        + coseno2 * np.cos(2 * w)
        + seno2 * np.sin(2 * w)
        - caida * (horas - despertar)
    )


def ajustar_energia(
    reportes: list[Autorreporte],
    iniciales: ParametrosEnergia | None = None,
    peso_previo: float = _HORAS_PREVIAS,
) -> ParametrosEnergia:
    """Ajusta E(t) a los autorreportes por mínimos cuadrados (`curve_fit`).

    Para que pocos reportes, o todos a la misma hora, no deformen la curva, se
    añaden puntos de la curva inicial que en total pesan como `peso_previo`
    reportes; por defecto, cada hora de la curva inicial vale un reporte. Con
    cientos de reportes su efecto casi desaparece. Sin reportes devuelve los
    parámetros iniciales.

    Un reporte antes de la hora de despertar se cuenta como del día siguiente.
    """
    iniciales = iniciales or ParametrosEnergia()
    if peso_previo <= 0:
        raise ValueError("peso_previo debe ser positivo")
    if not reportes:
        return iniciales
    p = iniciales
    despertar = p.hora_despertar

    horas = [r.hora.hour + r.hora.minute / 60 for r in reportes]
    horas = [h + 24 if h < despertar else h for h in horas]
    valores = [(r.nivel - 1) / 4 for r in reportes]
    previas = [despertar + i for i in range(_HORAS_PREVIAS)]
    a1, f1 = p.amplitud_circadiana, 2 * pi * p.fase_circadiana / 24
    a2, f2 = p.amplitud_semicircadiana, 4 * pi * p.fase_semicircadiana / 24
    de_partida = [p.base, a1 * cos(f1), a1 * sin(f1), a2 * cos(f2), a2 * sin(f2), p.caida_por_hora]
    curva_previa = _modelo_lineal(np.array(previas), despertar, *de_partida)

    ajustados, _ = curve_fit(
        lambda t, *c: _modelo_lineal(t, despertar, *c),
        np.array(horas + previas),
        np.concatenate([valores, curva_previa]),
        p0=de_partida,
        sigma=np.array([1.0] * len(horas) + [sqrt(_HORAS_PREVIAS / peso_previo)] * _HORAS_PREVIAS),
    )
    base, coseno1, seno1, coseno2, seno2, caida = (float(x) for x in ajustados)
    return ParametrosEnergia(
        base=base,
        amplitud_circadiana=hypot(coseno1, seno1),
        fase_circadiana=(atan2(seno1, coseno1) * 24 / (2 * pi)) % 24,
        amplitud_semicircadiana=hypot(coseno2, seno2),
        fase_semicircadiana=(atan2(seno2, coseno2) * 24 / (4 * pi)) % 12,
        caida_por_hora=caida,
        hora_despertar=despertar,
    )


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
