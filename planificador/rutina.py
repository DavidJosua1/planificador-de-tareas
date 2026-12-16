"""Arma el día de una fecha con las recurrentes y las clases guardadas.

El resultado es el mismo diccionario que se lee de `datos/ejemplos`: lo valida
`Dia` y de ahí en adelante nadie distingue si salió de un JSON o de la base.
"""

from collections.abc import Collection
from datetime import date, datetime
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


def armar_dia(fecha: date, almacen: Almacen) -> Datos:
    """El día de `fecha`, en el formato de los JSON y ya validado.

    Incluye las recurrentes activas que tocan ese día de la semana y no están
    marcadas como hechas en esa fecha, y las clases vigentes de ese día. Los ids
    salen del id en la base, así que armar dos veces la misma fecha da los mismos.
    """
    dia_semana = fecha.weekday()
    clases = [
        c
        for c in almacen.listar(Clase)
        if c.dia_semana == dia_semana and c.vigente_desde <= fecha <= c.vigente_hasta
    ]
    datos: Datos = {
        "fecha": fecha.isoformat(),
        "eventos": [_evento(c) for c in sorted(clases, key=lambda c: c.inicio)],
        "tareas": [
            _tarea(r, fecha)
            for r in almacen.listar(Recurrente)
            if r.activa and dia_semana in r.dias_semana
        ],
    }
    datos = sin_hechas(datos, {h.id_tarea for h in almacen.hechas(fecha)})
    Dia.model_validate(datos)
    return datos
