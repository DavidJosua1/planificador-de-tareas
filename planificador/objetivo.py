"""Función de costo del plan, compartida por todos los solvers.

Los costos son enteros en centésimas porque CP-SAT solo acepta coeficientes
enteros. Menor es mejor.
"""

from planificador.energia import curva_energia, deficit_energia
from planificador.modelos import (
    ENERGIA_REQUERIDA,
    Asignacion,
    Configuracion,
    EstadoPlan,
    Plan,
    Tarea,
)
from planificador.tiempo import FRANJAS_POR_DIA

ESCALA = 100


def urgencia(tarea: Tarea) -> float:
    """1 / (días hasta el plazo + 1); 0 si no tiene plazo."""
    if tarea.plazo is None:
        return 0.0
    return 1 / (tarea.plazo // FRANJAS_POR_DIA + 1)


def costo_inicio(
    tarea: Tarea, inicio: int, curva: list[float], configuracion: Configuracion
) -> int:
    """Costo de empezar la tarea en `inicio`: prioridad, urgencia y energía."""
    c = configuracion
    franja_normalizada = inicio / max(1, c.num_franjas - 1)
    peso_temprano = c.w_prioridad * tarea.prioridad + c.w_urgencia * urgencia(tarea)
    deficit = deficit_energia(ENERGIA_REQUERIDA[tarea.energia], curva, inicio, tarea.duracion)
    return round(ESCALA * (peso_temprano * franja_normalizada + c.w_energia * deficit))


def costo_omision(tarea: Tarea, configuracion: Configuracion) -> int:
    """Costo de dejar fuera la tarea. Su valor es la prioridad."""
    return round(ESCALA * configuracion.w_omitir * tarea.prioridad)


def costo_par_pesado(configuracion: Configuracion) -> int:
    """Costo de dos tareas de energía alta seguidas, sin descanso entre ellas."""
    return round(ESCALA * configuracion.w_fatiga)


def contar_pares_pesados(tareas: list[Tarea], inicios: dict[str, int]) -> int:
    """Cuenta las tareas de energía alta que empiezan justo al terminar otra."""
    pesadas = [t for t in tareas if t.energia == "alta" and t.id in inicios]
    fines = {inicios[t.id] + t.duracion for t in pesadas}
    return sum(inicios[t.id] in fines for t in pesadas)


def costo_plan(
    tareas: list[Tarea], inicios: dict[str, int], configuracion: Configuracion
) -> int:
    """Costo total de un plan. Las tareas sin inicio cuentan como omitidas."""
    curva = curva_energia(configuracion)
    total = sum(
        costo_inicio(t, inicios[t.id], curva, configuracion)
        if t.id in inicios
        else costo_omision(t, configuracion)
        for t in tareas
    )
    return total + costo_par_pesado(configuracion) * contar_pares_pesados(tareas, inicios)


def _motivo_omision(tarea: Tarea, inicios: dict[str, int], sin_hueco: dict[str, str]) -> str:
    if tarea.id in sin_hueco:
        return sin_hueco[tarea.id]
    for dependencia in tarea.depende_de:
        if dependencia not in inicios:
            return f"depende de '{dependencia}', que quedó fuera"
    return "no cupo junto con las demás tareas elegidas"


def construir_plan(
    tareas: list[Tarea],
    inicios: dict[str, int],
    sin_hueco: dict[str, str],
    configuracion: Configuracion,
    estado: EstadoPlan,
    motivo: str | None = None,
) -> Plan:
    """Arma el `Plan` a partir de los inicios elegidos por un solver."""
    asignaciones = [
        Asignacion(id_tarea=t.id, inicio=inicios[t.id], fin=inicios[t.id] + t.duracion)
        for t in tareas
        if t.id in inicios
    ]
    return Plan(
        estado=estado,
        motivo=motivo,
        asignaciones=sorted(asignaciones, key=lambda a: a.inicio),
        omitidas={
            t.id: _motivo_omision(t, inicios, sin_hueco) for t in tareas if t.id not in inicios
        },
        costo=costo_plan(tareas, inicios, configuracion),
    )
