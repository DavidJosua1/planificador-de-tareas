"""Tests de la curva de energía y del déficit."""

from datetime import time

import pytest

from planificador.energia import curva_energia, deficit_energia, energia_en_hora
from planificador.modelos import Configuracion, ParametrosEnergia
from planificador.tiempo import franja_a_horas_decimales

PLANA = ParametrosEnergia(
    base=0.5, amplitud_circadiana=0, amplitud_semicircadiana=0, caida_por_hora=0
)


def test_curva_sin_oscilacion_es_constante() -> None:
    assert curva_energia(Configuracion(energia=PLANA)) == [0.5] * 32


def test_modelo_de_coseno_en_un_punto() -> None:
    p = ParametrosEnergia(caida_por_hora=0)
    # En la fase circadiana el primer coseno vale 1 y el armónico cos(5 pi / 3) = 0.5.
    assert energia_en_hora(15.0, p) == pytest.approx(0.6 + 0.15 + 0.2 * -0.866, abs=1e-3)


@pytest.mark.parametrize(("base", "esperado"), [(5.0, 1.0), (-5.0, 0.0)])
def test_curva_recortada_a_cero_uno(base: float, esperado: float) -> None:
    assert energia_en_hora(10, ParametrosEnergia(base=base)) == esperado


def test_forma_predeterminada_tiene_pico_y_bajon() -> None:
    p = ParametrosEnergia()
    pico, bajon, tarde = (energia_en_hora(h, p) for h in (10, 16, 20))
    assert pico > tarde > bajon


def test_la_curva_respeta_el_inicio_del_dia() -> None:
    a_las_seis = curva_energia(Configuracion())
    a_las_ocho = curva_energia(Configuracion(inicio_dia=time(8, 0)))
    assert a_las_ocho[0] == a_las_seis[4]


def test_horas_decimales_no_vuelven_a_cero_a_medianoche() -> None:
    assert franja_a_horas_decimales(0) == 6.0
    assert franja_a_horas_decimales(38) == 25.0


def test_deficit_suma_solo_lo_que_falta() -> None:
    curva = [1.0, 0.5, 0.25, 0.9]
    assert deficit_energia(0.75, curva, 0, 4) == pytest.approx(0.25 + 0.5)
    assert deficit_energia(0.75, curva, 3, 1) == 0
