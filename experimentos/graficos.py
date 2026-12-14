"""Gráficos PNG a partir de los CSV de los experimentos.

    python -m experimentos.graficos [--rapido] [--salida CARPETA]

Lee y escribe en la misma carpeta. Cada gráfico tiene sus números en el CSV del
que sale. Los colores siguen a la entidad: cada solver y cada variante tiene el
mismo en todos los gráficos.
"""

from collections.abc import Sequence
from pathlib import Path
from statistics import mean, median

from matplotlib.figure import Figure

from experimentos.comun import leer_argumentos, leer_csv

TINTA, TINTA_SUAVE, REJILLA, EJE = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
AZUL, AZUL_CLARO, GRIS = "#257de0", "#9dc8f7", "#9a9a9a"

SOLVERS = {  # nombre visible, color, trazo
    "cpsat": ("CP-SAT", AZUL, "-"),
    "cpsat_1_nucleo": ("CP-SAT, 1 núcleo", AZUL, "--"),
    "backtracking": ("Backtracking", "#00b894", "-"),
    "branch_and_bound": ("Branch and bound", "#f2a600", "-"),
    "las_vegas": ("Las Vegas", "#ee7fac", "-"),
}
COLOR_EDF = "#f47230"
# (corrección, margen) con la energía encendida.
VARIANTES = {
    (0, 0): ("Ni corrección ni margen", GRIS),
    (0, 1): ("Solo margen", "#6a4ce2"),
    (1, 0): ("Solo corrección", "#008a17"),
    (1, 1): ("Corrección y margen", AZUL),
}


def _figura(ancho: float = 7.5, alto: float = 4.2, paneles: int = 1, **kwargs):
    figura = Figure(figsize=(ancho, alto), layout="constrained")
    ejes = figura.subplots(1, paneles, squeeze=False, **kwargs)[0]
    for eje in ejes:
        eje.spines[["top", "right"]].set_visible(False)
        eje.spines[["left", "bottom"]].set_color(EJE)
        eje.tick_params(colors=TINTA_SUAVE, labelsize=9, color=EJE)
        eje.grid(axis="y", color=REJILLA, linewidth=0.8)
        eje.set_axisbelow(True)
    return figura, ejes


def _titulos(eje, titulo: str, x: str = "", y: str = "") -> None:
    eje.set_title(titulo, loc="left", color=TINTA, fontsize=10.5)
    eje.set_xlabel(x, color=TINTA_SUAVE, fontsize=9)
    eje.set_ylabel(y, color=TINTA_SUAVE, fontsize=9)


def _leyenda(figura: Figure, eje, columnas: int) -> None:
    figura.legend(
        *eje.get_legend_handles_labels(),
        loc="outside lower center",
        ncols=columnas,
        frameon=False,
        fontsize=9,
        labelcolor=TINTA_SUAVE,
    )


def _barras(eje, categorias: list[str], series: list[tuple[str, str, list[float]]]) -> None:
    """Barras agrupadas; `series` son (nombre, color, valores por categoría)."""
    ancho = min(0.8 / len(series), 0.28)
    for posicion, (nombre, color, valores) in enumerate(series):
        desfase = (posicion - (len(series) - 1) / 2) * ancho
        eje.bar(
            [i + desfase for i in range(len(categorias))],
            valores,
            ancho,
            label=nombre,
            color=color,
            edgecolor="white",  # separa las barras vecinas
            linewidth=1.5,
        )
    eje.set_xticks(range(len(categorias)), categorias)


def _guardar(figura: Figure, ruta: Path) -> Path:
    figura.savefig(ruta, dpi=160, facecolor="white")
    return ruta


