"""Pestañas de lo que se guarda: plantillas, recurrentes, horario e historial.

Solo widgets y estado, como `app.py`. Guardar y validar le toca a
`planificador.almacen`; las tablas se arman en `planificador.presentacion`.
"""

import sqlite3
from collections.abc import Callable
from datetime import date, time, timedelta
from typing import Any

import streamlit as st

from planificador import presentacion as vista
from planificador.almacen import Almacen, Clase, Plantilla, Recurrente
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


def _elegir(tipo: type, seccion: str, singular: str) -> tuple[list, Any]:
    """Los elementos guardados y el que se está editando (None: uno nuevo)."""
    elementos = Almacen().listar(tipo)
    por_id = {e.id: e for e in elementos}
    elegido = st.selectbox(
        "Qué quieres hacer",
        [None, *por_id],
        format_func=lambda i: f"Crear {singular}" if i is None else f"Editar: {por_id[i].nombre}",
        key=f"elegir_{seccion}_{_version()}",
    )
    return elementos, por_id.get(elegido)


def _prefijo(seccion: str, actual: Any) -> str:
    return f"{seccion}_{actual.id if actual else 'nuevo'}_{_version()}"


def _boton_borrar(tipo: type, seccion: str, actual: Any) -> None:
    with st.popover(f"Borrar «{actual.nombre}»"):
        st.write("Se borra de forma definitiva.")
        st.button(
            "Sí, borrar",
            key=f"borrar_{seccion}",
            on_click=_intentar,
            args=(seccion, lambda: Almacen().borrar(tipo, actual.id)),
        )


def _campos_de_tarea(p: str, actual: Plantilla | None) -> None:
    st.text_input("Nombre", actual.nombre if actual else "", key=f"{p}_nombre")
    a, b, c = st.columns(3)
    a.number_input(
        "Duración (horas)",
        0.5,
        24.0,
        actual.duracion * HORAS_POR_FRANJA if actual else 1.0,
        0.5,
        key=f"{p}_horas",
        help="Con el tope, una tarea de más de 3 h no se puede programar.",
    )
    b.slider("Prioridad", 1, 5, actual.prioridad if actual else 3, key=f"{p}_prioridad")
    c.selectbox(
        "Energía que requiere",
        NIVELES,
        NIVELES.index(actual.energia) if actual else 1,
        key=f"{p}_energia",
    )
    st.text_input("Categoría", actual.categoria if actual else "general", key=f"{p}_categoria")


def _leer_tarea(p: str, actual: Plantilla | None) -> dict[str, Any]:
    return {
        "id": actual.id if actual else None,
        "nombre": estado[f"{p}_nombre"],
        "duracion": round(estado[f"{p}_horas"] / HORAS_POR_FRANJA),
        "prioridad": estado[f"{p}_prioridad"],
        "energia": estado[f"{p}_energia"],
        "categoria": estado[f"{p}_categoria"].strip() or "general",
    }


# --- Plantillas --------------------------------------------------------------


def _al_guardar_plantilla(p: str, actual: Plantilla | None) -> None:
    _intentar("plantillas", lambda: Almacen().guardar(Plantilla(**_leer_tarea(p, actual))))


def _al_usar_plantilla(plantilla: Plantilla) -> None:
    def accion() -> None:
        nuevos = vista.agregar_tarea(
            estado.datos,
            plantilla.nombre,
            plantilla.duracion * HORAS_POR_FRANJA,
            prioridad=plantilla.prioridad,
            energia=plantilla.energia,
            categoria=plantilla.categoria,
        )
        cambiar_dia(nuevos)
        estado.version += 1

    _intentar("plantillas", accion)


def seccion_plantillas() -> None:
    st.write("Tareas que repites sin un día fijo. Se agregan con un clic al día abierto.")
    elementos, actual = _elegir(Plantilla, "plantillas", "una plantilla")
    p = _prefijo("plantillas", actual)
    with st.form(f"form_{p}"):
        _campos_de_tarea(p, actual)
        st.form_submit_button("Guardar plantilla", on_click=_al_guardar_plantilla, args=(p, actual))
    _mostrar_error("plantillas")
    if actual:
        a, b = st.columns(2)
        a.button(
            "Agregar al día abierto",
            key="usar_plantilla",
            on_click=_al_usar_plantilla,
            args=(actual,),
        )
        with b:
            _boton_borrar(Plantilla, "plantillas", actual)
    if elementos:
        st.dataframe(vista.tabla_de_plantillas(elementos), hide_index=True)
    else:
        st.info("Todavía no hay plantillas.")


# --- Recurrentes -------------------------------------------------------------


def _al_guardar_recurrente(p: str, actual: Recurrente | None) -> None:
    def accion() -> None:
        ventana = estado[f"{p}_con_ventana"]
        plazo = estado[f"{p}_con_plazo"]
        Almacen().guardar(
            Recurrente(
                **_leer_tarea(p, actual),
                dias_semana=estado[f"{p}_dias"],
                desde=estado[f"{p}_desde"] if ventana else None,
                hasta=estado[f"{p}_hasta"] if ventana else None,
                hora_plazo=estado[f"{p}_hora_plazo"] if plazo else None,
                plazo_duro=estado[f"{p}_duro"],
                obligatoria=estado[f"{p}_obligatoria"],
                activa=estado[f"{p}_activa"],
            )
        )

    _intentar("recurrentes", accion)


