"""Hábitos detectados en el historial de tareas hechas.

Una regla de frecuencia, sin nada que entrenar: algo es un hábito de los martes si
se hizo en al menos `MINIMO` de los últimos `VENTANA` martes. Cada hábito trae la
frase que explica por qué se sugiere. Aquí no se crea nada: eso solo pasa cuando el
usuario lo aprueba.

Complejidad temporal, con h tareas hechas: O(h log h).
"""

import json
import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, time, timedelta
from statistics import median

from planificador.almacen import Almacen, Hecha, TareaFrecuente

VENTANA = 6
MINIMO = 3
CLAVE_RECHAZADOS = "habitos_rechazados"
_PLURALES = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábados", "domingos")


@dataclass(frozen=True)
class Habito:
    nombre: str
    categoria: str
    duracion: int  # franjas estimadas, la mediana
    dias_semana: frozenset[int]
    desde: time | None  # horario habitual, si lo hay
    hasta: time | None
    motivo: str

    @property
    def clave(self) -> str:
        return clave_de(self.nombre)


def clave_de(nombre: str) -> str:
    """El nombre sin mayúsculas, tildes, espacios de más ni numeración de partes."""
    sin_parte = re.sub(r"\s*\(\d+ de \d+\)$", "", nombre)
    sin_tildes = unicodedata.normalize("NFKD", sin_parte).encode("ascii", "ignore").decode()
    return " ".join(sin_tildes.lower().split())


def _frase(dia: int, fechas: set[date], ultimas: Sequence[date]) -> str:
    seguidos = 0
    for fecha in ultimas:  # de la más reciente hacia atrás
        if fecha not in fechas:
            break
        seguidos += 1
    if seguidos >= MINIMO:
        return f"lo hiciste {seguidos} {_PLURALES[dia]} seguidos"
    veces = sum(f in fechas for f in ultimas)
    return f"lo hiciste {veces} de los últimos {len(ultimas)} {_PLURALES[dia]}"


def _ventana_horaria(horas: Sequence[time], duracion: int) -> tuple[time | None, time | None]:
    """Una ventana de una hora a cada lado de la hora habitual, si la hay."""
    if len(horas) < MINIMO:
        return None, None
    minutos = sorted(h.hour * 60 + h.minute for h in horas)
    if minutos[-1] - minutos[0] > 120:
        return None, None
    centro = int(median(minutos)) // 30 * 30
    desde = max(centro - 60, 6 * 60)
    hasta = min(centro + duracion * 30 + 60, 22 * 60)
    if hasta - desde < duracion * 30:
        return None, None
    return time(desde // 60, desde % 60), time(hasta // 60, hasta % 60)


def detectar(
    hechas: Iterable[Hecha], hoy: date, frecuentes: Iterable[TareaFrecuente] = ()
) -> list[Habito]:
    """Los hábitos que se ven en el historial hasta ayer, sin los que ya son tareas frecuentes."""
    por_nombre: dict[str, list[Hecha]] = {}
    for h in hechas:
        if h.fecha < hoy:
            por_nombre.setdefault(clave_de(h.nombre), []).append(h)
    cubiertos: dict[str, set[int]] = {}
    for f in frecuentes:
        dias = f.dias_semana if f.horario != "opcional" else range(7)
        cubiertos.setdefault(clave_de(f.nombre), set()).update(dias)

    habitos = []
    for clave, registros in sorted(por_nombre.items()):
        fechas = {h.fecha for h in registros}
        frases: dict[int, str] = {}
        for dia in range(7):
            if dia in cubiertos.get(clave, ()):
                continue
            atras = (hoy.weekday() - dia) % 7 or 7
            primera = hoy - timedelta(days=atras)
            ultimas = [primera - timedelta(weeks=k) for k in range(VENTANA)]
            if sum(f in fechas for f in ultimas) >= MINIMO:
                frases[dia] = _frase(dia, fechas, ultimas)
        if not frases:
            continue
        suyos = sorted(
            (h for h in registros if h.fecha.weekday() in frases), key=lambda h: (h.fecha, h.id_tarea)
        )
        duracion = max(1, int(median(h.estimada for h in suyos) + 0.5))
        desde, hasta = _ventana_horaria([h.inicio for h in suyos if h.inicio], duracion)
        nombre = re.sub(r"\s*\(\d+ de \d+\)$", "", suyos[-1].nombre)
        habitos.append(Habito(
            nombre, suyos[-1].categoria, duracion, frozenset(frases), desde, hasta,
            "Lo sugiero porque " + " y ".join(frases[d] for d in sorted(frases)) + ".",
        ))
    return habitos


def rechazados(almacen: Almacen) -> set[str]:
    return set(json.loads(almacen.ajuste(CLAVE_RECHAZADOS) or "[]"))


def rechazar(almacen: Almacen, clave: str) -> None:
    almacen.guardar_ajuste(CLAVE_RECHAZADOS, json.dumps(sorted(rechazados(almacen) | {clave})))


def olvidar_rechazos(almacen: Almacen) -> None:
    almacen.guardar_ajuste(CLAVE_RECHAZADOS, None)


def sugeridos(almacen: Almacen, hoy: date) -> list[Habito]:
    """Los hábitos para ofrecer: detectados y no rechazados."""
    no = rechazados(almacen)
    return [
        h for h in detectar(almacen.hechas(), hoy, almacen.listar(TareaFrecuente))
        if h.clave not in no
    ]


def convertir(habito: Habito, almacen: Almacen) -> TareaFrecuente:
    """Crea la tarea frecuente de un hábito que el usuario aprobó."""
    return almacen.guardar(TareaFrecuente(
        nombre=habito.nombre, duracion=habito.duracion, categoria=habito.categoria,
        dias_semana=habito.dias_semana, desde=habito.desde, hasta=habito.hasta,
    ))
