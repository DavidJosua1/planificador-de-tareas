"""Ablación: energía, corrección de duraciones y margen ante el plazo.

    python -m experimentos.ablacion [--rapido] [--salida CARPETA] [--reiniciar]

Guarda el avance tras cada instancia: si se interrumpe, al volver a ejecutarlo
sigue donde quedó.

Se planifica cada instancia con las 8 combinaciones de los tres componentes:

- energía: `w_energia` por defecto o 0;
- corrección: el plan usa las duraciones multiplicadas por el factor aprendido
  del historial, o las estimadas;
- margen: `w_margen` por defecto o 0 (quita el término entero, también su
  recargo al omitir una tarea que vence hoy).

Como la prioridad incluida se maximiza primero, energía y margen no cambian
cuánta entra, solo cuándo se hace cada tarea; la corrección sí puede cambiarlo.

Los planes se evalúan igual en todas: la probabilidad de cumplir plazos se
simula con los factores REALES de la instancia, no con los aprendidos, sobre las
tareas que vencen hoy (una omitida vale 0). La sensibilidad repite la simulación
con otras "realidades" sin volver a planificar.

CP-SAT corre en modo reproducible (búsqueda paralela determinista con 8
trabajadores): de lo contrario elige entre planes empatados de forma distinta en
cada corrida. Con un solo núcleo, también determinista, muchas veces no prueba el
óptimo a tiempo y el plan depende de la máquina.
"""

from collections.abc import Sequence
from itertools import product
from statistics import mean
from time import perf_counter

from experimentos.comun import (
    Avance,
    construir_instancias,
    escribir_csv,
    filas_de_pruebas,
    leer_argumentos,
    wilcoxon_pareado,
)
from planificador.generador_instancias import CATEGORIAS, Instancia
from planificador.metricas import calcular_metricas
from planificador.riesgo import simular_riesgo
from planificador.solver_cpsat import resolver_cpsat

COMPONENTES = ("energia", "correccion", "margen")
FACTORES_REALIDAD = (1.0, 1.25, 1.5)
SIGMAS_REALIDAD = (0.3, 0.5)
LIMITE_CPSAT_S = 60.0
TRABAJADORES = 8  # fijo: el plan reproducible depende de cuántos sean
_COMPLETO = (1, 1, 1)


def _evaluar(
    instancia: Instancia, energia: int, correccion: int, margen: int
) -> tuple[dict, list[dict]]:
    """La fila principal de una variante y sus filas de sensibilidad."""
    base = instancia.configuracion
    conf = base.model_copy(
        update={
            "w_energia": base.w_energia if energia else 0.0,
            "w_margen": base.w_margen if margen else 0.0,
            "limite_tiempo_s": LIMITE_CPSAT_S,
            "num_trabajadores": TRABAJADORES,
            "reproducible": True,
        }
    )
    tareas_plan = instancia.tareas_corregidas() if correccion else instancia.tareas
    comienzo = perf_counter()
    plan = resolver_cpsat(tareas_plan, instancia.eventos, conf)
    tiempo = perf_counter() - comienzo

    identidad = {
        "instancia": instancia.nombre,
        "tareas": instancia.num_tareas,
        "carga": instancia.carga,
        "energia": energia,
        "correccion": correccion,
        "margen": margen,
    }
    hoy = [
        t.id
        for t in instancia.tareas
        if t.plazo is not None and t.plazo <= base.num_franjas
    ]

    def simular(factores: dict[str, float], sigma: float) -> list[float]:
        realidad = base.model_copy(update={"sigma_duracion": sigma})
        # El riesgo recibe siempre las tareas originales, no las corregidas.
        p = simular_riesgo(
            plan,
            instancia.tareas,
            instancia.eventos,
            realidad,
            factores=factores,
            semilla=instancia.semilla,
        )
        return [p[i] for i in hoy]

    m = calcular_metricas(plan, tareas_plan, instancia.eventos, conf)
    asignadas = {a.id_tarea for a in plan.asignaciones}
    probabilidades = simular(instancia.factores_reales, base.sigma_duracion) if hoy else []
    fila = identidad | {
        "estado": plan.estado,
        "tiempo_s": tiempo,
        "plazos_hoy": len(hoy),
        "prob_media": mean(probabilidades) if probabilidades else None,
        "prob_minima": min(probabilidades) if probabilidades else None,
        "omitidas": m.omitidas,
        "prioridad_incluida": sum(t.prioridad for t in instancia.tareas if t.id in asignadas),
        "ajuste_energia": m.ajuste_energia,
        "racha_maxima": m.racha_maxima,
        "incumplimientos": len(m.incumplimientos),
    }
    sensibilidad = [
        identidad
        | {
            "factor_real": factor,
            "sigma_real": sigma,
            "prob_media": mean(simular(dict.fromkeys(CATEGORIAS, factor), sigma)),
        }
        for factor, sigma in product(FACTORES_REALIDAD, SIGMAS_REALIDAD)
        if hoy
    ]
    return fila, sensibilidad


