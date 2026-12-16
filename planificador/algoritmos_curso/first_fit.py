"""First Fit Decreasing: el baseline voraz del reparto por días (bin packing).

Los días son los contenedores y los bloques de trabajo, los objetos. Se toman las
tareas de mayor a menor duración total (entre las que ya tienen resueltas sus
dependencias) y cada bloque va al **primer** día donde cabe. Si algún bloque de una
tarea no cabe en ninguno, se deshace la tarea entera.

En bin packing clásico, FFD usa a lo más 11/9 · OPT + 6/9 contenedores. Aquí el
número de días es fijo y hay plazos y dependencias, así que esa garantía no se
traslada: es una heurística sin garantía de incluir lo máximo, y no mira ni la
prioridad ni el equilibrio de la carga. Para eso se compara con `macro.py`.

Complejidad temporal, con n tareas, B bloques en total, D días y E dependencias:

- elegir en cada paso la tarea disponible más larga: O(n² + E);
- colocar los bloques, recorriendo los días desde el primero permitido: O(B · D);
- total: O(n² + E + B · D). Espacio: O(n + B + D).
"""

from collections.abc import Sequence
from datetime import date

from planificador.macro import (
    DiaMacro,
    Prohibidos,
    Reparto,
    TareaMacro,
    motivo_de_exclusion,
)


def resolver_first_fit(
    tareas: Sequence[TareaMacro], dias: Sequence[DiaMacro], prohibidos: Prohibidos = ()
) -> Reparto:
    """Reparte los bloques entre los días con First Fit Decreasing."""
    dias = sorted(dias, key=lambda d: d.fecha)
    libres = [max(d.capacidad, 0) for d in dias]
    ids = {t.id for t in tareas}
    nombres = {t.id: t.nombre for t in tareas}
    pendientes = list(tareas)
    colocadas: dict[str, tuple[date, ...]] = {}
    ultimo: dict[str, int] = {}
    fuera: set[str] = set()

    while pendientes:
        resueltas = colocadas.keys() | fuera
        listas = [
            t for t in pendientes if all(d in resueltas or d not in ids for d in t.depende_de)
        ]
        if not listas:  # un ciclo: ninguna de las que quedan puede empezar
            fuera |= {t.id for t in pendientes}
            break
        tarea = min(listas, key=lambda t: (-sum(t.bloques), t.id))
        pendientes.remove(tarea)
        previas = [d for d in tarea.depende_de if d in ids]
        if any(d in fuera for d in previas):
            fuera.add(tarea.id)
            continue

        desde = max((ultimo[d] + 1 for d in previas), default=0)
        intento = list(libres)
        elegidos: list[int] = []
        for bloque in tarea.bloques:
            sitio = next(
                (
                    i
                    for i in range(desde, len(dias))
                    if intento[i] >= bloque
                    and (tarea.id, dias[i].fecha) not in prohibidos
                    and (not tarea.plazo_duro or tarea.plazo is None or dias[i].fecha <= tarea.plazo)
                ),
                None,
            )
            if sitio is None:
                break
            intento[sitio] -= bloque
            elegidos.append(sitio)
            desde = sitio  # el bloque siguiente no puede ir antes
        if len(elegidos) < len(tarea.bloques):
            fuera.add(tarea.id)
            continue
        libres = intento
        colocadas[tarea.id] = tuple(dias[i].fecha for i in elegidos)
        ultimo[tarea.id] = elegidos[-1]

    por_id = {t.id: t for t in tareas}
    return Reparto(
        dias=colocadas,
        fuera={i: motivo_de_exclusion(por_id[i], dias, fuera, nombres) for i in sorted(fuera)},
        estado="FEASIBLE",
    )
