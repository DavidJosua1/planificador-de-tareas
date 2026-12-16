"""Interfaz del planificador. Se abre con `streamlit run app.py`.

Aquí solo hay widgets y estado de la sesión; lo que se muestra se arma en
`planificador.presentacion`.
"""

import json
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

import interfaz_datos
from planificador import presentacion as vista
from planificador import rutina
from planificador.almacen import Almacen
from planificador.ejecucion import (
    AVISO_REPRODUCIBLE_CORTADO,
    ESTADOS,
    SOLVER_PREDETERMINADO,
    SOLVERS,
    SOLVERS_DE_BUSQUEDA,
    Ejecucion,
    puede_variar,
    resolver_dia,
)
from planificador.modelos import Dia, Plan
from planificador.riesgo import SIMULACIONES_PREDETERMINADAS, simular_riesgo

RAIZ = Path(__file__).parent
EJEMPLOS = RAIZ / "datos" / "ejemplos"
ESTILOS = RAIZ / "assets" / "styles.css"  # solo lo que el tema no cubre
EJEMPLO_INICIAL = "dia_universitario.json"
DIA_NUEVO = "Día nuevo (vacío)"
MI_DIA = interfaz_datos.MI_DIA
MEDIA_HORA = timedelta(minutes=30)
ROJO = "background-color: rgba(220, 60, 61, 0.20)"
AMARILLO = "background-color: rgba(251, 179, 21, 0.28)"

estado = st.session_state


# --- Estado ------------------------------------------------------------------


def cargar(origen: str, fecha: date | None = None) -> None:
    """Pone en la sesión el día elegido y descarta lo calculado antes."""
    estado.pop("error_mi_dia", None)
    if origen == MI_DIA:
        # El contenido lo pone `sincronizar_mi_dia`, en cada ejecución.
        estado.fecha_mi_dia = fecha or estado.get("fecha_mi_dia", date.today())
        estado.datos = vista.dia_vacio(estado.fecha_mi_dia)
    elif origen == DIA_NUEVO:
        estado.datos = vista.dia_vacio(date.today())
    else:
        estado.datos = json.loads((EJEMPLOS / origen).read_text(encoding="utf-8"))
    estado.version = estado.get("version", 0) + 1  # reinicia los widgets del día
    for clave in ("resultado", "comparacion", "error_tarea", "error_evento"):
        estado.pop(clave, None)


def al_cambiar_de_dia() -> None:
    cargar(estado.origen)


def al_cambiar_de_fecha(clave: str) -> None:
    if estado[clave] is None:
        return
    if estado.origen == MI_DIA:
        cargar(MI_DIA, estado[clave])
    else:
        estado.datos = {**estado.datos, "fecha": estado[clave].isoformat()}


def sincronizar_mi_dia() -> tuple[list[str], bool]:
    """Arma «Mi día» con lo guardado y con lo cambiado a mano en esa fecha.

    Devuelve los avisos de choques y si hay algo quitado que se pueda restaurar.
    """
    if estado.origen != MI_DIA:
        return [], False
    fecha = date.fromisoformat(estado.datos["fecha"])
    try:
        almacen = Almacen()
        nuevo, avisos = rutina.armar_con_avisos(fecha, almacen)
        hay_quitados = any(almacen.quitados(fecha).values())
    except interfaz_datos.ERRORES as fallo:
        estado.error_mi_dia = vista.mensaje_de_error(fallo)
        return [], False
    estado.pop("error_mi_dia", None)
    if nuevo != estado.datos:
        estado.datos = nuevo
        estado.version += 1
    return avisos, hay_quitados


def al_rearmar() -> None:
    try:
        Almacen().restaurar_quitados(date.fromisoformat(estado.datos["fecha"]))
    except interfaz_datos.ERRORES as fallo:
        estado.error_mi_dia = vista.mensaje_de_error(fallo)


def modificar(cambio: Callable[[], dict], error: str) -> None:
    """Aplica un cambio al día; si no es válido, guarda el mensaje."""
    try:
        interfaz_datos.cambiar_dia(cambio())
    except interfaz_datos.ERRORES as fallo:
        estado[error] = str(fallo)
    else:
        estado.pop(error, None)
        estado.version += 1  # formularios en blanco


