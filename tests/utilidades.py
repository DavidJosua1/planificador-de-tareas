"""Ayudas compartidas por los tests: constructores, fuerza bruta y verificación."""

import itertools
import random
from collections.abc import Iterator

from planificador.modelos import Configuracion, EventoFijo, Plan, Tarea


def tarea(id: str, duracion: int = 2, **campos) -> Tarea:
    campos.setdefault("prioridad", 3)
    return Tarea(id=id, nombre=id.upper(), duracion=duracion, **campos)


def evento(id: str, inicio: int, fin: int) -> EventoFijo:
    return EventoFijo(id=id, nombre=id, inicio=inicio, fin=fin)


def instancia_aleatoria(
    semilla: int, num_tareas: int = 4, num_franjas: int = 10
) -> tuple[list[Tarea], list[EventoFijo]]:
    """Tareas al azar y un evento; por defecto, cuatro en un día de 10 franjas."""
    azar = random.Random(semilla)
    tareas = [
        tarea(
            f"t{i}",
            azar.randint(1, 3),
            prioridad=azar.randint(1, 5),
            energia=azar.choice(["baja", "media", "alta"]),
            depende_de=[f"t{j}" for j in range(i) if azar.random() < 0.3],
            obligatoria=azar.random() < 0.4,
            plazo=azar.randint(2, num_franjas),
            plazo_duro=azar.random() < 0.4,
            ventanas=[(azar.randint(0, 3), azar.randint(num_franjas - 4, num_franjas))]
            if azar.random() < 0.3
            else None,
        )
        for i in range(num_tareas)
    ]
    inicio = azar.randint(0, num_franjas - 2)
    return tareas, [evento("clase", inicio, inicio + azar.randint(1, 2))]


def pasa_el_tope(de_tareas: set[int], de_eventos: set[int], maximo: int, pausa: int) -> bool:
    """Referencia del tope, por ventanas deslizantes (no usa `planificador.tope`).

    Una franja está activa si no forma parte de `pausa` franjas libres seguidas.
    Se pasa el tope si `maximo + 1` franjas activas seguidas tienen alguna tarea.
    """
    trabajo = de_tareas | de_eventos
    if len(trabajo) + (pausa - 1) * len(trabajo) <= maximo:  # no llega ni uniendo huecos
        return False

    def activa(f: int) -> bool:
        return not any(
            trabajo.isdisjoint(range(j, j + pausa)) for j in range(f - pausa + 1, f + 1)
        )

    return any(
        all(activa(f) for f in range(a, a + maximo + 1))
        and not de_tareas.isdisjoint(range(a, a + maximo + 1))
        for a in range(max(trabajo, default=0))
    )


def errores_del_plan(
    inicios: dict[str, int],
    tareas: list[Tarea],
    eventos: list[EventoFijo],
    num_franjas: int,
    configuracion: Configuracion | None = None,
) -> list[str]:
    """Restricciones duras que el plan incumple; lista vacía si es válido."""
    por_id = {t.id: t for t in tareas}
    errores = []
    ocupado = [f for e in eventos for f in range(e.inicio, e.fin)]
    ocupado += [f for i, s in inicios.items() for f in range(s, s + por_id[i].duracion)]
    if len(ocupado) != len(set(ocupado)):
        errores.append("solapamiento")

    for t in tareas:
        if t.id not in inicios:
            if t.obligatoria:
                errores.append(f"falta la obligatoria {t.id}")
            continue
        inicio, fin = inicios[t.id], inicios[t.id] + t.duracion
        if inicio < 0 or fin > num_franjas:
            errores.append(f"{t.id} fuera del día")
        if t.ventanas and not any(a <= inicio and fin <= b for a, b in t.ventanas):
            errores.append(f"{t.id} fuera de sus ventanas")
        if t.plazo_duro and t.plazo is not None and fin > t.plazo:
            errores.append(f"{t.id} incumple su plazo duro")
        for d in t.depende_de:
            if d not in inicios or inicios[d] + por_id[d].duracion > inicio:
                errores.append(f"{t.id} no respeta su dependencia {d}")

    c = configuracion or Configuracion()
    # Se mira al final: la fuerza bruta solo necesita saber si hay algún error.
    if not errores and c.max_franjas_seguidas is not None:
        de_tareas = {
            f
            for t in tareas
            if t.id in inicios and t.categoria not in c.categorias_descanso
            for f in range(inicios[t.id], inicios[t.id] + t.duracion)
        }
        clases = {f for e in eventos for f in range(e.inicio, e.fin)}
        if pasa_el_tope(de_tareas, clases, c.max_franjas_seguidas, c.franjas_descanso):
            errores.append("supera el tope de trabajo seguido")
    return errores


def inicios_de(plan: Plan) -> dict[str, int]:
    return {a.id_tarea: a.inicio for a in plan.asignaciones}


def planes_validos(
    tareas: list[Tarea],
    eventos: list[EventoFijo],
    num_franjas: int,
    configuracion: Configuracion | None = None,
) -> Iterator[dict[str, int]]:
    """Fuerza bruta: todos los planes válidos. Una tarea ausente está omitida."""
    opciones = [[None, *range(num_franjas - t.duracion + 1)] for t in tareas]
    for combinacion in itertools.product(*opciones):
        plan = {t.id: s for t, s in zip(tareas, combinacion) if s is not None}
        if not errores_del_plan(plan, tareas, eventos, num_franjas, configuracion):
            yield plan
