"""Pestañas de lo que se guarda: tareas frecuentes, eventos fijos e historial.

Solo widgets y estado, como `app.py`. Guardar y validar le toca a
`planificador.almacen`; las tablas se arman en `planificador.presentacion`.
"""

import sqlite3
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from typing import Any

import streamlit as st

from planificador import presentacion as vista
from planificador.almacen import Almacen, EventoSemanal, TareaFrecuente
from planificador.tiempo import MINUTOS_POR_FRANJA

# Todo lo que puede fallar al leer o escribir la base. `ValueError` incluye la
# validación de pydantic.
ERRORES = (sqlite3.Error, OSError, ValueError)
MEDIA_HORA = timedelta(minutes=30)
HORAS_POR_FRANJA = MINUTOS_POR_FRANJA / 60
NIVELES = ["baja", "media", "alta"]

MI_DIA = "Mi día"

estado = st.session_state


def cambiar_dia(nuevos: dict[str, Any]) -> None:
    """Aplica una edición del usuario al día abierto. En «Mi día», además la guarda."""
    if estado.origen == MI_DIA:
        fecha = date.fromisoformat(estado.datos["fecha"])
        Almacen().registrar_cambios(fecha, estado.datos, nuevos)
    estado.datos = nuevos


def _version() -> int:
    return estado.get("version_datos", 0)


def _intentar(seccion: str, accion: Callable[[], Any]) -> None:
    """Ejecuta un cambio; si falla, el mensaje se muestra en su pestaña."""
    try:
        accion()
    except ERRORES as fallo:
        estado[f"error_{seccion}"] = vista.mensaje_de_error(fallo)
    else:
        estado.pop(f"error_{seccion}", None)
        estado.version_datos = _version() + 1  # formularios en blanco


def _mostrar_error(seccion: str) -> None:
    if f"error_{seccion}" in estado:
        st.error(estado[f"error_{seccion}"])


# --- Filas con menú y diálogos -----------------------------------------------
#
# Qué diálogo está abierto se guarda en la sesión como (sección, acción, id, n).
# `n` cambia en cada apertura, así los campos no arrastran lo de la vez anterior.

ACCIONES = ["Editar", "Eliminar"]
TIPOS_DE_EVENTO = {
    "ocupado": "Ocupado (clase, trabajo, cita)",
    "pausa": "Pausa (almuerzo, descanso)",
}


def abrir_dialogo(seccion: str, accion: str, id_: Any = None) -> None:
    estado.aperturas = estado.get("aperturas", 0) + 1
    estado.dialogo = (seccion, accion, id_, estado.aperturas)


def cerrar_dialogo() -> None:
    estado.pop("dialogo", None)


def _al_elegir_accion(clave: str, seccion: str, id_: Any) -> None:
    abrir_dialogo(seccion, estado[clave], id_)


def menu_de_fila(
    contenedor: Any, seccion: str, id_: Any, acciones: list[str] = ACCIONES
) -> None:
    """El botón «⋯» de una fila."""
    clave = f"menu_{seccion}_{id_}"
    contenedor.menu_button(
        "⋯",
        acciones,
        key=clave,
        type="tertiary",
        on_click=_al_elegir_accion,
        args=(clave, seccion, id_),
    )


def aplicar_y_cerrar(accion: Callable[[], Any]) -> None:
    """Hace el cambio y cierra el diálogo. Si falla, lo dice y el diálogo sigue abierto."""
    try:
        accion()
    except ERRORES as fallo:
        st.error(vista.mensaje_de_error(fallo))
    else:
        cerrar_dialogo()
        st.rerun()


def dialogo(titulo: str, contenido: Callable[[], None]) -> None:
    st.dialog(titulo, on_dismiss=cerrar_dialogo)(contenido)()


# --- Eventos fijos -----------------------------------------------------------