def al_agregar_tarea(p: str) -> None:
    def cambio() -> dict:
        plazo = ventana = None
        if estado[f"{p}_con_plazo"]:
            plazo = datetime.combine(estado[f"{p}_fecha"], estado[f"{p}_hora"])
        if estado[f"{p}_con_ventana"]:
            ventana = (estado[f"{p}_desde"], estado[f"{p}_hasta"])
        return vista.agregar_tarea(
            estado.datos,
            estado[f"{p}_nombre"],
            estado[f"{p}_horas"],
            prioridad=estado[f"{p}_prioridad"],
            energia=estado[f"{p}_energia"],
            categoria=estado[f"{p}_categoria"],
            plazo=plazo,
            plazo_duro=bool(plazo) and estado[f"{p}_duro"],
            obligatoria=estado[f"{p}_obligatoria"],
            depende_de=estado.get(f"{p}_depende", []),
            ventana=ventana,
        )

    modificar(cambio, "error_tarea")


def al_agregar_evento(p: str) -> None:
    modificar(
        lambda: vista.agregar_evento(
            estado.datos, estado[f"{p}_nombre"], estado[f"{p}_inicio"], estado[f"{p}_fin"]
        ),
        "error_evento",
    )


def quitar_evento_o_descanso(datos: dict, id_evento: str) -> dict:
    """Un evento que cuenta como descanso está guardado en el día como tarea."""
    if any(t["id"] == id_evento and rutina.es_pausa(t) for t in datos.get("tareas", [])):
        return vista.quitar_tarea(datos, id_evento)
    return vista.quitar_evento(datos, id_evento)


def al_quitar(quitar: Callable[[dict, str], dict], clave: str) -> None:
    if estado[clave] is not None:
        try:
            interfaz_datos.cambiar_dia(quitar(estado.datos, estado[clave]))
        except interfaz_datos.ERRORES as fallo:
            estado.error_mi_dia = vista.mensaje_de_error(fallo)
        estado.version += 1


# --- Pestaña "Día" -----------------------------------------------------------


def seccion_tareas(dia: Dia) -> None:
    v = estado.version
    st.subheader("Tareas")
    tareas = [t for t in estado.datos.get("tareas", []) if not rutina.es_pausa(t)]
    nombres = {t["id"]: t["nombre"] for t in tareas}
    if tareas:
        st.dataframe(vista.tabla_de_tareas({**estado.datos, "tareas": tareas}), hide_index=True)
        columna, boton = st.columns([3, 1], vertical_alignment="bottom")
        columna.selectbox(
            "Tarea a quitar",
            list(nombres),
            format_func=nombres.get,
            index=None,
            placeholder="Elige una tarea",
            key=f"quitar_tarea_{v}",
        )
        boton.button(
            "Quitar tarea",
            key="boton_quitar_tarea",
            on_click=al_quitar,
            args=(vista.quitar_tarea, f"quitar_tarea_{v}"),
        )
    else:
        st.info("Todavía no hay tareas.")

    p = f"tarea_{v}"
    with st.expander("Agregar tarea", expanded=not dia.tareas or "error_tarea" in estado):
        # Sin `st.form`: dentro de uno, marcar una casilla no muestra sus campos.
        with st.container():
            st.text_input("Nombre", key=f"{p}_nombre")
            a, b, c = st.columns(3)
            a.number_input(
                "Duración (horas)", 0.5, 12.0, 1.0, 0.5, key=f"{p}_horas",
                help="Con el tope, una tarea de más de 3 h no se puede programar: pártela.",
            )
            b.slider("Prioridad", 1, 5, 3, key=f"{p}_prioridad")
            c.selectbox("Energía que requiere", ["baja", "media", "alta"], 1, key=f"{p}_energia")
            st.text_input(
                "Categoría", "general", key=f"{p}_categoria",
                help='Las tareas "comida" o "descanso" cuentan como pausa.',
            )
            if nombres:
                st.multiselect(
                    "Depende de", list(nombres), format_func=nombres.get, key=f"{p}_depende"
                )
            if st.checkbox("Tiene plazo", key=f"{p}_con_plazo"):
                a, b = st.columns(2)
                a.date_input("Fecha del plazo", dia.fecha, format="DD/MM/YYYY", key=f"{p}_fecha")
                b.time_input("Hora del plazo", time(22, 0), step=MEDIA_HORA, key=f"{p}_hora")
                st.checkbox("El plazo es obligatorio (duro)", key=f"{p}_duro")
            st.checkbox("La tarea es obligatoria", key=f"{p}_obligatoria")
            if st.checkbox("Solo en un horario", key=f"{p}_con_ventana"):
                a, b = st.columns(2)
                a.time_input(
                    "Desde", dia.configuracion.inicio_dia, step=MEDIA_HORA, key=f"{p}_desde"
                )
                b.time_input("Hasta", time(22, 0), step=MEDIA_HORA, key=f"{p}_hasta")
            st.button("Agregar tarea", key=f"{p}_agregar", on_click=al_agregar_tarea, args=(p,))
        if "error_tarea" in estado:
            st.error(estado.error_tarea)


