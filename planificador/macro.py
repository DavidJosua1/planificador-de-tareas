"""Nivel macro: a qué día va cada bloque de trabajo.

Recibe tareas ya partidas en bloques de máximo 3 h y días con una capacidad en
franjas, y decide el día de cada bloque con CP-SAT. A qué hora va dentro del día
lo decide después el planificador diario.

Reglas:

- una tarea entra entera (todos sus bloques) o queda fuera con un motivo;
- ningún día pasa de su capacidad;
- ningún bloque va después de un plazo duro;
- los bloques de una tarea no retroceden de día, y una tarea empieza en un día
  posterior al último de cada tarea de la que depende.

Objetivo en dos etapas, como en el día: primero la mayor prioridad incluida; con
ese valor fijo, el menor atraso sobre los plazos blandos y el reparto más parejo
(suma de cuadrados de la carga), desempatando por terminar antes.

La capacidad es una relajación: no ve ventanas, contigüidad ni descansos.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from math import ceil
from typing import Literal

from ortools.sat.python import cp_model


@dataclass(frozen=True)
class TareaMacro:
    id: str
    nombre: str
    bloques: tuple[int, ...]  # franjas de cada bloque, en orden
    prioridad: int = 3
    plazo: date | None = None  # último día en que se puede trabajar en ella
    plazo_duro: bool = True
    depende_de: tuple[str, ...] = ()


@dataclass(frozen=True)
class DiaMacro:
    fecha: date
    capacidad: int  # franjas de trabajo que admite


@dataclass(frozen=True)
class Reparto:
    """El día de cada bloque de las tareas incluidas, y por qué no entró el resto."""

    dias: dict[str, tuple[date, ...]] = field(default_factory=dict)
    fuera: dict[str, str] = field(default_factory=dict)
    estado: Literal["OPTIMAL", "FEASIBLE"] = "OPTIMAL"


Prohibidos = Collection[tuple[str, date]]


def partir(duracion: int, maximo: int) -> tuple[int, ...]:
    """Parte `duracion` franjas en el menor número de bloques de `maximo` o menos.

    Los bloques salen parejos (difieren en una franja como mucho), los largos primero.
    """
    if duracion < 1 or maximo < 1:
        raise ValueError("la duración y el máximo deben ser de al menos una franja")
    n = ceil(duracion / maximo)
    base, resto = divmod(duracion, n)
    return tuple(base + (i < resto) for i in range(n))


def _horas(franjas: int) -> str:
    return f"{franjas / 2:g} h"


def motivo_de_exclusion(
    tarea: TareaMacro,
    dias: Sequence[DiaMacro],
    fuera: Collection[str],
    nombres: Mapping[str, str],
) -> str:
    """Por qué esta tarea no entró en el reparto, con la causa más concreta que se vea."""
    for d in tarea.depende_de:
        if d in fuera:
            return f"depende de «{nombres[d]}», que no cupo"
    if not dias:
        return "no hay días disponibles en el horizonte"
    utiles = [
        d for d in dias if not tarea.plazo_duro or tarea.plazo is None or d.fecha <= tarea.plazo
    ]
    if not utiles:
        return f"vence el {tarea.plazo:%d/%m}, antes del primer día que se puede planificar"
    mayor = max(tarea.bloques)
    if all(d.capacidad < mayor for d in utiles):
        return f"necesita un bloque de {_horas(mayor)} y ningún día disponible tiene tanto tiempo libre"
    necesita, hay = sum(tarea.bloques), sum(d.capacidad for d in utiles)
    hasta = f" hasta el {tarea.plazo:%d/%m}" if tarea.plazo_duro and tarea.plazo else ""
    if hay < necesita:
        return f"necesita {_horas(necesita)} y{hasta} solo hay {_horas(hay)} libres"
    return f"no hay sitio para sus {_horas(necesita)}{hasta} junto con las demás tareas elegidas"


def resolver_macro(
    tareas: Sequence[TareaMacro],
    dias: Sequence[DiaMacro],
    prohibidos: Prohibidos = (),
    limite_s: float = 5.0,
) -> Reparto:
    """Reparte los bloques entre los días con CP-SAT.

    `prohibidos` son pares (id de tarea, fecha) donde esa tarea no puede tener bloques:
    lo usa quien descubre, al armar el día en detalle, que ahí no cabía.
    """
    if not tareas:
        return Reparto()
    dias = sorted(dias, key=lambda d: d.fecha)
    n_dias = len(dias)
    por_id = {t.id: t for t in tareas}
    nombres = {t.id: t.nombre for t in tareas}
    if not n_dias:
        fuera = {t.id: "no hay días disponibles en el horizonte" for t in tareas}
        return Reparto(fuera=fuera)

    m = cp_model.CpModel()
    dentro = {t.id: m.new_bool_var(f"dentro_{t.id}") for t in tareas}
    x: dict[tuple[str, int], list] = {}
    indice: dict[tuple[str, int], object] = {}
    for t in tareas:
        for k in range(len(t.bloques)):
            fila = [m.new_bool_var(f"x_{t.id}_{k}_{i}") for i in range(n_dias)]
            m.add(sum(fila) == dentro[t.id])
            for i, d in enumerate(dias):
                tarde = t.plazo_duro and t.plazo is not None and d.fecha > t.plazo
                if tarde or (t.id, d.fecha) in prohibidos:
                    m.add(fila[i] == 0)
            x[t.id, k] = fila
            indice[t.id, k] = sum(i * v for i, v in enumerate(fila))
            if k:
                m.add(indice[t.id, k - 1] <= indice[t.id, k]).only_enforce_if(dentro[t.id])
    for t in tareas:
        for previa in t.depende_de:
            if previa not in por_id:
                continue
            m.add_implication(dentro[t.id], dentro[previa])
            ultimo = len(por_id[previa].bloques) - 1
            m.add(indice[t.id, 0] >= indice[previa, ultimo] + 1).only_enforce_if(dentro[t.id])

    cargas = []
    for i, d in enumerate(dias):
        tope = max(d.capacidad, 0)
        carga = m.new_int_var(0, tope, f"carga_{i}")
        m.add(carga == sum(t.bloques[k] * x[t.id, k][i] for t in tareas for k in range(len(t.bloques))))
        cargas.append(carga)

    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    solver.parameters.random_seed = 0
    solver.parameters.max_deterministic_time = limite_s / 2

    prioridad = sum(t.prioridad * dentro[t.id] for t in tareas)
    m.maximize(prioridad)
    primera = solver.solve(m)
    if primera not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return Reparto(
            fuera={t.id: "no se encontró un reparto a tiempo" for t in tareas}, estado="FEASIBLE"
        )
    mejor = round(solver.objective_value)
    m.add(prioridad >= mejor)
    for variable in (*dentro.values(), *(v for fila in x.values() for v in fila)):
        m.add_hint(variable, solver.value(variable))

    costo = []
    for i, carga in enumerate(cargas):
        cuadrado = m.new_int_var(0, max(dias[i].capacidad, 0) ** 2, f"cuadrado_{i}")
        m.add_multiplication_equality(cuadrado, [carga, carga])
        costo.append(100 * cuadrado)
    for t in tareas:
        ultimo = len(t.bloques) - 1
        costo.append(t.prioridad * indice[t.id, ultimo])
        if t.plazo is not None and not t.plazo_duro:
            for i, d in enumerate(dias):
                atraso = (d.fecha - t.plazo).days
                if atraso > 0:
                    costo.append(10_000 * t.prioridad * atraso * x[t.id, ultimo][i])
    m.minimize(sum(costo))
    respaldo = {clave: [solver.value(v) for v in fila] for clave, fila in x.items()}
    incluidas = {i for i, v in dentro.items() if solver.value(v)}
    segunda = solver.solve(m)
    if segunda in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        respaldo = {clave: [solver.value(v) for v in fila] for clave, fila in x.items()}
        incluidas = {i for i, v in dentro.items() if solver.value(v)}

    reparto = {
        t.id: tuple(dias[respaldo[t.id, k].index(1)].fecha for k in range(len(t.bloques)))
        for t in tareas
        if t.id in incluidas
    }
    fuera = {t.id for t in tareas} - incluidas
    probado = primera == cp_model.OPTIMAL and segunda == cp_model.OPTIMAL
    return Reparto(
        dias=reparto,
        fuera={i: motivo_de_exclusion(por_id[i], dias, fuera, nombres) for i in sorted(fuera)},
        estado="OPTIMAL" if probado else "FEASIBLE",
    )