def formulario_de_evento(
    actual: EventoSemanal | None, n: int, despues: Callable[[], Any] = lambda: None
) -> None:
    """Crea o edita un evento fijo. `despues` se ejecuta solo si se llegó a guardar."""
    p = f"evento_guardado_{n}"
    hoy = date.today()
    nombre = st.text_input(
        "Nombre",
        actual.nombre if actual else "",
        key=f"{p}_nombre",
        placeholder="Clase, trabajo, almuerzo, cita…",
    )
    dias = st.multiselect(
        "Días de la semana",
        range(7),
        sorted(actual.dias_semana) if actual else [],
        format_func=lambda d: vista.DIAS_SEMANA[d],
        key=f"{p}_dias",
        placeholder="Elige uno o más días",
    )
    a, b = st.columns(2)
    inicio = a.time_input(
        "Inicio", actual.inicio if actual else time(8), step=MEDIA_HORA, key=f"{p}_inicio"
    )
    fin = b.time_input("Fin", actual.fin if actual else time(10), step=MEDIA_HORA, key=f"{p}_fin")
    opciones = list(TIPOS_DE_EVENTO)
    tipo = st.selectbox(
        "Tipo",
        opciones,
        opciones.index(actual.tipo) if actual else None,
        format_func=TIPOS_DE_EVENTO.get,
        key=f"{p}_tipo",
        placeholder="Elige un tipo",
        help="Una pausa corta el tope de 3 h de trabajo seguido. Un evento ocupado, no.",
    )
    desde = hasta = None
    a, b = st.columns(2)
    if a.checkbox(
        "Empieza en una fecha", bool(actual and actual.vigente_desde), key=f"{p}_con_desde"
    ):
        desde = a.date_input(
            "Vigente desde",
            (actual and actual.vigente_desde) or hoy,
            format="DD/MM/YYYY",
            key=f"{p}_desde",
        )
    if b.checkbox(
        "Termina en una fecha", bool(actual and actual.vigente_hasta), key=f"{p}_con_hasta"
    ):
        hasta = b.date_input(
            "Vigente hasta",
            (actual and actual.vigente_hasta) or hoy + timedelta(weeks=16),
            format="DD/MM/YYYY",
            key=f"{p}_hasta",
        )
    guardar, cancelar, _ = st.columns([1, 1, 2])
    if cancelar.button("Cancelar", key=f"{p}_cancelar"):
        cerrar_dialogo()
        st.rerun()
    if guardar.button("Guardar", type="primary", key=f"{p}_guardar"):
        def accion() -> None:
            _guardar_evento(actual, nombre, dias, inicio, fin, tipo, desde, hasta)
            despues()

        aplicar_y_cerrar(accion)


def _guardar_evento(
    actual: EventoSemanal | None,
    nombre: str,
    dias: list[int],
    inicio: time,
    fin: time,
    tipo: str | None,
    desde: date | None,
    hasta: date | None,
) -> None:
    if not nombre.strip():
        raise ValueError("ponle un nombre al evento")
    if not dias:
        raise ValueError("elige al menos un día de la semana")
    if tipo is None:
        raise ValueError("elige el tipo de evento")
    Almacen().guardar(
        EventoSemanal(
            id=actual.id if actual else None,
            nombre=nombre,
            dias_semana=dias,
            inicio=inicio,
            fin=fin,
            tipo=tipo,
            vigente_desde=desde,
            vigente_hasta=hasta,
        )
    )


def _eliminar_evento(evento: EventoSemanal) -> None:
    st.write(vista.efecto_de_eliminar(evento))
    eliminar, cancelar, _ = st.columns([1, 1, 2])
    if cancelar.button("Cancelar", key="eliminar_evento_cancelar"):
        cerrar_dialogo()
        st.rerun()
    if eliminar.button("Eliminar", type="primary", key="eliminar_evento_confirmar"):
        aplicar_y_cerrar(lambda: Almacen().borrar(EventoSemanal, evento.id))


