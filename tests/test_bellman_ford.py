"""Bellman-Ford frente a la ruta crítica por orden topológico."""

import random

import pytest

from planificador.algoritmos_curso.bellman_ford import ruta_critica_bellman_ford
from planificador.validacion import ErrorDependencias, calcular_ruta_critica
from utilidades import tarea


@pytest.mark.parametrize("semilla", range(100))
def test_coincide_con_el_orden_topologico(semilla: int) -> None:
    azar = random.Random(semilla)
    n = azar.randint(0, 12)
    tareas = [
        tarea(
            f"t{i}",
            azar.randint(1, 5),
            depende_de=[f"t{j}" for j in range(i) if azar.random() < 0.25],
        )
        for i in range(n)
    ]
    azar.shuffle(tareas)  # el orden de los arcos no debe importar
    esperada = calcular_ruta_critica(tareas)
    obtenida = ruta_critica_bellman_ford(tareas)
    assert obtenida.inicio_mas_temprano == esperada.inicio_mas_temprano
    assert obtenida.longitud == esperada.longitud
    por_id = {t.id: t for t in tareas}
    assert sum(por_id[i].duracion for i in obtenida.camino) == obtenida.longitud
    for antes, despues in zip(obtenida.camino, obtenida.camino[1:]):
        assert antes in por_id[despues].depende_de


@pytest.mark.parametrize(
    "tareas",
    [
        [tarea("a", depende_de=["a"])],
        [tarea("a", depende_de=["b"]), tarea("b", depende_de=["a"])],
        [tarea("a", depende_de=["no-existe"])],
    ],
)
def test_rechaza_ciclos_y_referencias(tareas: list) -> None:
    with pytest.raises(ErrorDependencias):
        ruta_critica_bellman_ford(tareas)
