"""Validación de la entrada y poda de dominios antes de resolver.

Las dependencias forman un grafo con un arco A -> B cuando B depende de A.
Programar B exige programar también A.
"""

from collections import Counter, deque
from dataclasses import dataclass, field

from planificador.modelos import Configuracion, EventoFijo, Tarea
from planificador.tope import es_descanso, franjas_de_eventos, rompe_el_tope, texto_tope


class ErrorDependencias(ValueError):
    """Las dependencias no forman un grafo acíclico válido."""


@dataclass(frozen=True)
class RutaCritica:
    """Camino más largo del grafo de dependencias, en franjas."""

    inicio_mas_temprano: dict[str, int]
    camino: list[str]
    longitud: int


@dataclass
class ResultadoValidacion:
    """Resultado de `analizar`."""

    errores: list[str] = field(default_factory=list)
    ciclo: list[str] | None = None
    orden: list[str] = field(default_factory=list)
    ruta_critica: RutaCritica | None = None
    obligatorias: set[str] = field(default_factory=set)
    dominios: dict[str, list[int]] = field(default_factory=dict)  # inicios posibles
    sin_hueco: dict[str, str] = field(default_factory=dict)  # id -> motivo

    @property
    def es_valido(self) -> bool:
        """Indica si el día se puede enviar al solver."""
        return not self.errores


def revisar_referencias(tareas: list[Tarea], eventos: list[EventoFijo]) -> list[str]:
    """Busca ids repetidos, dependencias inexistentes y eventos solapados."""
    errores: list[str] = []
    for tipo, elementos in (("tarea", tareas), ("evento", eventos)):
        conteo = Counter(elemento.id for elemento in elementos)
        errores += [f"Id de {tipo} repetido: '{i}'" for i, n in conteo.items() if n > 1]

    ids = {tarea.id for tarea in tareas}
    for tarea in tareas:
        errores += [
            f"La tarea '{tarea.id}' depende de '{d}', que no existe"
            for d in tarea.depende_de
            if d not in ids
        ]

    anterior: EventoFijo | None = None  # el que termina más tarde hasta ahora
    for evento in sorted(eventos, key=lambda e: (e.inicio, e.fin)):
        if anterior and evento.inicio < anterior.fin:
            errores.append(f"Los eventos '{anterior.id}' y '{evento.id}' se solapan")
        if anterior is None or evento.fin > anterior.fin:
            anterior = evento
    return errores


def _sucesoras(tareas: list[Tarea]) -> dict[str, list[str]]:
    """Lista de adyacencia del grafo de dependencias."""
    sucesoras: dict[str, list[str]] = {tarea.id: [] for tarea in tareas}
    for tarea in tareas:
        for dependencia in dict.fromkeys(tarea.depende_de):
            if dependencia not in sucesoras:
                raise ErrorDependencias(f"'{tarea.id}' depende de '{dependencia}', que no existe")
            sucesoras[dependencia].append(tarea.id)
    return sucesoras


def detectar_ciclo(tareas: list[Tarea]) -> list[str] | None:
    """Busca un ciclo con DFS iterativo.

    Devuelve el ciclo con la primera tarea repetida al final (por ejemplo,
    ["a", "b", "a"]) o None si no hay ciclos.
    """
    sucesoras = _sucesoras(tareas)
    terminadas: set[str] = set()
    for raiz in sucesoras:
        if raiz in terminadas:
            continue
        camino = [raiz]
        en_camino = {raiz}
        pendientes = [iter(sucesoras[raiz])]
        while camino:
            siguiente = next(pendientes[-1], None)
            if siguiente is None:
                pendientes.pop()
                nodo = camino.pop()
                en_camino.remove(nodo)
                terminadas.add(nodo)
            elif siguiente in en_camino:
                return camino[camino.index(siguiente):] + [siguiente]
            elif siguiente not in terminadas:
                camino.append(siguiente)
                en_camino.add(siguiente)
                pendientes.append(iter(sucesoras[siguiente]))
    return None


def orden_topologico(tareas: list[Tarea]) -> list[str]:
    """Ordena las tareas de modo que cada una quede después de sus dependencias."""
    sucesoras = _sucesoras(tareas)
    grado = Counter(j for lista in sucesoras.values() for j in lista)
    cola = deque(i for i in sucesoras if grado[i] == 0)
    orden: list[str] = []
    while cola:
        actual = cola.popleft()
        orden.append(actual)
        for j in sucesoras[actual]:
            grado[j] -= 1
            if grado[j] == 0:
                cola.append(j)
    if len(orden) != len(sucesoras):
        raise ErrorDependencias("Hay dependencias circulares")
    return orden


def calcular_ruta_critica(tareas: list[Tarea]) -> RutaCritica:
    """Camino más largo en el DAG: hora más temprana de inicio de cada tarea.

    Solo considera dependencias y duraciones, no eventos ni ventanas.
    """
    por_id = {tarea.id: tarea for tarea in tareas}
    inicio: dict[str, int] = {}
    previa: dict[str, str | None] = {}
    for i in orden_topologico(tareas):
        inicio[i], previa[i] = 0, None
        for d in por_id[i].depende_de:
            fin_dependencia = inicio[d] + por_id[d].duracion
            if fin_dependencia > inicio[i]:
                inicio[i], previa[i] = fin_dependencia, d

    if not inicio:
        return RutaCritica({}, [], 0)
    ultima = max(inicio, key=lambda i: inicio[i] + por_id[i].duracion)
    longitud = inicio[ultima] + por_id[ultima].duracion
    camino: list[str] = []
    actual: str | None = ultima
    while actual is not None:
        camino.append(actual)
        actual = previa[actual]
    return RutaCritica(inicio, camino[::-1], longitud)


