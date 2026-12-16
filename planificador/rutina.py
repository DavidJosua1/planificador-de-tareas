"""Arma el día de una fecha: lo guardado, más lo agregado a mano, menos lo quitado.

El resultado es el mismo diccionario que se lee de `datos/ejemplos`: lo valida
`Dia` y de ahí en adelante nadie distingue si salió de un JSON o de la base.
"""

from collections.abc import Collection
from datetime import date, datetime, time
from typing import Any

from planificador.almacen import Almacen, EventoSemanal, TareaFrecuente
from planificador.modelos import Configuracion, Dia, EventoFijo, Plan
from planificador.tiempo import hora_a_franja
from planificador.tope import rompe_el_tope

Datos = dict[str, Any]


def _tarea(recurrente: TareaFrecuente, fecha: date) -> Datos:
    tarea: Datos = {
        "id": f"recurrente-{recurrente.id}",
        "nombre": recurrente.nombre,
        "duracion": recurrente.duracion,
        "prioridad": recurrente.prioridad,
        "energia": recurrente.energia,
        "categoria": recurrente.categoria,
    }
    if recurrente.hora_plazo is not None:
        plazo = datetime.combine(fecha, recurrente.hora_plazo)
        tarea["plazo"] = plazo.isoformat(timespec="minutes")
        tarea["plazo_duro"] = recurrente.plazo_duro
    if recurrente.hora is not None:
        inicio = hora_a_franja(recurrente.hora)
        fin = inicio + recurrente.duracion
        # Clavada en su hora. El plazo es para que EDF la ubique antes que otras.
        return {
            **tarea,
            "obligatoria": True,
            "ventanas": [[inicio, fin]],
            "plazo": fin,
            "plazo_duro": True,
        }
    if recurrente.obligatoria:
        tarea["obligatoria"] = True
    if recurrente.desde is not None and recurrente.hasta is not None:
        tarea["ventanas"] = [
            [hora_a_franja(recurrente.desde, redondeo="arriba"), hora_a_franja(recurrente.hasta)]
        ]
    return tarea


# El prefijo viene de cuando todos los eventos fijos eran clases. Se conserva
# porque lo quitado de un día está anotado con este id.
_PREFIJO_EVENTO = "clase-"
_CATEGORIA_DESCANSO = "descanso"


def _evento(evento: EventoSemanal) -> Datos:
    return {
        "id": f"{_PREFIJO_EVENTO}{evento.id}",
        "nombre": evento.nombre,
        "inicio": f"{evento.inicio:%H:%M}",
        "fin": f"{evento.fin:%H:%M}",
    }


def _pausa(evento: Datos, num_franjas: int) -> Datos | None:
    """El evento como tarea de descanso clavada en su hora.

    Los eventos fijos cuentan como trabajo para el tope; una tarea de categoría
    "descanso", no. Devuelve None si el evento cae entero después del día.
    """
    franjas = _franjas(evento)
    fin = min(franjas.stop, num_franjas)
    if franjas.start >= fin:
        return None
    return {
        "id": evento["id"],
        "nombre": evento["nombre"],
        "duracion": fin - franjas.start,
        "prioridad": 3,
        "energia": "baja",
        "categoria": _CATEGORIA_DESCANSO,
        "obligatoria": True,
        "ventanas": [[franjas.start, fin]],
        # Sin plazo, EDF la dejaría para el final y otra tarea le quitaría la hora.
        "plazo": fin,
        "plazo_duro": True,
    }


def _es_de_hora_fija(tarea: Datos) -> bool:
    ventanas = tarea.get("ventanas") or []
    return (
        tarea["id"].startswith("recurrente-")
        and bool(tarea.get("obligatoria"))
        and bool(tarea.get("plazo_duro"))
        and len(ventanas) == 1
        and ventanas[0][1] - ventanas[0][0] == tarea["duracion"]
        and tarea.get("plazo") == ventanas[0][1]
    )


def es_pausa(tarea: Datos) -> bool:
    """Si esta tarea del día es en realidad un evento fijo de tipo pausa."""
    return (
        tarea["id"].startswith(_PREFIJO_EVENTO)
        and tarea.get("categoria") == _CATEGORIA_DESCANSO
    )


def separar_pausas(dia: Dia, plan: Plan) -> tuple[Dia, Plan]:
    """El día y su plan como se muestran y se simulan.

    Los descansos fijos vuelven a ser eventos, y las tareas de horario fijo pierden
    el plazo, que solo existe para el solver.

    Es lo que se muestra y lo que se simula: un almuerzo no tarda un 25 % más.
    """
    pausas = [t for t in dia.tareas if es_pausa(t.model_dump()) and t.ventanas]
    ids = {t.id for t in pausas}
    eventos = [
        *dia.eventos,
        *(
            EventoFijo(id=t.id, nombre=t.nombre, inicio=t.ventanas[0][0], fin=t.ventanas[0][1])
            for t in pausas
        ),
    ]
    tareas = [
        t.model_copy(update={"plazo": None, "plazo_duro": False})
        if _es_de_hora_fija(t.model_dump())
        else t
        for t in dia.tareas
        if t.id not in ids
    ]
    asignaciones = [a for a in plan.asignaciones if a.id_tarea not in ids]
    return (
        dia.model_copy(update={"tareas": tareas, "eventos": eventos}),
        plan.model_copy(update={"asignaciones": asignaciones}),
    )