def seccion_recurrentes() -> None:
    st.write("Tareas que aparecen solas en «Mi día», los días de la semana que elijas.")
    elementos, actual = _elegir(Recurrente, "recurrentes", "una recurrente")
    p = _prefijo("recurrentes", actual)
    with st.form(f"form_{p}"):
        _campos_de_tarea(p, actual)
        st.multiselect(
            "Días de la semana",
            range(7),
            sorted(actual.dias_semana) if actual else [],
            format_func=lambda d: vista.DIAS_SEMANA[d],
            key=f"{p}_dias",
            placeholder="Elige uno o más días",
        )
        a, b, c = st.columns(3)
        a.checkbox(
            "Solo en un horario", bool(actual and actual.desde), key=f"{p}_con_ventana"
        )
        b.time_input(
            "Desde", (actual and actual.desde) or time(8), step=MEDIA_HORA, key=f"{p}_desde"
        )
        c.time_input(
            "Hasta", (actual and actual.hasta) or time(22), step=MEDIA_HORA, key=f"{p}_hasta"
        )
        a, b, c = st.columns(3)
        a.checkbox("Tiene plazo", bool(actual and actual.hora_plazo), key=f"{p}_con_plazo")
        b.time_input(
            "Vence ese día a las",
            (actual and actual.hora_plazo) or time(22),
            step=MEDIA_HORA,
            key=f"{p}_hora_plazo",
        )
        c.checkbox(
            "El plazo es obligatorio (duro)", bool(actual and actual.plazo_duro), key=f"{p}_duro"
        )
        a, b = st.columns(2)
        a.checkbox(
            "La tarea es obligatoria", bool(actual and actual.obligatoria), key=f"{p}_obligatoria"
        )
        b.checkbox(
            "Activa",
            actual.activa if actual else True,
            key=f"{p}_activa",
            help="Desactívala para que deje de aparecer sin borrarla.",
        )
        st.form_submit_button(
            "Guardar recurrente", on_click=_al_guardar_recurrente, args=(p, actual)
        )
    _mostrar_error("recurrentes")
    if actual:
        _boton_borrar(Recurrente, "recurrentes", actual)
    if elementos:
        st.dataframe(vista.tabla_de_recurrentes(elementos), hide_index=True)
    else:
        st.info("Todavía no hay tareas recurrentes.")


# --- Horario -----------------------------------------------------------------


def _al_guardar_clase(p: str, actual: Clase | None) -> None:
    def accion() -> None:
        Almacen().guardar(
            Clase(
                id=actual.id if actual else None,
                nombre=estado[f"{p}_nombre"],
                dia_semana=estado[f"{p}_dia"],
                inicio=estado[f"{p}_inicio"],
                fin=estado[f"{p}_fin"],
                vigente_desde=estado[f"{p}_vigente_desde"],
                vigente_hasta=estado[f"{p}_vigente_hasta"],
            )
        )

    _intentar("horario", accion)


def seccion_horario() -> None:
    st.write("Tus clases de cada semana. Aparecen en «Mi día» mientras estén vigentes.")
    elementos, actual = _elegir(Clase, "horario", "una clase")
    p = _prefijo("horario", actual)
    hoy = date.today()
    with st.form(f"form_{p}"):
        st.text_input("Nombre", actual.nombre if actual else "", key=f"{p}_nombre")
        st.selectbox(
            "Día de la semana",
            range(7),
            actual.dia_semana if actual else 0,
            format_func=lambda d: vista.DIAS_SEMANA[d],
            key=f"{p}_dia",
        )
        a, b = st.columns(2)
        a.time_input(
            "Inicio", actual.inicio if actual else time(8), step=MEDIA_HORA, key=f"{p}_inicio"
        )
        b.time_input("Fin", actual.fin if actual else time(10), step=MEDIA_HORA, key=f"{p}_fin")
        a, b = st.columns(2)
        a.date_input(
            "Vigente desde",
            actual.vigente_desde if actual else hoy,
            format="DD/MM/YYYY",
            key=f"{p}_vigente_desde",
        )
        b.date_input(
            "Vigente hasta",
            actual.vigente_hasta if actual else hoy + timedelta(weeks=16),
            format="DD/MM/YYYY",
            key=f"{p}_vigente_hasta",
        )
        st.form_submit_button("Guardar clase", on_click=_al_guardar_clase, args=(p, actual))
    _mostrar_error("horario")
    if actual:
        _boton_borrar(Clase, "horario", actual)
    if elementos:
        st.dataframe(vista.tabla_de_clases(elementos), hide_index=True)
    else:
        st.info("Todavía no hay clases en el horario.")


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
    "Plantillas": seccion_plantillas,
    "Recurrentes": seccion_recurrentes,
    "Horario": seccion_horario,
    "Historial": seccion_historial,
}


def mostrar(nombre: str) -> None:
    """Dibuja una pestaña. Si la base falla, lo dice ahí y el resto de la app sigue."""
    try:
        SECCIONES[nombre]()
    except ERRORES as fallo:
        st.error(f"No se pudieron leer tus datos guardados: {vista.mensaje_de_error(fallo)}")
