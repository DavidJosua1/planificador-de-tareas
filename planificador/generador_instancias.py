"""Instancias aleatorias con semilla fija para los experimentos.

Una instancia es un día de 32 franjas (06:00 a 22:00) con clases fijas, tareas,
un factor "real" de duración por categoría y el historial del que se aprende.
La misma semilla y los mismos parámetros dan siempre la misma instancia.

La carga es la suma de duraciones sobre las franjas libres: "holgado" (~0.65),
"justo" (~0.95) o "sobrecargado" (~1.35). Con la carga "libre" cada tarea dura
de 1 a 4 franjas sin importar cuántas haya; se usa para medir tiempos, donde la
duración no debe cambiar junto con el número de tareas. Como cada tarea dura al
menos una franja, con muchas tareas y pocas franjas libres la ocupación real
supera la nominal: `Instancia.ocupacion` da la real.

Las dependencias solo apuntan a tareas anteriores, así que no forman ciclos.

Complejidad temporal de `generar_candidata`, con n tareas, T franjas libres y H
registros de historial: O(n + T·n + H). `generar_instancias` además comprueba
cada candidata, lo que cuesta como resolver el día (EDF y, si falla, CP-SAT).
"""

import random
from dataclasses import dataclass
from datetime import date
from math import exp

from planificador.algoritmos_curso.flujo_maximo import comprobar_factibilidad
from planificador.aprendizaje import (
    RegistroDuracion,
    corregir_duraciones,
    factores_por_categoria,
)
from planificador.modelos import Configuracion, EventoFijo, Tarea
from planificador.solver_cpsat import ModeloCPSAT, ejecutar
from planificador.solver_edf import resolver_edf
from planificador.validacion import analizar

CARGAS = {"holgado": 0.65, "justo": 0.95, "sobrecargado": 1.35}
CARGA_LIBRE = "libre"
CATEGORIAS = ("estudio", "trabajo", "tramite", "personal")
DURACION_MAXIMA = 8
FECHA = date(2026, 1, 5)
REGISTROS_POR_CATEGORIA = 8

# Franja más temprana y más tardía en que puede empezar cada bloque de clases.
_BLOQUES_DE_CLASE = ((2, 6), (12, 16), (21, 26))


@dataclass(frozen=True)
class Instancia:
    """Un día generado y la "realidad" con la que se lo evalúa."""

    nombre: str
    semilla: int
    carga: str
    tareas: list[Tarea]
    eventos: list[EventoFijo]
    configuracion: Configuracion
    factores_reales: dict[str, float]
    historial: list[RegistroDuracion]

    @property
    def num_tareas(self) -> int:
        """Cantidad de tareas del día."""
        return len(self.tareas)

    @property
    def ocupacion(self) -> float:
        """Suma de duraciones sobre las franjas que dejan libres las clases."""
        libres = self.configuracion.num_franjas - sum(e.fin - e.inicio for e in self.eventos)
        return sum(t.duracion for t in self.tareas) / libres

    def factores_aprendidos(self) -> dict[str, float]:
        """Lo que el planificador estima a partir del historial."""
        return factores_por_categoria(self.historial, self.configuracion)

    def tareas_corregidas(self) -> list[Tarea]:
        """Las tareas con la duración multiplicada por el factor aprendido."""
        return corregir_duraciones(self.tareas, self.factores_aprendidos())


def _repartir(total: int, partes: int, maximo: int, azar: random.Random) -> list[int]:
    """Reparte `total` franjas en `partes` duraciones de 1 a `maximo`."""
    duraciones = [1] * partes
    for _ in range(min(total, partes * maximo) - partes):
        i = azar.choice([i for i, d in enumerate(duraciones) if d < maximo])
        duraciones[i] += 1
    return duraciones


def _eventos(azar: random.Random) -> list[EventoFijo]:
    """Dos o tres clases de 3 o 4 franjas, sin solaparse."""
    bloques = azar.sample(_BLOQUES_DE_CLASE, azar.choice([2, 3]))
    eventos = []
    for numero, (desde, hasta) in enumerate(sorted(bloques), start=1):
        inicio = azar.randint(desde, hasta)
        eventos.append(
            EventoFijo(
                id=f"clase{numero}",
                nombre=f"Clase {numero}",
                inicio=inicio,
                fin=inicio + azar.choice([3, 4]),
            )
        )
    return eventos


def _plazo(duracion: int, num_franjas: int, azar: random.Random) -> tuple[int | None, bool]:
    """60 % vence hoy (un tercio de ellos duro), 15 % otro día y el resto no vence."""
    sorteo = azar.random()
    if sorteo < 0.60:
        temprano = min(num_franjas, max(12, duracion + 4))
        return azar.randint(temprano, num_franjas), azar.random() < 0.3
    if sorteo < 0.75:
        return azar.randint(48, 144), False
    return None, False


def _historial(
    factores_reales: dict[str, float], sigma: float, azar: random.Random
) -> list[RegistroDuracion]:
    registros = []
    for categoria, factor in factores_reales.items():
        for _ in range(REGISTROS_POR_CATEGORIA):
            estimada = azar.randint(1, 6)
            real = estimada * factor * exp(sigma * azar.gauss(0, 1))
            registros.append(
                RegistroDuracion(categoria=categoria, estimada=estimada, real=real)
            )
    return registros


