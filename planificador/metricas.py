"""Métricas de calidad de un plan, independientes del solver que lo armó."""

from dataclasses import dataclass

from planificador.energia import curva_energia, deficit_energia
from planificador.modelos import ENERGIA_REQUERIDA, Configuracion, EventoFijo, Plan, Tarea
from planificador.objetivo import contar_pares_pesados, franjas_de_trabajo, longitudes_de_racha
from planificador.tope import es_descanso, franjas_de_eventos, rompe_el_tope, texto_tope


@dataclass(frozen=True)
class Metricas:
    """Resumen de un plan. Los tiempos están en franjas.

    Si el plan no es factible, las demás métricas describen solo lo que quedó
    asignado y no se deben comparar con las de un plan factible.
    """

    incumplimientos: list[str]  # restricciones duras rotas
    retraso_ponderado: int  # suma de prioridad · franjas pasadas del plazo
    ajuste_energia: float  # fracción de la energía requerida que se cubre, en [0, 1]
    racha_maxima: int  # franjas de trabajo seguidas sin descanso
    pares_pesados: int  # tareas de energía alta pegadas a otra
    omitidas: int

    @property
    def factible(self) -> bool:
        """Indica si el plan cumple todas las restricciones duras."""
        return not self.incumplimientos


def revisar_factibilidad(
    plan: Plan,
    tareas: list[Tarea],
    eventos: list[EventoFijo],
    configuracion: Configuracion,
) -> list[str]:
    """Restricciones duras que el plan incumple; lista vacía si es válido."""
    if plan.estado in ("INFEASIBLE", "UNKNOWN"):
        return [plan.motivo or "no hay plan"]

    por_id = {t.id: t for t in tareas}
    inicios = {a.id_tarea: a.inicio for a in plan.asignaciones}
    errores: list[str] = []
    if len(inicios) != len(plan.asignaciones):
        errores.append("hay tareas asignadas más de una vez")

    bloques = [(e.inicio, e.fin, e.id) for e in eventos]
    bloques += [(a.inicio, a.fin, a.id_tarea) for a in plan.asignaciones]
    fin_previo, previo = 0, ""  # bloque que termina más tarde hasta ahora
    for inicio, fin, nombre in sorted(bloques):
        if inicio < fin_previo:
            errores.append(f"'{previo}' y '{nombre}' se solapan")
        if fin > fin_previo:
            fin_previo, previo = fin, nombre

    for a in plan.asignaciones:
        t = por_id[a.id_tarea]
        if a.fin - a.inicio != t.duracion:
            errores.append(f"'{t.id}' no tiene su duración de {t.duracion} franjas")
        if a.fin > configuracion.num_franjas:
            errores.append(f"'{t.id}' termina fuera del día")
        if t.ventanas and not any(v <= a.inicio and a.fin <= w for v, w in t.ventanas):
            errores.append(f"'{t.id}' está fuera de sus ventanas")
        if t.plazo_duro and t.plazo is not None and a.fin > t.plazo:
            errores.append(f"'{t.id}' incumple su plazo duro")
        for d in t.depende_de:
            if d not in inicios or inicios[d] + por_id[d].duracion > a.inicio:
                errores.append(f"'{t.id}' no respeta su dependencia '{d}'")

    de_tareas = {
        f
        for a in plan.asignaciones
        if not es_descanso(por_id[a.id_tarea], configuracion)
        for f in range(a.inicio, a.fin)
    }
    if rompe_el_tope(de_tareas, franjas_de_eventos(eventos, configuracion), configuracion):
        errores.append(f"se supera el tope de {texto_tope(configuracion)}")

    errores += [
        f"falta la tarea obligatoria '{t.id}'"
        for t in tareas
        if t.obligatoria and t.id not in inicios
    ]
    return errores


def calcular_metricas(
    plan: Plan,
    tareas: list[Tarea],
    eventos: list[EventoFijo],
    configuracion: Configuracion | None = None,
) -> Metricas:
    """Calcula las métricas del plan.

    El retraso ponderado cuenta solo las tareas asignadas; las que quedaron
    fuera se reportan en `omitidas`.
    """
    configuracion = configuracion or Configuracion()
    por_id = {t.id: t for t in tareas}
    inicios = {a.id_tarea: a.inicio for a in plan.asignaciones}
    asignadas = [t for t in tareas if t.id in inicios]

    retraso = sum(
        t.prioridad * max(0, inicios[t.id] + t.duracion - t.plazo)
        for t in asignadas
        if t.plazo is not None
    )

    curva = curva_energia(configuracion)
    requerida = sum(ENERGIA_REQUERIDA[t.energia] * t.duracion for t in asignadas)
    falta = sum(
        deficit_energia(ENERGIA_REQUERIDA[t.energia], curva, inicios[t.id], t.duracion)
        for t in asignadas
    )

    trabajo = franjas_de_trabajo(tareas, eventos, inicios, configuracion)
    return Metricas(
        incumplimientos=revisar_factibilidad(plan, tareas, eventos, configuracion),
        retraso_ponderado=retraso,
        ajuste_energia=1 - falta / requerida if requerida else 1.0,
        racha_maxima=max(longitudes_de_racha(trabajo, configuracion), default=0),
        pares_pesados=contar_pares_pesados(tareas, inicios),
        omitidas=len(tareas) - len(asignadas),
    )