def tiempo_por_tamano(carpeta: Path) -> Path:
    """Mediana del tiempo de cada solver según el número de tareas, en escala log."""
    filas = leer_csv(carpeta / "crecimiento.csv")
    figura, (eje,) = _figura(8.0, 4.6)
    finales: list[tuple[float, int, str]] = []
    for solver, (nombre, color, trazo) in SOLVERS.items():
        tamanos = sorted({int(f["tareas"]) for f in filas if f["solver"] == solver})
        if not tamanos:
            continue
        puntos, cortados = [], []
        for n in tamanos:
            grupo = [f for f in filas if f["solver"] == solver and int(f["tareas"]) == n]
            puntos.append(median(float(f["tiempo_s"]) for f in grupo))
            cortados.append(2 * sum(int(f["cortado"]) for f in grupo) >= len(grupo))
        eje.plot(tamanos, puntos, trazo, color=color, linewidth=2, label=nombre)
        for n, t, cortado in zip(tamanos, puntos, cortados):
            eje.plot(
                n,
                t,
                "o",
                markersize=7,
                color=color,
                markerfacecolor="white" if cortado else color,
                markeredgewidth=1.8,
            )
        finales.append((puntos[-1], tamanos[-1], nombre))

    eje.set_yscale("log")
    # Etiquetas al final de cada línea, separadas si quedarían encimadas.
    anterior = 0.0
    for altura, n, nombre in sorted(finales):
        altura = max(altura, anterior * 1.7)
        eje.annotate(
            nombre, (n, altura), xytext=(8, 0), textcoords="offset points",
            va="center", fontsize=8.5, color=TINTA_SUAVE,
        )
        anterior = altura
    eje.set_xlim(right=max(int(f["tareas"]) for f in filas) * 1.22)
    eje.set_xticks(sorted({int(f["tareas"]) for f in filas}))
    _titulos(
        eje,
        "Tiempo mediano por número de tareas (escala logarítmica)\n"
        "Punto hueco: la mitad o más de las corridas se cortaron antes de probar el óptimo",
        "Tareas",
        "Segundos",
    )
    _leyenda(figura, eje, 3)
    return _guardar(figura, carpeta / "crecimiento_tiempo.png")


def brecha_edf(carpeta: Path) -> Path:
    """Lo que pierde el plan voraz frente al de CP-SAT, en prioridad y en costo."""
    filas = [f for f in leer_csv(carpeta / "comparacion_resumen.csv") if f["solver"] == "edf"]
    figura, ejes = _figura(8.0, 3.8, paneles=2)
    paneles = (
        ("prioridad_perdida_media", "{:.1f}", "Prioridad que EDF deja fuera de más", "Puntos"),
        ("brecha_media_pct", "{:.0f} %", "Costo de EDF frente al de CP-SAT", "%"),
    )
    for eje, (campo, formato, titulo, unidad) in zip(ejes, paneles):
        valores = [float(f[campo] or 0) for f in filas]
        _barras(eje, [f["tareas"] for f in filas], [("EDF", COLOR_EDF, valores)])
        for i, v in enumerate(valores):
            eje.annotate(
                formato.format(v), (i, v), xytext=(0, 3 if v >= 0 else -11),
                textcoords="offset points", ha="center", fontsize=9, color=TINTA,
            )
        eje.margins(y=0.12)
        _titulos(eje, titulo, "Tareas", unidad)
    return _guardar(figura, carpeta / "comparacion_brecha_edf.png")


def tiempo_por_nucleos(carpeta: Path) -> Path:
    """CP-SAT con un núcleo frente a todos: mediana y máximo por tamaño."""
    filas = leer_csv(carpeta / "comparacion_resumen.csv")
    tamanos = sorted({int(f["tareas"]) for f in filas})
    figura, ejes = _figura(8.0, 3.8, paneles=2)
    medidas = (("tiempo_mediano_s", "Mediana"), ("tiempo_maximo_s", "Peor caso"))
    for eje, (campo, titulo) in zip(ejes, medidas):
        series = []
        for solver, nombre, color in (
            ("cpsat", "Todos los núcleos", AZUL),
            ("cpsat_1_nucleo", "1 núcleo", AZUL_CLARO),
        ):
            por_tamano = {int(f["tareas"]): float(f[campo]) for f in filas if f["solver"] == solver}
            series.append((nombre, color, [por_tamano[n] for n in tamanos]))
        _barras(eje, [str(n) for n in tamanos], series)
        _titulos(eje, f"CP-SAT: {titulo.lower()}", "Tareas", "Segundos")
    _leyenda(figura, ejes[0], 2)
    return _guardar(figura, carpeta / "comparacion_nucleos.png")


