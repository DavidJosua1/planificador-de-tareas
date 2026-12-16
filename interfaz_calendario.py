"""Exportar e importar el calendario: botones y diálogos de la vista semanal.

Solo widgets y estado. El formato le toca a `planificador.calendario_ics`.
"""

from collections.abc import Sequence
from datetime import date
from typing import Any

import streamlit as st

import interfaz_datos as comun
from planificador import calendario_ics, dias_guardados
from planificador import presentacion as vista
from planificador import semana
from planificador.almacen import Almacen

EXPORTAR = "exportar"
RECORDATORIOS = {
    None: "Sin recordatorio",
    5: "5 minutos antes",
    10: "10 minutos antes",
    15: "15 minutos antes",
    30: "30 minutos antes",
    60: "1 hora antes",
}

estado = st.session_state


def botones(dias: Sequence[semana.DiaDeSemana]) -> None:
    with st.container(horizontal=True):
        st.button(
            "Exportar a calendario", key="exportar_calendario",
            on_click=comun.abrir_dialogo, args=(EXPORTAR, "Exportar", dias[0].fecha.isoformat()),
        )


def _exportar(lunes: date, n: int) -> None:
    p = f"exportar_dialogo_{n}"
    dias = semana.leer_semana(lunes, Almacen())
    opciones = [None, *range(7)]
    elegido = st.selectbox(
        "Qué exportar", opciones, key=f"{p}_alcance",
        format_func=lambda i: "Toda la semana" if i is None else semana.etiqueta(dias[i].fecha),
    )
    solo_tareas = st.checkbox("Solo las tareas del plan", key=f"{p}_solo")
    recordatorio = st.selectbox(
        "Recordatorio", list(RECORDATORIOS), index=2, key=f"{p}_recordatorio",
        format_func=RECORDATORIOS.__getitem__,
    )
    elegidos = dias if elegido is None else [dias[elegido]]
    texto, cuantos = calendario_ics.exportar(
        elegidos, dias_guardados.reloj(), recordatorio, solo_tareas
    )
    sin_plan = [semana.etiqueta(d.fecha) for d in elegidos if d.pendientes]
    if sin_plan:
        st.warning(
            "Hay tareas sin hora, que no van en el archivo, en: " + ", ".join(sin_plan) +
            ". Planifica y guarda esos días para incluirlas."
        )
    if not cuantos:
        st.info("No hay nada que exportar ahí.")
    else:
        nombre = (
            f"semana-{lunes.isoformat()}.ics" if elegido is None
            else f"dia-{dias[elegido].fecha.isoformat()}.ics"
        )
        st.download_button(
            f"Descargar .ics ({cuantos} {'evento' if cuantos == 1 else 'eventos'})",
            texto, file_name=nombre, mime="text/calendar", type="primary", key=f"{p}_descargar",
        )
    if st.button("Cerrar", key=f"{p}_cerrar"):
        comun.cerrar_dialogo()
        st.rerun()


def mostrar_dialogo() -> None:
    abierta, _, id_, n = estado.get("dialogo") or (None, None, None, 0)
    if abierta != EXPORTAR:
        return

    def contenido() -> None:
        try:
            _exportar(date.fromisoformat(id_), n)
        except comun.ERRORES as fallo:
            st.error(vista.mensaje_de_error(fallo))

    comun.dialogo("Exportar a calendario", contenido)
