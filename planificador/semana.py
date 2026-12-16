"""La semana de lunes a domingo: qué hay en cada día y cómo se dibuja.

Los eventos y las pausas salen del día tal como está hoy; las tareas con hora,
del plan guardado de esa fecha. Nada de esto resuelve ni escribe.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta
from math import ceil, floor
from typing import Any

import altair as alt

from planificador import presentacion as vista
from planificador import rutina
from planificador.duraciones import id_original
from planificador.almacen import Almacen
from planificador.modelos import Dia
from planificador.tiempo import franja_a_horas_decimales, hora_a_franja

ABREVIATURAS = ("Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom")
OCUPADO = "Ocupado"
PAUSA = "Pausa"
TAREA = "Tarea"
HECHA = "Hecha"
TIPOS = [OCUPADO, PAUSA, TAREA, HECHA]
ALTO_HORA = 56  # píxeles por hora: un bloque de 30 min mide 28 y le cabe su nombre
JORNADA = (6, 22)  # lo que se ve con «todas las horas» o en una semana vacía


def lunes_de(fecha: date) -> date:
    return fecha - timedelta(days=fecha.weekday())


def etiqueta(fecha: date) -> str:
    return f"{ABREVIATURAS[fecha.weekday()]} {fecha.day}"


@dataclass(frozen=True)
class Bloque:
    """Algo que ocupa las franjas [inicio, fin) de una fecha."""

    fecha: date
    nombre: str
    tipo: str
    inicio: int
    fin: int
    id: str


@dataclass(frozen=True)
class DiaDeSemana:
    fecha: date
    bloques: list[Bloque] = field(default_factory=list)
    con_plan: bool = False
    pendientes: int = 0  # tareas del día que no tienen hora en ningún plan


def leer_dia(fecha: date, almacen: Almacen) -> DiaDeSemana:
    """Lo que se ve de esa fecha en la semana."""
    datos = rutina.armar_dia(fecha, almacen)
    dia = Dia.model_validate(datos)
    bloques = [Bloque(fecha, e.nombre, OCUPADO, e.inicio, e.fin, e.id) for e in dia.eventos]
    tareas = []
    for cruda, t in zip(datos["tareas"], dia.tareas):
        if rutina.es_pausa(cruda) and t.ventanas:
            a, b = t.ventanas[0]
            bloques.append(Bloque(fecha, t.nombre, PAUSA, a, b, t.id))
        else:
            tareas.append(t)

    registros = {h.id_tarea: h for h in almacen.hechas(fecha)}
    hechas = set(registros)
    guardado = almacen.plan_guardado(fecha)
    colocadas: set[str] = set()
    if guardado is not None:
        visible, plan = rutina.separar_pausas(guardado.dia, guardado.plan)
        nombres = {t.id: t.nombre for t in visible.tareas}
        presentes = {t.id for t in tareas} | hechas
        for a in plan.asignaciones:
            if id_original(a.id_tarea) not in presentes:
                continue  # se eliminó del día después de guardar
            colocadas.add(id_original(a.id_tarea))
            tipo = HECHA if id_original(a.id_tarea) in hechas else TAREA
            bloques.append(Bloque(fecha, nombres[a.id_tarea], tipo, a.inicio, a.fin, a.id_tarea))
    for h in registros.values():
        if h.id_tarea not in colocadas and h.inicio is not None:
            inicio = hora_a_franja(h.inicio)
            bloques.append(Bloque(fecha, h.nombre, HECHA, inicio, inicio + h.estimada, h.id_tarea))
    return DiaDeSemana(
        fecha,
        sorted(bloques, key=lambda b: (b.inicio, b.nombre)),
        con_plan=guardado is not None,
        pendientes=sum(t.id not in colocadas for t in tareas),
    )


def leer_semana(lunes: date, almacen: Almacen) -> list[DiaDeSemana]:
    return [leer_dia(lunes + timedelta(days=i), almacen) for i in range(7)]


def estado_del_dia(dia: DiaDeSemana) -> str:
    """Una línea para debajo del nombre del día."""
    cuantas = f"{dia.pendientes} sin hora"
    if not dia.con_plan:
        return f"Sin plan ({cuantas})" if dia.pendientes else "Sin plan"
    return f"Con plan ({cuantas})" if dia.pendientes else "Con plan"


def rango_de_horas(dias: list[DiaDeSemana], todas: bool = False) -> tuple[int, int]:
    """Horas enteras entre las que se dibuja la semana: por defecto, las que tienen algo."""
    bloques = [b for d in dias for b in d.bloques]
    if not bloques:
        return JORNADA
    desde = floor(min(franja_a_horas_decimales(b.inicio) for b in bloques))
    hasta = ceil(max(franja_a_horas_decimales(b.fin) for b in bloques))
    if todas:
        return min(JORNADA[0], desde), max(JORNADA[1], hasta)
    return desde, hasta


def grafico(dias: list[DiaDeSemana], oscuro: bool = False, todas_las_horas: bool = False) -> Any:
    """La semana como rejilla de calendario: días en horizontal y horas en vertical."""
    orden = [etiqueta(d.fecha) for d in dias]
    filas = [
        {
            "dia": etiqueta(b.fecha),
            "fecha": b.fecha.isoformat(),
            "nombre": b.nombre,
            "tipo": b.tipo,
            "desde": franja_a_horas_decimales(b.inicio),
            "hasta": franja_a_horas_decimales(b.fin),
            "centro": franja_a_horas_decimales(b.inicio) + 0.25,  # de su primera media hora
            "horario": vista._horario(b.inicio, b.fin, Dia(fecha=b.fecha).configuracion),
        }
        for d in dias
        for b in d.bloques
    ]
    inicio, fin = rango_de_horas(dias, todas_las_horas)
    x = alt.X(
        "dia:N",
        sort=orden,
        scale=alt.Scale(domain=orden, paddingInner=0.16),
        axis=alt.Axis(orient="top", labelAngle=0, title=None, ticks=False, domain=False),
    )
    escala_y = alt.Scale(domain=[fin, inicio], nice=False)
    eje_y = alt.Axis(
        title=None, values=list(range(inicio, fin + 1)), domain=False, ticks=False,
        labelExpr="(datum.value < 10 ? '0' : '') + datum.value + ':00'",
    )
    gris = "#6b7280" if oscuro else "#b4b4b4"
    colores = alt.Scale(
        domain=TIPOS,
        range=[gris, "#e8c36a", "#338ced" if oscuro else "#1b64be", "#5aa469"],
    )

    fondo = (
        alt.Chart(alt.Data(values=[
            {"dia": etiqueta(d.fecha), "fecha": d.fecha.isoformat(), "desde": inicio,
             "hasta": fin, "estado": estado_del_dia(d), "con_plan": d.con_plan}
            for d in dias
        ]))
        .mark_rect(stroke="#8884", strokeWidth=0.5)
        .encode(
            x=x,
            y=alt.Y("desde:Q", scale=escala_y, axis=eje_y),
            y2="hasta:Q",
            color=alt.value("#8881"),
            opacity=alt.condition("datum.con_plan", alt.value(0.25), alt.value(0.8)),
            tooltip=[alt.Tooltip("dia:N", title="Día"), alt.Tooltip("estado:N", title="Estado")],
        )
        .add_params(alt.selection_point(name="abrir", fields=["fecha"], on="click"))
    )
    capas = [fondo]
    if filas:
        base = alt.Chart(alt.Data(values=filas))
        detalle = [
            alt.Tooltip("nombre:N", title="Nombre"),
            alt.Tooltip("tipo:N", title="Tipo"),
            alt.Tooltip("horario:N", title="Horario"),
        ]
        capas.append(
            base.mark_rect(cornerRadius=4, yOffset=1, y2Offset=-1).encode(
                x=x,
                y=alt.Y("desde:Q", scale=escala_y, axis=eje_y),
                y2="hasta:Q",
                color=alt.Color(
                    "tipo:N", scale=colores,
                    legend=alt.Legend(orient="bottom", title=None, columns=4),
                ),
                tooltip=detalle,
            )
        )
        capas.append(
            base.mark_text(
                align="center", baseline="middle", fontSize=12,
                limit=alt.expr("bandwidth('x') - 10"),
            ).encode(
                x=x,
                y=alt.Y("centro:Q", scale=escala_y),
                text="nombre:N",
                # Letra oscura sobre los fondos claros (pausas y, en tema claro, lo ocupado).
                color=alt.condition(
                    alt.FieldOneOfPredicate("tipo", [PAUSA] if oscuro else [PAUSA, OCUPADO]),
                    alt.value("#1f2937"), alt.value("white"),
                ),
                tooltip=detalle,  # el nombre completo también al pasar por encima del texto
            )
        )
    return (
        alt.layer(*capas)
        .resolve_scale(color="independent")
        .properties(
            height=(fin - inicio) * ALTO_HORA,
            autosize=alt.AutoSizeParams(type="fit-x", contains="padding"),
        )
    )
