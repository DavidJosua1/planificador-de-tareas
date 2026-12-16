"""El plan guardado de «Mi día»: guardarlo, reabrirlo y editarlo.

Solo widgets y estado, como `app.py`. Guardar y leer le toca a
`planificador.almacen`, y calcular cada cambio, a `planificador.dias_guardados`.
"""

from collections.abc import Callable
from datetime import date
from typing import Any

import streamlit as st

import interfaz_datos as comun
from planificador import dias_guardados as cambios
from planificador import presentacion as vista
from planificador import rutina
from planificador import preferencias
from planificador.duraciones import id_original
from planificador.almacen import Almacen, PlanGuardado
from planificador.ejecucion import Ejecucion
from planificador.modelos import Dia
from planificador.replanificacion import MovimientoRechazado, aviso_fuera_de_ventana
from planificador.tiempo import franja_a_hora

SECCION = "plan"
MOVER = "Mover"
QUITAR = "Quitar del plan"
SOLTAR = "Soltar"
DEVOLVER = "Devolver al plan"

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


def _hechas(fecha: date) -> set[str]:
    try:
        return {h.id_tarea for h in Almacen().hechas(fecha)}
    except comun.ERRORES:
        return set()


def desactualizado(guardado: PlanGuardado) -> bool:
    """Si el día cambió desde que se guardó el plan. Marcar algo como hecho no cuenta."""
    return cambios.desactualizado(guardado, estado.datos, _hechas(guardado.fecha))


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
                estimadas=resultado.get("estimadas", {}),
                factores=resultado.get("factores", {}),
            )
        )
    except comun.ERRORES as fallo:
        estado.error_al_guardar = vista.mensaje_de_error(fallo)
        return
    del estado.resultado  # desde ahora se muestra el guardado


def _pedir_plan() -> None:
    estado.volver_a_planificar = True


def volver_a_planificar(dia: Dia, clave: Any, factores: dict[str, float]) -> bool:
    """Replanifica conservando lo fijado y lo quitado del plan guardado.

    Devuelve False si no hay nada que conservar: entonces es un plan normal.
    """
    guardado = leer()
    if guardado is None or not (guardado.fijadas or guardado.quitadas):
        return False
    try:
        with st.spinner("Planificando..."):
            nuevo = cambios.volver_a_planificar(guardado, dia, estado.datos, factores=factores)
    except comun.ERRORES as fallo:
        st.sidebar.error(f"No se pudo volver a planificar: {vista.mensaje_de_error(fallo)}")
        return True
    estado.resultado = {
        "clave": clave,
        "dia": nuevo.dia,
        "ejecucion": Ejecucion(nuevo.solver, nuevo.plan, nuevo.segundos),
        "estimadas": nuevo.estimadas,
        "factores": nuevo.factores,
        "riesgo": nuevo.riesgo,
        "fijadas": nuevo.fijadas,
        "quitadas": nuevo.quitadas,
    }
    st.sidebar.success("Plan listo. Míralo en la pestaña «Plan».")
    return True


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


# --- Mover, quitar, soltar y devolver ----------------------------------------


def _editable(resultado: dict[str, Any] | None, guardado: PlanGuardado | None) -> bool:
    """Solo se edita el plan guardado que se está viendo, al día y de hoy en adelante."""
    return (
        resultado is None
        and guardado is not None
        and not desactualizado(guardado)
        and cambios.primera_franja_editable(guardado.dia) < guardado.dia.configuracion.num_franjas
    )


def _cancelar(columna: Any, p: str) -> None:
    if columna.button("Cancelar", key=f"{p}_cancelar"):
        estado.pop("propuesta_de_plan", None)
        comun.cerrar_dialogo()
        st.rerun()


def _aplicar(anterior: PlanGuardado, nuevo: PlanGuardado) -> None:
    def guardar() -> None:
        almacen = Almacen()
        almacen.guardar_plan(nuevo)
        preferencias.aprender(almacen, anterior, nuevo)

    estado.pop("propuesta_de_plan", None)
    comun.aplicar_y_cerrar(guardar)


def _botones(
    p: str, guardado: PlanGuardado, boton: str, calcular: Callable[[], PlanGuardado], intento: Any
) -> None:
    """Calcula el cambio y lo guarda; si dejaría tareas fuera, antes pide confirmación.

    `intento` identifica lo que se pidió: si cambia (otra hora, por ejemplo), una
    propuesta anterior deja de valer.
    """
    propuesta = estado.get("propuesta_de_plan")
    if propuesta is not None and propuesta[0] == intento:
        nuevo = propuesta[1]
        lineas = [
            f"- **{nombre}**: {motivo}" for nombre, motivo in cambios.recien_fuera(guardado, nuevo).items()
        ]
        st.warning("Con este cambio, esto queda fuera del plan:\n\n" + "\n".join(lineas))
        aceptar, cancelar = st.columns(2)
        _cancelar(cancelar, p)
        if aceptar.button("Guardar de todos modos", type="primary", key=f"{p}_confirmar"):
            _aplicar(guardado, nuevo)
        return
    aceptar, cancelar = st.columns(2)
    _cancelar(cancelar, p)
    if not aceptar.button(boton, type="primary", key=f"{p}_aceptar"):
        return
    try:
        with st.spinner("Acomodando el resto del día..."):
            nuevo = calcular()
    except MovimientoRechazado as rechazo:
        st.error(str(rechazo))
        return
    except comun.ERRORES as fallo:
        st.error(vista.mensaje_de_error(fallo))
        return
    if cambios.recien_fuera(guardado, nuevo):
        estado.propuesta_de_plan = (intento, nuevo)
        st.rerun()
    _aplicar(guardado, nuevo)


