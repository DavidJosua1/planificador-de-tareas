"""La pestaña «Día»: las tareas y los eventos del día abierto, con sus diálogos.

Solo widgets y estado, como `app.py`. Armar y validar los cambios le toca a
`planificador.presentacion`, y guardarlos, a `planificador.almacen`.

En «Mi día», lo que viene de una tarea frecuente o de un evento fijo se puede
editar o eliminar solo ese día o en todos.
"""

from datetime import date, datetime, time
from typing import Any

import streamlit as st

import interfaz_datos as comun
import interfaz_hechas
from planificador import presentacion as vista
from planificador import rutina
from planificador.almacen import Almacen, TareaFrecuente
from planificador.modelos import Dia

TAREAS = "dia_tareas"
EVENTOS = "dia_eventos"
SUGERENCIAS = "dia_sugerencias"
MAX_SUGERENCIAS = 5
HORARIOS = ["Que el planificador elija la hora", "Elegir yo la hora"]
RESTAURAR = "Restaurar original"
SOLO = "Solo este día"
TODOS = "Todos los días"

estado = st.session_state


def _fecha() -> date:
    return date.fromisoformat(estado.datos["fecha"])


def _aplicar(nuevos: dict[str, Any]) -> None:
    comun.cambiar_dia(nuevos)
    estado.version += 1


def _original(id_: str) -> Any:
    """La tarea frecuente o el evento fijo del que sale esta fila, si todavía existe."""
    origen = rutina.origen_guardado(id_)
    if estado.origen != comun.MI_DIA or origen is None:
        return None
    tipo, numero = origen
    return next((e for e in Almacen().listar(tipo) if e.id == numero), None)


def _editados() -> set[str]:
    if estado.origen != comun.MI_DIA:
        return set()
    try:
        return set(Almacen().editados(_fecha()))
    except comun.ERRORES:
        return set()  # la barra lateral ya dice que la base no se pudo leer


def _botones(p: str, principal: str) -> bool:
    """«`principal`» y «Cancelar». Devuelve si se pulsó el principal."""
    aceptar, cancelar, _ = st.columns([1, 1, 2])
    if cancelar.button("Cancelar", key=f"{p}_cancelar"):
        comun.cerrar_dialogo()
        st.rerun()
    return aceptar.button(principal, type="primary", key=f"{p}_guardar")


# --- Formularios -------------------------------------------------------------


def _valores_nuevos(n: int) -> tuple[dict[str, Any], str]:
    """Con qué se llena «Agregar tarea», y el prefijo de sus campos.

    El prefijo cambia con la tarea frecuente elegida, así los campos se vuelven a llenar.
    """
    valores: dict[str, Any] = {
        "nombre": "", "horas": 1.0, "prioridad": 3, "energia": "media",
        "categoria": "general", "depende_de": [], "obligatoria": False,
        "plazo": None, "ventana": None, "hora": None,
    }
    p = f"dia_tarea_{n}"
    try:
        frecuentes = {t.id: t for t in Almacen().listar(TareaFrecuente) if t.activa}
    except comun.ERRORES:
        frecuentes = {}
    if not frecuentes or not st.checkbox("Partir de una tarea frecuente", key=f"{p}_partir"):
        return valores, p
    if len(frecuentes) == 1:
        (tarea,) = frecuentes.values()
        st.caption(f"Partiendo de «{tarea.nombre}».")
    else:
        elegida = st.selectbox(
            "Tarea frecuente",
            list(frecuentes),
            format_func=lambda i: frecuentes[i].nombre,
            key=f"{p}_frecuente",
        )
        tarea = frecuentes[elegida]
    valores |= {
        "nombre": tarea.nombre,
        "horas": tarea.duracion * comun.HORAS_POR_FRANJA,
        "prioridad": tarea.prioridad,
        "energia": tarea.energia,
        "categoria": tarea.categoria,
        "obligatoria": tarea.obligatoria or tarea.horario == "fijo",
    }
    if tarea.hora:
        fin = datetime.combine(date.min, tarea.hora) + tarea.duracion * comun.MEDIA_HORA
        valores["ventana"] = (tarea.hora, fin.time())
    elif tarea.desde and tarea.hasta:
        valores["ventana"] = (tarea.desde, tarea.hasta)
    if tarea.hora_plazo:
        valores["plazo"] = (datetime.combine(_fecha(), tarea.hora_plazo), tarea.plazo_duro)
    return valores, f"{p}_de_{tarea.id}"


