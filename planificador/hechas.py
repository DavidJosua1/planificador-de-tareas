"""Marcar una tarea como hecha, con lo que tardó de verdad.

Lo que se guarda es el historial de `aprendizaje.py`: siempre la duración
**estimada original** del día, nunca la corregida con lo aprendido.
"""

from datetime import date, timedelta

from planificador import rutina
from planificador.almacen import Almacen, Hecha
from planificador.duraciones import id_original
from planificador.tiempo import MINUTOS_POR_FRANJA, franja_a_hora


def marcar(almacen: Almacen, fecha: date, id_tarea: str, minutos: float | None) -> Hecha:
    """Registra la tarea de esa fecha como hecha en `minutos`. Devuelve el registro."""
    if minutos is None or minutos <= 0:
        raise ValueError("escribe cuántos minutos te tomó")
    datos = rutina.armar_dia(fecha, almacen)
    tarea = next(
        (t for t in datos["tareas"] if t["id"] == id_tarea and not rutina.es_pausa(t)), None
    )
    if tarea is None:
        raise ValueError("esa tarea ya no está pendiente en ese día")

    hora = None
    guardado = almacen.plan_guardado(fecha)
    if guardado is not None:
        inicio = next(
            (a.inicio for a in guardado.plan.asignaciones if id_original(a.id_tarea) == id_tarea),
            None,
        )
        if inicio is not None:
            hora = franja_a_hora(inicio, guardado.dia.configuracion.inicio_dia)
    hecha = Hecha(
        fecha=fecha,
        id_tarea=id_tarea,
        nombre=tarea["nombre"],
        categoria=tarea.get("categoria", "general"),
        estimada=tarea["duracion"],
        real=minutos / MINUTOS_POR_FRANJA,
        inicio=hora,
    )
    almacen.marcar_hecha(hecha)
    return hecha


def pendientes_de_la_semana(lunes: date, almacen: Almacen) -> list[tuple[date, str, str]]:
    """(fecha, id, nombre) de cada tarea de la semana que aún no está marcada."""
    return [
        (fecha, t["id"], t["nombre"])
        for fecha in (lunes + timedelta(days=i) for i in range(7))
        for t in rutina.armar_dia(fecha, almacen)["tareas"]
        if not rutina.es_pausa(t)
    ]
