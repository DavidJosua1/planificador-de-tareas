"""Flujo máximo (Edmonds-Karp) como chequeo rápido de factibilidad.

Edmonds-Karp es Ford-Fulkerson buscando cada camino aumentante con BFS, es decir,
el de menos arcos.

Grafo: fuente -> tarea obligatoria (capacidad = duración) -> franjas permitidas
(capacidad 1) -> sumidero (capacidad 1). Si el flujo máximo es menor que la suma
de duraciones, las obligatorias no caben.

Es una relajación: permite partir una tarea en franjas sueltas e ignora el orden
entre tareas. Por eso "infactible" es seguro, pero "factible" no garantiza que
exista un plan. CP-SAT lo usa como chequeo previo.

Explicación por corte mínimo: al terminar, los nodos alcanzables desde la fuente
en el grafo residual forman el lado de la fuente de un corte mínimo. Sus tareas A
son el cuello de botella: cada franja permitida a A que quedó fuera del alcance
la usa una sola de ellas, así que la capacidad del corte es la duración de las
demás más |N(A)|, las franjas permitidas a A. Por el teorema de flujo máximo y
corte mínimo, A necesita exactamente `demanda - flujo` franjas más que |N(A)|
(la condición de Hall).

Complejidad temporal: O(V·E²) en general. Aquí las capacidades hacia el sumidero
limitan el flujo a T (franjas), así que bastan a lo más T caminos: O(T·E), con
E = O(n·T) para n tareas.
"""

from collections import deque
from collections.abc import Hashable, Mapping
from dataclasses import dataclass

from planificador.modelos import Configuracion, EventoFijo, Tarea
from planificador.tiempo import MINUTOS_POR_FRANJA, franja_a_hora
from planificador.validacion import ResultadoValidacion, analizar

_FUENTE = ("fuente",)
_SUMIDERO = ("sumidero",)


@dataclass(frozen=True)
class ResultadoFlujo:
    """Franjas que las obligatorias necesitan y cuántas se les pudo asignar."""

    flujo: int
    demanda: int
    # Del corte mínimo; vacíos si todo cabe.
    tareas_cuello: tuple[str, ...] = ()
    franjas_cuello: tuple[int, ...] = ()  # permitidas a alguna de esas tareas

    @property
    def factible(self) -> bool:
        """False garantiza que no hay plan; True no garantiza que lo haya."""
        return self.flujo == self.demanda

    def explicacion(self, tareas: list[Tarea], configuracion: Configuracion) -> str | None:
        """Por qué no caben las obligatorias, o None si el flujo no lo demuestra."""
        if self.factible:
            return None
        por_id = {t.id: t for t in tareas}
        nombres = ", ".join(f"'{por_id[i].nombre}'" for i in self.tareas_cuello)
        necesitan = sum(por_id[i].duracion for i in self.tareas_cuello)
        return (
            f"Las tareas obligatorias no caben juntas: {nombres} necesitan "
            f"{_en_franjas(necesitan)} y entre todas solo tienen "
            f"{_en_franjas(len(self.franjas_cuello))} permitidas "
            f"({_tramos(self.franjas_cuello, configuracion)}). "
            f"Faltan {_en_franjas(self.demanda - self.flujo)}: hay que quitar la marca de "
            "obligatoria a alguna, acortarla o ampliar su horario o su plazo."
        )


def _en_franjas(n: int) -> str:
    horas = n * MINUTOS_POR_FRANJA / 60
    return f"{n} {'franja' if n == 1 else 'franjas'} ({horas:g} h)"


def _tramos(franjas: tuple[int, ...], configuracion: Configuracion) -> str:
    """Franjas ordenadas como tramos de reloj, p. ej. "06:00-08:00 y 10:00-11:00"."""
    tramos: list[list[int]] = []
    for f in franjas:
        if tramos and tramos[-1][1] == f:
            tramos[-1][1] = f + 1
        else:
            tramos.append([f, f + 1])
    textos = [
        "-".join(franja_a_hora(x, configuracion.inicio_dia).strftime("%H:%M") for x in tramo)
        for tramo in tramos
    ]
    return " y ".join(filter(None, [", ".join(textos[:-1]), textos[-1]]))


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


def _edmonds_karp(
    capacidades: Mapping[Hashable, Mapping[Hashable, int]], fuente: Hashable, sumidero: Hashable
) -> tuple[int, dict[Hashable, dict[Hashable, int]]]:
    """Flujo máximo y grafo residual final."""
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
    return total, residual


def flujo_maximo(
    capacidades: Mapping[Hashable, Mapping[Hashable, int]], fuente: Hashable, sumidero: Hashable
) -> int:
    """Flujo máximo en un grafo dado como capacidades[u][v]."""
    return _edmonds_karp(capacidades, fuente, sumidero)[0]


def corte_minimo(
    capacidades: Mapping[Hashable, Mapping[Hashable, int]], fuente: Hashable, sumidero: Hashable
) -> tuple[int, set[Hashable]]:
    """Flujo máximo y lado de la fuente de un corte mínimo (BFS en el residual)."""
    total, residual = _edmonds_karp(capacidades, fuente, sumidero)
    alcanzables = {fuente}
    cola = deque([fuente])
    while cola:
        for v, capacidad in residual[cola.popleft()].items():
            if capacidad > 0 and v not in alcanzables:
                alcanzables.add(v)
                cola.append(v)
    return total, alcanzables


def comprobar_factibilidad(
    tareas: list[Tarea],
    eventos: list[EventoFijo],
    configuracion: Configuracion | None = None,
    validacion: ResultadoValidacion | None = None,
) -> ResultadoFlujo:
    """Comprueba si las obligatorias caben en las franjas que tienen permitidas.

    Las franjas permitidas salen de los dominios podados, que ya descuentan
    eventos, ventanas, plazos duros y dependencias. `validacion` evita repetir el
    análisis si ya se hizo.
    """
    configuracion = configuracion or Configuracion()
    validacion = validacion or analizar(tareas, eventos, configuracion)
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
    flujo, lado_fuente = corte_minimo(capacidades, _FUENTE, _SUMIDERO)
    if flujo == demanda:
        return ResultadoFlujo(flujo, demanda)
    cuello = tuple(t.id for t in tareas if ("tarea", t.id) in lado_fuente)
    franjas = {f for i in cuello for _, f in capacidades[("tarea", i)]}
    return ResultadoFlujo(flujo, demanda, cuello, tuple(sorted(franjas)))