def seccion_eventos(dia: Dia) -> None:
    v = estado.version
    st.subheader("Eventos fijos")
    visible, _ = rutina.separar_pausas(dia, Plan(estado="UNKNOWN"))
    if visible.eventos:
        st.dataframe(vista.tabla_de_eventos(visible), hide_index=True)
        nombres = {e.id: e.nombre for e in visible.eventos}
        columna, boton = st.columns([3, 1], vertical_alignment="bottom")
        columna.selectbox(
            "Evento a quitar",
            list(nombres),
            format_func=nombres.get,
            index=None,
            placeholder="Elige un evento",
            key=f"quitar_evento_{v}",
        )
        boton.button(
            "Quitar evento",
            key="boton_quitar_evento",
            on_click=al_quitar,
            args=(quitar_evento_o_descanso, f"quitar_evento_{v}"),
        )
    else:
        st.info("No hay eventos fijos.")

    p = f"evento_{v}"
    with st.expander("Agregar evento fijo", expanded="error_evento" in estado):
        with st.form(f"form_{p}"):
            st.text_input("Nombre", key=f"{p}_nombre")
            a, b = st.columns(2)
            a.time_input("Inicio", time(8, 0), step=MEDIA_HORA, key=f"{p}_inicio")
            b.time_input("Fin", time(10, 0), step=MEDIA_HORA, key=f"{p}_fin")
            st.form_submit_button("Agregar evento", on_click=al_agregar_evento, args=(p,))
        if "error_evento" in estado:
            st.error(estado.error_evento)


# --- Pestaña "Plan" ----------------------------------------------------------


def seccion_plan(umbral: float) -> None:
    resultado = estado.get("resultado")
    if resultado is None:
        st.info("Pulsa «Planificar» en la barra lateral para armar el plan.")
        return
    dia, ejecucion, riesgo = resultado["dia"], resultado["ejecucion"], resultado["riesgo"]
    plan = ejecucion.plan
    linea = (
        f"{vista.NOMBRES_SOLVER[ejecucion.solver]} · {plan.estado}: {ESTADOS[plan.estado]}"
    )
    if ejecucion.nodos is not None:
        linea += f" · {ejecucion.nodos} nodos"
    st.caption(linea)
    if puede_variar(dia, ejecucion.solver, plan):
        st.warning(AVISO_REPRODUCIBLE_CORTADO)
    if ejecucion.cortada_por_nodos:
        st.warning(
            "Búsqueda CORTADA por el límite de nodos. El plan y su costo son lo mejor que "
            "se vio; no está probado que sean los óptimos."
        )

    if plan.estado in ("INFEASIBLE", "UNKNOWN"):
        flujo = vista.explicacion_de_flujo(dia)
        motivo = plan.motivo or ""
        if flujo:
            completo = motivo if motivo.startswith(flujo) else flujo
            st.error(f"**No hay plan. Causa: flujo máximo.** {completo}")
        else:
            st.error(f"**No hay plan.** {motivo}")
        return

    dia, plan = rutina.separar_pausas(dia, plan)
    filas = vista.filas_de_riesgo(dia, plan, riesgo, umbral)
    comprometidas = sum(f["Estado"] != vista.A_TIEMPO for f in filas)
    mostrar_indicadores(dia, plan, ejecucion, comprometidas, umbral)

    with st.container(border=True):
        oscuro = st.context.theme.type == "dark"
        for grafico in vista.graficos_del_plan(dia, plan, riesgo, oscuro):
            st.altair_chart(grafico, width="stretch")

    with st.container(border=True):
        seccion_riesgo(dia, filas, comprometidas)

    with st.container(border=True):
        seccion_omitidas(dia, plan)

    for aviso in [*plan.avisos, *([plan.motivo] if plan.motivo else [])]:
        st.warning(aviso)


def mostrar_indicadores(
    dia: Dia, plan: Plan, ejecucion: Ejecucion, en_riesgo: int, umbral: float
) -> None:
    """Las tres cifras del plan."""
    planificadas, riesgo, tiempo = st.columns(3)
    planificadas.metric(
        "Tareas planificadas",
        f"{len(plan.asignaciones)} de {len(dia.tareas)}",
        border=True,
    )
    riesgo.metric(
        "Tareas en riesgo",
        en_riesgo,
        help=f"Plazos con menos de {umbral:.0%} de probabilidad, o fuera del plan.",
        border=True,
    )
    tiempo.metric("Tiempo del solver", f"{ejecucion.segundos:.2f} s", border=True)