def _contenido(guardado: PlanGuardado, accion: str, id_: str, n: int) -> None:
    dia = guardado.dia
    conf = dia.configuracion
    tarea = next(t for t in dia.tareas if t.id == id_)
    p = f"plan_dialogo_{n}"
    nombre = f"«{tarea.nombre}»"
    hechas = _hechas(dia.fecha)
    if accion == MOVER:
        actual = next(a.inicio for a in guardado.plan.asignaciones if a.id_tarea == id_)
        desde = cambios.primera_franja_editable(dia)
        horas = list(range(desde, conf.num_franjas - tarea.duracion + 1))
        if not horas:
            st.info(f"Hoy ya no queda ninguna hora en la que quepa {nombre}.")
            return
        inicio = st.selectbox(
            "Nueva hora de inicio", horas, horas.index(actual) if actual in horas else 0,
            format_func=lambda f: f"{franja_a_hora(f, conf.inicio_dia):%H:%M}", key=f"{p}_hora",
        )
        if aviso_fuera_de_ventana(tarea, inicio, conf):
            st.warning(f"A esa hora, {nombre} queda fuera de su horario permitido. Se puede mover igual.")
        st.caption("La tarea queda fijada 📌 y el resto del día se acomoda alrededor.")
        _botones(p, guardado, MOVER, lambda: cambios.mover(guardado, id_, inicio, hechas), (n, inicio))
    elif accion == QUITAR:
        st.write(f"{nombre} sale de este plan. Sigue en tu día y la puedes devolver cuando quieras.")
        _botones(p, guardado, "Quitar", lambda: cambios.quitar(guardado, id_, hechas), (n,))
    elif accion == SOLTAR:
        st.write(f"{nombre} deja de estar fijada: el planificador podrá cambiarle la hora.")
        _botones(p, guardado, SOLTAR, lambda: cambios.soltar(guardado, id_, hechas), (n,))
    else:
        st.write(f"{nombre} vuelve a estar entre las tareas que se pueden programar.")
        _botones(p, guardado, "Devolver", lambda: cambios.devolver(guardado, id_, hechas), (n,))


def _mostrar_dialogo(guardado: PlanGuardado) -> None:
    abierta, accion, id_, n = estado.get("dialogo") or (None, None, None, 0)
    if abierta != SECCION:
        return
    if not any(t.id == id_ for t in guardado.dia.tareas):
        comun.cerrar_dialogo()
        return
    titulo = {MOVER: "Mover tarea"}.get(accion, accion)
    comun.dialogo(titulo, lambda: _contenido(guardado, accion, id_, n))


def tareas_del_plan(resultado: dict[str, Any] | None, guardado: PlanGuardado | None) -> None:
    """Las tareas del plan guardado, cada una con su «⋯»."""
    if resultado is not None or guardado is None or estado.origen != comun.MI_DIA:
        return
    with st.container(border=True):
        st.subheader("Editar el plan")
        if desactualizado(guardado):
            st.caption("Para mover o quitar tareas, primero vuelve a planificar.")
            return
        if not _editable(resultado, guardado):
            st.caption("Este día ya terminó: su plan no se puede editar.")
            return
        visible, plan = rutina.separar_pausas(guardado.dia, guardado.plan)
        if not plan.asignaciones:
            st.write("No hay tareas en el plan.")
        conf = guardado.dia.configuracion
        desde = cambios.primera_franja_editable(guardado.dia)
        nombres = {t.id: t.nombre for t in visible.tareas}
        hechas = _hechas(guardado.fecha)
        for a in plan.asignaciones:
            horario, nombre, menu = st.columns([2, 9, 1], vertical_alignment="center")
            inicio, fin = (franja_a_hora(f, conf.inicio_dia) for f in (a.inicio, a.fin))
            horario.write(f"{inicio:%H:%M}-{fin:%H:%M}")
            fijada = a.id_tarea in guardado.fijadas
            marca = " 📌" if fijada else ""
            if id_original(a.id_tarea) in hechas:
                nombre.markdown(f"**{nombres[a.id_tarea]}** · hecha")
                continue
            if a.inicio < desde:
                nombre.markdown(f"**{nombres[a.id_tarea]}**{marca} · ya empezó")
                continue
            nombre.markdown(f"**{nombres[a.id_tarea]}**{marca}")
            acciones = [MOVER, QUITAR, *([SOLTAR] if fijada else [])]
            comun.menu_de_fila(menu, SECCION, a.id_tarea, acciones)
    _mostrar_dialogo(guardado)


def quitadas(resultado: dict[str, Any] | None, guardado: PlanGuardado | None) -> None:
    """Los botones para devolver lo que se quitó de este plan."""
    if not _editable(resultado, guardado) or guardado is None:
        return
    nombres = {t.id: t.nombre for t in guardado.dia.tareas}
    for i in guardado.quitadas:
        st.button(
            f"Devolver «{nombres[i]}» al plan", key=f"devolver_{i}",
            on_click=comun.abrir_dialogo, args=(SECCION, DEVOLVER, i),
        )
