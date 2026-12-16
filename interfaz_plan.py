"""El plan guardado de «Mi día»: guardarlo, reabrirlo y saber si quedó desactualizado.

Solo widgets y estado, como `app.py`. Guardar y leer le toca a `planificador.almacen`.
"""

from datetime import date
from typing import Any

import streamlit as st

import interfaz_datos as comun
from planificador import presentacion as vista
from planificador.almacen import Almacen, PlanGuardado
from planificador.ejecucion import Ejecucion
from planificador.modelos import Dia

estado = st.session_state


def leer() -> PlanGuardado | None:
    """El plan guardado de la fecha abierta, o None. Solo «Mi día» tiene planes."""
    if estado.origen != comun.MI_DIA:
        return None
    try:
        return Almacen().plan_guardado(date.fromisoformat(estado.datos["fecha"]))
    except comun.ERRORES as fallo:
        st.error(f"No se pudo leer el plan guardado: {vista.mensaje_de_error(fallo)}")
        return None


def desactualizado(guardado: PlanGuardado) -> bool:
    """Si el día cambió desde que se guardó el plan."""
    return guardado.datos != estado.datos


def como_resultado(guardado: PlanGuardado) -> tuple[Dia, Ejecucion, dict[str, float]]:
    """El plan guardado en la forma en que la pestaña muestra uno recién calculado."""
    ejecucion = Ejecucion(
        guardado.solver, guardado.plan, guardado.segundos, guardado.nodos, guardado.reinicios
    )
    return guardado.dia, ejecucion, guardado.riesgo


def _guardar(resultado: dict[str, Any]) -> None:
    ejecucion: Ejecucion = resultado["ejecucion"]
    try:
        Almacen().guardar_plan(
            PlanGuardado(
                datos=estado.datos,
                dia=resultado["dia"],
                plan=ejecucion.plan,
                riesgo=resultado["riesgo"],
                solver=ejecucion.solver,
                segundos=ejecucion.segundos,
                nodos=ejecucion.nodos,
                reinicios=ejecucion.reinicios,
                fijadas=resultado.get("fijadas", {}),
                quitadas=resultado.get("quitadas", []),
            )
        )
    except comun.ERRORES as fallo:
        estado.error_al_guardar = vista.mensaje_de_error(fallo)
        return
    del estado.resultado  # desde ahora se muestra el guardado


def _pedir_plan() -> None:
    estado.volver_a_planificar = True


def barra(resultado: dict[str, Any] | None, guardado: PlanGuardado | None) -> None:
    """Lo que va encima del plan: guardarlo, o el aviso de que quedó viejo."""
    if estado.origen != comun.MI_DIA:
        return
    error = estado.pop("error_al_guardar", None)
    if error:
        st.error(f"No se pudo guardar el plan: {error}")
    if resultado is not None:
        if resultado["ejecucion"].plan.estado not in ("OPTIMAL", "FEASIBLE"):
            return
        st.button("Guardar plan", key="guardar_plan", on_click=_guardar, args=(resultado,))
        if guardado is not None:
            st.caption("Esta fecha ya tiene un plan guardado. Si guardas este, lo reemplaza.")
    elif guardado is not None:
        if desactualizado(guardado):
            st.warning("El día cambió después de guardar este plan.")
            st.button("Volver a planificar", key="volver_a_planificar", on_click=_pedir_plan)
        else:
            st.caption("Plan guardado.")
