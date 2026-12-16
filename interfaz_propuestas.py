"""Sugerencias en la vista semanal: la semana propuesta, los hábitos y lo aprendido.

Solo widgets y estado. Proponer y guardar le toca a `planificador.propuesta_semana`,
`planificador.habitos` y `planificador.preferencias`.
"""

from datetime import timedelta
from typing import Any

import streamlit as st

import interfaz_datos as comun
from planificador import dias_guardados, habitos, preferencias
from planificador import presentacion as vista
from planificador import propuesta_semana as propuestas
from planificador import semana
from planificador.almacen import Almacen

PROPONER = "proponer_semana"
HABITO = "habito"
DECISIONES = ["Aprobar", "Editar", "Rechazar"]

estado = st.session_state


def _abrir_propuesta() -> None:
    estado.pop("semana_propuesta", None)
    comun.abrir_dialogo(PROPONER, "Proponer")


def _cerrar() -> None:
    estado.pop("semana_propuesta", None)
    comun.cerrar_dialogo()
    st.rerun()


def _al_cambiar_uso() -> None:
    preferencias.usar(Almacen(), estado.usar_preferencias)


def seccion() -> None:
    st.subheader("Sugerencias")
    st.caption("Nada de esto se guarda ni se crea hasta que lo apruebes.")
    st.button("Proponer mi semana", key="proponer_mi_semana", on_click=_abrir_propuesta)
    try:
        almacen = Almacen()
        sugeridos = habitos.sugeridos(almacen, dias_guardados.reloj().date())
        aprendido = preferencias.descripcion(preferencias.leer(almacen))
        en_uso = preferencias.en_uso(almacen)
    except comun.ERRORES as fallo:
        st.error(f"No se pudieron leer tus datos guardados: {vista.mensaje_de_error(fallo)}")
        return

    for h in sugeridos:
        nombre, motivo, si, no = st.columns([3, 6, 3, 2], vertical_alignment="center")
        nombre.markdown(f"**{h.nombre}**")
        motivo.caption(h.motivo)
        si.button(
            "Convertir en tarea frecuente", key=f"habito_si_{h.clave}",
            on_click=comun.abrir_dialogo, args=(HABITO, "Convertir", h.clave),
        )
        no.button(
            "No sugerir", key=f"habito_no_{h.clave}",
            on_click=lambda clave=h.clave: habitos.rechazar(Almacen(), clave),
        )

    if aprendido:
        st.markdown("**Lo que he aprendido de tus cambios**")
        for linea in aprendido:
            st.text(linea)
        estado.setdefault("usar_preferencias", en_uso)
        with st.container(horizontal=True, vertical_alignment="center"):
            st.toggle("Usar lo aprendido", key="usar_preferencias", on_change=_al_cambiar_uso)
            st.button(
                "Olvidar lo aprendido", key="olvidar_preferencias",
                on_click=lambda: preferencias.olvidar(Almacen()),
            )


def _habito(clave: str, n: int) -> None:
    p = f"habito_dialogo_{n}"
    almacen = Almacen()
    habito = next(
        (h for h in habitos.sugeridos(almacen, dias_guardados.reloj().date()) if h.clave == clave),
        None,
    )
    if habito is None:
        comun.cerrar_dialogo()
        return
    dias = ", ".join(vista.DIAS_SEMANA[d] for d in sorted(habito.dias_semana))
    st.write(f"Se creará la tarea frecuente «{habito.nombre}».")
    lineas = [f"Días: {dias}", f"Duración: {habito.duracion / 2:g} h"]
    if habito.desde and habito.hasta:
        lineas.append(f"Entre las {habito.desde:%H:%M} y las {habito.hasta:%H:%M}")
    st.text("\n".join(lineas))
    st.caption(f"{habito.motivo} Después la puedes editar o eliminar en Tareas frecuentes.")
    aceptar, cancelar, _ = st.columns([2, 1, 1])
    if cancelar.button("Cancelar", key=f"{p}_cancelar"):
        comun.cerrar_dialogo()
        st.rerun()
    if aceptar.button("Crear tarea frecuente", type="primary", key=f"{p}_crear"):
        comun.aplicar_y_cerrar(lambda: habitos.convertir(habito, almacen))


