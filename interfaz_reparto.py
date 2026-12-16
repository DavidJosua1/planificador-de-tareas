"""Tareas para repartir y «Planificar la semana», dentro de la vista semanal.

Solo widgets y estado. Calcular y guardar el reparto le toca a
`planificador.reparto_semanal`.
"""

from datetime import date, timedelta
from typing import Any

import streamlit as st

import interfaz_datos as comun
from planificador import dias_guardados
from planificador import presentacion as vista
from planificador import reparto_semanal as reparto
from planificador import semana
from planificador.almacen import Almacen, Pendiente
from planificador.tiempo import franja_a_hora

SECCION = "repartir"
PLANIFICAR = "planificar_semana"
ENERGIAS = ["baja", "media", "alta"]

estado = st.session_state


def _horas(franjas: int) -> str:
    return f"{franjas / 2:g} h"


def _abrir_propuesta() -> None:
    estado.pop("propuesta_semana", None)
    comun.abrir_dialogo(PLANIFICAR, "Planificar")


def seccion() -> None:
    """La lista de tareas para repartir, con sus botones."""
    st.subheader("Tareas para repartir")
    st.caption(
        "Trabajo de varias horas o varios días. El planificador lo parte en bloques de "
        "máximo 3 h y propone qué día va cada uno."
    )
    try:
        almacen = Almacen()
        pendientes = almacen.pendientes()
        cubiertas = reparto.franjas_cubiertas(almacen, dias_guardados.reloj().date())
    except comun.ERRORES as fallo:
        st.error(f"No se pudieron leer tus datos guardados: {vista.mensaje_de_error(fallo)}")
        return
    for p in pendientes:
        nombre, resumen, menu = st.columns([3, 8, 1], vertical_alignment="center")
        nombre.markdown(f"**{p.nombre}**")
        partes = [_horas(p.duracion), f"prioridad {p.prioridad}"]
        if p.plazo:
            partes.append(f"{'vence' if p.plazo_duro else 'idealmente para'} el {p.plazo:%d/%m}")
        puestas = min(cubiertas.get(p.id, 0), p.duracion)
        partes.append(
            "ya está repartida" if puestas == p.duracion
            else f"faltan {_horas(p.duracion - puestas)} por repartir"
        )
        resumen.caption(" · ".join(partes))
        comun.menu_de_fila(menu, SECCION, p.id)
    with st.container(horizontal=True):
        st.button(
            "Nueva tarea para repartir", key="nueva_para_repartir",
            on_click=comun.abrir_dialogo, args=(SECCION, "Nueva"),
        )
        if pendientes:
            st.button(
                "Planificar la semana", type="primary", key="planificar_semana",
                on_click=_abrir_propuesta,
            )


def _formulario(actual: Pendiente | None, n: int) -> None:
    p = f"repartir_dialogo_{n}"
    almacen = Almacen()
    hoy = dias_guardados.reloj().date()
    nombre = st.text_input(
        "Nombre", actual.nombre if actual else "", key=f"{p}_nombre",
        placeholder="Informe, proyecto, preparar un examen…",
    )
    horas = st.number_input(
        "Duración total (horas)", min_value=0.5, max_value=200.0, step=0.5,
        value=actual.duracion / 2 if actual else 4.0, key=f"{p}_horas",
    )
    prioridad = st.slider("Prioridad", 1, 5, actual.prioridad if actual else 3, key=f"{p}_prioridad")
    energia = st.selectbox(
        "Energía que requiere", ENERGIAS,
        index=ENERGIAS.index(actual.energia if actual else "media"), key=f"{p}_energia",
    )
    categoria = st.text_input(
        "Categoría", actual.categoria if actual else "general", key=f"{p}_categoria"
    )
    plazo, duro = None, False
    if st.checkbox("Tiene fecha límite", bool(actual and actual.plazo), key=f"{p}_con_plazo"):
        plazo = st.date_input(
            "Fecha límite", actual.plazo if actual and actual.plazo else hoy + timedelta(days=7),
            format="DD/MM/YYYY", key=f"{p}_plazo",
        )
        duro = st.checkbox(
            "No se puede pasar de esa fecha", bool(actual and actual.plazo_duro), key=f"{p}_duro"
        )
    depende: list[int] = []
    otras = {x.id: x.nombre for x in almacen.pendientes() if actual is None or x.id != actual.id}
    if otras and st.checkbox(
        "Depende de otra tarea", bool(actual and actual.depende_de), key=f"{p}_con_dependencia"
    ):
        depende = st.multiselect(
            "Tiene que ir después de", list(otras),
            [d for d in (actual.depende_de if actual else []) if d in otras],
            format_func=otras.__getitem__, key=f"{p}_depende",
        )
    aceptar, cancelar, _ = st.columns([1, 1, 2])
    if cancelar.button("Cancelar", key=f"{p}_cancelar"):
        comun.cerrar_dialogo()
        st.rerun()
    if aceptar.button("Guardar", type="primary", key=f"{p}_guardar"):
        def guardar() -> None:
            if not nombre.strip():
                raise ValueError("escribe un nombre para la tarea")
            almacen.guardar_pendiente(Pendiente(
                id=actual.id if actual else None, nombre=nombre, duracion=round(horas * 2),
                prioridad=prioridad, energia=energia, categoria=categoria or "general",
                plazo=plazo, plazo_duro=duro, depende_de=depende,
            ))

        comun.aplicar_y_cerrar(guardar)


