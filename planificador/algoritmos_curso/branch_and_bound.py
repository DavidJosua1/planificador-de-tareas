"""Ramificación y poda sobre el backtracking.

Una rama se corta cuando su costo parcial más una cota inferior del resto ya no
puede mejorar la mejor solución encontrada.

La cota es admisible (nunca supera el costo real), así que no se pierde el
óptimo: cada tarea pendiente paga al menos su opción más barata entre las que
todavía caben, y la fatiga y el descanso nunca bajan al ubicar más tareas. Si una
obligatoria pendiente ya no cabe, la cota es infinita.

Orden de exploración: primero las tareas con menos inicios posibles (MRV) y,
dentro de cada tarea, las opciones más baratas, para hallar pronto una buena
solución y podar más.

Complejidad temporal, con n tareas y T franjas: exponencial en el peor caso,
O((T + 1)^n), igual que el backtracking. Calcular la cota cuesta O(n·T·d) por
nodo (d es la duración máxima); en la práctica se recorren muchos menos nodos.
"""

from collections.abc import Iterable

from planificador.algoritmos_curso.backtracking import Busqueda, ResultadoBusqueda, buscar
from planificador.modelos import Configuracion, EventoFijo, Tarea


class BusquedaConPoda(Busqueda):
    """Backtracking con cota inferior y heurística MRV."""

    def ordenar_tareas(self) -> list[Tarea]:
        dominios = self.validacion.dominios
        return sorted(
            self.tareas, key=lambda t: (len(dominios[t.id]), -t.duracion, -t.prioridad, t.id)
        )

    def opciones(self, tarea: Tarea) -> Iterable[int | None]:
        costos = self.costos[tarea.id]
        return sorted(
            [*costos, None], key=lambda s: self.omision[tarea.id] if s is None else costos[s]
        )

    def cota_del_resto(self, nivel: int) -> int | None:
        """Cota inferior de las tareas sin decidir; None si ya no hay solución."""
        total = 0
        for tarea in self.orden[nivel:]:
            opciones = [c for s, c in self.costos[tarea.id].items() if self.puede_ubicar(tarea, s)]
            if self.puede_omitir(tarea):
                opciones.append(self.omision[tarea.id])
            if not opciones:
                return None
            total += min(opciones)
        return total

    def podar(self, nivel: int, costo: int) -> bool:
        cota = self.cota_del_resto(nivel)
        if cota is None:
            return True
        if self.mejor_costo is None:
            return False
        return costo + self.costo_acoplado() + cota >= self.mejor_costo


def resolver_branch_and_bound(
    tareas: list[Tarea],
    eventos: list[EventoFijo],
    configuracion: Configuracion | None = None,
    limite_nodos: int | None = None,
) -> ResultadoBusqueda:
    """Plan de menor costo por ramificación y poda."""
    return buscar(BusquedaConPoda, tareas, eventos, configuracion, limite_nodos)