def _resultado(resultado: propuestas.Resultado, p: str) -> None:
    st.success(f"Tareas guardadas: {len(resultado.guardados)}.")
    if resultado.no_entraron:
        st.warning("Estas no entraron:")
        for nombre, motivo in resultado.no_entraron:
            st.text(f"{nombre}: {motivo}")
    if st.button("Cerrar", key=f"{p}_cerrar"):
        _cerrar()


def _propuesta(n: int, factores: dict[str, float]) -> None:
    p = f"propuesta_dialogo_{n}"
    hoy = dias_guardados.reloj().date()
    if "semana_propuesta" not in estado:
        with st.spinner("Armando la propuesta..."):
            estado.semana_propuesta = propuestas.proponer(Almacen(), hoy, factores)
    actual = estado.semana_propuesta
    if isinstance(actual, propuestas.Resultado):
        _resultado(actual, p)
        return
    if not actual:
        st.info(
            "No tengo nada que proponerte todavía. Las propuestas salen de tus tareas para "
            "repartir y de lo que marcas como hecho varias semanas."
        )
        if st.button("Cerrar", key=f"{p}_cerrar"):
            _cerrar()
        return

    fechas = [hoy + timedelta(days=i + 1) for i in range(propuestas.DIAS)]
    aprobados: dict[str, propuestas.Aprobado] = {}
    descartados: set[str] = set()
    for i, e in enumerate(actual):
        with st.container(border=True):
            st.markdown(f"**{e.nombre}** · {semana.etiqueta(e.fecha)} · {e.duracion / 2:g} h")
            st.caption(e.motivo)
            decision = st.radio(
                f"Qué hago con {e.nombre}", DECISIONES, index=None, horizontal=True,
                label_visibility="collapsed", key=f"{p}_decision_{i}",
            )
            if decision == "Aprobar":
                aprobados[e.clave] = propuestas.Aprobado(e.fecha, e.duracion)
            elif decision == "Rechazar":
                descartados.add(e.clave)
            elif decision == "Editar":
                dia, horas = st.columns(2)
                fecha = dia.selectbox(
                    "Día", fechas, fechas.index(e.fecha) if e.fecha in fechas else 0,
                    format_func=semana.etiqueta, key=f"{p}_fecha_{i}",
                )
                duracion = horas.number_input(
                    "Duración (horas)", min_value=0.5, max_value=3.0, step=0.5,
                    value=e.duracion / 2, key=f"{p}_horas_{i}",
                )
                aprobados[e.clave] = propuestas.Aprobado(fecha, round(duracion * 2))
    st.caption(
        "Se guarda solo lo que apruebes o edites. Lo que rechaces no te lo vuelvo a proponer "
        "para ese día, y lo que dejes sin contestar queda para después."
    )
    aceptar, cancelar, _ = st.columns([2, 1, 1])
    if cancelar.button("Cancelar", key=f"{p}_cancelar"):
        _cerrar()
    if aceptar.button(
        "Guardar mis decisiones", type="primary", key=f"{p}_guardar",
        disabled=not (aprobados or descartados),
    ):
        with st.spinner("Comprobando que quepa..."):
            estado.semana_propuesta = propuestas.decidir(
                actual, aprobados, descartados, Almacen(), hoy, factores
            )
        st.rerun()


def mostrar_dialogo(factores: dict[str, float]) -> None:
    abierta, _, id_, n = estado.get("dialogo") or (None, None, None, 0)
    if abierta not in (PROPONER, HABITO):
        return

    def contenido() -> None:
        try:
            if abierta == HABITO:
                _habito(id_, n)
            else:
                _propuesta(n, factores)
        except comun.ERRORES as fallo:
            st.error(vista.mensaje_de_error(fallo))

    comun.dialogo(
        "Convertir en tarea frecuente" if abierta == HABITO else "Proponer mi semana", contenido
    )
