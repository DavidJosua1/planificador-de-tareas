"""Tests del min-heap propio."""

import random

import pytest

from planificador.estructuras.heap import MinHeap


def _vaciar(heap: MinHeap) -> list:
    return [heap.extraer_minimo() for _ in range(len(heap))]


@pytest.mark.parametrize("semilla", range(50))
def test_heapify_da_el_mismo_orden_que_sorted(semilla: int) -> None:
    azar = random.Random(semilla)
    datos = [azar.randint(-20, 20) for _ in range(azar.randint(0, 60))]
    assert _vaciar(MinHeap(datos)) == sorted(datos)


@pytest.mark.parametrize("semilla", range(50))
def test_insertar_y_extraer_intercalados(semilla: int) -> None:
    azar = random.Random(semilla)
    heap: MinHeap[int] = MinHeap()
    referencia: list[int] = []
    for _ in range(200):
        if referencia and azar.random() < 0.4:
            menor = min(referencia)
            assert heap.minimo() == menor
            assert heap.extraer_minimo() == menor
            referencia.remove(menor)
        else:
            valor = azar.randint(0, 30)
            heap.insertar(valor)
            referencia.append(valor)
        assert len(heap) == len(referencia)
    assert _vaciar(heap) == sorted(referencia)


def test_heap_vacio() -> None:
    with pytest.raises(IndexError):
        MinHeap().extraer_minimo()
    with pytest.raises(IndexError):
        MinHeap().minimo()