def seccion_riesgo(dia: Dia, filas: list[dict], comprometidas: int) -> None:
    st.subheader("Probabilidad de cumplir cada plazo")
    if not filas:
        st.info("Ninguna tarea del plan tiene plazo.")
        return
    if comprometidas:
        st.warning(f"Plazos en riesgo o fuera del plan: {comprometidas} de {len(filas)}.")
    st.dataframe(
        resaltar(filas, lambda f: ROJO if f["Estado"] != vista.A_TIEMPO else "").format(
            {"Probabilidad": "{:.0%}"}
        ),
        hide_index=True,
    )
    st.caption(
        f"Monte Carlo, {SIMULACIONES_PREDETERMINADAS} simulaciones. Sin historial, todo tarda "
        f"{dia.configuracion.factor_sesgo_inicial:g} veces lo estimado. Las que vencen otro día "
        "y no entraron hoy no aparecen: aún pueden hacerse."
    )


def seccion_omitidas(dia: Dia, plan: Plan) -> None:
    st.subheader("Tareas que quedaron fuera")
    omitidas = vista.filas_de_omitidas(dia, plan)
    if not omitidas:
        st.write("No quedó ninguna tarea fuera.")
        return
    st.dataframe(
        omitidas,
        hide_index=True,
        column_config={"Motivo": st.column_config.TextColumn(width="large")},
    )
    for fila in omitidas:  # el motivo completo, sin recortes de la tabla
        st.markdown(f"- **{fila['Tarea']}** ({fila['Causa']}): {fila['Motivo']}")


def resaltar(filas: list[dict], color: Callable[[pd.Series], str]):
    """Tabla con el fondo de cada fila según `color`."""
    return pd.DataFrame(filas).style.apply(lambda f: [color(f)] * len(f), axis=1)


# --- Pestaña "Algoritmos del curso" ------------------------------------------


@st.fragment  # comparar solo vuelve a ejecutar esta pestaña
def seccion_algoritmos(dia: Dia) -> None:
    st.write(
        "Los cinco solvers sobre el mismo día. Los del curso son exponenciales: "
        "solo sirven para días pequeños."
    )
    if not dia.tareas:
        st.info("Agrega tareas para comparar.")
        return
    if len(dia.tareas) > vista.MAX_TAREAS_CURSO:
        st.info(
            f"Este día tiene {len(dia.tareas)} tareas. La comparación se limita a "
            f"{vista.MAX_TAREAS_CURSO}; quita algunas o usa CP-SAT."
        )
        return

    limite = st.number_input(
        "Límite de nodos de los solvers del curso",
        min_value=1000,
        value=vista.LIMITE_NODOS_COMPARACION,
        step=50_000,
        key="limite_nodos",
        help="Más nodos, más tiempo: con un millón el backtracking puede pasar de 30 s.",
    )
    clave = (vista.a_json(estado.datos), limite, dia.configuracion.reproducible)
    if st.button("Comparar los cinco solvers", key="comparar"):
        with st.spinner("Resolviendo con los cinco solvers..."):
            estado.comparacion = {
                "clave": clave,
                "ejecuciones": vista.comparar_solvers(dia, limite),
            }
    comparacion = estado.get("comparacion")
    if comparacion is None or comparacion["clave"] != clave:
        return

    with st.container(border=True):
        ejecuciones = comparacion["ejecuciones"]
        filas = vista.filas_de_comparacion(dia, ejecuciones)
        st.dataframe(
            resaltar(filas, lambda f: AMARILLO if f["Corrida"] != vista.COMPLETA else "").format(
                {"Tiempo (s)": "{:.3f}"}
            ),
            hide_index=True,
        )
        cortadas = [vista.NOMBRES_SOLVER[e.solver] for e in ejecuciones if e.cortada_por_nodos]
        if cortadas:
            st.warning(
                f"**CORTADAS a los {limite} nodos: {', '.join(cortadas)}.** No recorrieron todo "
                "el árbol: su plan y su costo son lo mejor que vieron, no están probados como "
                "óptimos. Sube el límite para terminarlas."
            )
        st.caption(
            "El costo solo se compara entre planes con la misma prioridad omitida: primero se "
            "minimiza la prioridad omitida y después el costo. CP-SAT y EDF no cuentan nodos."
        )


# --- Página ------------------------------------------------------------------


