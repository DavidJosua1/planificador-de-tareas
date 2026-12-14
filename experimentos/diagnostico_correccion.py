"""¿Qué gana y qué pierde el plan al corregir las duraciones?

    python -m experimentos.diagnostico_correccion [--rapido] [--salida CARPETA]

La ablación promedia la probabilidad de todas las tareas que vencen hoy y una
omitida vale 0, así que no distingue entre "se cumple menos" y "se programa
menos". Aquí se planifica cada instancia sin y con corrección (con energía y
margen) y se mide, sobre todo lo que el plan programa, con los factores reales:

- cumplimiento: probabilidad media de terminar cada tarea programada antes de su
  plazo o del fin del día, lo que llegue primero;
- tareas y prioridad esperadas: cuánto se termina así, en total.

Es posterior a la corrida principal: se hizo para explicar un resultado.
"""

from collections.abc import Sequence
from statistics import mean

from experimentos.ablacion import LIMITE_CPSAT_S, TRABAJADORES
from experimentos.comun import (
    construir_instancias,
    escribir_csv,
    filas_de_pruebas,
    leer_argumentos,
    wilcoxon_pareado,
)
from planificador.generador_instancias import Instancia
from planificador.riesgo import simular_riesgo
from planificador.solver_cpsat import resolver_cpsat

MEDIDAS = ("programadas", "cumplimiento", "tareas_esperadas", "prioridad_esperada")


def evaluar(instancia: Instancia, correccion: int) -> dict:
    """Planifica una variante y mide lo que de verdad se terminaría."""
    base = instancia.configuracion
    conf = base.model_copy(
        update={
            "limite_tiempo_s": LIMITE_CPSAT_S,
            "num_trabajadores": TRABAJADORES,
            "reproducible": True,
        }
    )
    tareas_plan = instancia.tareas_corregidas() if correccion else instancia.tareas
    plan = resolver_cpsat(tareas_plan, instancia.eventos, conf)
    # Para evaluar, todo lo programado debe terminar hoy a más tardar.
    con_fin_del_dia = [
        t.model_copy(
            update={"plazo": base.num_franjas if t.plazo is None else min(t.plazo, base.num_franjas)}
        )
        for t in instancia.tareas
    ]
    probabilidades = simular_riesgo(
        plan,
        con_fin_del_dia,
        instancia.eventos,
        base,
        factores=instancia.factores_reales,
        semilla=instancia.semilla,
    )
    prioridades = {t.id: t.prioridad for t in instancia.tareas}
    programadas = [a.id_tarea for a in plan.asignaciones]
    return {
        "instancia": instancia.nombre,
        "tareas": instancia.num_tareas,
        "carga": instancia.carga,
        "correccion": correccion,
        "estado": plan.estado,
        "programadas": len(programadas),
        "cumplimiento": mean(probabilidades[i] for i in programadas) if programadas else None,
        "tareas_esperadas": sum(probabilidades[i] for i in programadas),
        "prioridad_esperada": sum(prioridades[i] * probabilidades[i] for i in programadas),
    }


def resumir(filas: list[dict]) -> list[dict]:
    """Media de cada medida sin y con corrección, y prueba de Wilcoxon pareada."""
    por_instancia: dict[str, dict[int, dict]] = {}
    for fila in filas:
        por_instancia.setdefault(fila["instancia"], {})[fila["correccion"]] = fila

    pruebas = []
    for medida in MEDIDAS:
        pares = [
            (v[1][medida], v[0][medida])
            for v in por_instancia.values()
            if v[1][medida] is not None and v[0][medida] is not None
        ]
        if not pares:
            continue
        con, sin = zip(*pares)
        etiqueta = {"medida": medida, "sin_correccion": mean(sin), "con_correccion": mean(con)}
        pruebas.append((etiqueta, wilcoxon_pareado(con, sin)))
    return filas_de_pruebas({}, pruebas)


def main(argumentos: Sequence[str] | None = None) -> None:
    opciones = leer_argumentos(__doc__.splitlines()[0], argumentos)
    print("Generando instancias...", flush=True)
    instancias, _ = construir_instancias(opciones.rapido)
    filas = []
    for posicion, instancia in enumerate(instancias, start=1):
        filas += [evaluar(instancia, correccion) for correccion in (0, 1)]
        print(f"  diagnóstico {posicion}/{len(instancias)} {instancia.nombre}", flush=True)
    escribir_csv(opciones.salida / "diagnostico_correccion.csv", filas)
    escribir_csv(opciones.salida / "diagnostico_correccion_resumen.csv", resumir(filas))
    print(f"Resultados en {opciones.salida}")


if __name__ == "__main__":
    main()