def medir(instancias: Sequence[Instancia], avance: Avance) -> tuple[list[dict], list[dict]]:
    """Las 8 variantes de cada instancia. Salta las que ya están en `avance`."""
    filas: list[dict] = []
    sensibilidad: list[dict] = []
    for posicion, instancia in enumerate(instancias, start=1):
        if instancia.nombre not in avance.hechas:
            resultados = [
                _evaluar(instancia, *variante)
                for variante in product((0, 1), repeat=len(COMPONENTES))
            ]
            avance.guardar(
                instancia.nombre,
                {
                    "filas": [fila for fila, _ in resultados],
                    "sensibilidad": [f for _, extra in resultados for f in extra],
                },
            )
        filas += avance.hechas[instancia.nombre]["filas"]
        sensibilidad += avance.hechas[instancia.nombre]["sensibilidad"]
        print(f"  ablación {posicion}/{len(instancias)} {instancia.nombre}", flush=True)
    return filas, sensibilidad


def _media(valores: list) -> float | None:
    validos = [v for v in valores if v is not None]
    return mean(validos) if validos else None


def resumir(filas: list[dict]) -> list[dict]:
    """Promedios por variante, en total y por carga."""
    medidas = (
        "prob_media",
        "prob_minima",
        "omitidas",
        "prioridad_incluida",
        "ajuste_energia",
        "racha_maxima",
    )
    resumen = []
    for carga in ("todas", *dict.fromkeys(f["carga"] for f in filas)):
        for variante in product((0, 1), repeat=len(COMPONENTES)):
            grupo = [
                f
                for f in filas
                if (carga == "todas" or f["carga"] == carga)
                and tuple(f[c] for c in COMPONENTES) == variante
            ]
            resumen.append(
                {
                    "carga": carga,
                    **dict(zip(COMPONENTES, variante)),
                    "instancias": len(grupo),
                    "no_optimas": sum(f["estado"] != "OPTIMAL" for f in grupo),
                    **{m: _media([f[m] for f in grupo]) for m in medidas},
                }
            )
    return resumen


def probar(filas: list[dict]) -> list[dict]:
    """Planificador completo contra el mismo sin un componente, instancia a instancia.

    Además, la interacción margen × corrección sobre la probabilidad media: cuánto
    más aporta el margen con corrección que sin ella.
    """
    por_instancia: dict[str, dict[tuple, dict]] = {}
    for f in filas:
        por_instancia.setdefault(f["instancia"], {})[tuple(f[c] for c in COMPONENTES)] = f

    salida = []
    for medida in ("prob_media", "prob_minima", "ajuste_energia", "omitidas"):
        pruebas = []
        for posicion, componente in enumerate(COMPONENTES):
            sin = tuple(0 if i == posicion else 1 for i in range(len(COMPONENTES)))
            pares = [
                (v[_COMPLETO][medida], v[sin][medida])
                for v in por_instancia.values()
                if v[_COMPLETO][medida] is not None and v[sin][medida] is not None
            ]
            if pares:
                con_valores, sin_valores = zip(*pares)
                etiqueta = {"comparacion": f"con menos sin {componente}"}
                pruebas.append((etiqueta, wilcoxon_pareado(con_valores, sin_valores)))
        salida += filas_de_pruebas({"medida": medida}, pruebas)

    # Con la energía encendida: variantes (energia, correccion, margen).
    pares = [
        (v[(1, 1, 1)]["prob_media"] - v[(1, 1, 0)]["prob_media"],
         v[(1, 0, 1)]["prob_media"] - v[(1, 0, 0)]["prob_media"])
        for v in por_instancia.values()
        if v[_COMPLETO]["prob_media"] is not None
    ]
    if pares:
        con_correccion, sin_correccion = zip(*pares)
        etiqueta = {"comparacion": "aporte del margen con menos sin correccion"}
        prueba = wilcoxon_pareado(con_correccion, sin_correccion)
        salida += filas_de_pruebas({"medida": "interaccion_prob_media"}, [(etiqueta, prueba)])
    return salida


def main(argumentos: Sequence[str] | None = None) -> None:
    opciones = leer_argumentos(__doc__.splitlines()[0], argumentos)
    print("Generando instancias...", flush=True)
    instancias, _ = construir_instancias(opciones.rapido)
    avance = Avance(opciones.salida / "ablacion.avance.jsonl", opciones.reiniciar)
    filas, sensibilidad = medir(instancias, avance)
    escribir_csv(opciones.salida / "ablacion.csv", filas)
    escribir_csv(opciones.salida / "ablacion_sensibilidad.csv", sensibilidad)
    escribir_csv(opciones.salida / "ablacion_resumen.csv", resumir(filas))
    escribir_csv(opciones.salida / "ablacion_pruebas.csv", probar(filas))
    print(f"Resultados en {opciones.salida}")


if __name__ == "__main__":
    main()