def _mostrar_dialogo_de_eventos(por_id: dict[int | None, EventoSemanal]) -> None:
    seccion, accion, id_, n = estado.get("dialogo") or (None, None, None, 0)
    if seccion != "eventos":
        return
    if accion == "Nuevo":
        dialogo("Nuevo evento", lambda: formulario_de_evento(None, n))
        return
    evento = por_id.get(id_)
    if evento is None:  # se eliminó mientras tanto
        cerrar_dialogo()
    elif accion == "Editar":
        dialogo("Editar evento", lambda: formulario_de_evento(evento, n))
    elif accion == "Eliminar":
        dialogo("Eliminar evento", lambda: _eliminar_evento(evento))


def seccion_eventos_fijos() -> None:
    eventos = sorted(
        Almacen().listar(EventoSemanal), key=lambda e: (min(e.dias_semana), e.inicio, e.id or 0)
    )
    st.write("Lo que ocupa la misma hora cada semana. Aparece solo en «Mi día».")
    st.button(
        "Nuevo evento", key="nuevo_evento", on_click=abrir_dialogo, args=("eventos", "Nuevo")
    )
    if not eventos:
        st.info("Todavía no hay eventos fijos.")
    for evento in eventos:
        with st.container(border=True):
            nombre, cuando, vigencia, menu = st.columns(
                [4, 3, 4, 1], vertical_alignment="center"
            )
            nombre.markdown(f"**{evento.nombre}**" + (" · pausa" if evento.tipo == "pausa" else ""))
            dias = vista.dias_en_palabras(evento.dias_semana)
            cuando.write(f"{dias[0].upper()}{dias[1:]}, {evento.inicio:%H:%M}-{evento.fin:%H:%M}")
            vigencia.write(vista.texto_de_vigencia(evento))
            menu_de_fila(menu, "eventos", evento.id)
    _mostrar_dialogo_de_eventos({e.id: e for e in eventos})


# --- Tareas frecuentes -------------------------------------------------------

HORARIOS = {
    "flexible": "Flexible: el planificador elige la hora",
    "fijo": "Fijo: siempre a la misma hora",
    "opcional": "Opcional: la agregas tú cuando quieras",
}
REPETIR = ["Nunca", "Días de la semana"]