def _eliminar(actual: Pendiente, n: int) -> None:
    p = f"repartir_dialogo_{n}"
    st.write(f"¿Eliminar «{actual.nombre}»?")
    st.caption(
        "Se quitan también sus bloques sin hacer de los días que vienen. Lo que ya "
        "marcaste como hecho se queda en tu historial."
    )
    aceptar, cancelar, _ = st.columns([1, 1, 2])
    if cancelar.button("Cancelar", key=f"{p}_cancelar"):
        comun.cerrar_dialogo()
        st.rerun()
    if aceptar.button("Eliminar", type="primary", key=f"{p}_eliminar"):
        def eliminar() -> None:
            almacen = Almacen()
            reparto.quitar_bloques_futuros(almacen, actual.id, dias_guardados.reloj().date())
            almacen.borrar_pendiente(actual.id)

        comun.aplicar_y_cerrar(eliminar)


def _lineas_del_dia(propuesta: reparto.Propuesta, fecha: date) -> list[str]:
    nuevos = propuesta.bloques[fecha]
    plan = propuesta.planes.get(fecha)
    if plan is None:
        return [f"{t['nombre']} ({_horas(t['duracion'])})" for t in nuevos]
    nombres = {t.id: t.nombre for t in plan.dia.tareas}
    propios = {t["id"] for t in nuevos}
    conf = plan.dia.configuracion
    return [
        f"{franja_a_hora(a.inicio, conf.inicio_dia):%H:%M}-"
        f"{franja_a_hora(a.fin, conf.inicio_dia):%H:%M}  {nombres[a.id_tarea]}"
        for a in sorted(plan.plan.asignaciones, key=lambda a: a.inicio)
        if a.id_tarea.split("~parte")[0] in propios
    ]


def _planificar(n: int, factores: dict[str, float]) -> None:
    p = f"semana_dialogo_{n}"
    if "propuesta_semana" not in estado:
        with st.spinner("Buscando qué día va cada cosa..."):
            estado.propuesta_semana = reparto.proponer(
                Almacen(), dias_guardados.reloj().date(), factores
            )
    propuesta: reparto.Propuesta = estado.propuesta_semana
    limite = propuesta.ultimo_dia_de_detalle
    cercanos = [f for f in sorted(propuesta.bloques) if limite is None or f <= limite]
    lejanos = [f for f in sorted(propuesta.bloques) if f not in cercanos]
    if cercanos:
        st.markdown("**Los próximos 7 días**")
        for fecha in cercanos:
            st.text("\n".join([
                f"{semana.etiqueta(fecha)}/{fecha:%m}",
                *(f"    {linea}" for linea in _lineas_del_dia(propuesta, fecha)),
            ]))
    if lejanos:
        st.markdown("**Más adelante** (la hora se decide cuando se acerque)")
        st.text("\n".join(
            f"{semana.etiqueta(f)}/{f:%m}  {', '.join(_lineas_del_dia(propuesta, f))}"
            for f in lejanos
        ))
    if propuesta.probabilidades:
        st.markdown("**Probabilidad de terminar antes de la fecha límite**")
        for nombre, valor in propuesta.probabilidades.items():
            st.text(f"{nombre}: {valor:.0%}")
        st.caption("Simulada con lo que sueles tardar; un atraso de un día empuja al siguiente.")
    if propuesta.fuera:
        st.warning("Esto no entra en la propuesta:")
        for nombre, motivo in propuesta.fuera.items():
            st.text(f"{nombre}: {motivo}")
    if not propuesta.bloques and not propuesta.fuera:
        st.info("Todo lo que tienes para repartir ya está puesto en algún día.")
    if propuesta.bloques:
        st.caption("Nada se guarda hasta que pulses Aprobar. Después puedes mover, fijar o quitar.")
    aceptar, cancelar, _ = st.columns([1, 1, 2])
    if cancelar.button("Cancelar" if propuesta.bloques else "Cerrar", key=f"{p}_cancelar"):
        estado.pop("propuesta_semana", None)
        comun.cerrar_dialogo()
        st.rerun()
    if propuesta.bloques and aceptar.button("Aprobar", type="primary", key=f"{p}_aprobar"):
        def aplicar() -> None:
            reparto.aplicar(propuesta, Almacen())
            estado.pop("propuesta_semana", None)

        comun.aplicar_y_cerrar(aplicar)


def mostrar_dialogo(factores: dict[str, float]) -> None:
    abierta, accion, id_, n = estado.get("dialogo") or (None, None, None, 0)
    if abierta not in (SECCION, PLANIFICAR):
        return

    def contenido() -> None:
        try:
            if abierta == PLANIFICAR:
                _planificar(n, factores)
                return
            actual = next((x for x in Almacen().pendientes() if x.id == id_), None)
            if accion == "Nueva":
                _formulario(None, n)
            elif actual is None:  # se borró mientras tanto
                comun.cerrar_dialogo()
            elif accion == "Eliminar":
                _eliminar(actual, n)
            else:
                _formulario(actual, n)
        except comun.ERRORES as fallo:
            st.error(vista.mensaje_de_error(fallo))

    titulos = {"Nueva": "Nueva tarea para repartir", "Editar": "Editar tarea para repartir",
               "Eliminar": "Eliminar tarea para repartir", "Planificar": "Planificar la semana"}
    comun.dialogo(titulos.get(accion, "Tareas para repartir"), contenido)