def _campos_de_tarea(dia: Dia, p: str, valores: dict[str, Any], id_: str | None) -> dict[str, Any]:
    """Dibuja el formulario y devuelve lo que dice, con las claves de `valores`."""
    leido = dict(valores)
    leido["nombre"] = st.text_input("Nombre", valores["nombre"], key=f"{p}_nombre")
    a, b, c = st.columns(3)
    leido["horas"] = a.number_input(
        "Duración (horas)", 0.5, max(24.0, valores["horas"]), float(valores["horas"]), 0.5,
        key=f"{p}_horas",
        help="Con el tope, una tarea de más de 3 h no se puede programar.",
    )
    leido["prioridad"] = b.slider("Prioridad", 1, 5, valores["prioridad"], key=f"{p}_prioridad")
    leido["energia"] = c.selectbox(
        "Energía que requiere", comun.NIVELES, comun.NIVELES.index(valores["energia"]),
        key=f"{p}_energia",
    )
    leido["categoria"] = st.text_input(
        "Categoría", valores["categoria"], key=f"{p}_categoria",
        help='Las tareas "comida" o "descanso" cuentan como pausa.',
    )
    if valores["hora"] is not None:
        leido["hora"] = st.time_input(
            "A las", valores["hora"], step=comun.MEDIA_HORA, key=f"{p}_a_las"
        )
    else:
        leido["ventana"] = leido["plazo"] = None
        if st.checkbox("Solo en un horario", valores["ventana"] is not None, key=f"{p}_con_ventana"):
            desde, hasta = valores["ventana"] or (dia.configuracion.inicio_dia, time(22))
            a, b = st.columns(2)
            leido["ventana"] = (
                a.time_input("Desde", desde, step=comun.MEDIA_HORA, key=f"{p}_desde"),
                b.time_input("Hasta", hasta, step=comun.MEDIA_HORA, key=f"{p}_hasta"),
            )
        if st.checkbox("Tiene plazo", valores["plazo"] is not None, key=f"{p}_con_plazo"):
            momento, duro = valores["plazo"] or (datetime.combine(dia.fecha, time(22)), False)
            a, b = st.columns(2)
            leido["plazo"] = (
                datetime.combine(
                    a.date_input("Fecha del plazo", momento.date(), format="DD/MM/YYYY",
                                 key=f"{p}_fecha"),
                    b.time_input("Hora del plazo", momento.time(), step=comun.MEDIA_HORA,
                                 key=f"{p}_hora"),
                ),
                st.checkbox("El plazo es obligatorio (duro)", duro, key=f"{p}_duro"),
            )
        leido["obligatoria"] = st.checkbox(
            "La tarea es obligatoria", valores["obligatoria"], key=f"{p}_obligatoria"
        )
    otras = {
        t["id"]: t["nombre"]
        for t in estado.datos.get("tareas", [])
        if t["id"] != id_ and not rutina.es_pausa(t)
    }
    if otras:
        leido["depende_de"] = st.multiselect(
            "Depende de", list(otras), valores["depende_de"],
            format_func=otras.get, key=f"{p}_depende", placeholder="Elige una o más tareas",
        )
    return leido


def _nueva_tarea(dia: Dia, n: int) -> None:
    valores, p = _valores_nuevos(n)
    leido = _campos_de_tarea(dia, p, valores, None)

    def guardar() -> None:
        plazo, duro = leido["plazo"] or (None, False)
        _aplicar(vista.agregar_tarea(
            estado.datos, leido["nombre"], leido["horas"],
            prioridad=leido["prioridad"], energia=leido["energia"], categoria=leido["categoria"],
            plazo=plazo, plazo_duro=duro, obligatoria=leido["obligatoria"],
            depende_de=leido["depende_de"], ventana=leido["ventana"],
        ))

    if _botones(p, "Guardar"):
        comun.aplicar_y_cerrar(guardar)


def _editar_tarea(dia: Dia, id_: str, n: int) -> None:
    valores = vista.valores_de_tarea(estado.datos, id_)
    p = f"dia_tarea_{n}"
    leido = _campos_de_tarea(dia, p, valores, id_)
    cambios = {campo: v for campo, v in leido.items() if v != valores[campo]}

    def guardar() -> None:
        if cambios:
            _aplicar(vista.editar_tarea(estado.datos, id_, cambios))

    if _botones(p, "Guardar"):
        comun.aplicar_y_cerrar(guardar)


