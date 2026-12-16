"""Arma el día de una fecha: lo guardado, más lo agregado a mano, menos lo quitado.

El resultado es el mismo diccionario que se lee de `datos/ejemplos`: lo valida
`Dia` y de ahí en adelante nadie distingue si salió de un JSON o de la base.
"""

from collections.abc import Collection
from datetime import date, datetime, time
from typing import Any

from planificador.almacen import Almacen, Clase, Recurrente
from planificador.modelos import Dia
from planificador.tiempo import hora_a_franja

Datos = dict[str, Any]


def _tarea(recurrente: Recurrente, fecha: date) -> Datos:
    tarea: Datos = {
        "id": f"recurrente-{recurrente.id}",
        "nombre": recurrente.nombre,
        "duracion": recurrente.duracion,
        "prioridad": recurrente.prioridad,
        "energia": recurrente.energia,
        "categoria": recurrente.categoria,
    }
    if recurrente.hora_plazo is not None:
        plazo = datetime.combine(fecha, recurrente.hora_plazo)
        tarea["plazo"] = plazo.isoformat(timespec="minutes")
        tarea["plazo_duro"] = recurrente.plazo_duro
    if recurrente.obligatoria:
        tarea["obligatoria"] = True
    if recurrente.desde is not None and recurrente.hasta is not None:
        tarea["ventanas"] = [
            [hora_a_franja(recurrente.desde, redondeo="arriba"), hora_a_franja(recurrente.hasta)]
        ]
    return tarea


def _evento(clase: Clase) -> Datos:
    return {
        "id": f"clase-{clase.id}",
        "nombre": clase.nombre,
        "inicio": f"{clase.inicio:%H:%M}",
        "fin": f"{clase.fin:%H:%M}",
    }


def sin_hechas(datos: Datos, hechas: Collection[str]) -> Datos:
    """Copia del día sin esas tareas. Una dependencia ya hecha está cumplida y se quita."""
    tareas = []
    for tarea in datos.get("tareas", []):
        if tarea["id"] in hechas:
            continue
        if "depende_de" in tarea:
            tarea = {**tarea, "depende_de": [d for d in tarea["depende_de"] if d not in hechas]}
        tareas.append(tarea)
    return {**datos, "tareas": tareas}


def _franjas(evento: Datos) -> range:
    """Las franjas que ocupa un evento, con el mismo redondeo que `Dia`."""

    def franja(valor: str | int, redondeo: Any) -> int:
        if isinstance(valor, int):
            return valor
        return hora_a_franja(time.fromisoformat(valor), redondeo=redondeo)

    return range(franja(evento["inicio"], "abajo"), franja(evento["fin"], "arriba"))


def _cabe(tarea: Datos, ocupadas: set[int]) -> bool:
    """Si en alguna ventana de la tarea quedan seguidas las franjas que necesita."""
    for desde, hasta in tarea.get("ventanas") or []:
        libres = 0
        for franja in range(desde, hasta):
            libres = 0 if franja in ocupadas else libres + 1
            if libres >= tarea["duracion"]:
                return True
    return not tarea.get("ventanas")


def armar_con_avisos(fecha: date, almacen: Almacen) -> tuple[Datos, list[str]]:
    """El día de `fecha` y los choques entre lo agregado a mano y lo guardado.

    Incluye las recurrentes activas y las clases vigentes que tocan esa fecha, menos
    lo que se quitó de ese día, más lo agregado a mano. Lo agregado a mano nunca se
    descarta: si un evento suyo se solapa con uno guardado, ese día manda el suyo.
    """
    dia_semana = fecha.weekday()
    a_mano = almacen.agregados(fecha)
    quitados = almacen.quitados(fecha)
    avisos: list[str] = []

    clases = [
        c
        for c in almacen.listar(Clase)
        if c.dia_semana == dia_semana and c.vigente_desde <= fecha <= c.vigente_hasta
    ]
    eventos = []
    for evento in map(_evento, clases):
        if evento["id"] in quitados["eventos"]:
            continue
        choque = next(
            (
                m
                for m in a_mano["eventos"]
                if set(_franjas(m)) & set(_franjas(evento))
            ),
            None,
        )
        if choque is None:
            eventos.append(evento)
        else:
            avisos.append(
                f"«{evento['nombre']}» no aparece este día porque choca con "
                f"«{choque['nombre']}», que agregaste a mano."
            )
    eventos += a_mano["eventos"]
    eventos.sort(key=lambda e: _franjas(e).start)

    tareas = [
        _tarea(r, fecha)
        for r in almacen.listar(Recurrente)
        if r.activa and dia_semana in r.dias_semana
    ]
    tareas = [t for t in tareas if t["id"] not in quitados["tareas"]] + a_mano["tareas"]
    ocupadas = {f for e in eventos for f in _franjas(e)}
    for tarea in a_mano["tareas"]:
        if not _cabe(tarea, ocupadas):
            avisos.append(
                f"«{tarea['nombre']}», que agregaste a mano, choca con tus eventos: "
                "en su horario no queda tiempo libre suficiente."
            )

    datos = sin_hechas(
        {"fecha": fecha.isoformat(), "eventos": eventos, "tareas": tareas},
        {h.id_tarea for h in almacen.hechas(fecha)},
    )
    # Una dependencia hacia algo que ya no está en el día no puede quedar colgando.
    presentes = {t["id"] for t in datos["tareas"]}
    datos["tareas"] = [
        {**t, "depende_de": [d for d in t["depende_de"] if d in presentes]}
        if "depende_de" in t
        else t
        for t in datos["tareas"]
    ]
    Dia.model_validate(datos)
    return datos, avisos


def armar_dia(fecha: date, almacen: Almacen) -> Datos:
    """El día de `fecha`, en el formato de los JSON y ya validado."""
    return armar_con_avisos(fecha, almacen)[0]