def formulario_de_tarea(
    actual: TareaFrecuente | None, n: int, despues: Callable[[], Any] = lambda: None
) -> None:
    """Crea o edita una tarea frecuente. `despues` se ejecuta solo si se llegó a guardar."""
    p = f"frecuente_{n}"
    nombre = st.text_input("Nombre", actual.nombre if actual else "", key=f"{p}_nombre")
    a, b, c = st.columns(3)
    horas = a.number_input(
        "Duración (horas)",
        0.5,
        24.0,
        actual.duracion * HORAS_POR_FRANJA if actual else 1.0,
        0.5,
        key=f"{p}_horas",
        help="Con el tope, una tarea de más de 3 h no se puede programar.",
    )
    prioridad = b.slider("Prioridad", 1, 5, actual.prioridad if actual else 3, key=f"{p}_prioridad")
    energia = c.selectbox(
        "Energía que requiere",
        NIVELES,
        NIVELES.index(actual.energia) if actual else 1,
        key=f"{p}_energia",
    )
    categoria = st.text_input(
        "Categoría", actual.categoria if actual else "general", key=f"{p}_categoria"
    )

    repetir = st.radio(
        "Repetir",
        REPETIR,
        1 if actual and actual.dias_semana else 0,
        horizontal=True,
        key=f"{p}_repetir",
    )
    dias: list[int] = []
    if repetir == REPETIR[1]:
        dias = st.multiselect(
            "Días de la semana",
            range(7),
            sorted(actual.dias_semana) if actual else [],
            format_func=lambda d: vista.DIAS_SEMANA[d],
            key=f"{p}_dias",
            placeholder="Elige uno o más días",
        )

    opciones = list(HORARIOS)
    horario = st.selectbox(
        "Horario",
        opciones,
        opciones.index(actual.horario) if actual else 0,
        format_func=HORARIOS.get,
        key=f"{p}_horario",
    )
    hora = desde = hasta = hora_plazo = None
    plazo_duro = obligatoria = False
    if horario == "fijo":
        hora = st.time_input(
            "A las", (actual and actual.hora) or time(18), step=MEDIA_HORA, key=f"{p}_hora"
        )
    else:
        if st.checkbox("Solo en un horario", bool(actual and actual.desde), key=f"{p}_con_ventana"):
            a, b = st.columns(2)
            desde = a.time_input(
                "Desde", (actual and actual.desde) or time(8), step=MEDIA_HORA, key=f"{p}_desde"
            )
            hasta = b.time_input(
                "Hasta", (actual and actual.hasta) or time(22), step=MEDIA_HORA, key=f"{p}_hasta"
            )
        if st.checkbox("Tiene plazo", bool(actual and actual.hora_plazo), key=f"{p}_con_plazo"):
            hora_plazo = st.time_input(
                "Vence ese día a las",
                (actual and actual.hora_plazo) or time(22),
                step=MEDIA_HORA,
                key=f"{p}_hora_plazo",
            )
            plazo_duro = st.checkbox(
                "El plazo es obligatorio (duro)", bool(actual and actual.plazo_duro), key=f"{p}_duro"
            )
        if horario == "flexible":
            obligatoria = st.checkbox(
                "La tarea es obligatoria",
                bool(actual and actual.obligatoria),
                key=f"{p}_obligatoria",
            )
    activa = True
    if actual:
        activa = st.checkbox(
            "Activa",
            actual.activa,
            key=f"{p}_activa",
            help="Desactívala para que deje de aparecer sin eliminarla.",
        )

    def guardar_tarea() -> None:
        if not nombre.strip():
            raise ValueError("ponle un nombre a la tarea")
        if repetir == REPETIR[1] and not dias:
            raise ValueError("elige al menos un día de la semana")
        Almacen().guardar(
            TareaFrecuente(
                id=actual.id if actual else None,
                nombre=nombre,
                duracion=round(horas / HORAS_POR_FRANJA),
                prioridad=prioridad,
                energia=energia,
                categoria=categoria.strip() or "general",
                dias_semana=dias,
                horario=horario,
                hora=hora,
                desde=desde,
                hasta=hasta,
                hora_plazo=hora_plazo,
                plazo_duro=plazo_duro,
                obligatoria=obligatoria,
                activa=activa,
            )
        )
        despues()

    guardar, cancelar, _ = st.columns([1, 1, 2])
    if cancelar.button("Cancelar", key=f"{p}_cancelar"):
        cerrar_dialogo()
        st.rerun()
    if guardar.button("Guardar", type="primary", key=f"{p}_guardar"):
        aplicar_y_cerrar(guardar_tarea)


def _eliminar_tarea(tarea: TareaFrecuente) -> None:
    st.write(vista.efecto_de_eliminar_tarea(tarea))
    eliminar, cancelar, _ = st.columns([1, 1, 2])
    if cancelar.button("Cancelar", key="eliminar_tarea_cancelar"):
        cerrar_dialogo()
        st.rerun()
    if eliminar.button("Eliminar", type="primary", key="eliminar_tarea_confirmar"):
        aplicar_y_cerrar(lambda: Almacen().borrar(TareaFrecuente, tarea.id))


def _mostrar_dialogo_de_tareas(por_id: dict[int | None, TareaFrecuente]) -> None:
    seccion, accion, id_, n = estado.get("dialogo") or (None, None, None, 0)
    if seccion != "tareas":
        return
    if accion == "Nuevo":
        dialogo("Nueva tarea", lambda: formulario_de_tarea(None, n))
        return
    tarea = por_id.get(id_)
    if tarea is None:  # se eliminó mientras tanto
        cerrar_dialogo()
    elif accion == "Editar":
        dialogo("Editar tarea", lambda: formulario_de_tarea(tarea, n))
    elif accion == "Eliminar":
        dialogo("Eliminar tarea", lambda: _eliminar_tarea(tarea))


