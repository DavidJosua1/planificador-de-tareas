"""Riesgo de varios días por Monte Carlo: un atraso se propaga al día siguiente.

Usa el mismo modelo de duraciones que `riesgo.py` (log-normal con mediana d · f) y la
misma forma de ejecutar un día: en el orden del plan, ninguna tarea antes de su hora
y los eventos fijos interrumpen. La diferencia es el final del día: lo que no se
alcanzó a hacer no se termina de noche, sino que ocupa el comienzo del día siguiente
y empuja lo que estaba planificado ahí.

Complejidad temporal, con N simulaciones, D días, n bloques en total y k eventos por
día: O(N · (n + D) · (k + 1)).
"""

from collections.abc import Mapping
from datetime import date, timedelta

import numpy as np

from planificador import rutina
from planificador.almacen import PlanGuardado
from planificador.riesgo import SIMULACIONES_PREDETERMINADAS

_TOLERANCIA = 1e-9


def _avanzar(comienzo: np.ndarray, trabajo: np.ndarray, bloqueos: list[tuple[int, int]]) -> np.ndarray:
    """Cuándo se termina `trabajo` empezando en `comienzo`, saltando los eventos."""
    fin = comienzo + trabajo
    for inicio_evento, fin_evento in bloqueos:
        interrumpe = (fin_evento > comienzo) & (inicio_evento < fin)
        fin = fin + np.where(interrumpe, fin_evento - np.maximum(comienzo, inicio_evento), 0.0)
    return fin


def dias_hasta_terminar(
    planes: Mapping[date, PlanGuardado],
    num_simulaciones: int = SIMULACIONES_PREDETERMINADAS,
    semilla: int = 0,
) -> dict[tuple[date, str], np.ndarray]:
    """Para cada tarea planificada, cuántos días después de su fecha se termina.

    La clave es (fecha, id de la tarea en ese plan) y el valor, un arreglo con un
    entero por simulación: 0 si se terminó ese mismo día, 1 si al siguiente, etc.
    """
    if num_simulaciones < 1:
        raise ValueError("se necesita al menos una simulación")
    if not planes:
        return {}
    azar = np.random.default_rng(semilla)
    resultado: dict[tuple[date, str], np.ndarray] = {}
    arrastre = np.zeros(num_simulaciones)  # franjas de trabajo que pasan al día siguiente
    fecha, ultima = min(planes), max(planes)
    while fecha <= ultima:
        guardado = planes.get(fecha)
        if guardado is None:  # un día sin plan solo absorbe atraso
            arrastre = np.maximum(arrastre - rutina.Configuracion().num_franjas, 0.0)
            fecha += timedelta(days=1)
            continue
        conf = guardado.dia.configuracion
        visible, plan = rutina.separar_pausas(guardado.dia, guardado.plan)
        bloqueos = sorted((e.inicio, e.fin) for e in visible.eventos)
        por_id = {t.id: t for t in visible.tareas}
        cursor = np.where(arrastre > 0, _avanzar(np.zeros(num_simulaciones), arrastre, bloqueos), 0.0)
        for asignacion in sorted(plan.asignaciones, key=lambda a: a.inicio):
            tarea = por_id[asignacion.id_tarea]
            estimada = guardado.estimadas.get(tarea.id, tarea.duracion)
            factor = guardado.factores.get(tarea.categoria, conf.factor_sesgo_inicial)
            ruido = np.exp(conf.sigma_duracion * azar.standard_normal(num_simulaciones))
            cursor = _avanzar(
                np.maximum(asignacion.inicio, cursor), estimada * factor * ruido, bloqueos
            )
            exceso = np.maximum(cursor - conf.num_franjas - _TOLERANCIA, 0.0)
            resultado[fecha, tarea.id] = np.ceil(exceso / conf.num_franjas).astype(int)
        arrastre = np.maximum(cursor - conf.num_franjas, 0.0)
        fecha += timedelta(days=1)
    return resultado


def probabilidad_de_terminar(
    terminos: Mapping[tuple[date, str], np.ndarray],
    bloques: Mapping[date, list[str]],
    plazo: date,
) -> float:
    """Probabilidad de que todos esos bloques estén terminados a más tardar en `plazo`.

    Un bloque que no está en ningún plan cuenta como no terminado.
    """
    a_tiempo: np.ndarray | None = None
    for fecha, ids in bloques.items():
        for id_ in ids:
            partes = [v for (f, i), v in terminos.items() if f == fecha and i.split("~parte")[0] == id_]
            if not partes:
                return 0.0
            for dias in partes:
                cumple = dias <= (plazo - fecha).days
                a_tiempo = cumple if a_tiempo is None else a_tiempo & cumple
    return 1.0 if a_tiempo is None else float(np.mean(a_tiempo))
