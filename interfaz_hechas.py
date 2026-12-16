"""«Marcar como hecha»: el botón y su diálogo, para la vista del día y la semanal.

Solo widgets y estado. Registrar la tarea le toca a `planificador.hechas`.
"""

from collections.abc import Sequence
from datetime import date
from typing import Any

import streamlit as st

import interfaz_datos as comun
from planificador import dias_guardados, hechas
from planificador import presentacion as vista
from planificador import semana
from planificador.almacen import Almacen

SECCION = "hecha"

estado = st.session_state


def se_puede(fecha: date) -> bool:
    """No se marca como hecho algo de un día que todavía no llega."""
    return fecha <= dias_guardados.reloj().date()


def boton_de_fila(contenedor: Any, fecha: date, id_tarea: str) -> None:
    if estado.origen == comun.MI_DIA and se_puede(fecha):
        contenedor.button(
            "Marcar como hecha", key=f"hecha_{id_tarea}",
            on_click=comun.abrir_dialogo, args=(SECCION, "Una", (fecha.isoformat(), id_tarea)),
        )


def boton_de_semana(dias: Sequence[semana.DiaDeSemana]) -> None:
    if any(se_puede(d.fecha) for d in dias):
        st.button(
            "Marcar como hecha", key="hecha_de_la_semana",
            on_click=comun.abrir_dialogo, args=(SECCION, "Semana", dias[0].fecha.isoformat()),
        )


def _formulario(accion: str, id_: Any, n: int) -> None:
    p = f"hecha_dialogo_{n}"
    almacen = Almacen()
    if accion == "Semana":
        lunes = date.fromisoformat(id_)
        opciones = [
            (fecha, t_id, nombre)
            for fecha, t_id, nombre in hechas.pendientes_de_la_semana(lunes, almacen)
            if se_puede(fecha)
        ]
        if not opciones:
            st.info("No hay tareas sin marcar en esta semana, hasta hoy.")
            if st.button("Cerrar", key=f"{p}_cerrar"):
                comun.cerrar_dialogo()
                st.rerun()
            return
        elegida = st.selectbox(
            "Tarea", opciones, index=None, placeholder="Elige una tarea",
            format_func=lambda o: f"{semana.etiqueta(o[0])} · {o[2]}", key=f"{p}_tarea",
        )
    else:
        fecha, t_id = date.fromisoformat(id_[0]), id_[1]
        nombre = next(
            (t["nombre"] for t in estado.datos.get("tareas", []) if t["id"] == t_id), None
        )
        if nombre is None:  # ya no está en el día
            comun.cerrar_dialogo()
            return
        elegida = (fecha, t_id, nombre)
        st.write(f"«{nombre}», del {fecha:%d/%m/%Y}.")
    minutos = st.number_input(
        "Minutos que te tomó", min_value=1, max_value=24 * 60, value=None, step=5,
        placeholder="Por ejemplo, 45", key=f"{p}_minutos",
        help="Con estos datos el planificador aprende cuánto tardas de verdad.",
    )
    aceptar, cancelar, _ = st.columns([1, 1, 2])
    if cancelar.button("Cancelar", key=f"{p}_cancelar"):
        comun.cerrar_dialogo()
        st.rerun()
    if aceptar.button("Guardar", type="primary", key=f"{p}_guardar"):
        def accion_de_guardar() -> None:
            if elegida is None:
                raise ValueError("elige la tarea que hiciste")
            hechas.marcar(almacen, elegida[0], elegida[1], minutos)

        comun.aplicar_y_cerrar(accion_de_guardar)


def mostrar_dialogo() -> None:
    abierta, accion, id_, n = estado.get("dialogo") or (None, None, None, 0)
    if abierta != SECCION:
        return

    def contenido() -> None:
        try:
            _formulario(accion, id_, n)
        except comun.ERRORES as fallo:
            st.error(vista.mensaje_de_error(fallo))

    comun.dialogo("Marcar como hecha", contenido)
