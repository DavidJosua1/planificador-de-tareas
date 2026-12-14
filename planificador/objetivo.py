"""Función de costo del plan, compartida por todos los solvers.

Los planes se comparan en orden estricto (`clave_plan`):

1. menor prioridad omitida: nunca se deja fuera algo que cabe para mejorar los
   términos blandos,
2. entre planes con el mismo valor incluido, menor costo.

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

from collections.abc import Callable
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
from planificador.tope import (
    cabe_sin_tope,
    es_descanso,
    franjas_de_eventos,
    texto_tope,
)
from planificador.validacion import analizar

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


def prioridad_omitida(tareas: list[Tarea], inicios: dict[str, int]) -> int:
    """Suma de las prioridades de las tareas que quedaron fuera."""
    return sum(t.prioridad for t in tareas if t.id not in inicios)


def clave_plan(
    tareas: list[Tarea],
    eventos: list[EventoFijo],
    inicios: dict[str, int],
    configuracion: Configuracion,
) -> tuple[int, int]:
    """Criterio con el que se ordenan los planes; menor es mejor."""
    return (
        prioridad_omitida(tareas, inicios),
        costo_plan(tareas, eventos, inicios, configuracion),
    )


def _hay_hueco(
    tarea: Tarea,
    inicios: dict[str, int],
    por_id: dict[str, Tarea],
    dominio: list[int],
) -> bool:
    """Si en el plan queda un hueco donde la tarea cabría sin exigir el tope."""
    ocupadas = {f for i, s in inicios.items() for f in range(s, s + por_id[i].duracion)}
    minimo = max((inicios[d] + por_id[d].duracion for d in tarea.depende_de), default=0)
    return any(
        s >= minimo and ocupadas.isdisjoint(range(s, s + tarea.duracion)) for s in dominio
    )


def _cabe_reorganizando(
    tarea: Tarea,
    inicios: dict[str, int],
    por_id: dict[str, Tarea],
    dominios: dict[str, list[int]],
    franjas_libres: int,
) -> bool:
    """Si sin tope hay un plan con la tarea, quizá en lugar de una menos prioritaria."""
    dentro = [por_id[i] for i in inicios]
    necesarias = {d for t in dentro for d in t.depende_de}
    cambiables = [
        None,
        *[t for t in dentro if t.prioridad < tarea.prioridad
          and not t.obligatoria and t.id not in necesarias],
    ]
    return any(
        cabe_sin_tope([t for t in dentro if t is not otra] + [tarea], dominios, franjas_libres)
        for otra in cambiables
    )


def _motivo_omision(
    tarea: Tarea, inicios: dict[str, int], sin_hueco: dict[str, str]
) -> str | None:
    if tarea.id in sin_hueco:
        return sin_hueco[tarea.id]
    for dependencia in tarea.depende_de:
        if dependencia not in inicios:
            return f"depende de '{dependencia}', que quedó fuera"
    return None


def motivos_de_omision(
    tareas: list[Tarea],
    eventos: list[EventoFijo],
    inicios: dict[str, int],
    sin_hueco: dict[str, str],
    configuracion: Configuracion,
    optimo: bool,
    dominios_sin_tope: dict[str, list[int]] | None = None,
    explicar: Callable[[list[str]], set[str]] | None = None,
) -> dict[str, str]:
    """Por qué quedó fuera cada tarea sin inicio.

    Se culpa al tope solo si se puede demostrar. Con un hueco libre en el plan, el
    tope es lo único que la rechaza. Si el plan es óptimo, también basta con que
    sin tope exista uno mejor que la incluya: `explicar` recibe las ids pendientes
    y devuelve las que cumplen eso. Sin `explicar` se buscan con un backtracking,
    suficiente para días pequeños.
    """
    motivos = {
        t.id: _motivo_omision(t, inicios, sin_hueco) for t in tareas if t.id not in inicios
    }
    pendientes = [i for i, motivo in motivos.items() if motivo is None]
    if pendientes and configuracion.max_franjas_seguidas is not None:
        sin_tope = configuracion.model_copy(update={"max_franjas_seguidas": None})
        if dominios_sin_tope is None:
            dominios_sin_tope = analizar(tareas, eventos, sin_tope).dominios
        por_id = {t.id: t for t in tareas}
        libres = configuracion.num_franjas - len(franjas_de_eventos(eventos, configuracion))
        de_trabajo = [i for i in pendientes if not es_descanso(por_id[i], configuracion)]
        por_tope = {
            i
            for i in de_trabajo
            if _hay_hueco(por_id[i], inicios, por_id, dominios_sin_tope[i])
        }
        resto = [i for i in de_trabajo if i not in por_tope]
        if optimo and resto:
            por_tope |= (
                explicar(resto)
                if explicar
                else {
                    i
                    for i in resto
                    if _cabe_reorganizando(por_id[i], inicios, por_id, dominios_sin_tope, libres)
                }
            )
        for i in por_tope:
            motivos[i] = (
                f"quedó fuera por el tope de {texto_tope(configuracion)}: sin él habría cabido"
            )
    return {i: m or "no cupo junto con las demás tareas elegidas" for i, m in motivos.items()}


def construir_plan(
    tareas: list[Tarea],
    eventos: list[EventoFijo],
    inicios: dict[str, int],
    sin_hueco: dict[str, str],
    configuracion: Configuracion,
    estado: EstadoPlan,
    motivo: str | None = None,
    dominios_sin_tope: dict[str, list[int]] | None = None,
    explicar: Callable[[list[str]], set[str]] | None = None,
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
        omitidas=motivos_de_omision(
            tareas,
            eventos,
            inicios,
            sin_hueco,
            configuracion,
            optimo=estado == "OPTIMAL",
            dominios_sin_tope=dominios_sin_tope,
            explicar=explicar,
        ),
        costo=costo_plan(tareas, eventos, inicios, configuracion),
    )
