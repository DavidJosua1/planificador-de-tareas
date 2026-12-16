"""Planificación en dos niveles de las tareas para repartir.

`proponer` calcula, sin escribir nada: el macro decide el día de cada bloque y, para
los primeros días del horizonte, el planificador diario comprueba que de verdad
caben. Si un día no puede con lo que le tocó, ese par tarea-día se prohíbe y se
reparte otra vez. `aplicar` guarda una propuesta que el usuario aprobó.

El horizonte empieza mañana: el día en curso no se toca.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from itertools import count
from math import floor
from typing import Any

from planificador import dias_guardados, duraciones, preferencias, riesgo_semana, rutina
from planificador.almacen import Almacen, Pendiente, PlanGuardado
from planificador.ejecucion import con_modo_reproducible
from planificador.macro import DiaMacro, TareaMacro, partir, resolver_macro
from planificador.modelos import Dia

PREFIJO = "semana-"
DIAS_DE_DETALLE = 7
HORIZONTE = 28
INTENTOS = 6


def pendiente_de(id_bloque: str) -> int | None:
    """De qué tarea para repartir sale este id del día, o None."""
    if not id_bloque.startswith(PREFIJO):
        return None
    numero = id_bloque.removeprefix(PREFIJO).split("-", 1)[0]
    return int(numero) if numero.isdigit() else None


def franjas_cubiertas(almacen: Almacen, desde: date) -> dict[int, int]:
    """Franjas estimadas de cada pendiente que ya están hechas o puestas de `desde` en adelante.

    Un bloque de un día pasado que no se hizo no cuenta: ese trabajo se vuelve a repartir.
    """
    hechas = {(h.fecha, h.id_tarea) for h in almacen.hechas()}
    cubiertas: dict[int, int] = {}
    for fecha, tarea in almacen.bloques_agregados(PREFIJO):
        id_ = pendiente_de(tarea["id"])
        if id_ is not None and (fecha >= desde or (fecha, tarea["id"]) in hechas):
            cubiertas[id_] = cubiertas.get(id_, 0) + tarea["duracion"]
    return cubiertas


def capacidad(datos: Mapping[str, Any]) -> int:
    """Franjas de trabajo nuevo que admite un día ya armado."""
    dia = Dia.model_validate(datos)
    conf = dia.configuracion
    ocupadas = {f for e in dia.eventos for f in range(e.inicio, e.fin)}
    libres = conf.num_franjas - len(ocupadas) - sum(t.duracion for t in dia.tareas)
    maximo = conf.max_franjas_seguidas
    if maximo is not None:
        libres = libres * maximo // (maximo + conf.franjas_descanso)
    return max(libres, 0)


def _corregida(estimada: int, factor: float) -> int:
    return max(1, floor(estimada * factor + 0.5))


def _bloques(restante: int, factor: float, maximo: int) -> tuple[int, ...]:
    """Franjas estimadas de cada bloque, de modo que ya corregido no pase de `maximo`."""
    mayor = max((e for e in range(1, maximo + 1) if _corregida(e, factor) <= maximo), default=1)
    return partir(restante, mayor)


@dataclass(frozen=True)
class Propuesta:
    """Lo que se guardaría si el usuario la aprueba."""

    bloques: dict[date, list[dict[str, Any]]] = field(default_factory=dict)
    planes: dict[date, PlanGuardado] = field(default_factory=dict)
    fuera: dict[str, str] = field(default_factory=dict)  # nombre -> motivo
    antes: dict[date, dict[str, Any]] = field(default_factory=dict)  # el día al calcular
    ultimo_dia_de_detalle: date | None = None
    # nombre -> probabilidad de terminarla antes de su fecha límite, con propagación
    probabilidades: dict[str, float] = field(default_factory=dict)


def _probabilidades(
    bloques: Mapping[date, list[dict[str, Any]]],
    planes: Mapping[date, PlanGuardado],
    pendientes: Mapping[int, Pendiente],
    almacen: Almacen,
    de_detalle: set[date],
) -> dict[str, float]:
    """Solo de las tareas con fecha límite cuyos bloques nuevos tienen todos hora."""
    todos = {f: p for f in de_detalle if (p := almacen.plan_guardado(f)) is not None}
    todos.update(planes)
    terminos = riesgo_semana.dias_hasta_terminar(todos)
    por_tarea: dict[int, dict[date, list[str]]] = {}
    for fecha, tareas in bloques.items():
        for t in tareas:
            por_tarea.setdefault(pendiente_de(t["id"]), {}).setdefault(fecha, []).append(t["id"])
    return {
        p.nombre: riesgo_semana.probabilidad_de_terminar(terminos, suyos, p.plazo)
        for i, suyos in por_tarea.items()
        if (p := pendientes[i]).plazo is not None and suyos.keys() <= de_detalle
    }


def _tarea_del_bloque(
    p: Pendiente, estimada: int, k: int, total: int, anterior: str | None
) -> dict[str, Any]:
    tarea: dict[str, Any] = {
        "id": f"{PREFIJO}{p.id}-{uuid.uuid4().hex[:8]}",
        "nombre": p.nombre if total == 1 else f"{p.nombre} ({k + 1} de {total})",
        "duracion": estimada,
        "prioridad": p.prioridad,
        "energia": p.energia,
        "categoria": p.categoria,
    }
    if anterior:  # dos bloques de la misma tarea en el mismo día conservan su orden
        tarea["depende_de"] = [anterior]
    return tarea


def _resolver_dia(
    fecha: date,
    datos: dict[str, Any],
    almacen: Almacen,
    factores: Mapping[str, float],
    solver: str,
    hoy: date,
) -> PlanGuardado:
    dia = con_modo_reproducible(Dia.model_validate(datos), True)
    guardado = almacen.plan_guardado(fecha)
    if guardado is not None:
        # Conserva lo que el usuario fijó o quitó en ese plan.
        return dias_guardados.volver_a_planificar(guardado, dia, datos, hoy, factores)
    dia = preferencias.aplicar(dia, preferencias.vigentes(almacen))
    r = duraciones.resolver(dia, factores, solver, 200_000, partir=True)
    return PlanGuardado(
        datos=datos, dia=r.dia, plan=r.ejecucion.plan, riesgo=r.riesgo, solver=solver,
        segundos=r.ejecucion.segundos, estimadas=r.estimadas, factores=r.factores,
    )


def _programadas(plan: PlanGuardado) -> set[str]:
    return {duraciones.id_original(a.id_tarea) for a in plan.plan.asignaciones}


def proponer(
    almacen: Almacen,
    hoy: date,
    factores: Mapping[str, float] | None = None,
    solver: str = "cpsat",
    horizonte: int = HORIZONTE,
    detalle: int = DIAS_DE_DETALLE,
) -> Propuesta:
    """Cómo se repartiría lo que falta de cada tarea para repartir. No escribe nada."""
    factores = factores or {}
    desde = hoy + timedelta(days=1)
    fechas = [desde + timedelta(days=i) for i in range(horizonte)]
    de_detalle = set(fechas[:detalle])
    originales = {f: rutina.armar_dia(f, almacen) for f in fechas}
    dias = [DiaMacro(f, capacidad(originales[f])) for f in fechas]

    cubiertas = franjas_cubiertas(almacen, desde)
    todos = {p.id: p for p in almacen.pendientes()}
    faltan = {
        i: (p, p.duracion - cubiertas.get(i, 0))
        for i, p in todos.items()
        if p.duracion > cubiertas.get(i, 0)
    }
    maximo = Dia(fecha=desde).configuracion.max_franjas_seguidas or 48
    estimadas: dict[str, tuple[int, ...]] = {}
    tareas: list[TareaMacro] = []
    prohibidos: set[tuple[str, date]] = set()
    ya_puestos = almacen.bloques_agregados(PREFIJO)
    for i, (p, restante) in faltan.items():
        factor = factores.get(p.categoria, 1.0)
        clave = str(i)
        estimadas[clave] = _bloques(restante, factor, maximo)
        tareas.append(TareaMacro(
            clave, p.nombre,
            tuple(_corregida(e, factor) for e in estimadas[clave]),
            prioridad=p.prioridad, plazo=p.plazo, plazo_duro=p.plazo_duro,
            depende_de=tuple(str(d) for d in p.depende_de if d in faltan),
        ))
        for previa in p.depende_de:
            # Lo previo que ya está puesto en días futuros también manda.
            ultimo = max(
                (f for f, t in ya_puestos if pendiente_de(t["id"]) == previa and f >= desde),
                default=None,
            )
            if ultimo is not None:
                prohibidos |= {(clave, f) for f in fechas if f <= ultimo}

    sin_bloques: dict[date, set[str]] = {}

    def ya_cabian(fecha: date) -> set[str]:
        """Lo que ese día programa sin ningún bloque nuevo: no se puede perder."""
        if fecha not in sin_bloques:
            sin_bloques[fecha] = _programadas(
                _resolver_dia(fecha, originales[fecha], almacen, factores, solver, hoy)
            )
        return sin_bloques[fecha]

    fallos: dict[str, str] = {}
    # Termina: pasados los reintentos, cada vuelta con fallos deja fuera alguna tarea.
    for intento in count():
        activas = [t for t in tareas if t.id not in fallos]
        reparto = resolver_macro(activas, dias, prohibidos)
        bloques: dict[date, list[dict[str, Any]]] = {}
        duenos: dict[str, str] = {}
        for t in activas:
            anterior: tuple[date, str] | None = None
            for k, fecha in enumerate(reparto.dias.get(t.id, ())):
                previo = anterior[1] if anterior and anterior[0] == fecha else None
                nueva = _tarea_del_bloque(
                    todos[int(t.id)], estimadas[t.id][k], k, len(t.bloques), previo
                )
                bloques.setdefault(fecha, []).append(nueva)
                duenos[nueva["id"]] = t.id
                anterior = (fecha, nueva["id"])

        planes: dict[date, PlanGuardado] = {}
        nuevos_prohibidos: set[tuple[str, date]] = set()
        for fecha in sorted(bloques.keys() & de_detalle):
            datos = {
                **originales[fecha], "tareas": [*originales[fecha]["tareas"], *bloques[fecha]]
            }
            plan = _resolver_dia(fecha, datos, almacen, factores, solver, hoy)
            planes[fecha] = plan
            puestas = _programadas(plan)
            del_dia = {t["id"]: duenos[t["id"]] for t in bloques[fecha]}
            culpables = {dueno for id_, dueno in del_dia.items() if id_ not in puestas}
            if not culpables and not ya_cabian(fecha) <= puestas:
                por_prioridad = sorted(
                    set(del_dia.values()), key=lambda c: (todos[int(c)].prioridad, c)
                )
                culpables = {por_prioridad[0]}
            nuevos_prohibidos |= {(c, fecha) for c in culpables}

        if not nuevos_prohibidos:
            break
        if intento >= INTENTOS - 1:
            for clave, fecha in nuevos_prohibidos:
                fallos[clave] = (
                    f"se probó en varios días y, al armar el {fecha:%d/%m} en detalle, "
                    "no cupo con tus horarios, pausas y descansos"
                )
        else:
            prohibidos |= nuevos_prohibidos

    fuera = {todos[int(c)].nombre: m for c, m in {**reparto.fuera, **fallos}.items()}
    return Propuesta(
        bloques=bloques,
        planes=planes,
        fuera=fuera,
        antes={f: originales[f] for f in bloques},
        ultimo_dia_de_detalle=fechas[min(detalle, len(fechas)) - 1] if fechas else None,
        probabilidades=_probabilidades(bloques, planes, todos, almacen, de_detalle),
    )


def aplicar(propuesta: Propuesta, almacen: Almacen) -> None:
    """Guarda los bloques en sus días y el plan de los días de detalle."""
    for fecha, antes in propuesta.antes.items():
        if rutina.armar_dia(fecha, almacen) != antes:
            raise ValueError(
                f"el {fecha:%d/%m} cambió desde que se calculó la propuesta; calcúlala otra vez"
            )
    almacen.agregar_bloques(propuesta.bloques)
    for fecha, plan in propuesta.planes.items():
        datos = rutina.armar_dia(fecha, almacen)
        almacen.guardar_plan(plan.model_copy(update={"datos": datos}))


def quitar_bloques_futuros(almacen: Almacen, id_pendiente: int, hoy: date) -> int:
    """Quita de los días que vienen los bloques sin hacer de esa tarea. Devuelve cuántos."""
    hechas = {(h.fecha, h.id_tarea) for h in almacen.hechas()}
    sobran = [
        (fecha, t["id"])
        for fecha, t in almacen.bloques_agregados(PREFIJO)
        if pendiente_de(t["id"]) == id_pendiente and fecha > hoy and (fecha, t["id"]) not in hechas
    ]
    almacen.borrar_bloques(sobran)
    return len(sobran)
