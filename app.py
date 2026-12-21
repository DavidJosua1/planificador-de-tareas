"""Interfaz del planificador. Se abre con `streamlit run app.py`.

Aquí solo hay widgets y estado de la sesión; lo que se muestra se arma en
`planificador.presentacion`.
"""

import json
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

import interfaz_datos
import interfaz_calendario
import interfaz_dia
import interfaz_hechas
import interfaz_plan
import interfaz_propuestas
import interfaz_reparto
import interfaz_semana
from planificador import presentacion as vista
from planificador import duraciones, preferencias, rutina, verdi
from planificador.almacen import Almacen
from planificador.ejecucion import (
    AVISO_REPRODUCIBLE_CORTADO,
    ESTADOS,
    SOLVER_PREDETERMINADO,
    SOLVERS,
    SOLVERS_DE_BUSQUEDA,
    Ejecucion,
    puede_variar,
)
from planificador.modelos import Dia, Plan
from planificador.riesgo import SIMULACIONES_PREDETERMINADAS

RAIZ = Path(__file__).parent
EJEMPLOS = RAIZ / "datos" / "ejemplos"
ESTILOS = RAIZ / "assets" / "styles.css"  # solo lo que el tema no cubre
LOGO = str(RAIZ / "assets" / "verdi.svg")  # el dibujo de `verdi.dibujar()`
EJEMPLO_INICIAL = "dia_universitario.json"
DIA_NUEVO = "Día nuevo (vacío)"
MI_DIA = interfaz_datos.MI_DIA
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
    for clave in ("resultado", "comparacion", "dialogo"):
        estado.pop(clave, None)


def abrir_en_plan(fecha: date) -> None:
    """Abre esa fecha de «Mi día» en la pestaña «Plan»."""
    estado.origen = MI_DIA
    cargar(MI_DIA, fecha)
    estado.vista_plan = "Día"


def acciones_de_la_semana(dias: list) -> None:
    interfaz_hechas.boton_de_semana(dias)
    interfaz_calendario.botones(dias)
    interfaz_reparto.seccion()
    interfaz_propuestas.seccion()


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


def preferencias_vigentes() -> dict[str, float]:
    """Los pesos aprendidos de tus cambios. Solo en «Mi día»: los ejemplos no cambian."""
    if estado.origen != MI_DIA:
        return preferencias.neutras()
    try:
        return preferencias.vigentes(Almacen())
    except interfaz_datos.ERRORES:
        return preferencias.neutras()


def factores_de_la_semana(factores: dict[str, float]) -> dict[str, float]:
    """Los factores para repartir la semana, que siempre trabaja con lo guardado."""
    if estado.origen == MI_DIA:
        return factores
    try:
        return duraciones.factores_del_historial(Almacen())
    except interfaz_datos.ERRORES:
        return {}


def factores_aprendidos(activos: bool) -> dict[str, float]:
    """Los factores del historial. Solo se usan en «Mi día»: los ejemplos no cambian."""
    if not activos or estado.origen != MI_DIA:
        return {}
    try:
        return duraciones.factores_del_historial(Almacen())
    except interfaz_datos.ERRORES:
        return {}  # la barra lateral ya dice que la base no se pudo leer


def al_rearmar() -> None:
    try:
        Almacen().restaurar_quitados(date.fromisoformat(estado.datos["fecha"]))
    except interfaz_datos.ERRORES as fallo:
        estado.error_mi_dia = vista.mensaje_de_error(fallo)


# --- Pestaña "Plan" ----------------------------------------------------------


def seccion_plan(umbral: float) -> None:
    resultado = estado.get("resultado")
    guardado = interfaz_plan.leer()
    if resultado is None and guardado is None:
        st.info("Pulsa «Planificar» en la barra lateral para armar el plan.")
        return
    interfaz_plan.barra(resultado, guardado)
    if resultado is None:
        dia, ejecucion, riesgo = interfaz_plan.como_resultado(guardado)
    else:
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

    interfaz_plan.tareas_del_plan(resultado, guardado)

    with st.container(border=True):
        seccion_riesgo(dia, filas, comprometidas)

    with st.container(border=True):
        seccion_omitidas(dia, plan)
        interfaz_plan.quitadas(resultado, guardado)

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


# --- Verdi -------------------------------------------------------------------


def plan_a_la_vista() -> tuple[Dia, Plan, dict] | None:
    """El plan recién calculado o, si no hay, el guardado de la fecha abierta."""
    resultado = estado.get("resultado")
    if resultado is not None:
        return resultado["dia"], resultado["ejecucion"].plan, resultado["riesgo"]
    if estado.origen != MI_DIA:
        return None
    try:
        guardado = Almacen().plan_guardado(date.fromisoformat(estado.datos["fecha"]))
    except interfaz_datos.ERRORES:
        return None  # la pestaña «Plan» ya muestra el error
    if guardado is None:
        return None
    dia, ejecucion, riesgo = interfaz_plan.como_resultado(guardado)
    return dia, ejecucion.plan, riesgo


