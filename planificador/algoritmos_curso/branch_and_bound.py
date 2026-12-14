"""Ramificación y poda sobre el backtracking.

Una rama se corta cuando ni en el mejor caso puede mejorar la mejor solución
encontrada. Como los planes se comparan por (prioridad omitida, costo), hay una
cota inferior para cada parte, y las dos son admisibles:

- prioridad omitida: la ya omitida, más la de las tareas que ya no tienen dónde
  ir, más lo que no entra ni llenando las franjas libres con las de mayor
  prioridad por franja (relajación fraccionaria de la mochila);
- costo: cada tarea pendiente paga al menos su opción más barata entre las que
  todavía caben, y la fatiga y el descanso nunca bajan al ubicar más tareas. Si
  la mejor solución ya solo se puede igualar en prioridad colocando todo lo que
  aún cabe, se descarta la opción de omitir y la cota es más ajustada.

Si una obligatoria pendiente ya no cabe, la rama no tiene solución.

Orden de exploración: primero las tareas con menos inicios posibles (MRV) y,
dentro de cada tarea, las opciones más baratas, para hallar pronto una buena
solución y podar más.

Complejidad temporal, con n tareas y T franjas: exponencial en el peor caso,
O((T + 1)^n), igual que el backtracking. Calcular la cota cuesta O(n·T·d) por
nodo (d es la duración máxima) más O(n) de la mochila fraccionaria, con el orden
calculado una sola vez; en la práctica se recorren muchos menos nodos.
"""

from collections.abc import Iterable

from planificador.algoritmos_curso.backtracking import Busqueda, ResultadoBusqueda, buscar
from planificador.modelos import Configuracion, EventoFijo, Tarea
from planificador.validacion import ResultadoValidacion


class BusquedaConPoda(Busqueda):
    """Backtracking con cota inferior y heurística MRV."""

    def __init__(
        self,
        tareas: list[Tarea],
        eventos: list[EventoFijo],
        configuracion: Configuracion,
        validacion: ResultadoValidacion,
    ) -> None:
        super().__init__(tareas, eventos, configuracion, validacion)
        bloqueadas = {
            f for e in eventos for f in range(e.inicio, min(e.fin, configuracion.num_franjas))
        }
        self.franjas_sin_eventos = configuracion.num_franjas - len(bloqueadas)
        self.por_densidad = sorted(tareas, key=lambda t: -t.prioridad / t.duracion)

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

    def prioridad_que_no_entra(self, caben: set[str]) -> int:
        """Cota de lo que habrá que omitir entre `caben` por falta de franjas."""
        libres = self.franjas_sin_eventos - len(self.ocupadas)
        total = sum(self.por_id[i].prioridad for i in caben)
        dentro = 0
        for tarea in self.por_densidad:
            if tarea.id not in caben:
                continue
            if tarea.duracion > libres:
                dentro += tarea.prioridad * libres // tarea.duracion
                break
            libres -= tarea.duracion
            dentro += tarea.prioridad
        return total - dentro

    def podar(self, nivel: int, costo: int) -> bool:
        omitida = self.prioridad_omitida()  # más la de las que ya no caben
        caben: set[str] = set()
        cota_libre = 0  # cada pendiente elige su opción más barata
        cota_colocando = 0  # cada pendiente que cabe, se coloca
        for tarea in self.orden[nivel:]:
            colocaciones = [
                c for s, c in self.costos[tarea.id].items() if self.puede_ubicar(tarea, s)
            ]
            omision = [self.omision[tarea.id]] if self.puede_omitir(tarea) else []
            if not colocaciones and not omision:
                return True
            cota_libre += min(colocaciones + omision)
            cota_colocando += min(colocaciones or omision)
            if colocaciones:
                caben.add(tarea.id)
            else:
                omitida += tarea.prioridad
        if self.mejor_clave is None:
            return False

        mejor_omitida, mejor_costo = self.mejor_clave
        minima = omitida + self.prioridad_que_no_entra(caben)
        if minima != mejor_omitida:
            return minima > mejor_omitida
        cota = cota_colocando if omitida == mejor_omitida else cota_libre
        return costo + self.costo_acoplado() + cota >= mejor_costo


def resolver_branch_and_bound(
    tareas: list[Tarea],
    eventos: list[EventoFijo],
    configuracion: Configuracion | None = None,
    limite_nodos: int | None = None,
) -> ResultadoBusqueda:
    """El mejor plan por ramificación y poda."""
    return buscar(BusquedaConPoda, tareas, eventos, configuracion, limite_nodos)
