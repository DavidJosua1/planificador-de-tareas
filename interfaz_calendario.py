"""Exportar e importar el calendario: botones y diálogos de la vista semanal.

Solo widgets y estado. El formato le toca a `planificador.calendario_ics` y a
`planificador.importar_ics`.
"""

from collections.abc import Sequence
from datetime import date
from typing import Any

import streamlit as st

import interfaz_datos as comun
from planificador import calendario_ics, dias_guardados, importar_ics
from planificador import presentacion as vista
from planificador import semana
from planificador.almacen import Almacen

EXPORTAR = "exportar"
IMPORTAR = "importar"
RECORDATORIOS = {
    None: "Sin recordatorio",
    5: "5 minutos antes",
    10: "10 minutos antes",
    15: "15 minutos antes",
    30: "30 minutos antes",
    60: "1 hora antes",
}

estado = st.session_state


def botones(dias: Sequence[semana.DiaDeSemana]) -> None:
    with st.container(horizontal=True):
        st.button(
            "Exportar a calendario", key="exportar_calendario",
            on_click=comun.abrir_dialogo, args=(EXPORTAR, "Exportar", dias[0].fecha.isoformat()),
        )
        st.button(
            "Importar calendario", key="importar_calendario",
            on_click=_abrir_importacion,
        )


def _abrir_importacion() -> None:
    estado.pop("importar_lectura", None)
    comun.abrir_dialogo(IMPORTAR, "Importar")


def _cerrar() -> None:
    estado.pop("importar_lectura", None)
    comun.cerrar_dialogo()
    st.rerun()


def _descripcion(p: importar_ics.Propuesta) -> str:
    horario = f"{p.inicio:%H:%M}-{p.fin:%H:%M}"
    if p.fecha is not None:
        cuando = f"{p.fecha:%d/%m/%Y}, {horario}"
    else:
        dias = ", ".join(semana.ABREVIATURAS[d] for d in sorted(p.dias_semana))
        cuando = f"cada {dias}, {horario}"
        if p.hasta:
            cuando += f", hasta el {p.hasta:%d/%m/%Y}"
    notas = f" ({'; '.join(p.notas)})" if p.notas else ""
    return f"{p.nombre} · {cuando}{notas}"


def _leer(texto: str) -> None:
    estado.importar_lectura = importar_ics.leer(texto, dias_guardados.reloj().date())


def _vista_previa(lectura: importar_ics.Lectura, p: str) -> None:
    elegidas = []
    for titulo, grupo in (
        ("Se agregan a Eventos fijos", [x for x in lectura.propuestas if x.fecha is None]),
        ("Se agregan a su día", [x for x in lectura.propuestas if x.fecha is not None]),
    ):
        if grupo:
            st.markdown(f"**{titulo}**")
        for x in grupo:
            i = lectura.propuestas.index(x)
            if st.checkbox(_descripcion(x), value=True, key=f"{p}_elegir_{i}"):
                elegidas.append(x)
    if not lectura.propuestas:
        st.info("No hay eventos que se puedan importar de ese calendario.")
    if lectura.descartados:
        with st.expander(f"No se pueden importar ({len(lectura.descartados)})"):
            for nombre, motivo in lectura.descartados:
                st.text(f"{nombre}: {motivo}")
    if lectura.pasados:
        st.caption(f"Eventos que ya pasaron y no se muestran: {lectura.pasados}.")
    st.caption("Nada se guarda hasta que pulses Importar.")
    aceptar, cancelar, _ = st.columns([1, 1, 2])
    if cancelar.button("Cancelar", key=f"{p}_cancelar"):
        _cerrar()
    if lectura.propuestas and aceptar.button("Importar", type="primary", key=f"{p}_confirmar"):
        importados, rechazados = importar_ics.aplicar(elegidas, Almacen())
        estado.importar_lectura = (importados, rechazados)
        st.rerun()


def _resultado(importados: int, rechazados: list[tuple[str, str]], p: str) -> None:
    st.success(f"Eventos importados: {importados}.")
    if rechazados:
        st.warning("Estos no entraron:")
        for nombre, motivo in rechazados:
            st.text(f"{nombre}: {motivo}")
    if st.button("Cerrar", key=f"{p}_cerrar"):
        _cerrar()