def _por_carga(filas: list[dict], medida: str, variante: tuple[int, int, int]) -> dict[str, float]:
    energia, correccion, margen = (str(x) for x in variante)
    return {
        f["carga"]: float(f[medida])
        for f in filas
        if (f["energia"], f["correccion"], f["margen"]) == (energia, correccion, margen)
        and f[medida]
    }


def _cargas(filas: list[dict]) -> list[str]:
    orden = ("holgado", "justo", "sobrecargado", "todas")
    return [c for c in orden if any(f["carga"] == c for f in filas)]


def probabilidad_por_variante(carpeta: Path) -> Path:
    """Probabilidad media de cumplir los plazos de hoy, con la energía encendida."""
    filas = leer_csv(carpeta / "ablacion_resumen.csv")
    cargas = _cargas(filas)
    figura, ejes = _figura(9.0, 4.0, paneles=2, sharey=True)
    for eje, (medida, titulo) in zip(
        ejes, (("prob_media", "Media de las tareas"), ("prob_minima", "La peor tarea del día"))
    ):
        series = []
        for (correccion, margen), (nombre, color) in VARIANTES.items():
            valores = _por_carga(filas, medida, (1, correccion, margen))
            series.append((nombre, color, [100 * valores[c] for c in cargas]))
        _barras(eje, cargas, series)
        eje.set_ylim(0, 100)
        _titulos(eje, titulo, "Carga del día")
    ejes[0].set_ylabel("Probabilidad de cumplir el plazo (%)", color=TINTA_SUAVE, fontsize=9)
    _leyenda(figura, ejes[0], 4)
    return _guardar(figura, carpeta / "ablacion_probabilidad.png")


def sensibilidad(carpeta: Path) -> Path:
    """Los mismos planes evaluados con otras duraciones reales."""
    filas = [f for f in leer_csv(carpeta / "ablacion_sensibilidad.csv") if f["energia"] == "1"]
    sigmas = sorted({float(f["sigma_real"]) for f in filas})
    factores = sorted({float(f["factor_real"]) for f in filas})
    figura, ejes = _figura(9.0, 4.0, paneles=len(sigmas), sharey=True)
    for eje, sigma in zip(ejes, sigmas):
        for (correccion, margen), (nombre, color) in VARIANTES.items():
            valores = [
                100
                * mean(
                    float(f["prob_media"])
                    for f in filas
                    if (int(f["correccion"]), int(f["margen"])) == (correccion, margen)
                    and float(f["factor_real"]) == factor
                    and float(f["sigma_real"]) == sigma
                )
                for factor in factores
            ]
            eje.plot(factores, valores, "-o", color=color, linewidth=2, markersize=6, label=nombre)
        eje.set_xticks(factores)
        _titulos(eje, f"Dispersión real sigma = {sigma:g}", "Factor real / estimada")
    ejes[0].set_ylabel("Probabilidad media (%)", color=TINTA_SUAVE, fontsize=9)
    _leyenda(figura, ejes[0], 4)
    return _guardar(figura, carpeta / "ablacion_sensibilidad.png")


def ajuste_de_energia(carpeta: Path) -> Path:
    """Fracción de la energía requerida que cubre el plan, con y sin el término."""
    filas = leer_csv(carpeta / "ablacion_resumen.csv")
    cargas = _cargas(filas)
    figura, (eje,) = _figura(6.5, 3.8)
    series = []
    for energia, nombre, color in ((1, "Con término de energía", AZUL), (0, "Sin él", GRIS)):
        valores = _por_carga(filas, "ajuste_energia", (energia, 1, 1))
        series.append((nombre, color, [100 * valores[c] for c in cargas]))
    _barras(eje, cargas, series)
    eje.set_ylim(0, 100)
    _titulos(eje, "Ajuste de energía según la curva E(t)", "Carga del día", "%")
    _leyenda(figura, eje, 2)
    return _guardar(figura, carpeta / "ablacion_energia.png")


GRAFICOS = (
    tiempo_por_tamano,
    brecha_edf,
    tiempo_por_nucleos,
    probabilidad_por_variante,
    sensibilidad,
    ajuste_de_energia,
)


def main(argumentos: Sequence[str] | None = None) -> None:
    opciones = leer_argumentos(__doc__.splitlines()[0], argumentos)
    for grafico in GRAFICOS:
        print(grafico(opciones.salida))


if __name__ == "__main__":
    main()
