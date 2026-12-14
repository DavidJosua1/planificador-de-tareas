"""Árbol de intervalos para consultar los huecos libres entre eventos.

Es un árbol binario de búsqueda ordenado por el inicio de cada intervalo [a, b),
donde cada nodo guarda además el mayor fin de su subárbol. Ese máximo permite
descartar ramas enteras que terminan antes de la consulta. Los eventos son fijos,
así que se construye de una vez tomando la mediana y queda balanceado.

Complejidad temporal, con n intervalos y k resultados:
    construir           O(n log n)   (por el ordenamiento)
    solapados           O(log n + k) si los intervalos no se solapan entre sí;
                        en general, O(min(n, (k + 1) log n))
    huecos_libres       igual que solapados
"""

from collections.abc import Iterable
from dataclasses import dataclass

Intervalo = tuple[int, int]


@dataclass
class _Nodo:
    intervalo: Intervalo
    max_fin: int
    izquierdo: "_Nodo | None"
    derecho: "_Nodo | None"


def _construir(ordenados: list[Intervalo], desde: int, hasta: int) -> _Nodo | None:
    """Árbol balanceado con los intervalos ordenados[desde:hasta]."""
    if desde >= hasta:
        return None
    medio = (desde + hasta) // 2
    izquierdo = _construir(ordenados, desde, medio)
    derecho = _construir(ordenados, medio + 1, hasta)
    intervalo = ordenados[medio]
    max_fin = max([intervalo[1], *(h.max_fin for h in (izquierdo, derecho) if h)])
    return _Nodo(intervalo, max_fin, izquierdo, derecho)


class ArbolIntervalos:
    """Intervalos [inicio, fin) de franjas ocupadas."""

    def __init__(self, intervalos: Iterable[Intervalo] = ()) -> None:
        ordenados = sorted(intervalos)
        for inicio, fin in ordenados:
            if fin <= inicio:
                raise ValueError(f"intervalo vacío o invertido: ({inicio}, {fin})")
        self._raiz = _construir(ordenados, 0, len(ordenados))

    def solapados(self, inicio: int, fin: int) -> list[Intervalo]:
        """Intervalos que comparten alguna franja con [inicio, fin), por orden de inicio."""
        hallados: list[Intervalo] = []
        self._buscar(self._raiz, inicio, fin, hallados)
        return hallados

    def _buscar(
        self, nodo: _Nodo | None, inicio: int, fin: int, hallados: list[Intervalo]
    ) -> None:
        if nodo is None or nodo.max_fin <= inicio:  # todo el subárbol termina antes
            return
        self._buscar(nodo.izquierdo, inicio, fin, hallados)
        a, b = nodo.intervalo
        if a >= fin:  # este y los de la derecha empiezan después
            return
        if b > inicio:
            hallados.append(nodo.intervalo)
        self._buscar(nodo.derecho, inicio, fin, hallados)

    def esta_libre(self, inicio: int, fin: int) -> bool:
        """Indica si [inicio, fin) no toca ningún intervalo."""
        return not self.solapados(inicio, fin)

    def huecos_libres(self, desde: int, hasta: int, duracion_minima: int = 1) -> list[Intervalo]:
        """Tramos libres máximos de [desde, hasta) con al menos `duracion_minima` franjas."""
        huecos: list[Intervalo] = []
        libre_desde = desde
        for a, b in [*self.solapados(desde, hasta), (hasta, hasta)]:
            if min(a, hasta) - libre_desde >= max(1, duracion_minima):
                huecos.append((libre_desde, min(a, hasta)))
            libre_desde = max(libre_desde, b)
        return huecos
