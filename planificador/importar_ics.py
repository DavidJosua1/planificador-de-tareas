"""Importar eventos desde un .ics o desde la dirección iCal de Google Calendar.

`leer` solo propone: devuelve qué se importaría y qué no, con su motivo. Nada se
guarda hasta llamar a `aplicar` con lo que el usuario confirmó. Lo que se repite
por semanas pasa a evento fijo; lo puntual, a evento de su día.

La dirección secreta da acceso de lectura al calendario entero, así que se trata
como una contraseña: ningún mensaje de error de este módulo la incluye.
"""

import re
import urllib.request
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from planificador import rutina
from planificador.almacen import Almacen, EventoSemanal
from planificador.modelos import Dia

CLAVE_URL = "url_ical"
MAXIMO_BYTES = 5 * 1024 * 1024
_CODIGOS_DIA = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
_PREFIJO = "importado-"


@dataclass(frozen=True)
class Propuesta:
    """Un evento que se puede importar. Sin `fecha`, es semanal."""

    nombre: str
    inicio: time
    fin: time
    fecha: date | None = None
    dias_semana: frozenset[int] = frozenset()
    desde: date | None = None
    hasta: date | None = None
    notas: tuple[str, ...] = ()


@dataclass(frozen=True)
class Lectura:
    propuestas: list[Propuesta] = field(default_factory=list)
    descartados: list[tuple[str, str]] = field(default_factory=list)  # (nombre, motivo)
    pasados: int = 0


class _Descartado(Exception):
    """Por qué un evento no se puede importar."""


class _Pasado(Exception):
    pass


Propiedades = dict[str, tuple[dict[str, str], str]]


def _eventos_crudos(texto: str) -> Iterable[Propiedades]:
    texto = re.sub(r"\r?\n[ \t]", "", texto)
    actual: Propiedades | None = None
    anidados = 0
    for linea in texto.splitlines():
        cabeza, separador, valor = linea.partition(":")
        if '"' in cabeza and cabeza.count('"') % 2:  # un parámetro entre comillas con ':'
            m = re.match(r'((?:[^":]|"[^"]*")*):(.*)', linea)
            if m:
                cabeza, valor = m.group(1), m.group(2)
        if not separador:
            continue
        nombre, *parametros = cabeza.split(";")
        nombre = nombre.upper()
        if nombre == "BEGIN":
            if valor == "VEVENT":
                actual, anidados = {}, 0
            elif actual is not None:
                anidados += 1
        elif nombre == "END":
            if valor == "VEVENT" and actual is not None:
                yield actual
                actual = None
            elif actual is not None:
                anidados -= 1
        elif actual is not None and anidados == 0:
            pares = dict(p.split("=", 1) for p in parametros if "=" in p)
            actual.setdefault(nombre, ({k.upper(): v.strip('"') for k, v in pares.items()}, valor))


def _desescapar(texto: str) -> str:
    return re.sub(
        r"\\(.)", lambda m: " " if m.group(1) in "nN" else m.group(1), texto
    ).strip()


def _a_local(momento: datetime) -> datetime:
    """De un momento con zona a la hora local del equipo, sin zona."""
    return momento.astimezone().replace(tzinfo=None)


def _momento(
    propiedad: tuple[dict[str, str], str], a_local: Callable[[datetime], datetime]
) -> tuple[datetime, date]:
    """(momento en hora local, fecha tal como está escrita en el archivo)."""
    parametros, valor = propiedad
    if parametros.get("VALUE") == "DATE" or re.fullmatch(r"\d{8}", valor):
        raise _Descartado("dura todo el día; el planificador trabaja con horas")
    try:
        crudo = datetime.strptime(valor.rstrip("Z"), "%Y%m%dT%H%M%S")
    except ValueError:
        raise _Descartado("su fecha no se pudo leer") from None
    if valor.endswith("Z"):
        return a_local(crudo.replace(tzinfo=timezone.utc)), crudo.date()
    if "TZID" in parametros:
        try:
            zona = ZoneInfo(parametros["TZID"])
        except Exception:
            raise _Descartado(f"usa una zona horaria desconocida ({parametros['TZID']})") from None
        return a_local(crudo.replace(tzinfo=zona)), crudo.date()
    return crudo, crudo.date()


def _duracion(valor: str) -> timedelta:
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", valor)
    if not m or not any(m.groups()):
        raise _Descartado("su duración no se pudo leer")
    d, h, mi, s = (int(g or 0) for g in m.groups())
    return timedelta(days=d, hours=h, minutes=mi, seconds=s)


