"""Tests del árbol de intervalos frente a un recorrido lineal."""

import random

import pytest

from planificador.estructuras.arbol_intervalos import ArbolIntervalos


@pytest.mark.parametrize("semilla", range(100))
def test_coincide_con_el_recorrido_lineal(semilla: int) -> None:
    azar = random.Random(semilla)
    intervalos = []
    for _ in range(azar.randint(0, 15)):
        a = azar.randint(0, 40)
        intervalos.append((a, a + azar.randint(1, 8)))  # pueden solaparse
    arbol = ArbolIntervalos(intervalos)
    for _ in range(20):
        a = azar.randint(0, 40)
        b = a + azar.randint(1, 10)
        esperados = sorted((x, y) for x, y in intervalos if x < b and y > a)
        assert arbol.solapados(a, b) == esperados
        assert arbol.esta_libre(a, b) == (not esperados)


@pytest.mark.parametrize("semilla", range(100))
def test_huecos_libres(semilla: int) -> None:
    azar = random.Random(semilla)
    intervalos = []
    for _ in range(azar.randint(0, 8)):
        a = azar.randint(0, 36)
        intervalos.append((a, a + azar.randint(1, 6)))
    desde, hasta = sorted(azar.sample(range(33), 2))
    minimo = azar.randint(1, 4)

    esperados, racha = [], []
    for franja in range(desde, hasta + 1):
        if franja < hasta and not any(a <= franja < b for a, b in intervalos):
            racha.append(franja)
            continue
        if len(racha) >= minimo:
            esperados.append((racha[0], racha[-1] + 1))
        racha = []
    assert ArbolIntervalos(intervalos).huecos_libres(desde, hasta, minimo) == esperados


def test_rechaza_intervalos_vacios() -> None:
    with pytest.raises(ValueError):
        ArbolIntervalos([(3, 3)])
