"""Cambios sobre un plan guardado: mover, quitar, soltar, devolver y volver a planificar.

Ninguna función escribe en la base: devuelven el `PlanGuardado` que resultaría,
para que la interfaz pueda enseñarlo (y pedir confirmación) antes de guardarlo.
El plan siempre lo rehace `replanificacion.replanificar`.
"""

from collections.abc import Collection, Mapping
from datetime import date, datetime
from time import perf_counter
from typing import Any

from planificador import duraciones, rutina
from planificador.almacen import PlanGuardado
from planificador.modelos import Dia, Plan, Tarea
from planificador.replanificacion import MovimientoRechazado, replanificar
from planificador.tiempo import franja_actual

MOTIVO_QUITADA = "La quitaste de este plan."
MOTIVO_HECHA = "Ya la hiciste."


def desactualizado(
    guardado: PlanGuardado, datos: dict[str, Any], hechas: Collection[str] = ()
) -> bool:
    """Si el día cambió desde que se guardó el plan. Marcar algo como hecho no cuenta."""
    return rutina.sin_hechas(guardado.datos, hechas) != rutina.sin_hechas(datos, hechas)


def reloj() -> datetime:
    """La fecha y hora actuales. Está aparte para poder fijarla en los tests."""
    return datetime.now()


def primera_franja_editable(dia: Dia) -> int:
    """Desde qué franja se puede mover algo: 0 en un día futuro, ninguna en uno pasado."""
    conf = dia.configuracion
    return franja_actual(reloj(), dia.fecha, conf.inicio_dia, conf.num_franjas)


def _fuera_por_quitadas(tareas: list[Tarea], quitadas: Collection[str]) -> dict[str, str]:
    """Las quitadas y todo lo que depende de ellas, con el motivo de cada una."""
    nombres = {t.id: t.nombre for t in tareas}
    fuera = {i: MOTIVO_QUITADA for i in quitadas}
    cambio = True
    while cambio:
        cambio = False
        for t in tareas:
            culpable = next((d for d in t.depende_de if d in fuera), None)
            if t.id not in fuera and culpable is not None:
                fuera[t.id] = f"depende de «{nombres[culpable]}», que no está en este plan"
                cambio = True
    return fuera


def _para_replanificar(tarea: Tarea, fijadas: Mapping[str, int]) -> Tarea:
    # Una tarea de horario fijo trae un plazo duro que solo existe para clavarla
    # en su hora. Si se la fija a otra, ese plazo no puede impedirlo.
    if tarea.id in fijadas and rutina.es_de_hora_fija(tarea.model_dump()):
        return tarea.model_copy(update={"plazo": None, "plazo_duro": False})
    return tarea


def _rehacer(
    dia: Dia,
    datos: dict[str, Any],
    anterior: Plan,
    fijadas: Mapping[str, int],
    quitadas: Collection[str],
    ahora: int,
    hechas: Collection[str] = (),
    estimadas: Mapping[str, int] | None = None,
    factores: Mapping[str, float] | None = None,
) -> PlanGuardado:
    conf = dia.configuracion
    fuera = _fuera_por_quitadas(dia.tareas, quitadas)
    por_id = {t.id: t for t in dia.tareas}
    for i in fijadas:
        if i in fuera and i in por_id:
            raise MovimientoRechazado(i, f"«{por_id[i].nombre}» {fuera[i]}.")
    hechas = {t.id for t in dia.tareas if duraciones.id_original(t.id) in hechas}
    # Lo hecho se queda donde estaba. Si no tenía hora, ya no se programa, y lo que
    # dependía de ello queda libre.
    clavadas = {
        a.id_tarea: a.inicio for a in anterior.asignaciones if a.id_tarea in hechas
    }
    sin_hora = {i for i in hechas if i not in clavadas}
    impuestas = {
        **{i: s for i, s in clavadas.items() if s >= ahora},
        **{i: s for i, s in fijadas.items() if i not in hechas},
    }
    tareas = [
        _para_replanificar(
            t.model_copy(update={"depende_de": [d for d in t.depende_de if d not in sin_hora]}),
            impuestas,
        )
        for t in dia.tareas
        if t.id not in fuera and t.id not in sin_hora
    ]
    fuera |= {i: MOTIVO_HECHA for i in sin_hora if i in por_id}

    comienzo = perf_counter()
    plan = replanificar(anterior, tareas, dia.eventos, ahora, conf, fijadas=impuestas)
    segundos = perf_counter() - comienzo
    if plan.estado not in ("OPTIMAL", "FEASIBLE"):
        raise ValueError(plan.motivo or "no se encontró un plan")

    plan.omitidas |= fuera
    estimadas = dict(estimadas or {})
    factores = dict(factores or {})
    return PlanGuardado(
        datos=datos,
        dia=dia,
        plan=plan,
        riesgo=duraciones.simular(dia, plan, estimadas, factores),
        estimadas=estimadas,
        factores=factores,
        solver="cpsat",
        segundos=segundos,
        fijadas=dict(fijadas),
        quitadas=list(quitadas),
    )


def _exigir_sin_empezar(guardado: PlanGuardado, id_tarea: str, ahora: int) -> None:
    for a in guardado.plan.asignaciones:
        if a.id_tarea == id_tarea and a.inicio < ahora:
            nombre = next(t.nombre for t in guardado.dia.tareas if t.id == id_tarea)
            raise MovimientoRechazado(id_tarea, f"«{nombre}» ya empezó: no se puede cambiar.")