def obligatorias_efectivas(tareas: list[Tarea]) -> set[str]:
    """Tareas obligatorias más todas aquellas de las que dependen."""
    por_id = {tarea.id: tarea for tarea in tareas}
    obligatorias = {tarea.id for tarea in tareas if tarea.obligatoria}
    for i in reversed(orden_topologico(tareas)):
        if i in obligatorias:
            obligatorias.update(por_id[i].depende_de)
    return obligatorias


def _inicios_propios(
    tarea: Tarea, eventos: list[EventoFijo], configuracion: Configuracion
) -> tuple[list[int], str | None]:
    """Inicios posibles sin mirar dependencias, y el motivo si no queda ninguno."""
    d = tarea.duracion
    num_franjas = configuracion.num_franjas
    maximo = configuracion.max_franjas_seguidas
    # Primero el tope: no cabe en ningún día, así que es lo que hay que decir.
    if maximo is not None and d > maximo and not es_descanso(tarea, configuracion):
        horas = f"{maximo / 2:g} h"
        return [], (
            f"dura más que el tope de {texto_tope(configuracion)}; "
            f"divídela en bloques de máximo {horas}"
        )
    inicios = list(range(num_franjas - d + 1))
    if not inicios:
        return [], f"dura {d} franjas y el día solo tiene {num_franjas}"

    if tarea.ventanas is not None:
        inicios = [s for s in inicios if any(a <= s and s + d <= b for a, b in tarea.ventanas)]
        if not inicios:
            return [], "no cabe en sus ventanas de disponibilidad"

    inicios = [s for s in inicios if all(s + d <= e.inicio or s >= e.fin for e in eventos)]
    if not inicios:
        return [], "no hay un hueco libre suficiente entre los eventos fijos"

    if maximo is not None and not es_descanso(tarea, configuracion):
        clases = franjas_de_eventos(eventos, configuracion)
        inicios = [
            s for s in inicios if not rompe_el_tope(set(range(s, s + d)), clases, configuracion)
        ]
        if not inicios:
            return [], f"junto a los eventos fijos superaría el tope de {texto_tope(configuracion)}"

    if tarea.plazo_duro and tarea.plazo is not None:
        inicios = [s for s in inicios if s + d <= tarea.plazo]
        if not inicios:
            return [], "no puede terminar antes de su plazo"
    return inicios, None


def podar_dominios(
    tareas: list[Tarea], eventos: list[EventoFijo], configuracion: Configuracion
) -> tuple[dict[str, list[int]], dict[str, str]]:
    """Elimina los inicios imposibles de cada tarea.

    Devuelve los inicios posibles por tarea y el motivo de las que no tienen
    ninguno. La poda nunca descarta un inicio que aparezca en un plan válido.
    """
    por_id = {tarea.id: tarea for tarea in tareas}
    orden = orden_topologico(tareas)
    obligatorias = obligatorias_efectivas(tareas)
    dominios: dict[str, list[int]] = {}
    sin_hueco: dict[str, str] = {}

    # Hacia adelante: ventanas, eventos, plazo y fin más temprano de las dependencias.
    for i in orden:
        tarea = por_id[i]
        inicios, motivo = _inicios_propios(tarea, eventos, configuracion)
        for d in tarea.depende_de:
            if not inicios:
                break
            if not dominios[d]:
                inicios, motivo = [], f"depende de '{d}', que no se puede programar"
                break
            fin_minimo = dominios[d][0] + por_id[d].duracion
            inicios = [s for s in inicios if s >= fin_minimo]
            if not inicios:
                motivo = "no queda tiempo después de sus dependencias"
        dominios[i] = inicios
        if motivo:
            sin_hueco[i] = motivo

    # Hacia atrás: dejar tiempo a las sucesoras obligatorias. No vacía ningún
    # dominio, porque cada inicio de la sucesora ya es posterior al menor fin.
    sucesoras = _sucesoras(tareas)
    for i in reversed(orden):
        for j in sucesoras[i]:
            if j in obligatorias and dominios[j]:
                limite = dominios[j][-1]
                dominios[i] = [s for s in dominios[i] if s + por_id[i].duracion <= limite]

    return dominios, sin_hueco


def analizar(
    tareas: list[Tarea], eventos: list[EventoFijo], configuracion: Configuracion
) -> ResultadoValidacion:
    """Valida el día completo y poda los dominios."""
    resultado = ResultadoValidacion(errores=revisar_referencias(tareas, eventos))
    if resultado.errores:
        return resultado

    resultado.ciclo = detectar_ciclo(tareas)
    if resultado.ciclo:
        resultado.errores.append("Dependencia circular: " + " -> ".join(resultado.ciclo))
        return resultado

    resultado.orden = orden_topologico(tareas)
    resultado.ruta_critica = calcular_ruta_critica(tareas)
    resultado.obligatorias = obligatorias_efectivas(tareas)
    resultado.dominios, resultado.sin_hueco = podar_dominios(tareas, eventos, configuracion)
    resultado.errores = [
        f"La tarea obligatoria '{i}' no cabe: {motivo}"
        for i, motivo in resultado.sin_hueco.items()
        if i in resultado.obligatorias
    ]
    return resultado