def sin_hechas(datos: Datos, hechas: Collection[str]) -> Datos:
    """Copia del día sin esas tareas. Una dependencia ya hecha está cumplida y se quita."""
    tareas = []
    for tarea in datos.get("tareas", []):
        if tarea["id"] in hechas:
            continue
        if "depende_de" in tarea:
            tarea = {**tarea, "depende_de": [d for d in tarea["depende_de"] if d not in hechas]}
        tareas.append(tarea)
    return {**datos, "tareas": tareas}


def _franjas(evento: Datos) -> range:
    """Las franjas que ocupa un evento, con el mismo redondeo que `Dia`."""

    def franja(valor: str | int, redondeo: Any) -> int:
        if isinstance(valor, int):
            return valor
        return hora_a_franja(time.fromisoformat(valor), redondeo=redondeo)

    return range(franja(evento["inicio"], "abajo"), franja(evento["fin"], "arriba"))


def _cabe(tarea: Datos, ocupadas: set[int]) -> bool:
    """Si en alguna ventana de la tarea quedan seguidas las franjas que necesita."""
    for desde, hasta in tarea.get("ventanas") or []:
        libres = 0
        for franja in range(desde, hasta):
            libres = 0 if franja in ocupadas else libres + 1
            if libres >= tarea["duracion"]:
                return True
    return not tarea.get("ventanas")


def armar_con_avisos(fecha: date, almacen: Almacen) -> tuple[Datos, list[str]]:
    """El día de `fecha` y los choques entre lo agregado a mano y lo guardado.

    Incluye las recurrentes activas y los eventos fijos vigentes que tocan esa fecha, menos
    lo que se quitó de ese día, más lo agregado a mano. Lo agregado a mano nunca se
    descarta: si un evento suyo se solapa con uno guardado, ese día manda el suyo.
    """
    dia_semana = fecha.weekday()
    a_mano = almacen.agregados(fecha)
    quitados = almacen.quitados(fecha)
    avisos: list[str] = []

    semanales = [e for e in almacen.listar(EventoSemanal) if e.vigente_en(fecha)]
    num_franjas = Configuracion().num_franjas
    eventos = []
    pausas = []
    for semanal in semanales:
        evento = _evento(semanal)
        if evento["id"] in quitados["eventos"] | quitados["tareas"]:
            continue
        choque = next(
            (m for m in a_mano["eventos"] if set(_franjas(m)) & set(_franjas(evento))),
            None,
        )
        if choque is not None:
            avisos.append(
                f"«{evento['nombre']}» no aparece este día porque choca con "
                f"«{choque['nombre']}», que agregaste a mano."
            )
            continue
        pausa = _pausa(evento, num_franjas) if semanal.tipo == "pausa" else None
        if pausa is None:
            eventos.append(evento)
        else:
            pausas.append(pausa)
    eventos += a_mano["eventos"]
    eventos.sort(key=lambda e: _franjas(e).start)

    conf = Configuracion()
    de_eventos = {f for e in eventos for f in _franjas(e)}
    de_pausas = {f for p in pausas for f in range(*p["ventanas"][0])}
    de_fijas: set[int] = set()  # franjas de trabajo de las fijas ya aceptadas
    tomadas = de_eventos | de_pausas
    tareas = []
    for frecuente in almacen.listar(TareaFrecuente):
        if not frecuente.activa or frecuente.horario == "opcional":
            continue
        if dia_semana not in frecuente.dias_semana:
            continue
        tarea = _tarea(frecuente, fecha)
        if tarea["id"] in quitados["tareas"]:
            continue
        if frecuente.horario == "fijo":
            franjas = set(range(*tarea["ventanas"][0]))
            es_trabajo = frecuente.categoria not in conf.categorias_descanso
            if franjas & tomadas:
                avisos.append(
                    f"«{frecuente.nombre}» no entra este día: a las {frecuente.hora:%H:%M} "
                    "ya tienes otra cosa."
                )
                continue
            if es_trabajo and rompe_el_tope(de_fijas | franjas, de_eventos, conf):
                avisos.append(
                    f"«{frecuente.nombre}» no entra este día: a las {frecuente.hora:%H:%M} "
                    "quedaría pegada a más de 3 h de trabajo seguido."
                )
                continue
            tomadas |= franjas
            if es_trabajo:
                de_fijas |= franjas
        tareas.append(tarea)
    tareas += [*a_mano["tareas"], *pausas]
    ocupadas = {f for e in eventos for f in _franjas(e)}
    ocupadas |= de_pausas
    for tarea in a_mano["tareas"]:
        if not _cabe(tarea, ocupadas):
            avisos.append(
                f"«{tarea['nombre']}», que agregaste a mano, choca con tus eventos: "
                "en su horario no queda tiempo libre suficiente."
            )

    datos = sin_hechas(
        {"fecha": fecha.isoformat(), "eventos": eventos, "tareas": tareas},
        {h.id_tarea for h in almacen.hechas(fecha)},
    )
    # Una dependencia hacia algo que ya no está en el día no puede quedar colgando.
    presentes = {t["id"] for t in datos["tareas"]}
    datos["tareas"] = [
        {**t, "depende_de": [d for d in t["depende_de"] if d in presentes]}
        if "depende_de" in t
        else t
        for t in datos["tareas"]
    ]
    Dia.model_validate(datos)
    return datos, avisos


def armar_dia(fecha: date, almacen: Almacen) -> Datos:
    """El día de `fecha`, en el formato de los JSON y ya validado."""
    return armar_con_avisos(fecha, almacen)[0]