def generar_candidata(
    semilla: int,
    num_tareas: int,
    carga: str,
    proporcion_obligatorias: float = 0.25,
    configuracion: Configuracion | None = None,
) -> Instancia:
    """Un día al azar, que puede no tener solución."""
    if num_tareas < 1:
        raise ValueError("se necesita al menos una tarea")
    if carga != CARGA_LIBRE and carga not in CARGAS:
        raise ValueError(f"carga desconocida: '{carga}'")
    configuracion = configuracion or Configuracion()
    azar = random.Random(f"{semilla}-{num_tareas}-{carga}-{proporcion_obligatorias}")
    eventos = _eventos(azar)

    if carga == CARGA_LIBRE:
        duraciones = [azar.randint(1, 4) for _ in range(num_tareas)]
    else:
        libres = configuracion.num_franjas - sum(e.fin - e.inicio for e in eventos)
        if carga != "sobrecargado" and num_tareas > libres:
            raise ValueError(f"{num_tareas} tareas no caben en una carga '{carga}'")
        total = max(round(CARGAS[carga] * libres), num_tareas)
        # Una tarea más larga que el tope de trabajo seguido no entraría nunca.
        maximo = min(DURACION_MAXIMA, configuracion.max_franjas_seguidas or DURACION_MAXIMA)
        duraciones = _repartir(total, num_tareas, maximo, azar)

    tareas = []
    for i, duracion in enumerate(duraciones):
        plazo, duro = _plazo(duracion, configuracion.num_franjas, azar)
        tareas.append(
            Tarea(
                id=f"t{i}",
                nombre=f"Tarea {i}",
                duracion=duracion,
                prioridad=azar.randint(1, 5),
                plazo=plazo,
                plazo_duro=duro,
                energia=azar.choice(["baja", "media", "alta"]),
                categoria=azar.choice(CATEGORIAS),
                depende_de=[f"t{azar.randrange(i)}"] if i and azar.random() < 0.15 else [],
                obligatoria=azar.random() < proporcion_obligatorias,
            )
        )

    factores = {categoria: round(azar.uniform(1.0, 1.7), 2) for categoria in CATEGORIAS}
    return Instancia(
        nombre=f"n{num_tareas}-{carga}-{semilla}",
        semilla=semilla,
        carga=carga,
        tareas=tareas,
        eventos=eventos,
        configuracion=configuracion,
        factores_reales=factores,
        historial=_historial(factores, configuracion.sigma_duracion, azar),
    )


def motivo_infactible(
    tareas: list[Tarea], eventos: list[EventoFijo], configuracion: Configuracion
) -> str | None:
    """Quién demuestra que no hay plan: "validacion", "flujo", "cpsat" o None.

    "validacion": una obligatoria no cabe ni estando sola. "flujo": juntas
    necesitan más franjas de las que tienen. "cpsat": solo se ve con el modelo
    completo.
    """
    validacion = analizar(tareas, eventos, configuracion)
    if not validacion.es_valido:
        return "validacion"
    if not comprobar_factibilidad(tareas, eventos, configuracion, validacion).factible:
        return "flujo"
    if resolver_edf(tareas, eventos, configuracion).estado == "FEASIBLE":
        return None
    sin_limite_corto = configuracion.model_copy(update={"limite_tiempo_s": 30.0})
    modelo = ModeloCPSAT(tareas, eventos, sin_limite_corto, validacion)
    _, inicios = ejecutar(modelo, sin_limite_corto)
    # Con al menos una obligatoria (si no, EDF habría acertado), una solución
    # siempre ubica alguna tarea.
    return None if inicios else "cpsat"


@dataclass(frozen=True)
class Rechazada:
    """Una candidata sin solución y en qué condiciones lo es."""

    instancia: Instancia
    motivo: str  # "validacion", "flujo" o "cpsat"
    corregida: bool  # True si solo falla con las duraciones corregidas


def generar_instancias(
    num_tareas: int,
    cantidad: int,
    carga: str,
    semilla_base: int = 0,
    proporcion_obligatorias: float = 0.25,
    configuracion: Configuracion | None = None,
) -> tuple[list[Instancia], list[Rechazada]]:
    """`cantidad` instancias con solución y las candidatas que se descartaron.

    Una instancia se acepta si tiene plan con las duraciones estimadas y también
    con las corregidas, para que todas las variantes de un experimento comparen
    los mismos días.
    """
    aceptadas: list[Instancia] = []
    rechazadas: list[Rechazada] = []
    semilla = semilla_base
    while len(aceptadas) < cantidad:
        if semilla - semilla_base >= 50 * cantidad:
            raise RuntimeError(
                f"demasiadas instancias sin solución (n={num_tareas}, carga={carga})"
            )
        candidata = generar_candidata(
            semilla, num_tareas, carga, proporcion_obligatorias, configuracion
        )
        semilla += 1
        args = (candidata.eventos, candidata.configuracion)
        motivo = motivo_infactible(candidata.tareas, *args)
        corregida = False
        if motivo is None:
            motivo = motivo_infactible(candidata.tareas_corregidas(), *args)
            corregida = True
        if motivo is None:
            aceptadas.append(candidata)
        else:
            rechazadas.append(Rechazada(candidata, motivo, corregida))
    return aceptadas, rechazadas