def mover(
    guardado: PlanGuardado, id_tarea: str, inicio: int, hechas: Collection[str] = ()
) -> PlanGuardado:
    """El plan con la tarea fijada en `inicio` y el resto acomodado alrededor."""
    ahora = primera_franja_editable(guardado.dia)
    _exigir_sin_empezar(guardado, id_tarea, ahora)
    # Va al final: si no puede convivir con otra fijada, se culpa a este movimiento.
    fijadas = {i: s for i, s in guardado.fijadas.items() if i != id_tarea}
    fijadas[id_tarea] = inicio
    return _rehacer(
        guardado.dia, guardado.datos, guardado.plan, fijadas, guardado.quitadas, ahora, hechas,
        guardado.estimadas, guardado.factores,
    )


def soltar(
    guardado: PlanGuardado, id_tarea: str, hechas: Collection[str] = ()
) -> PlanGuardado:
    """El plan con la tarea otra vez en manos del planificador."""
    ahora = primera_franja_editable(guardado.dia)
    _exigir_sin_empezar(guardado, id_tarea, ahora)
    fijadas = {i: s for i, s in guardado.fijadas.items() if i != id_tarea}
    return _rehacer(
        guardado.dia, guardado.datos, guardado.plan, fijadas, guardado.quitadas, ahora, hechas,
        guardado.estimadas, guardado.factores,
    )


def quitar(
    guardado: PlanGuardado, id_tarea: str, hechas: Collection[str] = ()
) -> PlanGuardado:
    """El plan sin la tarea. La tarea sigue en el día y se puede devolver."""
    ahora = primera_franja_editable(guardado.dia)
    _exigir_sin_empezar(guardado, id_tarea, ahora)
    quitadas = [*(i for i in guardado.quitadas if i != id_tarea), id_tarea]
    # Lo que dependía de ella sale con ella, así que tampoco puede seguir fijado.
    fuera = _fuera_por_quitadas(guardado.dia.tareas, quitadas)
    fijadas = {i: s for i, s in guardado.fijadas.items() if i not in fuera}
    return _rehacer(
        guardado.dia, guardado.datos, guardado.plan, fijadas, quitadas, ahora, hechas,
        guardado.estimadas, guardado.factores,
    )


def devolver(
    guardado: PlanGuardado, id_tarea: str, hechas: Collection[str] = ()
) -> PlanGuardado:
    """El plan con la tarea quitada otra vez entre las que se pueden programar."""
    ahora = primera_franja_editable(guardado.dia)
    quitadas = [i for i in guardado.quitadas if i != id_tarea]
    return _rehacer(
        guardado.dia, guardado.datos, guardado.plan, guardado.fijadas, quitadas, ahora, hechas,
        guardado.estimadas, guardado.factores,
    )


def volver_a_planificar(
    guardado: PlanGuardado,
    dia: Dia,
    datos: dict[str, Any],
    hoy: date | None = None,
    factores: Mapping[str, float] | None = None,
) -> PlanGuardado:
    """El plan del día tal como está ahora, conservando las fijadas y las quitadas.

    Una fijada que ya no se puede respetar se suelta, y `Plan.avisos` dice por qué.
    Si el día es hoy, lo que ya empezó se queda donde estaba.
    """
    hoy = hoy or reloj().date()
    preparado = duraciones.preparar(dia, factores or {}, partir=True)
    dia = preparado.dia
    ahora = 0 if dia.fecha < hoy else primera_franja_editable(dia)
    ids = {t.id for t in dia.tareas}
    empezadas = [a for a in guardado.plan.asignaciones if a.id_tarea in ids and a.inicio < ahora]
    anterior = Plan(estado="FEASIBLE", asignaciones=empezadas)
    quitadas = [i for i in guardado.quitadas if i in ids]
    fuera = _fuera_por_quitadas(dia.tareas, quitadas)

    nombres = {t.id: t.nombre for t in guardado.dia.tareas}
    fijadas: dict[str, int] = {}
    avisos: list[str] = list(preparado.avisos)
    for i, s in guardado.fijadas.items():
        if i not in ids:
            avisos.append(f"«{nombres[i]}» estaba fijada, pero ya no está en este día.")
        elif i in fuera:
            avisos.append(f"«{nombres[i]}» estaba fijada y se soltó: {fuera[i]}.")
        else:
            fijadas[i] = s

    while True:
        try:
            nuevo = _rehacer(
                dia, datos, anterior, fijadas, quitadas, ahora,
                estimadas=preparado.estimadas, factores=factores,
            )
            break
        except MovimientoRechazado as rechazo:
            del fijadas[rechazo.id_tarea]
            avisos.append(f"{rechazo} Se soltó.")
    nuevo.plan.avisos += avisos
    return nuevo


def recien_fuera(antes: PlanGuardado, despues: PlanGuardado) -> dict[str, str]:
    """Nombre y motivo de lo que estaba en el plan y saldría con el cambio.

    No cuenta la tarea que se pidió quitar: esa sale a propósito.
    """
    dentro = {a.id_tarea for a in despues.plan.asignaciones}
    pedidas = set(despues.quitadas) - set(antes.quitadas)
    nombres = {t.id: t.nombre for t in antes.dia.tareas}
    return {
        nombres[a.id_tarea]: despues.plan.omitidas.get(a.id_tarea, "")
        for a in antes.plan.asignaciones
        if a.id_tarea not in dentro and a.id_tarea not in pedidas
    }
