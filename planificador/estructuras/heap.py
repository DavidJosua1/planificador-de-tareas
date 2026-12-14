"""Min-heap binario implementado a mano (sin heapq).

El árbol binario completo se guarda en una lista: los hijos del nodo i están en
2i + 1 y 2i + 2. Cada padre es menor o igual que sus hijos.

Complejidad temporal, con n elementos:
    heapify (constructor)   O(n)
    insertar                O(log n)
    extraer_minimo          O(log n)
    minimo                  O(1)

`heapify` es O(n) y no O(n log n) porque hunde desde los últimos padres: la
mayoría de los nodos está cerca de las hojas y baja muy pocos niveles.
"""

from collections.abc import Iterable
from typing import Generic, TypeVar

T = TypeVar("T")


class MinHeap(Generic[T]):
    """Cola de prioridad que entrega primero el elemento menor."""

    def __init__(self, elementos: Iterable[T] = ()) -> None:
        self._datos: list[T] = list(elementos)
        for i in reversed(range(len(self._datos) // 2)):
            self._hundir(i)

    def __len__(self) -> int:
        return len(self._datos)

    def insertar(self, elemento: T) -> None:
        """Agrega un elemento."""
        self._datos.append(elemento)
        self._flotar(len(self._datos) - 1)

    def minimo(self) -> T:
        """Devuelve el menor elemento sin quitarlo."""
        if not self._datos:
            raise IndexError("el heap está vacío")
        return self._datos[0]

    def extraer_minimo(self) -> T:
        """Quita y devuelve el menor elemento."""
        menor = self.minimo()
        ultimo = self._datos.pop()
        if self._datos:
            self._datos[0] = ultimo
            self._hundir(0)
        return menor

    def _flotar(self, i: int) -> None:
        """Sube el elemento i mientras sea menor que su padre."""
        datos = self._datos
        while i > 0:
            padre = (i - 1) // 2
            if not datos[i] < datos[padre]:
                return
            datos[i], datos[padre] = datos[padre], datos[i]
            i = padre

    def _hundir(self, i: int) -> None:
        """Baja el elemento i mientras sea mayor que alguno de sus hijos."""
        datos = self._datos
        n = len(datos)
        while True:
            menor = i
            for hijo in (2 * i + 1, 2 * i + 2):
                if hijo < n and datos[hijo] < datos[menor]:
                    menor = hijo
            if menor == i:
                return
            datos[i], datos[menor] = datos[menor], datos[i]
            i = menor