def _origen(p: str) -> None:
    almacen = Almacen()
    guardada = almacen.ajuste(importar_ics.CLAVE_URL)
    st.markdown("**Desde un archivo**")
    archivo = st.file_uploader("Archivo .ics", type=["ics"], key=f"{p}_archivo")
    if archivo is not None:
        _leer(archivo.getvalue().decode("utf-8", errors="replace"))
        st.rerun()

    st.markdown("**Desde Google Calendar**")
    if guardada:
        st.caption("Hay una dirección secreta guardada en este equipo.")
        with st.container(horizontal=True):
            traer = st.button("Traer eventos", type="primary", key=f"{p}_traer")
            if st.button("Olvidar la dirección", key=f"{p}_olvidar"):
                almacen.guardar_ajuste(importar_ics.CLAVE_URL, None)
                st.rerun()
        url, recordar = guardada, False
    else:
        url = st.text_input(
            "Dirección secreta en formato iCal", type="password", key=f"{p}_url",
            autocomplete="off",
            help="En Google Calendar: Configuración, tu calendario, Integrar el calendario. "
            "Da acceso de lectura a todo ese calendario: trátala como una contraseña.",
        )
        recordar = st.checkbox("Recordarla en este equipo", key=f"{p}_recordar")
        traer = st.button("Traer eventos", type="primary", key=f"{p}_traer")
    if traer:
        with st.spinner("Descargando..."):
            texto = importar_ics.descargar(url)
        _leer(texto)
        if recordar:
            almacen.guardar_ajuste(importar_ics.CLAVE_URL, importar_ics.validar_url(url))
        st.rerun()


def _importar(n: int) -> None:
    p = f"importar_dialogo_{n}"
    lectura = estado.get("importar_lectura")
    if lectura is None:
        _origen(p)
    elif isinstance(lectura, tuple):
        _resultado(*lectura, p)
    else:
        _vista_previa(lectura, p)


def _exportar(lunes: date, n: int) -> None:
    p = f"exportar_dialogo_{n}"
    dias = semana.leer_semana(lunes, Almacen())
    opciones = [None, *range(7)]
    elegido = st.selectbox(
        "Qué exportar", opciones, key=f"{p}_alcance",
        format_func=lambda i: "Toda la semana" if i is None else semana.etiqueta(dias[i].fecha),
    )
    solo_tareas = st.checkbox("Solo las tareas del plan", key=f"{p}_solo")
    recordatorio = st.selectbox(
        "Recordatorio", list(RECORDATORIOS), index=2, key=f"{p}_recordatorio",
        format_func=RECORDATORIOS.__getitem__,
    )
    elegidos = dias if elegido is None else [dias[elegido]]
    texto, cuantos = calendario_ics.exportar(
        elegidos, dias_guardados.reloj(), recordatorio, solo_tareas
    )
    sin_plan = [semana.etiqueta(d.fecha) for d in elegidos if d.pendientes]
    if sin_plan:
        st.warning(
            "Hay tareas sin hora, que no van en el archivo, en: " + ", ".join(sin_plan) +
            ". Planifica y guarda esos días para incluirlas."
        )
    if not cuantos:
        st.info("No hay nada que exportar ahí.")
    else:
        nombre = (
            f"semana-{lunes.isoformat()}.ics" if elegido is None
            else f"dia-{dias[elegido].fecha.isoformat()}.ics"
        )
        st.download_button(
            f"Descargar .ics ({cuantos} {'evento' if cuantos == 1 else 'eventos'})",
            texto, file_name=nombre, mime="text/calendar", type="primary", key=f"{p}_descargar",
        )
    if st.button("Cerrar", key=f"{p}_cerrar"):
        comun.cerrar_dialogo()
        st.rerun()


def mostrar_dialogo() -> None:
    abierta, _, id_, n = estado.get("dialogo") or (None, None, None, 0)
    if abierta not in (EXPORTAR, IMPORTAR):
        return

    def contenido() -> None:
        try:
            if abierta == EXPORTAR:
                _exportar(date.fromisoformat(id_), n)
            else:
                _importar(n)
        except comun.ERRORES as fallo:
            st.error(vista.mensaje_de_error(fallo))

    titulo = "Exportar a calendario" if abierta == EXPORTAR else "Importar calendario"
    comun.dialogo(titulo, contenido)
