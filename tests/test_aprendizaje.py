"""Factores de duración aprendidos y ajuste de la curva de energía."""

import random
from datetime import time

import pytest
from pydantic import ValidationError

from planificador.aprendizaje import (
    RegistroDuracion,
    cargar_historial,
    corregir_duraciones,
    factores_por_categoria,
    guardar_historial,
)
from planificador.energia import Autorreporte, ajustar_energia, energia_en_hora
from planificador.modelos import Configuracion, ParametrosEnergia
from utilidades import tarea


def _registros(categoria: str, *reales: float, estimada: int = 2) -> list[RegistroDuracion]:
    return [RegistroDuracion(categoria=categoria, estimada=estimada, real=r) for r in reales]


def test_el_factor_es_la_mediana_de_real_sobre_estimada() -> None:
    historial = _registros("estudio", 2, 3, 10)  # razones 1, 1.5 y 5
    assert factores_por_categoria(historial) == {"estudio": 1.5}


def test_con_pocos_datos_no_hay_factor_propio() -> None:
    historial = _registros("estudio", 4, 4, 4) + _registros("salud", 4, 4)
    assert factores_por_categoria(historial) == {"estudio": 2.0}
    assert factores_por_categoria(historial, Configuracion(min_registros_factor=2)) == {
        "estudio": 2.0,
        "salud": 2.0,
    }


@pytest.mark.parametrize(
    ("duracion", "factor", "esperada"),
    [(4, 1.25, 5), (2, 1.25, 3), (1, 1.25, 1), (3, 1.0, 3), (1, 0.2, 1), (4, 0.5, 2)],
)
def test_corrige_la_duracion(duracion: int, factor: float, esperada: int) -> None:
    original = tarea("a", duracion, categoria="estudio")
    (corregida,) = corregir_duraciones([original], {"estudio": factor})
    assert corregida.duracion == esperada
    assert corregida.duracion_corregida
    assert original.duracion == duracion  # no modifica la original


def test_sin_historial_el_plan_respeta_la_estimacion() -> None:
    (igual,) = corregir_duraciones([tarea("a", 4)], {})
    assert (igual.duracion, igual.duracion_corregida) == (4, False)


def test_el_historial_se_guarda_y_se_lee(tmp_path) -> None:
    ruta = tmp_path / "historial.json"
    assert cargar_historial(ruta) == []
    historial = _registros("estudio", 2.5, 3)
    guardar_historial(historial, ruta)
    assert cargar_historial(ruta) == historial


def test_registro_invalido() -> None:
    with pytest.raises(ValidationError):
        RegistroDuracion(categoria="x", estimada=0, real=1)


def _reportes(parametros: ParametrosEnergia, cuantos: int, semilla: int = 0) -> list[Autorreporte]:
    """Reportes de 1 a 5 de alguien cuya energía real es `parametros`."""
    azar = random.Random(semilla)
    reportes = []
    for _ in range(cuantos):
        hora = time(azar.randint(6, 22), azar.choice([0, 30]))
        energia = energia_en_hora(hora.hour + hora.minute / 60, parametros)
        nivel = round(1 + 4 * energia + azar.gauss(0, 0.4))
        reportes.append(Autorreporte(hora=hora, nivel=min(5, max(1, nivel))))
    return reportes


def _error(a: ParametrosEnergia, b: ParametrosEnergia) -> float:
    horas = [6 + i / 2 for i in range(33)]
    return sum(abs(energia_en_hora(h, a) - energia_en_hora(h, b)) for h in horas) / len(horas)


def test_el_ajuste_aprende_a_una_persona_nocturna() -> None:
    nocturna = ParametrosEnergia(
        base=0.55, amplitud_circadiana=0.3, fase_circadiana=21, amplitud_semicircadiana=0.05
    )
    ajustada = ajustar_energia(_reportes(nocturna, 300))
    assert _error(ajustada, nocturna) < 0.06
    assert _error(ajustada, nocturna) < _error(ParametrosEnergia(), nocturna) / 3
    assert energia_en_hora(21, ajustada) > energia_en_hora(9, ajustada)


def test_mas_reportes_acercan_la_curva() -> None:
    real = ParametrosEnergia(fase_circadiana=20, amplitud_circadiana=0.25)
    errores = [_error(ajustar_energia(_reportes(real, n)), real) for n in (3, 30, 600)]
    assert errores == sorted(errores, reverse=True)


def test_sin_reportes_no_cambia_nada() -> None:
    assert ajustar_energia([]) == ParametrosEnergia()


def test_un_solo_reporte_mueve_poco_la_curva() -> None:
    ajustada = ajustar_energia([Autorreporte(hora=time(10, 0), nivel=1)])
    assert _error(ajustada, ParametrosEnergia()) < 0.07
    cambio = energia_en_hora(10, ajustada) - energia_en_hora(10, ParametrosEnergia())
    assert -0.2 < cambio < 0  # el reporte pedía bajar 0.8


def test_un_reporte_de_madrugada_cuenta_como_del_dia_siguiente() -> None:
    con = ajustar_energia([Autorreporte(hora=time(1, 0), nivel=5)] * 20)
    assert energia_en_hora(25, con) > energia_en_hora(25, ParametrosEnergia()) + 0.1


@pytest.mark.parametrize("nivel", [0, 6])
def test_autorreporte_fuera_de_escala(nivel: int) -> None:
    with pytest.raises(ValidationError):
        Autorreporte(hora=time(9, 0), nivel=nivel)
