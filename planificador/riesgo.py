"""Riesgo por simulación de Monte Carlo.

Monte Carlo: el tiempo de cómputo es fijo (N simulaciones) y lo aproximado es la
respuesta. El error estándar de una probabilidad estimada es a lo más
0.5 / raíz(N), es decir 0.005 con N = 10 000.

Modelo de duraciones: cada tarea dura d · f · exp(sigma · Z), con Z normal
estándar. Es log-normal con mediana d · f, donde d es la duración estimada y f el
factor de su categoría (real / estimada). Sin historial, f es
`Configuracion.factor_sesgo_inicial` (1.25, falacia de planificación); sigma es
`Configuracion.sigma_duracion`. Con sigma = 0 y f = 1 se reproduce el plan.

Las tareas deben traer la duración estimada original: si el plan se armó con
duraciones ya corregidas, pasarlas aquí contaría el sesgo dos veces.

Cómo se ejecuta el plan en cada simulación:

- las tareas se hacen en el orden planificado, una a la vez;
- ninguna empieza antes de su hora planificada, ni antes de que termine la
  anterior (con eso se respetan también las dependencias);
- un evento fijo interrumpe la tarea en curso, que se retoma al salir;
- pasado el fin del día se sigue trabajando, así un plazo de días después cuenta
  como cumplido.

Complejidad temporal, con N simulaciones, n tareas asignadas y k eventos:
O(n log n + k log k) para ordenar y O(N · n · (k + 1)) para simular.

El módulo también mide la variación de Las Vegas, el caso opuesto a Monte Carlo:
respuesta exacta y tiempo aleatorio. Ese costo es el del solver, por corrida.
"""

import csv
from collections.abc import Iterable, Mapping
from dataclasses import astuple, dataclass, fields
from pathlib import Path
from time import perf_counter

import numpy as np

from planificador.algoritmos_curso.las_vegas import resolver_las_vegas
from planificador.modelos import Configuracion, EventoFijo, Plan, Tarea

SIMULACIONES_PREDETERMINADAS = 10_000
_TOLERANCIA = 1e-9


def simular_riesgo(
    plan: Plan,
    tareas: list[Tarea],
    eventos: list[EventoFijo],
    configuracion: Configuracion | None = None,
    factores: Mapping[str, float] | None = None,
    num_simulaciones: int = SIMULACIONES_PREDETERMINADAS,
    semilla: int = 0,
) -> dict[str, float]:
    """Probabilidad de que cada tarea con plazo lo cumpla si se sigue el plan.

    `factores` son los factores real / estimada por categoría que ya se conocen;
    las demás categorías usan el factor de sesgo inicial. Una tarea que quedó
    fuera del plan tiene probabilidad 0 si vence dentro del día; si vence
    después no aparece, porque todavía puede hacerse otro día.
    """
    factores = factores or {}
    if any(f <= 0 for f in factores.values()):
        raise ValueError("los factores deben ser positivos")
    if num_simulaciones < 1:
        raise ValueError("se necesita al menos una simulación")
    configuracion = configuracion or Configuracion()
    por_id = {t.id: t for t in tareas}
    bloqueos = sorted((e.inicio, e.fin) for e in eventos)
    azar = np.random.default_rng(semilla)

    probabilidades: dict[str, float] = {}
    fin_anterior = np.zeros(num_simulaciones)
    for asignacion in sorted(plan.asignaciones, key=lambda a: a.inicio):
        tarea = por_id[asignacion.id_tarea]
        factor = factores.get(tarea.categoria, configuracion.factor_sesgo_inicial)
        ruido = np.exp(configuracion.sigma_duracion * azar.standard_normal(num_simulaciones))
        duracion = tarea.duracion * factor * ruido
        comienzo = np.maximum(asignacion.inicio, fin_anterior)
        fin = comienzo + duracion
        for inicio_evento, fin_evento in bloqueos:
            interrumpe = (fin_evento > comienzo) & (inicio_evento < fin)
            fin += np.where(interrumpe, fin_evento - np.maximum(comienzo, inicio_evento), 0.0)
        if tarea.plazo is not None:
            probabilidades[tarea.id] = float(np.mean(fin <= tarea.plazo + _TOLERANCIA))
        fin_anterior = fin

    asignadas = {a.id_tarea for a in plan.asignaciones}
    for t in tareas:
        if t.id not in asignadas and t.plazo is not None and t.plazo <= configuracion.num_franjas:
            probabilidades[t.id] = 0.0
    return probabilidades


@dataclass(frozen=True)
class CorridaLasVegas:
    """Esfuerzo de Las Vegas con una semilla."""

    semilla: int
    tiempo_s: float
    nodos: int
    reinicios: int
    costo: int | None  # None si no hay plan


@dataclass(frozen=True)
class Dispersion:
    """Resumen estadístico de una medida."""

    media: float
    desviacion: float  # muestral
    minimo: float
    mediana: float
    maximo: float

    @property
    def coeficiente_variacion(self) -> float:
        """Desviación relativa a la media."""
        return self.desviacion / self.media if self.media else 0.0


def _resumir(valores: list[float]) -> Dispersion:
    a = np.asarray(valores, dtype=float)
    return Dispersion(
        media=float(a.mean()),
        desviacion=float(a.std(ddof=1)),
        minimo=float(a.min()),
        mediana=float(np.median(a)),
        maximo=float(a.max()),
    )


@dataclass(frozen=True)
class VariacionLasVegas:
    """Corridas de una misma instancia con distintas semillas."""

    corridas: list[CorridaLasVegas]
    tiempo_s: Dispersion
    nodos: Dispersion

    def guardar_csv(self, ruta: str | Path) -> None:
        """Escribe una fila por semilla, creando la carpeta si hace falta."""
        ruta = Path(ruta)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        with ruta.open("w", newline="", encoding="utf-8") as archivo:
            escritor = csv.writer(archivo)
            escritor.writerow(campo.name for campo in fields(CorridaLasVegas))
            escritor.writerows(astuple(c) for c in self.corridas)


def medir_variacion_las_vegas(
    tareas: list[Tarea],
    eventos: list[EventoFijo],
    configuracion: Configuracion | None = None,
    semillas: Iterable[int] = range(30),
    repeticiones: int = 3,
) -> VariacionLasVegas:
    """Corre Las Vegas con cada semilla y resume el tiempo y los nodos.

    Una semilla siempre recorre el mismo árbol, así que de sus `repeticiones` se
    toma el menor tiempo para quitar el ruido del sistema. La variación que
    queda es la del algoritmo. Solo para instancias pequeñas (hasta ~8 tareas).
    """
    semillas = list(semillas)
    if len(semillas) < 2 or repeticiones < 1:
        raise ValueError("se necesitan al menos 2 semillas y 1 repetición")

    corridas = []
    for semilla in semillas:
        tiempos = []
        for _ in range(repeticiones):
            comienzo = perf_counter()
            resultado = resolver_las_vegas(tareas, eventos, configuracion, semilla=semilla)
            tiempos.append(perf_counter() - comienzo)
        corridas.append(
            CorridaLasVegas(
                semilla, min(tiempos), resultado.nodos, resultado.reinicios, resultado.plan.costo
            )
        )
    return VariacionLasVegas(
        corridas,
        tiempo_s=_resumir([c.tiempo_s for c in corridas]),
        nodos=_resumir([c.nodos for c in corridas]),
    )
