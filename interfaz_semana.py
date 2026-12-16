"""La vista «Semana» de la pestaña «Plan»: de lunes a domingo, con navegación.

Solo widgets y estado, como `app.py`. Leer y dibujar la semana le toca a
`planificador.semana`.
"""

from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import streamlit as st

import interfaz_datos as comun
from planificador import dias_guardados
from planificador import presentacion as vista
from planificador import semana
from planificador.almacen import Almacen

estado = st.session_state


def lunes_mostrado() -> date:
    if "semana_lunes" not in estado:
        inicial = dias_guardados.reloj().date()
        if estado.origen == comun.MI_DIA:
            inicial = date.fromisoformat(estado.datos["fecha"])
        estado.semana_lunes = semana.lunes_de(inicial)
    return estado.semana_lunes


def _ir(semanas: int) -> None:
    estado.semana_lunes = (
        lunes_mostrado() + timedelta(weeks=semanas)
        if semanas
        else semana.lunes_de(dias_guardados.reloj().date())
    )


def _al_elegir_en_el_grafico(clave: str, abrir: Callable[[date], None]) -> None:
    puntos = (estado[clave].get("selection") or {}).get("abrir") or []
    if puntos and puntos[0].get("fecha"):
        abrir(date.fromisoformat(puntos[0]["fecha"]))
        # Otra clave para el gráfico: así el mismo día se puede volver a pulsar.
        estado.semana_clics = estado.get("semana_clics", 0) + 1


def mostrar(abrir: Callable[[date], None], extra: Callable[[list], None] = lambda _: None) -> None:
    """Dibuja la vista. `abrir` lleva una fecha a la vista «Día»."""
    lunes = lunes_mostrado()
    domingo = lunes + timedelta(days=6)
    st.subheader(f"Semana del {lunes:%d/%m} al {domingo:%d/%m/%Y}")
    with st.container(horizontal=True):
        st.button("Semana anterior", key="semana_anterior", on_click=_ir, args=(-1,))
        st.button("Esta semana", key="semana_actual", on_click=_ir, args=(0,))
        st.button("Semana siguiente", key="semana_siguiente", on_click=_ir, args=(1,))
    try:
        dias = semana.leer_semana(lunes, Almacen())
    except comun.ERRORES as fallo:
        st.error(f"No se pudieron leer tus datos guardados: {vista.mensaje_de_error(fallo)}")
        return

    todas = st.toggle("Mostrar todas las horas", key="semana_todas_las_horas")
    clave = f"semana_grafico_{lunes.isoformat()}_{estado.get('semana_clics', 0)}"
    # El contenedor da el desplazamiento horizontal en ventanas estrechas (styles.css).
    with st.container(key="semana_rejilla"):
        st.altair_chart(
            semana.grafico(dias, st.context.theme.type == "dark", todas),
            width="stretch",
            key=clave,
            selection_mode="abrir",
            on_select=lambda: _al_elegir_en_el_grafico(clave, abrir),
        )
    st.caption("Pulsa un día para abrir su plan.")
    with st.container(horizontal=True):
        for dia in dias:
            st.button(
                semana.etiqueta(dia.fecha), key=f"abrir_{dia.fecha.isoformat()}",
                help=semana.estado_del_dia(dia), on_click=abrir, args=(dia.fecha,),
            )
    extra(dias)
