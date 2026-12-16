"""Exportar días o semanas a un archivo .ics (RFC 5545), con la biblioteca estándar.

Las horas salen en UTC, convertidas desde la hora local del equipo, para no tener
que describir la zona horaria en el archivo. Cada evento lleva un VALARM si se piden
recordatorios; que la aplicación que lo importe los respete ya no depende de aquí.
"""

from collections.abc import Callable, Iterable
from datetime import datetime, time, timezone

from planificador.semana import TAREA, Bloque, DiaDeSemana
from planificador.tiempo import franja_a_momento

_FORMATO = "%Y%m%dT%H%M%SZ"


def _a_utc(momento: datetime) -> datetime:
    """De hora local sin zona a UTC."""
    return momento.astimezone(timezone.utc)


def _escapar(texto: str) -> str:
    texto = texto.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return texto.replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n")


def _plegar(linea: str) -> str:
    """Parte la línea en trozos de 75 octetos como máximo, sin cortar un carácter."""
    trozos, actual, octetos = [], "", 0
    for caracter in linea:
        n = len(caracter.encode("utf-8"))
        if octetos + n > 75:
            trozos.append(actual)
            actual, octetos = " ", 1
        actual += caracter
        octetos += n
    trozos.append(actual)
    return "\r\n".join(trozos)


def evento(
    uid: str,
    nombre: str,
    desde: datetime,
    hasta: datetime,
    ahora: datetime,
    recordatorio: int | None,
    a_utc: Callable[[datetime], datetime] = _a_utc,
) -> list[str]:
    """Las líneas de un VEVENT entre dos momentos locales."""
    lineas = [
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTAMP:{a_utc(ahora).strftime(_FORMATO)}",
        f"DTSTART:{a_utc(desde).strftime(_FORMATO)}",
        f"DTEND:{a_utc(hasta).strftime(_FORMATO)}",
        f"SUMMARY:{_escapar(nombre)}",
    ]
    if recordatorio is not None:
        lineas += [
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            f"DESCRIPTION:{_escapar(nombre)}",
            f"TRIGGER:-PT{recordatorio}M",
            "END:VALARM",
        ]
    return [*lineas, "END:VEVENT"]


def calendario(eventos: Iterable[list[str]]) -> str:
    lineas = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Planificador inteligente de tareas//ES",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
    ]
    for e in eventos:
        lineas += e
    lineas.append("END:VCALENDAR")
    return "".join(_plegar(linea) + "\r\n" for linea in lineas)


def exportar(
    dias: Iterable[DiaDeSemana],
    ahora: datetime,
    recordatorio: int | None = 10,
    solo_tareas: bool = False,
    inicio_dia: time = time(6),
    a_utc: Callable[[datetime], datetime] = _a_utc,
) -> tuple[str, int]:
    """El .ics de esos días y cuántos eventos tiene."""
    def del_bloque(b: Bloque) -> list[str]:
        return evento(
            f"{b.fecha:%Y%m%d}-{b.id}@planificador",
            b.nombre,
            franja_a_momento(b.fecha, b.inicio, inicio_dia),
            franja_a_momento(b.fecha, b.fin, inicio_dia),
            ahora,
            recordatorio,
            a_utc,
        )

    bloques = [b for d in dias for b in d.bloques if not solo_tareas or b.tipo == TAREA]
    return calendario(del_bloque(b) for b in bloques), len(bloques)
