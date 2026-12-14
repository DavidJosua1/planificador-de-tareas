"""Solver por backtracking, con el mismo esquema que N-reinas o Sudoku.

Se decide una tarea por nivel del árbol: cada uno de sus inicios posibles (los
dominios ya podados por `validacion`) o dejarla fuera, si no es obligatoria. Una
rama se abandona en cuanto hay un solapamiento o una dependencia rota. Al llegar
a una hoja se compara el plan (primero la prioridad omitida, después el costo) y
se guarda el mejor.

`Busqueda` es el núcleo que reutilizan branch and bound y Las Vegas: ellos solo
cambian el orden de exploración y la poda.

Complejidad temporal, con n tareas y T franjas: O((T + 1)^n · (n + T)) en el
peor caso, porque cada tarea tiene hasta T + 1 opciones y evaluar una hoja cuesta
O(n + T). Sirve solo para instancias pequeñas: con un día de 32 franjas y tareas
sin restricciones deja de terminar en pocos segundos a partir de unas 5 tareas.
Con ventanas, plazos y dependencias llega a unas 8.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from planificador.energia import curva_energia
from planificador.modelos import Configuracion, EventoFijo, Plan, Tarea
from planificador.objetivo import (
    construir_plan,
    contar_pares_pesados,
    costo_descanso,
    costo_inicio,
    costo_omision,
    costo_par_pesado,
    franjas_de_trabajo,
)
from planificador.tope import es_descanso, franjas_de_eventos, pasa_al_agregar
from planificador.validacion import ResultadoValidacion, analizar


@dataclass(frozen=True)
class ResultadoBusqueda:
    """Plan encontrado y esfuerzo que costó encontrarlo."""

    plan: Plan
    nodos: int
    reinicios: int = 0


class LimiteNodos(Exception):
    """La búsqueda superó el número de nodos permitido."""


class Busqueda:
    """Recorrido en profundidad del árbol de decisiones."""

    def __init__(
        self,
        tareas: list[Tarea],
        eventos: list[EventoFijo],
        configuracion: Configuracion,
        validacion: ResultadoValidacion,
    ) -> None:
        self.tareas = tareas
        self.eventos = eventos
        self.configuracion = configuracion
        self.validacion = validacion
        self.por_id = {t.id: t for t in tareas}
        self.sucesoras: dict[str, list[str]] = {t.id: [] for t in tareas}
        for t in tareas:
            for d in set(t.depende_de):
                self.sucesoras[d].append(t.id)

        curva = curva_energia(configuracion)
        self.costos = {
            t.id: {
                s: costo_inicio(t, s, curva, configuracion) for s in validacion.dominios[t.id]
            }
            for t in tareas
        }
        self.omision = {t.id: costo_omision(t, configuracion) for t in tareas}

        # Estado de la rama actual.
        self.inicios: dict[str, int] = {}
        self.omitidas: set[str] = set()
        self.ocupadas: set[int] = set()  # los eventos ya están fuera de los dominios
        self.clases = franjas_de_eventos(eventos, configuracion)
        self.trabajo = set(self.clases)  # más las de las ubicadas que no son pausa

        self.mejor_inicios: dict[str, int] | None = None
        self.mejor_clave: tuple[int, int] | None = None  # (prioridad omitida, costo)
        self.nodos = 0
        self.limite: int | None = None  # nodo en el que se interrumpe la búsqueda
        self.orden = self.ordenar_tareas()

    # --- Puntos que cambian entre los solvers --------------------------------

    def ordenar_tareas(self) -> list[Tarea]:
        """Orden topológico: cada tarea después de sus dependencias."""
        return [self.por_id[i] for i in self.validacion.orden]

    def opciones(self, tarea: Tarea) -> Iterable[int | None]:
        """Inicios a probar, en orden. None significa dejar la tarea fuera."""
        return [*self.validacion.dominios[tarea.id], None]

    def podar(self, nivel: int, costo: int) -> bool:
        """El backtracking simple no poda por costo."""
        return False

    # --- Restricciones y costo -----------------------------------------------

    def puede_ubicar(self, tarea: Tarea, inicio: int) -> bool:
        """Sin solapamiento, sin romper dependencias y sin pasar el tope."""
        fin = inicio + tarea.duracion
        if not self.ocupadas.isdisjoint(range(inicio, fin)):
            return False
        for d in tarea.depende_de:
            if d in self.omitidas:
                return False
            if d in self.inicios and self.inicios[d] + self.por_id[d].duracion > inicio:
                return False
        if any(j in self.inicios and fin > self.inicios[j] for j in self.sucesoras[tarea.id]):
            return False
        return es_descanso(tarea, self.configuracion) or not pasa_al_agregar(
            self.trabajo, inicio, fin, self.configuracion
        )

    def puede_omitir(self, tarea: Tarea) -> bool:
        """No es obligatoria y ninguna tarea ya ubicada depende de ella."""
        return tarea.id not in self.validacion.obligatorias and not any(
            j in self.inicios for j in self.sucesoras[tarea.id]
        )

    def costo_acoplado(self) -> int:
        """Fatiga y descanso: dependen de varias tareas a la vez.

        Nunca bajan al ubicar más tareas, así que sirven como costo parcial.
        """
        c = self.configuracion
        trabajo = franjas_de_trabajo(self.tareas, self.eventos, self.inicios, c)
        pares = contar_pares_pesados(self.tareas, self.inicios)
        return costo_par_pesado(c) * pares + costo_descanso(trabajo, c)

    def prioridad_omitida(self) -> int:
        """Prioridad que la rama actual ya dejó fuera."""
        return sum(self.por_id[i].prioridad for i in self.omitidas)

    # --- Recorrido -----------------------------------------------------------

    def explorar(self, nivel: int = 0, costo: int = 0) -> None:
        """Visita el subárbol; `costo` suma colocaciones y omisiones ya decididas."""
        if self.limite is not None and self.nodos >= self.limite:
            raise LimiteNodos
        self.nodos += 1

        if nivel == len(self.orden):
            clave = (self.prioridad_omitida(), costo + self.costo_acoplado())
            if self.mejor_clave is None or clave < self.mejor_clave:
                self.mejor_clave, self.mejor_inicios = clave, dict(self.inicios)
            return
        if self.podar(nivel, costo):
            return

        tarea = self.orden[nivel]
        for inicio in self.opciones(tarea):
            if inicio is None:
                if self.puede_omitir(tarea):
                    self.omitidas.add(tarea.id)
                    self.explorar(nivel + 1, costo + self.omision[tarea.id])
                    self.omitidas.remove(tarea.id)
            elif self.puede_ubicar(tarea, inicio):
                franjas = range(inicio, inicio + tarea.duracion)
                trabaja = () if es_descanso(tarea, self.configuracion) else franjas
                self.inicios[tarea.id] = inicio
                self.ocupadas.update(franjas)
                self.trabajo.update(trabaja)
                self.explorar(nivel + 1, costo + self.costos[tarea.id][inicio])
                self.trabajo.difference_update(trabaja)
                self.ocupadas.difference_update(franjas)
                del self.inicios[tarea.id]

    def reiniciar_rama(self) -> None:
        """Vuelve a la raíz tras una interrupción. Conserva la mejor solución."""
        self.inicios.clear()
        self.omitidas.clear()
        self.ocupadas.clear()
        self.trabajo = set(self.clases)

    def resultado(self, completa: bool, reinicios: int = 0) -> ResultadoBusqueda:
        """Arma la respuesta. `completa` indica que se recorrió todo el árbol."""
        if self.mejor_inicios is None:
            plan = (
                Plan(estado="INFEASIBLE", motivo="Las tareas obligatorias no caben juntas")
                if completa
                else Plan(estado="UNKNOWN", motivo="Límite de nodos alcanzado sin un plan")
            )
        else:
            plan = construir_plan(
                self.tareas,
                self.eventos,
                self.mejor_inicios,
                self.validacion.sin_hueco,
                self.configuracion,
                estado="OPTIMAL" if completa else "FEASIBLE",
                motivo=None if completa else "Límite de nodos alcanzado",
            )
        return ResultadoBusqueda(plan, self.nodos, reinicios)


def buscar(
    clase: type[Busqueda],
    tareas: list[Tarea],
    eventos: list[EventoFijo],
    configuracion: Configuracion | None,
    limite_nodos: int | None,
) -> ResultadoBusqueda:
    """Valida el día y recorre el árbol una vez con la estrategia `clase`."""
    configuracion = configuracion or Configuracion()
    validacion = analizar(tareas, eventos, configuracion)
    if not validacion.es_valido:
        return ResultadoBusqueda(
            Plan(estado="INFEASIBLE", motivo="; ".join(validacion.errores)), nodos=0
        )
    busqueda = clase(tareas, eventos, configuracion, validacion)
    busqueda.limite = limite_nodos
    try:
        busqueda.explorar()
    except LimiteNodos:
        return busqueda.resultado(completa=False)
    return busqueda.resultado(completa=True)


def resolver_backtracking(
    tareas: list[Tarea],
    eventos: list[EventoFijo],
    configuracion: Configuracion | None = None,
    limite_nodos: int | None = None,
) -> ResultadoBusqueda:
    """El mejor plan por enumeración de todos los planes válidos.

    Con `limite_nodos` se corta antes y devuelve el mejor plan visto.
    """
    return buscar(Busqueda, tareas, eventos, configuracion, limite_nodos)
