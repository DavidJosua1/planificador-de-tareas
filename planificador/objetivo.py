"""Función de costo del plan, compartida por todos los solvers.

Los costos son enteros en centésimas porque CP-SAT solo acepta coeficientes
enteros. Menor es mejor.

Cada término blando se normaliza a [0, 1] antes de aplicar su peso:

    prioridad   (p / 5) · t̂
    urgencia    u · t̂
    energía     déficit / (energía requerida · duración): fracción que falta
    omisión     p / 5
    fatiga      1 por cada par de tareas pesadas seguidas
    descanso    1 por cada franja de trabajo que excede cada umbral de descanso
                (leve y fuerte, cada uno con su peso)
    margen      fracción de la duración pesimista (percentil 90) que quedaría
                después del plazo

El margen usa la misma log-normal que el riesgo: la tarea dura d · f · exp(sigma·Z)
y su percentil 90 es P90. Se penaliza cuando inicio + P90 supera el plazo, es
decir, cuando fin + colchón lo supera, con colchón = P90 - d.
"""

from math import exp
from statistics import NormalDist

from planificador.energia import curva_energia, deficit_energia
from planificador.modelos import (
    ENERGIA_REQUERIDA,
    Asignacion,
    PRIORIDAD_MAXIMA,
    Configuracion,
    EstadoPlan,
    EventoFijo,
    Plan,
    Tarea,
)
from planificador.tiempo import FRANJAS_POR_DIA

ESCALA = 100
PERCENTIL_MARGEN = 0.9
_Z_MARGEN = NormalDist().inv_cdf(PERCENTIL_MARGEN)


