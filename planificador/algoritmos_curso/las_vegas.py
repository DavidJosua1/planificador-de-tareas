"""Algoritmo Las Vegas: backtracking aleatorizado con reinicios.

El orden de las tareas y de sus inicios es aleatorio. Si un recorrido supera su
límite de nodos, se reinicia con otro orden y se conserva la mejor solución, que
sirve para podar (la misma cota de branch and bound).

Es Las Vegas y no Monte Carlo porque la respuesta nunca es incorrecta: solo
termina cuando un recorrido agota el árbol, lo que demuestra que es óptima. Lo
aleatorio es el tiempo. El límite se multiplica tras cada reinicio, así que
alguna vez supera el tamaño del árbol y la búsqueda termina siempre.

Complejidad temporal: el peor caso es exponencial, O((T + 1)^n). El tiempo es una
variable aleatoria que depende de la semilla; como los límites crecen en
progresión geométrica, todos los reinicios fallidos suman a lo más un múltiplo
constante del último.
"""

import random
from collections.abc import Iterable

from planificador.algoritmos_curso.backtracking import LimiteNodos, ResultadoBusqueda
from planificador.algoritmos_curso.branch_and_bound import BusquedaConPoda
from planificador.modelos import Configuracion, EventoFijo, Plan, Tarea
from planificador.validacion import ResultadoValidacion, analizar


class BusquedaAleatoria(BusquedaConPoda):
    """Misma poda que branch and bound, con órdenes al azar."""

    def __init__(
        self,
        tareas: list[Tarea],
        eventos: list[EventoFijo],
        configuracion: Configuracion,
        validacion: ResultadoValidacion,
        semilla: int,
    ) -> None:
        self.azar = random.Random(semilla)
        super().__init__(tareas, eventos, configuracion, validacion)

    def ordenar_tareas(self) -> list[Tarea]:
        return self.azar.sample(self.tareas, len(self.tareas))

    def opciones(self, tarea: Tarea) -> Iterable[int | None]:
        todas = [*self.validacion.dominios[tarea.id], None]
        self.azar.shuffle(todas)
        return todas


def resolver_las_vegas(
    tareas: list[Tarea],
    eventos: list[EventoFijo],
    configuracion: Configuracion | None = None,
    semilla: int = 0,
    limite_inicial: int = 100,
    factor: float = 2.0,
    limite_nodos: int | None = None,
) -> ResultadoBusqueda:
    """Plan de menor costo con reinicios aleatorios.

    `limite_inicial` son los nodos del primer intento y `factor` cuánto crece el
    límite en cada reinicio. `limite_nodos` acota el total de todos los intentos.
    """
    if limite_inicial < 1 or factor <= 1:
        raise ValueError("limite_inicial debe ser al menos 1 y factor mayor que 1")
    configuracion = configuracion or Configuracion()
    validacion = analizar(tareas, eventos, configuracion)
    if not validacion.es_valido:
        return ResultadoBusqueda(
            Plan(estado="INFEASIBLE", motivo="; ".join(validacion.errores)), nodos=0
        )

    busqueda = BusquedaAleatoria(tareas, eventos, configuracion, validacion, semilla)
    presupuesto = limite_inicial
    reinicios = 0
    while True:
        busqueda.limite = busqueda.nodos + presupuesto
        if limite_nodos is not None:
            busqueda.limite = min(busqueda.limite, limite_nodos)
        try:
            busqueda.explorar()
            return busqueda.resultado(completa=True, reinicios=reinicios)
        except LimiteNodos:
            if limite_nodos is not None and busqueda.nodos >= limite_nodos:
                return busqueda.resultado(completa=False, reinicios=reinicios)
        reinicios += 1
        presupuesto = max(presupuesto + 1, int(presupuesto * factor))
        busqueda.reiniciar_rama()
        busqueda.orden = busqueda.ordenar_tareas()
