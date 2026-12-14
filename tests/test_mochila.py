"""Tests de la mochila 0/1."""

import itertools
import random

import pytest

from planificador.algoritmos_curso.mochila import mochila, seleccionar_opcionales
from planificador.modelos import Configuracion
from utilidades import evento, tarea


@pytest.mark.parametrize("semilla", range(150))
def test_coincide_con_la_fuerza_bruta(semilla: int) -> None:
    azar = random.Random(semilla)
    n = azar.randint(0, 9)
    pesos = [azar.randint(0, 8) for _ in range(n)]
    valores = [azar.randint(1, 5) for _ in range(n)]
    capacidad = azar.randint(0, 20)
    optimo = max(
        sum(valores[i] for i in elegidos)
        for r in range(n + 1)
        for elegidos in itertools.combinations(range(n), r)
        if sum(pesos[i] for i in elegidos) <= capacidad
    )
    valor, elegidos = mochila(pesos, valores, capacidad)
    assert valor == optimo
    assert len(set(elegidos)) == len(elegidos)
    assert sum(valores[i] for i in elegidos) == valor
    assert sum(pesos[i] for i in elegidos) <= capacidad


def test_descuenta_eventos_y_obligatorias() -> None:
    tareas = [
        tarea("fija", 3, obligatoria=True),
        tarea("grande", 4, prioridad=4),
        tarea("chica", 2, prioridad=3),
        tarea("otra", 2, prioridad=3),
        tarea("imposible", 9, prioridad=5),
    ]
    # 10 franjas - 2 de clase - 3 obligatorias = 5: solo cabe 2 + 2.
    conf = Configuracion(num_franjas=10)
    assert seleccionar_opcionales(tareas, [evento("c", 0, 2)], conf) == ["chica", "otra"]


def test_sin_capacidad_no_elige_nada() -> None:
    tareas = [tarea("fija", 12, obligatoria=True), tarea("extra", 1)]
    assert seleccionar_opcionales(tareas, [], Configuracion(num_franjas=10)) == []


@pytest.mark.parametrize(("pesos", "valores", "capacidad"), [([1], [], 3), ([1], [1], -1)])
def test_rechaza_entradas_invalidas(pesos: list[int], valores: list[int], capacidad: int) -> None:
    with pytest.raises(ValueError):
        mochila(pesos, valores, capacidad)