def _formulario_de_evento(dia: Dia, evento: dict[str, Any] | None, n: int) -> None:
    p = f"dia_evento_{n}"
    inicio_dia = dia.configuracion.inicio_dia
    inicio, fin = time(8), time(10)
    if evento:
        inicio = vista.franja_a_hora(evento["desde"], inicio_dia)
        fin = vista.franja_a_hora(evento["hasta"], inicio_dia)
    nombre = st.text_input(
        "Nombre", evento["nombre"] if evento else "", key=f"{p}_nombre",
        placeholder="Clase, trabajo, almuerzo, cita…",
    )
    a, b = st.columns(2)
    inicio = a.time_input("Inicio", inicio, step=comun.MEDIA_HORA, key=f"{p}_inicio")
    fin = b.time_input("Fin", fin, step=comun.MEDIA_HORA, key=f"{p}_fin")
    opciones = list(comun.TIPOS_DE_EVENTO)
    tipo = st.selectbox(
        "Tipo", opciones, opciones.index(evento["tipo"]) if evento else None,
        format_func=comun.TIPOS_DE_EVENTO.get, key=f"{p}_tipo", placeholder="Elige un tipo",
        help="Una pausa corta el tope de 3 h de trabajo seguido. Un evento ocupado, no.",
    )

    def guardar() -> None:
        _aplicar(vista.guardar_evento_del_dia(
            estado.datos, evento["id"] if evento else None, nombre, inicio, fin, tipo
        ))

    if _botones(p, "Guardar"):
        comun.aplicar_y_cerrar(guardar)


# --- Eliminar, restaurar y elegir el alcance ---------------------------------


def _quitar(seccion: str, id_: str) -> None:
    quitar = vista.quitar_tarea
    if seccion == EVENTOS and not any(t["id"] == id_ for t in estado.datos.get("tareas", [])):
        quitar = vista.quitar_evento
    _aplicar(quitar(estado.datos, id_))


def _preguntar_alcance(
    seccion: str, accion: str, id_: str, nombre: str, original: Any, editado: bool
) -> None:
    if accion == "Eliminar":
        st.write(f"**Solo este día:** «{nombre}» se quita del {_fecha():%d/%m/%Y} y nada más.")
        if isinstance(original, TareaFrecuente):
            st.write(f"**Todos los días:** {vista.efecto_de_eliminar_tarea(original)}")
        else:
            st.write(f"**Todos los días:** {vista.efecto_de_eliminar(original)}")
    else:
        st.write(f"**Solo este día:** cambia «{nombre}» el {_fecha():%d/%m/%Y} y nada más.")
        que = "la tarea frecuente" if isinstance(original, TareaFrecuente) else "el evento fijo"
        st.write(f"**Todos los días:** cambia {que} «{original.nombre}», en todas sus fechas.")
    if accion == "Eliminar":
        st.caption("Con «Todos los días» se eliminan también sus versiones editadas en otras fechas.")
    elif editado:
        st.caption("Con «Todos los días» se descarta lo que cambiaste solo para hoy.")
    solo, todos, cancelar = st.columns(3)
    p = f"alcance_{seccion}"
    if cancelar.button("Cancelar", key=f"{p}_cancelar"):
        comun.cerrar_dialogo()
        st.rerun()
    if solo.button(SOLO, type="primary", key=f"{p}_solo"):
        if accion == "Eliminar":
            comun.aplicar_y_cerrar(lambda: _quitar(seccion, id_))
        else:
            comun.abrir_dialogo(seccion, "Editar solo", id_)
            st.rerun()
    if todos.button(TODOS, key=f"{p}_todos"):
        if accion == "Eliminar":
            comun.aplicar_y_cerrar(
                lambda: Almacen().eliminar_en_todos_los_dias(type(original), original.id, id_)
            )
        else:
            comun.abrir_dialogo(seccion, "Editar todos", id_)
            st.rerun()


def _confirmar(texto: str, boton: str, accion: Any) -> None:
    st.write(texto)
    if _botones("dia_confirmar", boton):
        comun.aplicar_y_cerrar(accion)


