"""Respaldo voraz EDF (Earliest Deadline First) con el heap propio.

Estrategia voraz, como en la selección de actividades: entre las tareas cuyas
dependencias ya se atendieron se toma la de plazo más cercano y se ubica en el
primer hueco donde cabe. Nunca revisa una decisión, así que no garantiza el
óptimo ni encontrar un plan aunque exista.

Complejidad temporal, con n tareas, m dependencias, T franjas y duración
máxima d: O((n + m) log n) para el orden con el heap, más O(n·T·d) para buscar
los huecos. La validación previa se cuenta aparte.
"""

from math import inf

from planificador.estructuras.heap import MinHeap
from planificador.modelos import Configuracion, EventoFijo, Plan, Tarea
from planificador.objetivo import construir_plan
from planificador.tope import es_descanso, franjas_de_eventos, pasa_al_agregar
from planificador.validacion import ResultadoValidacion, analizar


def _plazos_efectivos(
    tareas: list[Tarea], validacion: ResultadoValidacion, num_franjas: int
) -> dict[str, float]:
    """Límite usado para ordenar cada tarea.

    Cuenta el plazo y también el último fin que permiten sus ventanas o eventos,
    si es anterior al fin del día. Una dependencia hereda el límite de sus
    sucesoras menos lo que ellas duran.
    """
    por_id = {t.id: t for t in tareas}
    plazos: dict[str, float] = {t.id: inf if t.plazo is None else t.plazo for t in tareas}
    for t in tareas:
        dominio = validacion.dominios[t.id]
        if dominio and dominio[-1] + t.duracion < num_franjas:
            plazos[t.id] = min(plazos[t.id], dominio[-1] + t.duracion)
    for i in reversed(validacion.orden):
        for d in por_id[i].depende_de:
            plazos[d] = min(plazos[d], plazos[i] - por_id[i].duracion)
    return plazos


def _asignar(
    tareas: list[Tarea],
    eventos: list[EventoFijo],
    validacion: ResultadoValidacion,
    configuracion: Configuracion,
    obligatorias_primero: bool,
) -> dict[str, int]:
    """Una pasada voraz. Devuelve el inicio de cada tarea que logró ubicar."""
    num_franjas = configuracion.num_franjas
    por_id = {t.id: t for t in tareas}
    plazos = _plazos_efectivos(tareas, validacion, num_franjas)
    claves = {
        t.id: (
            obligatorias_primero and t.id not in validacion.obligatorias,
            plazos[t.id],
            -t.prioridad,
            posicion,
            t.id,
        )
        for posicion, t in enumerate(tareas)
    }
    faltan = {t.id: len(set(t.depende_de)) for t in tareas}
    sucesoras: dict[str, list[str]] = {t.id: [] for t in tareas}
    for t in tareas:
        for d in set(t.depende_de):
            sucesoras[d].append(t.id)

    listas = MinHeap(claves[i] for i in faltan if faltan[i] == 0)
    ocupada = [False] * num_franjas  # los eventos ya están fuera de los dominios
    inicios: dict[str, int] = {}
    # Clases y tareas ubicadas que no son pausa.
    trabajo = franjas_de_eventos(eventos, configuracion)
    while listas:
        tarea = por_id[listas.extraer_minimo()[-1]]
        if all(d in inicios for d in tarea.depende_de):
            minimo = max((inicios[d] + por_id[d].duracion for d in tarea.depende_de), default=0)
            for s in validacion.dominios[tarea.id]:
                if s < minimo or any(ocupada[s : s + tarea.duracion]):
                    continue
                if not es_descanso(tarea, configuracion):
                    if pasa_al_agregar(trabajo, s, s + tarea.duracion, configuracion):
                        continue
                    trabajo.update(range(s, s + tarea.duracion))
                inicios[tarea.id] = s
                ocupada[s : s + tarea.duracion] = [True] * tarea.duracion
                break
        for j in sucesoras[tarea.id]:
            faltan[j] -= 1
            if faltan[j] == 0:
                listas.insertar(claves[j])
    return inicios


def resolver_edf(
    tareas: list[Tarea],
    eventos: list[EventoFijo],
    configuracion: Configuracion | None = None,
) -> Plan:
    """Arma un plan con EDF respetando eventos, ventanas, plazos duros y dependencias.

    Devuelve un plan vacío con estado "INFEASIBLE" si la validación demuestra
    que no hay solución, o "UNKNOWN" si EDF no logra ubicar las obligatorias.
    """
    configuracion = configuracion or Configuracion()
    validacion = analizar(tareas, eventos, configuracion)
    if not validacion.es_valido:
        return Plan(estado="INFEASIBLE", motivo="; ".join(validacion.errores))

    for obligatorias_primero in (False, True):
        inicios = _asignar(tareas, eventos, validacion, configuracion, obligatorias_primero)
        fuera = sorted(validacion.obligatorias - inicios.keys())
        if not fuera:
            return construir_plan(
                tareas, eventos, inicios, validacion.sin_hueco, configuracion, estado="FEASIBLE"
            )
    return Plan(
        estado="UNKNOWN",
        motivo="EDF no pudo ubicar las tareas obligatorias: " + ", ".join(fuera),
    )