def principal() -> None:
    st.set_page_config(page_title="Planificador de tareas", layout="wide")
    st.html(ESTILOS)
    if "datos" not in estado:
        estado.origen = EJEMPLO_INICIAL
        cargar(EJEMPLO_INICIAL)

    avisos_mi_dia, hay_quitados = sincronizar_mi_dia()  # antes de dibujar: puede cambiar el día

    st.title("Planificador inteligente de tareas")
    lateral = st.sidebar
    opciones = [*sorted(r.name for r in EJEMPLOS.glob("*.json")), MI_DIA, DIA_NUEVO]
    lateral.selectbox("Día", opciones, key="origen", on_change=al_cambiar_de_dia)
    clave_fecha = f"fecha_{estado.version}"
    lateral.date_input(
        "Fecha",
        date.fromisoformat(estado.datos["fecha"]),
        format="DD/MM/YYYY",
        key=clave_fecha,
        on_change=al_cambiar_de_fecha,
        args=(clave_fecha,),
        help="Los plazos son fechas fijas: no se mueven con el día.",
    )
    if "error_mi_dia" in estado:
        lateral.error(f"No se pudieron leer tus datos guardados: {estado.error_mi_dia}")
    for aviso in avisos_mi_dia:
        lateral.warning(aviso)
    if hay_quitados:
        lateral.button(
            "Volver a armar",
            key="rearmar",
            on_click=al_rearmar,
            help="Trae de vuelta lo que quitaste de este día. Lo que agregaste a mano se queda.",
        )
    solver = lateral.selectbox(
        "Solver",
        SOLVERS,
        index=SOLVERS.index(SOLVER_PREDETERMINADO),
        format_func=vista.NOMBRES_SOLVER.get,
        key="solver",
    )
    umbral = lateral.slider(
        "Umbral de riesgo (%)", 50, 99, round(100 * vista.UMBRAL_RIESGO), key="umbral",
        help="Por debajo de esta probabilidad, el plazo está en riesgo.",
    ) / 100
    reproducible = lateral.toggle(
        "Modo reproducible", value=True, key="reproducible",
        help="El mismo día da siempre el mismo plan. Tarda algo más.",
    )
    planificar = lateral.button("Planificar", type="primary", key="planificar")

    try:
        dia = vista.con_modo_reproducible(vista.validar(estado.datos), reproducible)
    except ValueError as error:
        st.error(f"El día no es válido: {error}")
        return
    lateral.download_button(
        "Descargar día (JSON)",
        vista.a_json(estado.datos),
        file_name=f"dia_{estado.datos['fecha']}.json",
        mime="application/json",
        on_click="ignore",
    )

    # Un plan calculado con otros datos, otro solver u otro modo ya no vale.
    clave = (vista.a_json(estado.datos), solver, reproducible)
    if estado.get("resultado", {}).get("clave", clave) != clave:
        del estado.resultado

    if planificar:
        if not dia.tareas and not dia.eventos:
            lateral.error("El día está vacío: agrega tareas o eventos fijos.")
        elif solver in SOLVERS_DE_BUSQUEDA and len(dia.tareas) > vista.MAX_TAREAS_CURSO:
            lateral.error(
                f"{vista.NOMBRES_SOLVER[solver]} es para días de hasta "
                f"{vista.MAX_TAREAS_CURSO} tareas. Usa CP-SAT."
            )
        else:
            with st.spinner("Planificando..."):
                ejecucion = resolver_dia(dia, solver, vista.LIMITE_NODOS_COMPARACION)
                riesgo = {}
                if ejecucion.plan.estado in ("OPTIMAL", "FEASIBLE"):
                    visible, plan = rutina.separar_pausas(dia, ejecucion.plan)
                    riesgo = simular_riesgo(
                        plan, visible.tareas, visible.eventos, visible.configuracion
                    )
            estado.resultado = {
                "clave": clave, "dia": dia, "ejecucion": ejecucion, "riesgo": riesgo
            }
            lateral.success("Plan listo. Míralo en la pestaña «Plan».")

    pestana_dia, pestana_plan, pestana_algoritmos, *pestanas_de_datos = st.tabs(
        ["Día", "Plan", "Algoritmos del curso", *interfaz_datos.SECCIONES]
    )
    with pestana_dia:
        seccion_tareas(dia)
        seccion_eventos(dia)
    with pestana_plan:
        seccion_plan(umbral)
    with pestana_algoritmos:
        seccion_algoritmos(dia)
    for pestana, nombre in zip(pestanas_de_datos, interfaz_datos.SECCIONES):
        with pestana:
            interfaz_datos.mostrar(nombre)


principal()
