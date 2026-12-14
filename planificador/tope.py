"""Tope obligatorio de trabajo seguido.

Una racha son franjas de trabajo separadas por huecos de menos de
`Configuracion.franjas_descanso`: solo una pausa así de larga la corta. Ninguna
racha que incluya una tarea puede pasar de `Configuracion.max_franjas_seguidas`.
Las formadas solo por clases o eventos (o por tareas ya empezadas) se respetan
como están, pero no se les puede pegar trabajo. Las tareas de descanso y comida
cuentan como pausa.

Añadir trabajo nunca acorta una racha, así que un plan parcial que rompe el tope
no se arregla agregando tareas. Por eso sirve para podar en todos los solvers.

Complejidad temporal: `rompe_el_tope` es O(W log W) con W franjas de trabajo.
`cabe_sin_tope` es un backtracking, exponencial en el peor caso, con límite de
nodos.
"""

from planificador.modelos import Configuracion, EventoFijo, Tarea

LIMITE_NODOS_EXPLICACION = 5_000


def es_descanso(tarea: Tarea, configuracion: Configuracion) -> bool:
    """Indica si la tarea cuenta como pausa y no como trabajo (p. ej., el almuerzo)."""
    return tarea.categoria in configuracion.categorias_descanso


def franjas_de_eventos(eventos: list[EventoFijo], configuracion: Configuracion) -> set[int]:
    """Franjas del día que ocupan las clases y eventos fijos."""
    return {f for e in eventos for f in range(e.inicio, min(e.fin, configuracion.num_franjas))}


def rachas(trabajo: set[int], pausa_minima: int) -> list[tuple[int, int]]:
    """Tramos [inicio, fin) sin una pausa de al menos `pausa_minima` franjas."""
    tramos: list[list[int]] = []
    for franja in sorted(trabajo):
        if tramos and franja - tramos[-1][1] < pausa_minima:
            tramos[-1][1] = franja + 1
        else:
            tramos.append([franja, franja + 1])
    return [(a, b) for a, b in tramos]


def rompe_el_tope(
    de_tareas: set[int], otras: set[int], configuracion: Configuracion
) -> bool:
    """Si alguna racha con franjas `de_tareas` supera el máximo.

    `otras` son las de eventos y tareas ya empezadas: cuentan para el largo, pero
    una racha formada solo por ellas no infringe nada.
    """
    maximo = configuracion.max_franjas_seguidas
    if maximo is None or not de_tareas:
        return False
    return any(
        fin - inicio > maximo and any(f in de_tareas for f in range(inicio, fin))
        for inicio, fin in rachas(de_tareas | otras, configuracion.franjas_descanso)
    )


def pasa_al_agregar(
    trabajo: set[int], inicio: int, fin: int, configuracion: Configuracion
) -> bool:
    """Si la racha que forma una tarea en [inicio, fin) supera el máximo.

    Equivale a `rompe_el_tope` cuando `trabajo` (clases y tareas ya puestas) no lo
    infringe, pero solo recorre la racha de la tarea nueva: O(máximo + pausa). Es
    la versión que usan las búsquedas, que la llaman en cada colocación.
    """
    maximo = configuracion.max_franjas_seguidas
    if maximo is None:
        return False
    pausa = configuracion.franjas_descanso
    primera, ultima = inicio, fin
    for paso in (-1, 1):
        franja = inicio - 1 if paso < 0 else fin
        libres = 0
        while libres < pausa and ultima - primera <= maximo:
            if franja in trabajo:
                primera, ultima = min(primera, franja), max(ultima, franja + 1)
                libres = 0
            else:
                libres += 1
            franja += paso
    return ultima - primera > maximo


def texto_tope(configuracion: Configuracion) -> str:
    """"3 h de trabajo seguido", para los motivos."""
    return f"{(configuracion.max_franjas_seguidas or 0) / 2:g} h de trabajo seguido"


def cabe_sin_tope(
    tareas: list[Tarea],
    dominios: dict[str, list[int]],
    franjas_libres: int,
    limite_nodos: int = LIMITE_NODOS_EXPLICACION,
) -> bool:
    """Si las tareas entran juntas cuando no se exige el tope.

    Busca una sola colocación sin solapes y con las dependencias en orden. True
    la demuestra; False puede ser también que se agotó el límite de nodos.
    """
    if sum(t.duracion for t in tareas) > franjas_libres:
        return False
    por_id = {t.id: t for t in tareas}
    if any(d not in por_id for t in tareas for d in t.depende_de):
        return False
    orden = sorted(tareas, key=lambda t: (len(dominios[t.id]), -t.duracion, t.id))
    inicios: dict[str, int] = {}
    ocupadas: set[int] = set()
    nodos = 0

    def respeta(tarea: Tarea, inicio: int) -> bool:
        fin = inicio + tarea.duracion
        return all(
            d not in inicios or inicios[d] + por_id[d].duracion <= inicio
            for d in tarea.depende_de
        ) and all(
            tarea.id not in por_id[j].depende_de or fin <= s for j, s in inicios.items()
        )

    def ubicar(nivel: int) -> bool:
        nonlocal nodos
        if nivel == len(orden):
            return True
        tarea = orden[nivel]
        for inicio in dominios[tarea.id]:
            franjas = range(inicio, inicio + tarea.duracion)
            if not ocupadas.isdisjoint(franjas) or not respeta(tarea, inicio):
                continue
            nodos += 1
            if nodos > limite_nodos:
                return False
            inicios[tarea.id] = inicio
            ocupadas.update(franjas)
            if ubicar(nivel + 1):
                return True
            ocupadas.difference_update(franjas)
            del inicios[tarea.id]
        return False

    return ubicar(0)