def saludo_de_verdi(dia: Dia, umbral: float) -> str:
    """La cabecera con Verdi: su cara y su frase resumen el plan a la vista."""
    visto = plan_a_la_vista()
    if visto is None:
        tareas = len(dia.tareas) + len(dia.eventos)
        return verdi.cabecera(*verdi.mensaje(tareas, None))
    dia, plan, riesgo = visto
    if plan.estado in ("INFEASIBLE", "UNKNOWN"):
        return verdi.cabecera(*verdi.mensaje(len(dia.tareas), plan.estado))
    dia, plan = rutina.separar_pausas(dia, plan)
    filas = vista.filas_de_riesgo(dia, plan, riesgo, umbral)
    en_riesgo = sum(f["Estado"] != vista.A_TIEMPO for f in filas)
    return verdi.cabecera(
        *verdi.mensaje(len(dia.tareas), plan.estado, len(plan.asignaciones), en_riesgo)
    )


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
    st.set_page_config(page_title="Planificador de tareas", page_icon=LOGO, layout="wide")
    st.html(ESTILOS)
    st.logo(LOGO, size="large")
    if "datos" not in estado:
        estado.origen = EJEMPLO_INICIAL
        cargar(EJEMPLO_INICIAL)

    avisos_mi_dia, hay_quitados = sincronizar_mi_dia()  # antes de dibujar: puede cambiar el día

    cabecera = st.empty()  # se llena al final, cuando ya se sabe cómo quedó el plan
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
    aprendidas = estado.origen == MI_DIA and lateral.toggle(
        "Usar duraciones aprendidas", value=True, key="usar_aprendidas",
        help="Con 3 o más tareas hechas de una categoría, el plan usa lo que sueles tardar.",
    )
    factores = factores_aprendidos(aprendidas)
    planificar = lateral.button("Planificar", type="primary", key="planificar")
    # El botón de la pestaña «Plan» lo pide desde su callback.
    volver = estado.pop("volver_a_planificar", False)
    planificar = volver or planificar

    try:
        dia = vista.con_modo_reproducible(vista.validar(estado.datos), reproducible)
    except ValueError as error:
        cabecera.html(verdi.cabecera(verdi.SUSTO, "Hay algo mal en este día."))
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
    pesos = preferencias_vigentes()
    clave = (
        vista.a_json(estado.datos), solver, reproducible,
        tuple(sorted(factores.items())), tuple(sorted(pesos.items())),
    )
    if estado.get("resultado", {}).get("clave", clave) != clave:
        del estado.resultado

    if volver and interfaz_plan.volver_a_planificar(dia, clave, factores):
        pass
    elif planificar:
        if not dia.tareas and not dia.eventos:
            lateral.error("El día está vacío: agrega tareas o eventos fijos.")
        elif solver in SOLVERS_DE_BUSQUEDA and len(dia.tareas) > vista.MAX_TAREAS_CURSO:
            lateral.error(
                f"{vista.NOMBRES_SOLVER[solver]} es para días de hasta "
                f"{vista.MAX_TAREAS_CURSO} tareas. Usa CP-SAT."
            )
        else:
            with st.spinner("Verdi está armando tu día..."):
                calculado = duraciones.resolver(
                    preferencias.aplicar(dia, pesos), factores, solver,
                    vista.LIMITE_NODOS_COMPARACION, partir=True,
                )
            estado.resultado = {
                "clave": clave,
                "dia": calculado.dia,
                "ejecucion": calculado.ejecucion,
                "riesgo": calculado.riesgo,
                "estimadas": calculado.estimadas,
                "factores": calculado.factores,
            }
            lateral.success("Plan listo. Míralo en la pestaña «Plan».")

    cabecera.html(saludo_de_verdi(dia, umbral))

    pestana_dia, pestana_plan, pestana_algoritmos, *pestanas_de_datos = st.tabs(
        ["Día", "Plan", "Algoritmos del curso", *interfaz_datos.SECCIONES]
    )
    with pestana_dia:
        interfaz_dia.seccion_tareas(dia)
        interfaz_dia.seccion_sugerencias()
        interfaz_dia.seccion_eventos(dia)
    with pestana_plan:
        estado.setdefault("vista_plan", "Día")
        vista_plan = st.segmented_control(
            "Vista", ["Día", "Semana"], key="vista_plan", label_visibility="collapsed"
        )
        if vista_plan == "Semana":
            interfaz_semana.mostrar(abrir_en_plan, acciones_de_la_semana)
        else:
            seccion_plan(umbral)
    with pestana_algoritmos:
        seccion_algoritmos(dia)
    interfaz_hechas.mostrar_dialogo()
    interfaz_calendario.mostrar_dialogo()
    interfaz_reparto.mostrar_dialogo(factores_de_la_semana(factores))
    interfaz_propuestas.mostrar_dialogo(factores_de_la_semana(factores))
    for pestana, nombre in zip(pestanas_de_datos, interfaz_datos.SECCIONES):
        with pestana:
            interfaz_datos.mostrar(nombre)


principal()