def urgencia(tarea: Tarea) -> float:
    """1 / (días hasta el plazo + 1); 0 si no tiene plazo."""
    if tarea.plazo is None:
        return 0.0
    return 1 / (tarea.plazo // FRANJAS_POR_DIA + 1)


def duracion_pesimista(tarea: Tarea, configuracion: Configuracion) -> float:
    """Percentil 90 de lo que puede durar la tarea, en franjas."""
    factor = 1.0 if tarea.duracion_corregida else configuracion.factor_sesgo_inicial
    return tarea.duracion * factor * exp(_Z_MARGEN * configuracion.sigma_duracion)


def falta_de_margen(tarea: Tarea, inicio: int, configuracion: Configuracion) -> float:
    """Fracción de la duración pesimista que queda después del plazo, en [0, 1]."""
    if tarea.plazo is None:
        return 0.0
    p90 = duracion_pesimista(tarea, configuracion)
    return min(1.0, max(0.0, inicio + p90 - tarea.plazo) / p90)


def costo_inicio(
    tarea: Tarea, inicio: int, curva: list[float], configuracion: Configuracion
) -> int:
    """Costo de empezar la tarea en `inicio`: prioridad, urgencia, energía y margen."""
    c = configuracion
    franja_normalizada = inicio / max(1, c.num_franjas - 1)
    importancia = tarea.prioridad / PRIORIDAD_MAXIMA
    peso_temprano = c.w_prioridad * importancia + c.w_urgencia * urgencia(tarea)
    requerida = ENERGIA_REQUERIDA[tarea.energia]
    deficit = deficit_energia(requerida, curva, inicio, tarea.duracion)
    falta = deficit / (requerida * tarea.duracion)
    margen = c.w_margen * falta_de_margen(tarea, inicio, c)
    return round(ESCALA * (peso_temprano * franja_normalizada + c.w_energia * falta + margen))


def costo_omision(tarea: Tarea, configuracion: Configuracion) -> int:
    """Costo de dejar fuera la tarea. Su valor es la prioridad.

    Si vence dentro del día, omitirla además la deja sin ningún margen; sin esto,
    una tarea vencida saldría más barata fuera que dentro.
    """
    c = configuracion
    sin_margen = c.w_margen if tarea.plazo is not None and tarea.plazo <= c.num_franjas else 0
    return round(ESCALA * (c.w_omitir * tarea.prioridad / PRIORIDAD_MAXIMA + sin_margen))


def costo_par_pesado(configuracion: Configuracion) -> int:
    """Costo de dos tareas de energía alta seguidas, sin descanso entre ellas."""
    return round(ESCALA * configuracion.w_fatiga)


def contar_pares_pesados(tareas: list[Tarea], inicios: dict[str, int]) -> int:
    """Cuenta las tareas de energía alta que empiezan justo al terminar otra."""
    pesadas = [t for t in tareas if t.energia == "alta" and t.id in inicios]
    fines = {inicios[t.id] + t.duracion for t in pesadas}
    return sum(inicios[t.id] in fines for t in pesadas)


def niveles_descanso(configuracion: Configuracion) -> tuple[tuple[int, int], ...]:
    """Pares (franjas seguidas permitidas, costo de cada franja que las excede)."""
    c = configuracion
    return (
        (c.max_franjas_sin_descanso, round(ESCALA * c.w_descanso)),
        (c.max_franjas_sin_descanso_fuerte, round(ESCALA * c.w_descanso_fuerte)),
    )


def es_descanso(tarea: Tarea, configuracion: Configuracion) -> bool:
    """Indica si la tarea cuenta como pausa y no como trabajo (p. ej., el almuerzo)."""
    return tarea.categoria in configuracion.categorias_descanso


def franjas_de_trabajo(
    tareas: list[Tarea],
    eventos: list[EventoFijo],
    inicios: dict[str, int],
    configuracion: Configuracion,
) -> set[int]:
    """Franjas del día ocupadas por eventos o por tareas que no son de descanso."""
    ocupadas = [(e.inicio, e.fin) for e in eventos]
    ocupadas += [
        (inicios[t.id], inicios[t.id] + t.duracion)
        for t in tareas
        if t.id in inicios and not es_descanso(t, configuracion)
    ]
    return {f for a, b in ocupadas for f in range(a, min(b, configuracion.num_franjas))}


def longitudes_de_racha(trabajo: set[int], configuracion: Configuracion) -> list[int]:
    """Largo de la racha en cada franja de trabajo, en orden.

    Solo un hueco de al menos `franjas_descanso` franjas corta la racha. Un
    hueco más corto no es un descanso y cuenta como parte de la racha.
    """
    rachas: list[int] = []
    racha = 0  # franjas transcurridas desde el último descanso
    anterior: int | None = None
    for franja in sorted(trabajo):
        hueco = None if anterior is None else franja - anterior - 1
        if hueco is None or hueco >= configuracion.franjas_descanso:
            racha = 0
        else:
            racha += hueco
        racha += 1
        rachas.append(racha)
        anterior = franja
    return rachas


def contar_franjas_sin_descanso(
    trabajo: set[int], configuracion: Configuracion, maximo: int | None = None
) -> int:
    """Franjas de trabajo cuya racha supera `maximo` (por defecto, el umbral leve)."""
    if maximo is None:
        maximo = configuracion.max_franjas_sin_descanso
    return sum(r > maximo for r in longitudes_de_racha(trabajo, configuracion))


def costo_descanso(trabajo: set[int], configuracion: Configuracion) -> int:
    """Penalización escalonada por trabajar seguido."""
    return sum(
        costo * contar_franjas_sin_descanso(trabajo, configuracion, maximo)
        for maximo, costo in niveles_descanso(configuracion)
    )


def costo_plan(
    tareas: list[Tarea],
    eventos: list[EventoFijo],
    inicios: dict[str, int],
    configuracion: Configuracion,
) -> int:
    """Costo total de un plan. Las tareas sin inicio cuentan como omitidas."""
    curva = curva_energia(configuracion)
    total = sum(
        costo_inicio(t, inicios[t.id], curva, configuracion)
        if t.id in inicios
        else costo_omision(t, configuracion)
        for t in tareas
    )
    total += costo_par_pesado(configuracion) * contar_pares_pesados(tareas, inicios)
    trabajo = franjas_de_trabajo(tareas, eventos, inicios, configuracion)
    return total + costo_descanso(trabajo, configuracion)


def _motivo_omision(tarea: Tarea, inicios: dict[str, int], sin_hueco: dict[str, str]) -> str:
    if tarea.id in sin_hueco:
        return sin_hueco[tarea.id]
    for dependencia in tarea.depende_de:
        if dependencia not in inicios:
            return f"depende de '{dependencia}', que quedó fuera"
    return "no cupo junto con las demás tareas elegidas"


def construir_plan(
    tareas: list[Tarea],
    eventos: list[EventoFijo],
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
        costo=costo_plan(tareas, eventos, inicios, configuracion),
    )
