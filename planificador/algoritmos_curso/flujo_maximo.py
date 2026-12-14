"""Flujo máximo (Edmonds-Karp) como chequeo rápido de factibilidad.

Edmonds-Karp es Ford-Fulkerson buscando cada camino aumentante con BFS, es decir,
el de menos arcos.

Grafo: fuente -> tarea obligatoria (capacidad = duración) -> franjas permitidas
(capacidad 1) -> sumidero (capacidad 1). Si el flujo máximo es menor que la suma
de duraciones, las obligatorias no caben.

Es una relajación: permite partir una tarea en franjas sueltas e ignora el orden
entre tareas. Por eso "infactible" es seguro, pero "factible" no garantiza que
exista un plan.

Complejidad temporal: O(V·E²) en general. Aquí las capacidades hacia el sumidero
limitan el flujo a T (franjas), así que bastan a lo más T caminos: O(T·E), con
E = O(n·T) para n tareas.
"""

from collections import deque
from collections.abc import Hashable, Mapping
from dataclasses import dataclass

from planificador.modelos import Configuracion, EventoFijo, Tarea
from planificador.validacion import analizar

_FUENTE = ("fuente",)
_SUMIDERO = ("sumidero",)


@dataclass(frozen=True)
class ResultadoFlujo:
    """Franjas que las obligatorias necesitan y cuántas se les pudo asignar."""

    flujo: int
    demanda: int

    @property
    def factible(self) -> bool:
        """False garantiza que no hay plan; True no garantiza que lo haya."""
        return self.flujo == self.demanda


def _camino_bfs(
    residual: dict[Hashable, dict[Hashable, int]], fuente: Hashable, sumidero: Hashable
) -> dict[Hashable, Hashable] | None:
    """Padre de cada nodo en el camino aumentante más corto, o None si no hay."""
    padre: dict[Hashable, Hashable] = {fuente: fuente}
    cola = deque([fuente])
    while cola:
        u = cola.popleft()
        for v, capacidad in residual[u].items():
            if capacidad > 0 and v not in padre:
                padre[v] = u
                if v == sumidero:
                    return padre
                cola.append(v)
    return None


def flujo_maximo(
    capacidades: Mapping[Hashable, Mapping[Hashable, int]], fuente: Hashable, sumidero: Hashable
) -> int:
    """Flujo máximo en un grafo dado como capacidades[u][v]."""
    if fuente == sumidero:
        raise ValueError("la fuente y el sumidero deben ser distintos")
    residual: dict[Hashable, dict[Hashable, int]] = {fuente: {}, sumidero: {}}
    for u, arcos in capacidades.items():
        for v, capacidad in arcos.items():
            residual.setdefault(u, {})
            residual.setdefault(v, {})
            residual[u][v] = residual[u].get(v, 0) + capacidad
            residual[v].setdefault(u, 0)  # arco de retroceso

    total = 0
    while (padre := _camino_bfs(residual, fuente, sumidero)) is not None:
        camino = []
        v = sumidero
        while v != fuente:
            camino.append((padre[v], v))
            v = padre[v]
        cuello = min(residual[u][v] for u, v in camino)
        for u, v in camino:
            residual[u][v] -= cuello
            residual[v][u] += cuello
        total += cuello
    return total


def comprobar_factibilidad(
    tareas: list[Tarea], eventos: list[EventoFijo], configuracion: Configuracion | None = None
) -> ResultadoFlujo:
    """Comprueba si las obligatorias caben en las franjas que tienen permitidas.

    Las franjas permitidas salen de los dominios podados, que ya descuentan
    eventos, ventanas, plazos duros y dependencias.
    """
    configuracion = configuracion or Configuracion()
    validacion = analizar(tareas, eventos, configuracion)
    if tareas and not validacion.dominios:  # ids, referencias o ciclos inválidos
        raise ValueError("; ".join(validacion.errores))

    capacidades: dict[Hashable, dict[Hashable, int]] = {_FUENTE: {}}
    demanda = 0
    for tarea in tareas:
        if tarea.id not in validacion.obligatorias:
            continue
        demanda += tarea.duracion
        nodo = ("tarea", tarea.id)
        capacidades[_FUENTE][nodo] = tarea.duracion
        permitidas = {
            f for s in validacion.dominios[tarea.id] for f in range(s, s + tarea.duracion)
        }
        capacidades[nodo] = {("franja", f): 1 for f in sorted(permitidas)}
        for f in permitidas:
            capacidades[("franja", f)] = {_SUMIDERO: 1}
    return ResultadoFlujo(flujo_maximo(capacidades, _FUENTE, _SUMIDERO), demanda)
