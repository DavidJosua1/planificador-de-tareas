"""CP-SAT frente a First Fit Decreasing en el reparto de tareas entre días.

    python -m experimentos.reparto --rapido

Cada instancia sale de una semilla: 7 días con capacidad aleatoria y tareas de 1 a
8 horas partidas en bloques de máximo 3 h, con plazos y dependencias. Se mide qué
coloca cada método, cómo reparte la carga y cuánto tarda.
"""

import argparse
import csv
import random
from collections.abc import Callable, Sequence
from datetime import date, timedelta
from pathlib import Path
from statistics import mean, pstdev
from time import perf_counter

import experimentos  # noqa: F401  (limita OpenBLAS antes de cargar NumPy)
from planificador.algoritmos_curso.first_fit import resolver_first_fit
from planificador.macro import DiaMacro, Reparto, TareaMacro, partir, resolver_macro

INICIO = date(2026, 12, 21)
METODOS: dict[str, Callable[..., Reparto]] = {
    "cpsat": resolver_macro,
    "first_fit_decreasing": resolver_first_fit,
}
CARPETA = Path(__file__).parent / "resultados"


def instancia(num_tareas: int, semilla: int) -> tuple[list[TareaMacro], list[DiaMacro]]:
    azar = random.Random(semilla)
    dias = [DiaMacro(INICIO + timedelta(days=i), azar.randint(8, 18)) for i in range(7)]
    tareas = []
    for i in range(num_tareas):
        previas = tuple(f"t{j}" for j in range(i) if azar.random() < 0.08)
        tareas.append(TareaMacro(
            f"t{i}", f"Tarea {i}", partir(azar.randint(2, 16), 6),
            prioridad=azar.randint(1, 5),
            plazo=INICIO + timedelta(days=azar.randint(1, 6)) if azar.random() < 0.5 else None,
            depende_de=previas,
        ))
    return tareas, dias


def medir(
    metodo: str, tareas: Sequence[TareaMacro], dias: Sequence[DiaMacro]
) -> dict[str, object]:
    comienzo = perf_counter()
    reparto = METODOS[metodo](tareas, dias)
    segundos = perf_counter() - comienzo
    carga = {d.fecha: 0 for d in dias}
    colocadas = [t for t in tareas if t.id in reparto.dias]
    for t in colocadas:
        for fecha, bloque in zip(reparto.dias[t.id], t.bloques):
            carga[fecha] += bloque
    ocupacion = [carga[d.fecha] / d.capacidad for d in dias]
    return {
        "metodo": metodo,
        "tareas_colocadas": len(colocadas),
        "prioridad_colocada": sum(t.prioridad for t in colocadas),
        "franjas_colocadas": sum(carga.values()),
        "desequilibrio": round(pstdev(carga.values()), 3),
        "ocupacion_maxima": round(max(ocupacion), 3),
        "estado": reparto.estado,
        "tiempo_s": round(segundos, 4),
    }


def correr(tamanos: Sequence[int], semillas: int) -> list[dict[str, object]]:
    filas = []
    for n in tamanos:
        for semilla in range(semillas):
            tareas, dias = instancia(n, semilla)
            for metodo in METODOS:
                filas.append({"tareas": n, "semilla": semilla, **medir(metodo, tareas, dias)})
    return filas


def resumir(filas: Sequence[dict[str, object]]) -> list[dict[str, object]]:
    salida = []
    grupos: dict[tuple[object, object], list[dict[str, object]]] = {}
    for f in filas:
        grupos.setdefault((f["tareas"], f["metodo"]), []).append(f)
    medidas = ("tareas_colocadas", "prioridad_colocada", "desequilibrio", "tiempo_s")
    for (n, metodo), grupo in grupos.items():
        fila: dict[str, object] = {"tareas": n, "metodo": metodo, "instancias": len(grupo)}
        for m in medidas:
            fila[f"{m}_media"] = round(mean(float(g[m]) for g in grupo), 3)  # type: ignore[arg-type]
        salida.append(fila)
    return salida


def escribir(ruta: Path, filas: Sequence[dict[str, object]]) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("w", newline="", encoding="utf-8") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=list(filas[0]))
        escritor.writeheader()
        escritor.writerows(filas)


def main(argumentos: Sequence[str] | None = None) -> None:
    analizador = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    analizador.add_argument("--rapido", action="store_true", help="pocas instancias")
    analizador.add_argument("--salida", type=Path, default=None)
    opciones = analizador.parse_args(argumentos)
    tamanos, semillas = ((8, 15), 10) if opciones.rapido else ((8, 15, 25, 40), 30)
    salida = opciones.salida or CARPETA / ("reparto_rapido" if opciones.rapido else "reparto")
    filas = correr(tamanos, semillas)
    resumen = resumir(filas)
    escribir(salida / "reparto.csv", filas)
    escribir(salida / "reparto_resumen.csv", resumen)
    for fila in resumen:
        print(fila)
    print(f"Resultados en {salida}")


if __name__ == "__main__":
    main()
