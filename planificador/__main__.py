"""Planifica un día desde la línea de comandos.

    python -m planificador <dia.json> [--solver cpsat|edf|backtracking|branch_and_bound|las_vegas]

Muestra el plan, la probabilidad de cumplir cada plazo, las tareas que quedaron
fuera con su motivo y el tiempo del solver. Termina con código 0 si hay plan, 1
si no lo hay y 2 si no se pudo leer el día.

Los solvers del curso son para días pequeños: cortan a los `--limite-nodos`
nodos y entonces muestran el mejor plan que hayan visto.
"""

import argparse
import sys
from collections.abc import Sequence
from time import perf_counter

from planificador.algoritmos_curso.backtracking import resolver_backtracking
from planificador.algoritmos_curso.branch_and_bound import resolver_branch_and_bound
from planificador.algoritmos_curso.las_vegas import resolver_las_vegas
from planificador.modelos import Dia, Plan, cargar_dia
from planificador.riesgo import SIMULACIONES_PREDETERMINADAS, simular_riesgo
from planificador.solver_cpsat import resolver_cpsat
from planificador.solver_edf import resolver_edf
from planificador.tiempo import franja_a_fecha_hora, franja_a_hora

LIMITE_NODOS = 1_000_000
_DIRECTOS = {"cpsat": resolver_cpsat, "edf": resolver_edf}
_DE_BUSQUEDA = {
    "backtracking": resolver_backtracking,
    "branch_and_bound": resolver_branch_and_bound,
    "las_vegas": resolver_las_vegas,
}
SOLVERS = (*_DIRECTOS, *_DE_BUSQUEDA)
_ESTADOS = {
    "OPTIMAL": "óptimo probado",
    "FEASIBLE": "plan válido, sin probar que sea el mejor",
    "INFEASIBLE": "no existe ningún plan",
    "UNKNOWN": "no se encontró un plan",
}


def _tabla(cabecera: Sequence[str], filas: Sequence[Sequence[str]]) -> str:
    """Columnas de texto alineadas."""
    anchos = [max(len(f[i]) for f in (cabecera, *filas)) for i in range(len(cabecera))]
    lineas = [cabecera, ["-" * ancho for ancho in anchos], *filas]
    return "\n".join(
        "  ".join(celda.ljust(ancho) for celda, ancho in zip(linea, anchos)).rstrip()
        for linea in lineas
    )


def _tabla_del_plan(dia: Dia, plan: Plan) -> str:
    """Las tareas del plan y los eventos fijos, en orden de hora."""
    por_id = {t.id: t for t in dia.tareas}
    bloques = [
        (a.inicio, a.fin, por_id[a.id_tarea].nombre, por_id[a.id_tarea].energia)
        for a in plan.asignaciones
    ]
    bloques += [(e.inicio, e.fin, f"{e.nombre} (fijo)", "") for e in dia.eventos]

    def hora(franja: int) -> str:
        return franja_a_hora(franja, dia.configuracion.inicio_dia).strftime("%H:%M")

    return _tabla(
        ("Hora", "Tarea", "Energía"),
        [(f"{hora(a)}-{hora(b)}", nombre, energia) for a, b, nombre, energia in sorted(bloques)],
    )


def _tabla_de_plazos(dia: Dia, riesgo: dict[str, float]) -> str:
    """Probabilidad de cada plazo, de la más comprometida a la más segura."""
    por_id = {t.id: t for t in dia.tareas}

    def vence(franja: int) -> str:
        return franja_a_fecha_hora(franja, dia.fecha, dia.configuracion.inicio_dia).strftime(
            "%d/%m %H:%M"
        )

    return _tabla(
        ("Tarea", "Vence", "Probabilidad"),
        [
            (por_id[i].nombre, vence(por_id[i].plazo), f"{100 * p:.0f} %")
            for i, p in sorted(riesgo.items(), key=lambda par: (par[1], par[0]))
        ],
    )


def informe(dia: Dia, solver: str, plan: Plan, segundos: float, nodos: int | None) -> str:
    """El texto completo que muestra el comando."""
    partes = [f"Día {dia.fecha:%d/%m/%Y} · solver {solver} · {plan.estado}: {_ESTADOS[plan.estado]}"]
    esfuerzo = f"Tiempo del solver: {segundos:.3f} s"
    if nodos is not None:
        esfuerzo += f" ({nodos} nodos)"

    if plan.estado in ("INFEASIBLE", "UNKNOWN"):
        partes += [f"No hay plan. {plan.motivo}", esfuerzo]
        return "\n\n".join(partes)

    partes.append(_tabla_del_plan(dia, plan))
    riesgo = simular_riesgo(plan, dia.tareas, dia.eventos, dia.configuracion)
    if riesgo:
        partes.append(
            f"Probabilidad de cumplir cada plazo ({SIMULACIONES_PREDETERMINADAS} simulaciones; "
            f"sin historial se supone que todo tarda {dia.configuracion.factor_sesgo_inicial:g} "
            "veces lo estimado)\n" + _tabla_de_plazos(dia, riesgo)
        )
    nombres = {t.id: t.nombre for t in dia.tareas}
    if plan.omitidas:
        partes.append(
            "Quedaron fuera\n"
            + "\n".join(f"- {nombres[i]}: {motivo}" for i, motivo in plan.omitidas.items())
        )
    else:
        partes.append("No quedó ninguna tarea fuera.")
    avisos = [*plan.avisos, *([plan.motivo] if plan.motivo else [])]
    if avisos:
        partes.append("Avisos\n" + "\n".join(f"- {aviso}" for aviso in avisos))
    partes.append(esfuerzo)
    return "\n\n".join(partes)


def main(argumentos: Sequence[str] | None = None) -> int:
    lector = argparse.ArgumentParser(
        prog="python -m planificador", description="Arma el plan de un día."
    )
    lector.add_argument("dia", help="archivo JSON con las tareas y los eventos")
    lector.add_argument("--solver", choices=SOLVERS, default="cpsat", help="por defecto, cpsat")
    lector.add_argument(
        "--limite-nodos",
        type=int,
        default=LIMITE_NODOS,
        help=f"corte de los solvers del curso (por defecto {LIMITE_NODOS})",
    )
    opciones = lector.parse_args(argumentos)

    try:
        dia = cargar_dia(opciones.dia)
    except (OSError, ValueError) as error:  # incluye los errores de validación de pydantic
        print(f"No se pudo leer el día '{opciones.dia}': {error}", file=sys.stderr)
        return 2

    entrada = (dia.tareas, dia.eventos, dia.configuracion)
    nodos = None
    comienzo = perf_counter()
    if opciones.solver in _DIRECTOS:
        plan = _DIRECTOS[opciones.solver](*entrada)
    else:
        resultado = _DE_BUSQUEDA[opciones.solver](*entrada, limite_nodos=opciones.limite_nodos)
        plan, nodos = resultado.plan, resultado.nodos
    segundos = perf_counter() - comienzo

    print(informe(dia, opciones.solver, plan, segundos, nodos))
    return 0 if plan.estado in ("OPTIMAL", "FEASIBLE") else 1


if __name__ == "__main__":
    sys.exit(main())