def _al_agregar_al_dia(tarea: TareaFrecuente) -> None:
    def accion() -> None:
        plazo = ventana = None
        if tarea.hora_plazo:
            fecha = date.fromisoformat(estado.datos["fecha"])
            plazo = datetime.combine(fecha, tarea.hora_plazo)
        if tarea.hora:
            fin = datetime.combine(date.min, tarea.hora) + tarea.duracion * MEDIA_HORA
            ventana = (tarea.hora, fin.time())
        elif tarea.desde and tarea.hasta:
            ventana = (tarea.desde, tarea.hasta)
        nuevos = vista.agregar_tarea(
            estado.datos,
            tarea.nombre,
            tarea.duracion * HORAS_POR_FRANJA,
            prioridad=tarea.prioridad,
            energia=tarea.energia,
            categoria=tarea.categoria,
            plazo=plazo,
            plazo_duro=tarea.plazo_duro,
            obligatoria=tarea.obligatoria or tarea.horario == "fijo",
            ventana=ventana,
        )
        cambiar_dia(nuevos)
        estado.version += 1

    _intentar("tareas", accion)


def seccion_tareas_frecuentes() -> None:
    tareas = Almacen().listar(TareaFrecuente)
    st.write("Tareas que haces a menudo. Las que se repiten aparecen solas en «Mi día».")
    st.button("Nueva tarea", key="nueva_tarea", on_click=abrir_dialogo, args=("tareas", "Nuevo"))
    _mostrar_error("tareas")
    if not tareas:
        st.info("Todavía no hay tareas frecuentes.")
    for tarea in tareas:
        with st.container(border=True):
            nombre, resumen, agregar, menu = st.columns([3, 6, 2, 1], vertical_alignment="center")
            nombre.markdown(f"**{tarea.nombre}**")
            resumen.write(vista.resumen_de_tarea(tarea))
            if tarea.activa and (not tarea.dias_semana or tarea.horario == "opcional"):
                agregar.button(
                    "Agregar al día",
                    key=f"agregar_frecuente_{tarea.id}",
                    on_click=_al_agregar_al_dia,
                    args=(tarea,),
                )
            menu_de_fila(menu, "tareas", tarea.id)
    _mostrar_dialogo_de_tareas({t.id: t for t in tareas})


# --- Historial ---------------------------------------------------------------


def seccion_historial() -> None:
    st.write("Las tareas que marcaste como hechas, con lo que tardaron de verdad.")
    hechas = Almacen().hechas()
    _mostrar_error("historial")
    if not hechas:
        st.info("Todavía no hay tareas hechas.")
        return
    st.dataframe(vista.tabla_de_hechas(hechas), hide_index=True)
    columna, boton = st.columns([3, 1], vertical_alignment="bottom")
    elegida = columna.selectbox(
        "Registro a deshacer",
        range(len(hechas)),
        format_func=lambda i: f"{hechas[i].fecha:%d/%m/%Y} · {hechas[i].nombre}",
        index=None,
        placeholder="Elige un registro",
        key=f"elegir_historial_{_version()}",
    )
    if elegida is not None:
        hecha = hechas[elegida]
        boton.button(
            "Deshacer",
            key="deshacer_hecha",
            on_click=_intentar,
            args=("historial", lambda: Almacen().deshacer_hecha(hecha.fecha, hecha.id_tarea)),
        )


SECCIONES: dict[str, Callable[[], None]] = {
    "Tareas frecuentes": seccion_tareas_frecuentes,
    "Eventos fijos": seccion_eventos_fijos,
    "Historial": seccion_historial,
}


def mostrar(nombre: str) -> None:
    """Dibuja una pestaña. Si la base falla, lo dice ahí y el resto de la app sigue."""
    try:
        SECCIONES[nombre]()
    except ERRORES as fallo:
        st.error(f"No se pudieron leer tus datos guardados: {vista.mensaje_de_error(fallo)}")