def _mostrar_dialogo(dia: Dia, seccion: str, filas: dict[str, dict[str, Any]]) -> None:
    abierta, accion, id_, n = estado.get("dialogo") or (None, None, None, 0)
    if abierta != seccion:
        return
    de_tareas = seccion == TAREAS
    que = "tarea" if de_tareas else "evento"
    if accion == "Nuevo":
        if de_tareas:
            comun.dialogo("Agregar tarea", lambda: _nueva_tarea(dia, n))
        else:
            comun.dialogo("Agregar evento", lambda: _formulario_de_evento(dia, None, n))
        return
    fila = filas.get(id_)
    if fila is None:  # ya no está en el día
        comun.cerrar_dialogo()
        return
    try:
        original = _original(id_)
    except comun.ERRORES as fallo:
        st.error(vista.mensaje_de_error(fallo))
        return
    nombre = fila["nombre"]
    fecha = _fecha()
    if accion == RESTAURAR:
        comun.dialogo(
            RESTAURAR,
            lambda: _confirmar(
                f"«{nombre}» vuelve a estar como la tienes guardada. Se pierde lo que "
                "cambiaste solo para este día.",
                RESTAURAR,
                lambda: Almacen().restaurar_original(fecha, id_),
            ),
        )
    elif accion in ("Editar", "Eliminar") and original is not None:
        editado = id_ in _editados()
        comun.dialogo(
            f"{accion} {que}",
            lambda: _preguntar_alcance(seccion, accion, id_, nombre, original, editado),
        )
    elif accion == "Eliminar":
        comun.dialogo(
            f"Eliminar {que}",
            lambda: _confirmar(
                f"«{nombre}» se elimina de este día.", "Eliminar", lambda: _quitar(seccion, id_)
            ),
        )
    elif accion == "Editar todos" and original is not None:
        def despues() -> Any:
            return Almacen().restaurar_original(fecha, id_)

        if isinstance(original, TareaFrecuente):
            comun.dialogo(
                "Editar tarea frecuente", lambda: comun.formulario_de_tarea(original, n, despues)
            )
        else:
            comun.dialogo(
                "Editar evento fijo", lambda: comun.formulario_de_evento(original, n, despues)
            )
    elif de_tareas:
        comun.dialogo("Editar tarea", lambda: _editar_tarea(dia, id_, n))
    else:
        comun.dialogo("Editar evento", lambda: _formulario_de_evento(dia, fila, n))


# --- Sugerencias -------------------------------------------------------------


def _formulario_de_sugerencia(tarea: TareaFrecuente, n: int) -> None:
    p = f"dia_sugerencia_{n}"
    inicial = tarea.duracion * comun.HORAS_POR_FRANJA
    horas = st.number_input(
        "Duración (horas)", 0.5, max(24.0, inicial), inicial, 0.5, key=f"{p}_horas",
        help="Con el tope, una tarea de más de 3 h no se puede programar.",
    )
    horario = st.radio("Horario", HORARIOS, key=f"{p}_horario")
    hora = None
    if horario == HORARIOS[1]:
        hora = st.time_input(
            "A las", tarea.desde or time(18), step=comun.MEDIA_HORA, key=f"{p}_a_las"
        )
    if _botones(p, "Guardar"):
        comun.aplicar_y_cerrar(
            lambda: _aplicar(vista.agregar_sugerencia(estado.datos, tarea, horas, hora))
        )


def _resumen_de_sugerencia(tarea: TareaFrecuente) -> str:
    partes = [f"{tarea.duracion * comun.HORAS_POR_FRANJA:g} h", f"prioridad {tarea.prioridad}"]
    if tarea.desde and tarea.hasta:
        partes.append(f"entre {tarea.desde:%H:%M} y {tarea.hasta:%H:%M}")
    if tarea.hora_plazo:
        partes.append(f"vence a las {tarea.hora_plazo:%H:%M}")
    return " · ".join(partes)


def _alternar_sugerencias() -> None:
    estado.ver_todas_las_sugerencias = not estado.get("ver_todas_las_sugerencias", False)


def seccion_sugerencias() -> None:
    """Las tareas frecuentes opcionales que se pueden agregar a este día."""
    fecha = _fecha()
    try:
        almacen = Almacen()
        hechas: set[str] = set()
        if estado.origen == comun.MI_DIA:
            hechas = {h.id_tarea for h in almacen.hechas(fecha)}
        disponibles = rutina.sugerencias(
            almacen.listar(TareaFrecuente), fecha, estado.datos, hechas
        )
    except comun.ERRORES:
        return  # sin base no hay sugerencias; el resto del día sigue funcionando

    abierta, _, id_, n = estado.get("dialogo") or (None, None, None, 0)
    if abierta == SUGERENCIAS:
        elegida = next((t for t in disponibles if t.id == id_), None)
        if elegida is None:
            comun.cerrar_dialogo()
        else:
            comun.dialogo(
                f"Agregar «{elegida.nombre}»", lambda: _formulario_de_sugerencia(elegida, n)
            )
    if not disponibles:
        return

    st.subheader("Sugerencias")
    todas = estado.get("ver_todas_las_sugerencias", False)
    for tarea in disponibles if todas else disponibles[:MAX_SUGERENCIAS]:
        with st.container(border=True):
            nombre, resumen, boton = st.columns([3, 7, 2], vertical_alignment="center")
            nombre.markdown(f"**{tarea.nombre}**")
            resumen.write(_resumen_de_sugerencia(tarea))
            boton.button(
                "Agregar", key=f"sugerencia_{tarea.id}",
                on_click=comun.abrir_dialogo, args=(SUGERENCIAS, "Agregar", tarea.id),
            )
    if len(disponibles) > MAX_SUGERENCIAS:
        st.button(
            "Ver menos" if todas else f"Ver todas ({len(disponibles)})",
            key="ver_sugerencias", type="tertiary", on_click=_alternar_sugerencias,
        )


