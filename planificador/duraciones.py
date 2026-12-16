"""Planificar con las duraciones aprendidas del historial.

El plan se arma con las duraciones corregidas por categoría y el riesgo se simula
con las estimadas originales y los mismos factores, para no contar el sesgo dos
veces. Sin factores, todo es exactamente `resolver_dia` y `simular_riesgo`.
"""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace

from planificador import ejecucion as _ejecucion
from planificador import riesgo as _riesgo
from planificador import macro, rutina
from planificador.almacen import Almacen
from planificador.aprendizaje import corregir_duraciones, factores_por_categoria
from planificador.modelos import Dia, Plan, Tarea
from planificador.tope import es_descanso


@dataclass(frozen=True)
class Preparado:
    """El día listo para el solver y lo necesario para deshacer la corrección."""

    dia: Dia
    estimadas: dict[str, int] = field(default_factory=dict)  # id -> duración original
    avisos: list[str] = field(default_factory=list)


def id_original(id_: str) -> str:
    """El id de la tarea del día, aunque se haya planificado partida."""
    return re.sub(r"~parte\d+$", "", id_)


def _partes(original: Tarea, corregida: Tarea, maximo: int) -> list[tuple[Tarea, int]] | None:
    """La tarea en bloques que caben en el tope, cada uno con su parte de la estimación."""
    tamanos = macro.partir(corregida.duracion, maximo)
    n = len(tamanos)
    if original.duracion < n:
        return None
    base, resto = divmod(original.duracion, n)
    partes = []
    for k, duracion in enumerate(tamanos):
        parte = corregida.model_copy(update={
            "id": f"{original.id}~parte{k + 1}",
            "nombre": f"{original.nombre} ({k + 1} de {n})",
            "duracion": duracion,
            "depende_de": [f"{original.id}~parte{k}"] if k else list(original.depende_de),
        })
        partes.append((parte, base + (k < resto)))
    return partes


def factores_del_historial(almacen: Almacen) -> dict[str, float]:
    return factores_por_categoria(almacen.historial())


def _horas(franjas: int) -> str:
    return f"{franjas / 2:g} h"


def _impedimento(original: Tarea, corregida: Tarea, dia: Dia) -> str | None:
    """Por qué no se puede planificar con la duración corregida, o None."""
    conf = dia.configuracion
    maximo = conf.max_franjas_seguidas
    d = corregida.duracion
    if maximo is not None and d > maximo and not es_descanso(original, conf):
        return f"pasaría el tope de {_horas(maximo)}"
    if original.ventanas is not None and not any(b - a >= d for a, b in original.ventanas):
        return "no cabría en su horario permitido"
    if original.plazo_duro and original.plazo is not None and d > original.plazo:
        return "no terminaría antes de su plazo obligatorio"
    return None


def preparar(dia: Dia, factores: Mapping[str, float], partir: bool = False) -> Preparado:
    """El día con las duraciones corregidas, salvo donde la corrección no cabe.

    Las pausas y las tareas de horario fijo no se corrigen. Si la duración
    corregida no se puede programar, la tarea se queda con su estimación y se avisa.
    Con `partir`, la que solo pasa del tope se divide en bloques que sí caben.
    """
    if not factores:
        return Preparado(dia)
    tareas: list[Tarea] = []
    estimadas: dict[str, int] = {}
    avisos: list[str] = []
    ultima_parte: dict[str, str] = {}
    for tarea in dia.tareas:
        cruda = tarea.model_dump()
        if (
            tarea.categoria not in factores
            or rutina.es_pausa(cruda)
            or rutina.es_de_hora_fija(cruda)
        ):
            tareas.append(tarea)
            continue
        (corregida,) = corregir_duraciones([tarea], dict(factores))
        impedimento = _impedimento(tarea, corregida, dia)
        maximo = dia.configuracion.max_franjas_seguidas
        if partir and maximo is not None and corregida.duracion > maximo:
            partes = _partes(tarea, corregida, maximo)
            if partes and not any(_impedimento(tarea, p, dia) for p, _ in partes):
                for parte, estimada in partes:
                    tareas.append(parte)
                    estimadas[parte.id] = estimada
                ultima_parte[tarea.id] = partes[-1][0].id
                continue
        if impedimento:
            tareas.append(tarea)
            avisos.append(
                f"«{tarea.nombre}» suele tomarte {_horas(corregida.duracion)}, pero así "
                f"{impedimento}: se planificó con tu estimación de {_horas(tarea.duracion)}."
            )
            continue
        tareas.append(corregida)
        estimadas[tarea.id] = tarea.duracion
    if ultima_parte:
        tareas = [
            t.model_copy(update={"depende_de": [ultima_parte.get(d, d) for d in t.depende_de]})
            for t in tareas
        ]
    return Preparado(dia.model_copy(update={"tareas": tareas}), estimadas, avisos)


def simular(
    dia: Dia, plan: Plan, estimadas: Mapping[str, int], factores: Mapping[str, float]
) -> dict[str, float]:
    """El riesgo del plan, con las duraciones estimadas originales y los factores."""
    originales = [
        t.model_copy(update={"duracion": estimadas[t.id], "duracion_corregida": False})
        if t.id in estimadas
        else t
        for t in dia.tareas
    ]
    visible, mostrado = rutina.separar_pausas(dia.model_copy(update={"tareas": originales}), plan)
    return _riesgo.simular_riesgo(
        mostrado, visible.tareas, visible.eventos, visible.configuracion, factores=factores
    )


@dataclass(frozen=True)
class Resultado:
    dia: Dia  # tal como se resolvió
    ejecucion: "_ejecucion.Ejecucion"
    riesgo: dict[str, float]
    estimadas: dict[str, int]
    factores: dict[str, float]


def resolver(
    dia: Dia,
    factores: Mapping[str, float],
    solver: str,
    limite_nodos: int,
    resolver_dia: Callable | None = None,
    partir: bool = False,
) -> Resultado:
    """Resuelve el día y simula su riesgo, con lo aprendido si hay factores.

    Si con las duraciones corregidas no hay plan y con las estimadas sí, se entrega
    el de las estimadas y se avisa: es mejor un plan optimista que ninguno.
    """
    resolver_dia = resolver_dia or _ejecucion.resolver_dia
    preparado = preparar(dia, factores, partir)
    corrida = resolver_dia(preparado.dia, solver, limite_nodos)
    hay_plan = corrida.plan.estado in ("OPTIMAL", "FEASIBLE")
    if not hay_plan and preparado.estimadas:
        otra = resolver_dia(dia, solver, limite_nodos)
        if otra.plan.estado in ("OPTIMAL", "FEASIBLE"):
            preparado = Preparado(dia, avisos=[
                "Con lo que sueles tardar, tus tareas obligatorias no caben hoy: el plan "
                "usa tus estimaciones."
            ])
            corrida, hay_plan = otra, True
    if preparado.avisos:
        plan = corrida.plan.model_copy(update={"avisos": [*corrida.plan.avisos, *preparado.avisos]})
        corrida = replace(corrida, plan=plan)
    riesgo = simular(preparado.dia, corrida.plan, preparado.estimadas, factores) if hay_plan else {}
    return Resultado(preparado.dia, corrida, riesgo, preparado.estimadas, dict(factores))