def _franjas(desde: datetime, hasta: datetime) -> tuple[time, time, list[str]]:
    """El horario redondeado a medias horas y recortado al día de 06:00 a 22:00."""
    if hasta <= desde:
        raise _Descartado("no tiene duración")
    medianoche = datetime.combine(desde.date(), time())
    a = int((desde - medianoche).total_seconds() // 60)
    b = int(-(-(hasta - medianoche).total_seconds() // 60))
    if b > 24 * 60:
        raise _Descartado("cruza la medianoche")
    notas = []
    ra, rb = a // 30 * 30, -(-b // 30) * 30
    if (ra, rb) != (a, b):
        notas.append("se redondeó a medias horas")
    inicio_dia, fin_dia = 6 * 60, 22 * 60
    if rb <= inicio_dia or ra >= fin_dia:
        raise _Descartado("queda fuera del día que se planifica (06:00 a 22:00)")
    if ra < inicio_dia or rb > fin_dia:
        notas.append("se recortó al día que se planifica (06:00 a 22:00)")
        ra, rb = max(ra, inicio_dia), min(rb, fin_dia)
    return time(ra // 60, ra % 60), time(rb // 60, rb % 60), notas


def _repeticion(
    regla: str, escrita: date, local: date, a_local: Callable[[datetime], datetime]
) -> tuple[frozenset[int], date | None]:
    """(días de la semana en hora local, último día o None)."""
    partes = dict(p.split("=", 1) for p in regla.upper().split(";") if "=" in p)
    frecuencia = partes.get("FREQ")
    if frecuencia not in ("WEEKLY", "DAILY"):
        nombres = {"MONTHLY": "cada mes", "YEARLY": "cada año"}
        como = nombres.get(frecuencia or "", "de una forma no reconocida")
        raise _Descartado(f"se repite {como}; solo se importan repeticiones semanales")
    if int(partes.get("INTERVAL", "1")) != 1:
        raise _Descartado("se repite saltándose semanas o días; solo se importan los de cada semana")
    if "BYDAY" in partes:
        codigos = partes["BYDAY"].split(",")
        if any(c not in _CODIGOS_DIA for c in codigos):
            raise _Descartado("su regla de repetición no es semanal simple")
        dias = {_CODIGOS_DIA.index(c) for c in codigos}
    elif frecuencia == "DAILY":
        dias = set(range(7))
    else:
        dias = {escrita.weekday()}

    ultimo = None
    if "UNTIL" in partes:
        valor = partes["UNTIL"]
        if re.fullmatch(r"\d{8}", valor):
            ultimo = datetime.strptime(valor, "%Y%m%d").date()
        else:
            ultimo = _momento(({}, valor), a_local)[0].date()
    elif "COUNT" in partes:
        restantes, cursor = int(partes["COUNT"]), escrita
        if not 1 <= restantes <= 5000:
            raise _Descartado("su número de repeticiones no se pudo leer")
        while True:
            if cursor.weekday() in dias:
                restantes -= 1
                if restantes == 0:
                    break
            cursor += timedelta(days=1)
        ultimo = cursor + (local - escrita)
    corrimiento = (local - escrita).days
    return frozenset((d + corrimiento) % 7 for d in dias), ultimo


def _propuesta(
    crudo: Propiedades, nombre: str, hoy: date, a_local: Callable[[datetime], datetime]
) -> Propuesta:
    if crudo.get("STATUS", ({}, ""))[1].upper() == "CANCELLED":
        raise _Descartado("está cancelado")
    if "RECURRENCE-ID" in crudo:
        raise _Descartado("es un cambio a una sola fecha de un evento que se repite")
    if "DTSTART" not in crudo:
        raise _Descartado("no tiene fecha de inicio")
    desde, escrita = _momento(crudo["DTSTART"], a_local)
    if "DTEND" in crudo:
        hasta = _momento(crudo["DTEND"], a_local)[0]
    elif "DURATION" in crudo:
        hasta = desde + _duracion(crudo["DURATION"][1])
    else:
        raise _Descartado("no tiene hora de fin")

    if "RRULE" not in crudo:
        if desde.date() < hoy:
            raise _Pasado
        inicio, fin, notas = _franjas(desde, hasta)
        return Propuesta(nombre, inicio, fin, fecha=desde.date(), notas=tuple(notas))

    dias, ultimo = _repeticion(crudo["RRULE"][1], escrita, desde.date(), a_local)
    if ultimo is not None and ultimo < hoy:
        raise _Pasado
    inicio, fin, notas = _franjas(desde, hasta)
    if "EXDATE" in crudo:
        notas.append("tiene fechas exceptuadas, que no se importan: revisa esos días")
    return Propuesta(
        nombre, inicio, fin, dias_semana=dias, desde=desde.date(), hasta=ultimo, notas=tuple(notas)
    )


def leer(
    texto: str, hoy: date, a_local: Callable[[datetime], datetime] = _a_local
) -> Lectura:
    """Qué se podría importar de ese calendario. No guarda nada."""
    if "BEGIN:VCALENDAR" not in texto:
        raise ValueError("eso no es un calendario en formato iCal (.ics)")
    propuestas: list[Propuesta] = []
    descartados: list[tuple[str, str]] = []
    pasados = 0
    for crudo in _eventos_crudos(texto):
        nombre = _desescapar(crudo.get("SUMMARY", ({}, ""))[1])[:120] or "Evento sin título"
        try:
            propuesta = _propuesta(crudo, nombre, hoy, a_local)
        except _Pasado:
            pasados += 1
        except _Descartado as motivo:
            descartados.append((nombre, str(motivo)))
        except (ValueError, OverflowError):
            descartados.append((nombre, "no se pudo leer"))
        else:
            if propuesta not in propuestas:
                propuestas.append(propuesta)
    return Lectura(propuestas, descartados, pasados)


def _evento_del_dia(p: Propuesta) -> dict[str, Any]:
    return {
        "id": f"{_PREFIJO}evento",
        "nombre": p.nombre,
        "inicio": f"{p.inicio:%H:%M}",
        "fin": f"{p.fin:%H:%M}",
    }


def _importar_uno(p: Propuesta, almacen: Almacen) -> None:
    if p.fecha is None:
        nuevo = EventoSemanal(
            nombre=p.nombre, dias_semana=p.dias_semana, inicio=p.inicio, fin=p.fin,
            tipo="ocupado", vigente_desde=p.desde, vigente_hasta=p.hasta,
        )
        for existente in almacen.listar(EventoSemanal):
            if existente.model_copy(update={"id": None, "tipo": "ocupado"}) == nuevo:
                raise ValueError("ya lo tienes")
        almacen.guardar(nuevo)
        return
    antes = rutina.armar_dia(p.fecha, almacen)
    evento = _evento_del_dia(p)
    for e in antes["eventos"]:
        if (e["nombre"], e["inicio"], e["fin"]) == (p.nombre, evento["inicio"], evento["fin"]):
            raise ValueError("ya lo tienes")
    for e in antes["eventos"]:
        if e["inicio"] < evento["fin"] and evento["inicio"] < e["fin"]:
            raise ValueError(f"choca con «{e['nombre']}» ({e['inicio']}-{e['fin']})")
    despues = {**antes, "eventos": [*antes["eventos"], evento]}
    Dia.model_validate(despues)
    almacen.registrar_cambios(p.fecha, antes, despues)


def aplicar(
    propuestas: Iterable[Propuesta], almacen: Almacen
) -> tuple[int, list[tuple[str, str]]]:
    """Guarda lo confirmado. Devuelve cuántos entraron y cuáles no, con su motivo."""
    importados = 0
    rechazados: list[tuple[str, str]] = []
    for p in propuestas:
        try:
            _importar_uno(p, almacen)
        except ValueError as motivo:
            errores = getattr(motivo, "errors", None)
            texto = errores()[0]["msg"].removeprefix("Value error, ") if errores else str(motivo)
            rechazados.append((p.nombre, texto))
        else:
            importados += 1
    return importados, rechazados


# --- Descarga ----------------------------------------------------------------


def validar_url(url: str) -> str:
    """La dirección limpia, o ValueError sin repetirla."""
    url = (url or "").strip()
    if url.startswith("webcal://"):
        url = "https://" + url.removeprefix("webcal://")
    partes = urlsplit(url)
    if (
        partes.scheme != "https"
        or partes.netloc.lower() != "calendar.google.com"
        or not partes.path.startswith("/calendar/ical/")
    ):
        raise ValueError(
            "esa no parece la dirección secreta en formato iCal de Google Calendar "
            "(empieza por https://calendar.google.com/calendar/ical/)"
        )
    return url


class _SinRedirecciones(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def _abrir(url: str) -> Any:
    abridor = urllib.request.build_opener(_SinRedirecciones)
    return abridor.open(url, timeout=15)


def descargar(url: str, abrir: Callable[[str], Any] = _abrir) -> str:
    """El contenido del calendario. Los errores nunca incluyen la dirección."""
    url = validar_url(url)
    try:
        with abrir(url) as respuesta:
            crudo = respuesta.read(MAXIMO_BYTES + 1)
    except Exception:
        # `from None`: la excepción original puede llevar la dirección dentro.
        raise ValueError(
            "no se pudo descargar el calendario. Revisa la conexión y que la dirección "
            "secreta siga vigente en Google Calendar."
        ) from None
    if len(crudo) > MAXIMO_BYTES:
        raise ValueError("ese calendario pesa más de 5 MB; expórtalo por partes")
    return crudo.decode("utf-8", errors="replace")