# --- Filas -------------------------------------------------------------------


def _acciones(id_: str, editados: set[str]) -> list[str]:
    if id_ in editados and _original(id_) is not None:
        return [*comun.ACCIONES, RESTAURAR]
    return comun.ACCIONES


def _resumen_de_tarea(fila: dict[str, Any], hora: time | None) -> str:
    partes = [
        f"{fila['Duración (h)']:g} h",
        f"prioridad {fila['Prioridad']}",
        f"energía {fila['Energía']}",
        fila["Categoría"],
    ]
    if hora is not None:  # su ventana y su plazo solo existen para el solver
        partes.append(f"a las {hora:%H:%M}")
    else:
        if fila["Horario permitido"]:
            partes.append(fila["Horario permitido"])
        if fila["Plazo"]:
            partes.append(f"vence {fila['Plazo']}")
        if fila["Obligatoria"] == "sí":
            partes.append("obligatoria")
    if fila["Depende de"]:
        partes.append(f"depende de {fila['Depende de']}")
    return " · ".join(partes)


def seccion_tareas(dia: Dia) -> None:
    titulo, boton = st.columns([4, 1], vertical_alignment="bottom")
    titulo.subheader("Tareas")
    boton.button(
        "Agregar tarea", key="agregar_tarea", on_click=comun.abrir_dialogo, args=(TAREAS, "Nuevo")
    )
    tareas = [t for t in estado.datos.get("tareas", []) if not rutina.es_pausa(t)]
    if not tareas:
        st.info("Todavía no hay tareas.")
    editados = _editados()
    filas = {}
    # Las dependencias pueden apuntar a cualquier tarea del día, así que se arma con todas.
    todas = dict(zip(
        (t["id"] for t in estado.datos.get("tareas", [])), vista.tabla_de_tareas(estado.datos)
    ))
    for tarea in tareas:
        id_ = tarea["id"]
        filas[id_] = tarea
        with st.container(border=True):
            nombre, resumen, hecha, menu = st.columns([3, 6, 2, 1], vertical_alignment="center")
            interfaz_hechas.boton_de_fila(hecha, _fecha(), id_)
            marca = " · editada hoy" if id_ in editados else ""
            nombre.markdown(f"**{tarea['nombre']}**{marca}")
            hora = vista.valores_de_tarea(estado.datos, id_)["hora"]
            resumen.write(_resumen_de_tarea(todas[id_], hora))
            comun.menu_de_fila(menu, TAREAS, id_, _acciones(id_, editados))
    _mostrar_dialogo(dia, TAREAS, filas)


def seccion_eventos(dia: Dia) -> None:
    titulo, boton = st.columns([4, 1], vertical_alignment="bottom")
    titulo.subheader("Eventos fijos")
    boton.button(
        "Agregar evento", key="agregar_evento", on_click=comun.abrir_dialogo, args=(EVENTOS, "Nuevo")
    )
    eventos = vista.eventos_del_dia(estado.datos)
    if not eventos:
        st.info("No hay eventos fijos.")
    editados = _editados()
    inicio_dia = dia.configuracion.inicio_dia
    for evento in eventos:
        id_ = evento["id"]
        with st.container(border=True):
            nombre, cuando, menu = st.columns([3, 8, 1], vertical_alignment="center")
            marca = " · pausa" if evento["tipo"] == "pausa" else ""
            marca += " · editado hoy" if id_ in editados else ""
            nombre.markdown(f"**{evento['nombre']}**{marca}")
            desde = vista.franja_a_hora(evento["desde"], inicio_dia)
            hasta = vista.franja_a_hora(evento["hasta"], inicio_dia)
            cuando.write(f"{desde:%H:%M}-{hasta:%H:%M}")
            comun.menu_de_fila(menu, EVENTOS, id_, _acciones(id_, editados))
    _mostrar_dialogo(dia, EVENTOS, {e["id"]: e for e in eventos})
