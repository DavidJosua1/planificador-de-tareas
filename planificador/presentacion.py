"""Lo que muestra la interfaz, sin Streamlit: día editable, tablas y gráficos.

El día se guarda como un diccionario con el mismo formato que los JSON de
`datos/ejemplos` (plazos en ISO y horas de eventos como "HH:MM"). Así lo valida
`Dia`, igual que en la consola, y se puede descargar y volver a cargar tal cual.

Complejidad temporal: todo es lineal en el número de tareas, eventos y franjas,
salvo `comparar_solvers`, que cuesta lo que cuesten los cinco solvers.
"""

import json
import re
import unicodedata
from collections.abc import Collection, Mapping
from datetime import date, datetime, time
from typing import Any

import altair as alt
from pydantic import ValidationError

from planificador.algoritmos_curso.flujo_maximo import comprobar_factibilidad
from planificador.almacen import EventoSemanal, Hecha, TareaFrecuente
from planificador.ejecucion import (
    LIMITE_REPRODUCIBLE_S,
    SOLVERS,
    Ejecucion,
    con_modo_reproducible,
    resolver_dia,
)
from planificador.energia import curva_energia
from planificador.modelos import Configuracion, Dia, Plan
from planificador.objetivo import prioridad_omitida
from planificador.tiempo import (
    MINUTOS_POR_FRANJA,
    franja_a_fecha_hora,
    franja_a_hora,
    franja_a_horas_decimales,
    hora_a_franja,
)
from planificador.rutina import (
    PREFIJO_PAUSA,
    es_de_hora_fija,
    es_pausa,
    id_de_sugerencia,
    origen_guardado,
    pausa_del_dia,
)
from planificador.tope import rompe_el_tope
from planificador.validacion import analizar, detectar_ciclo, revisar_referencias

Datos = dict[str, Any]
Filas = list[dict[str, Any]]

MAX_TAREAS_CURSO = 10  # los solvers del curso son para días pequeños
LIMITE_NODOS_COMPARACION = 200_000
UMBRAL_RIESGO = 0.8

NOMBRES_SOLVER = {
    "cpsat": "CP-SAT",
    "edf": "EDF (voraz)",
    "backtracking": "Backtracking",
    "branch_and_bound": "Ramificación y poda",
    "las_vegas": "Las Vegas",
}

EN_RIESGO = "En riesgo"
A_TIEMPO = "A tiempo"
FUERA_DEL_PLAN = "Fuera del plan"
CORTADA_POR_NODOS = "CORTADA por límite de nodos"
CORTADA_POR_TIEMPO = "Cortada por tiempo"
COMPLETA = "Completa"

# Rampa de un solo tono. De aquí salen los colores del Gantt, la curva E(t) y el
# acento del tema (.streamlit/config.toml).
RAMPA_AZUL = (
    "#cce3fd", "#b6d5f8", "#9dc8f7", "#84b9f3", "#6aabf1", "#519ced", "#338ced",
    "#257de0", "#2370cd", "#1b64be", "#1757ac", "#0f4a96", "#0e3d7e",
)
# Energía ordinal de claro a oscuro; en tema oscuro se invierte para que lo más
# alto siga siendo lo que más resalta. El último color son los eventos fijos.
_TIPOS = ["baja", "media", "alta", "evento fijo"]
_COLORES = {
    False: ["#84b9f3", "#257de0", "#0f4a96", "#b5b5b5"],
    True: ["#1757ac", "#338ced", "#9dc8f7", "#6b6b6b"],
}
_COLOR_CURVA = {False: "#1b64be", True: "#338ced"}
_FILA_DE_EVENTOS = "Eventos fijos"
# Igual en los dos gráficos para que las horas coincidan. Es fijo, así que se deja
# poco: en una ventana estrecha los nombres largos se recortan.
_ANCHO_ETIQUETAS = 150


# --- El día editable ---------------------------------------------------------


def dia_vacio(fecha: date) -> Datos:
    """Un día sin tareas ni eventos."""
    return {"fecha": fecha.isoformat(), "eventos": [], "tareas": []}


def mensaje_de_error(error: Exception) -> str:
    """El motivo de un error de validación, sin la traza de pydantic."""
    if not isinstance(error, ValidationError):
        return str(error)
    mensajes = []
    for detalle in error.errors():
        lugar = ".".join(str(parte) for parte in detalle["loc"])
        mensaje = detalle["msg"].removeprefix("Value error, ")
        mensajes.append(f"{lugar}: {mensaje}" if lugar else mensaje)
    return "; ".join(mensajes)


def validar(datos: Datos) -> Dia:
    """El día que describen los datos. Lanza ValueError con un mensaje legible."""
    try:
        dia = Dia.model_validate(datos)
    except ValueError as error:
        raise ValueError(mensaje_de_error(error)) from error
    errores = revisar_referencias(dia.tareas, dia.eventos)
    if errores:
        raise ValueError("; ".join(errores))
    return dia


def a_json(datos: Datos) -> str:
    """El día en el formato de `datos/ejemplos`, para descargarlo."""
    return json.dumps(datos, ensure_ascii=False, indent=2) + "\n"


def nuevo_id(nombre: str, existentes: Collection[str], respaldo: str = "tarea") -> str:
    """Un id legible y sin tildes a partir del nombre, que no esté repetido."""
    sin_tildes = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode()
    base = re.sub(r"[^a-z0-9]+", "-", sin_tildes.lower()).strip("-") or respaldo
    candidato, n = base, 2
    while candidato in existentes:
        candidato, n = f"{base}-{n}", n + 1
    return candidato


def _ids(datos: Datos, lista: str) -> set[str]:
    return {elemento["id"] for elemento in datos.get(lista, [])}


def _inicio_del_dia(datos: Datos) -> time:
    return Configuracion.model_validate(datos.get("configuracion", {})).inicio_dia


def agregar_tarea(
    datos: Datos,
    nombre: str,
    horas: float,
    prioridad: int = 3,
    energia: str = "media",
    categoria: str = "general",
    plazo: datetime | None = None,
    plazo_duro: bool = False,
    obligatoria: bool = False,
    depende_de: list[str] | None = None,
    ventana: tuple[time, time] | None = None,
) -> Datos:
    """Copia de los datos con una tarea más. La duración se redondea a franjas."""
    nombre = nombre.strip()
    if not nombre:
        raise ValueError("la tarea necesita un nombre")
    tarea: dict[str, Any] = {
        "id": nuevo_id(nombre, _ids(datos, "tareas")),
        "nombre": nombre,
        "duracion": round(horas * 60 / MINUTOS_POR_FRANJA),
        "prioridad": prioridad,
        "energia": energia,
        "categoria": categoria.strip() or "general",
    }
    if plazo is not None:
        tarea["plazo"] = plazo.isoformat(timespec="minutes")
        tarea["plazo_duro"] = plazo_duro
    if obligatoria:
        tarea["obligatoria"] = True
    if depende_de:
        tarea["depende_de"] = list(depende_de)
    if ventana is not None:
        inicio_dia = _inicio_del_dia(datos)
        desde = max(0, hora_a_franja(ventana[0], inicio_dia, "arriba"))
        hasta = hora_a_franja(ventana[1], inicio_dia, "abajo")
        if hasta <= desde:
            raise ValueError("el horario permitido debe terminar después de empezar")
        tarea["ventanas"] = [[desde, hasta]]
    nuevos = {**datos, "tareas": [*datos.get("tareas", []), tarea]}
    validar(nuevos)
    return nuevos


def agregar_evento(datos: Datos, nombre: str, inicio: time, fin: time) -> Datos:
    """Copia de los datos con un evento fijo más."""
    nombre = nombre.strip()
    if not nombre:
        raise ValueError("el evento necesita un nombre")
    inicio_dia = _inicio_del_dia(datos)
    if hora_a_franja(inicio, inicio_dia) < 0:
        raise ValueError(f"el día empieza a las {inicio_dia:%H:%M}")
    if fin <= inicio:
        raise ValueError("el evento debe terminar después de empezar")
    evento = {
        "id": nuevo_id(nombre, _ids(datos, "eventos"), respaldo="evento"),
        "nombre": nombre,
        "inicio": f"{inicio:%H:%M}",
        "fin": f"{fin:%H:%M}",
    }
    nuevos = {**datos, "eventos": [*datos.get("eventos", []), evento]}
    validar(nuevos)
    return nuevos


def quitar_tarea(datos: Datos, id_tarea: str) -> Datos:
    """Copia sin la tarea; las que dependían de ella dejan de hacerlo."""
    tareas = []
    for tarea in datos.get("tareas", []):
        if tarea["id"] == id_tarea:
            continue
        if id_tarea in tarea.get("depende_de", []):
            tarea = {**tarea, "depende_de": [d for d in tarea["depende_de"] if d != id_tarea]}
        tareas.append(tarea)
    return {**datos, "tareas": tareas}


def quitar_evento(datos: Datos, id_evento: str) -> Datos:
    """Copia sin el evento."""
    return {**datos, "eventos": [e for e in datos.get("eventos", []) if e["id"] != id_evento]}


def valores_de_tarea(datos: Datos, id_tarea: str) -> dict[str, Any]:
    """Los campos de una tarea del día como los pide su formulario.

    `plazo` es (momento, es_duro) y `ventana` es (desde, hasta), o None. Una tarea de
    horario fijo trae su `hora` y no tiene ni plazo ni ventana que editar.
    """
    dia = validar(datos)
    tarea = next(t for t in dia.tareas if t.id == id_tarea)
    escrita = next(t for t in datos["tareas"] if t["id"] == id_tarea)
    inicio_dia = dia.configuracion.inicio_dia
    valores: dict[str, Any] = {
        "nombre": tarea.nombre,
        "horas": _horas(tarea.duracion),
        "prioridad": tarea.prioridad,
        "energia": tarea.energia,
        "categoria": tarea.categoria,
        "depende_de": list(tarea.depende_de),
        "obligatoria": tarea.obligatoria,
        "plazo": None,
        "ventana": None,
        "hora": None,
    }
    if es_de_hora_fija(tarea.model_dump()):
        valores["hora"] = franja_a_hora(tarea.ventanas[0][0], inicio_dia)
        return valores
    if tarea.plazo is not None:
        plazo = escrita["plazo"]
        momento = (
            datetime.fromisoformat(plazo)
            if isinstance(plazo, str)
            else franja_a_fecha_hora(tarea.plazo, dia.fecha, inicio_dia)
        )
        valores["plazo"] = (momento, tarea.plazo_duro)
    if tarea.ventanas:
        desde, hasta = tarea.ventanas[0]
        valores["ventana"] = (franja_a_hora(desde, inicio_dia), franja_a_hora(hasta, inicio_dia))
    return valores


def editar_tarea(datos: Datos, id_tarea: str, cambios: Mapping[str, Any]) -> Datos:
    """Copia de los datos con esos campos de la tarea cambiados.

    `cambios` usa las claves de `valores_de_tarea` y solo trae lo que se tocó: lo demás
    se conserva tal como estaba escrito, aunque el formulario no sepa representarlo.
    """
    tarea = dict(next(t for t in datos["tareas"] if t["id"] == id_tarea))
    inicio_dia = _inicio_del_dia(datos)
    if "nombre" in cambios:
        tarea["nombre"] = cambios["nombre"].strip()
        if not tarea["nombre"]:
            raise ValueError("la tarea necesita un nombre")
    if "horas" in cambios:
        tarea["duracion"] = round(cambios["horas"] * 60 / MINUTOS_POR_FRANJA)
    for campo in ("prioridad", "energia", "obligatoria"):
        if campo in cambios:
            tarea[campo] = cambios[campo]
    if "categoria" in cambios:
        tarea["categoria"] = cambios["categoria"].strip() or "general"
    if "depende_de" in cambios:
        tarea["depende_de"] = list(cambios["depende_de"])
    if "plazo" in cambios:
        tarea.pop("plazo", None)
        tarea.pop("plazo_duro", None)
        if cambios["plazo"] is not None:
            momento, duro = cambios["plazo"]
            tarea["plazo"] = momento.isoformat(timespec="minutes")
            tarea["plazo_duro"] = duro
    if "ventana" in cambios:
        tarea.pop("ventanas", None)
        if cambios["ventana"] is not None:
            desde = max(0, hora_a_franja(cambios["ventana"][0], inicio_dia, "arriba"))
            hasta = hora_a_franja(cambios["ventana"][1], inicio_dia, "abajo")
            if hasta <= desde:
                raise ValueError("el horario permitido debe terminar después de empezar")
            tarea["ventanas"] = [[desde, hasta]]
    valores = valores_de_tarea(datos, id_tarea)
    if valores["hora"] is not None and {"hora", "horas"} & cambios.keys():
        desde = hora_a_franja(cambios.get("hora", valores["hora"]), inicio_dia)
        hasta = desde + tarea["duracion"]
        configuracion = Configuracion.model_validate(datos.get("configuracion", {}))
        if desde < 0 or hasta > configuracion.num_franjas:
            raise ValueError("la tarea no cabe en el día a esa hora")
        _exigir_libre(datos, id_tarea, desde, hasta)
        tarea |= {"ventanas": [[desde, hasta]], "plazo": hasta}
    nuevos = {**datos, "tareas": [tarea if t["id"] == id_tarea else t for t in datos["tareas"]]}
    ciclo = detectar_ciclo(validar(nuevos).tareas)
    if ciclo:
        nombres = {t["id"]: t["nombre"] for t in nuevos["tareas"]}
        raise ValueError(
            "las dependencias forman un ciclo: " + " → ".join(nombres[i] for i in ciclo)
        )
    return nuevos


def agregar_sugerencia(
    datos: Datos, frecuente: TareaFrecuente, horas: float, hora: time | None
) -> Datos:
    """Copia de los datos con la tarea frecuente agregada al día.

    Sin `hora`, la ubica el solver, con la ventana y el plazo de la tarea frecuente. Con
    `hora`, queda clavada ahí como una tarea de horario fijo, y se rechaza si pisa algo
    que ya tiene hora, si rompe el tope o si termina después de su plazo duro.
    """
    plazo = ventana = None
    if hora is None:
        if frecuente.hora_plazo:
            plazo = datetime.combine(date.fromisoformat(datos["fecha"]), frecuente.hora_plazo)
        if frecuente.desde and frecuente.hasta:
            ventana = (frecuente.desde, frecuente.hasta)
    nuevos = agregar_tarea(
        datos, frecuente.nombre, horas,
        prioridad=frecuente.prioridad, energia=frecuente.energia, categoria=frecuente.categoria,
        plazo=plazo, plazo_duro=frecuente.plazo_duro, ventana=ventana,
    )
    tarea = nuevos["tareas"][-1]
    tarea["id"] = nuevo_id(id_de_sugerencia(frecuente), _ids(datos, "tareas"))
    if hora is None:
        return nuevos

    inicio_dia = _inicio_del_dia(datos)
    conf = Configuracion.model_validate(datos.get("configuracion", {}))
    desde = hora_a_franja(hora, inicio_dia)
    hasta = desde + tarea["duracion"]
    if desde < 0 or hasta > conf.num_franjas:
        raise ValueError("la tarea no cabe en el día a esa hora")
    if frecuente.plazo_duro and frecuente.hora_plazo:
        if hasta > hora_a_franja(frecuente.hora_plazo, inicio_dia):
            raise ValueError(f"terminaría después de su plazo ({frecuente.hora_plazo:%H:%M})")
    _exigir_libre(datos, None, desde, hasta)
    dia = validar(datos)
    de_fijas: set[int] = set()
    for otra in dia.tareas:
        escrita = otra.model_dump()
        if es_pausa(escrita) or not es_de_hora_fija(escrita):
            continue
        suyas = set(range(*otra.ventanas[0]))
        if suyas & set(range(desde, hasta)):
            raise ValueError(f"se solapan: a esa hora ya tienes «{otra.nombre}»")
        if otra.categoria not in conf.categorias_descanso:
            de_fijas |= suyas
    de_eventos = {f for e in dia.eventos for f in range(e.inicio, e.fin)}
    if tarea["categoria"] not in conf.categorias_descanso and rompe_el_tope(
        de_fijas | set(range(desde, hasta)), de_eventos, conf
    ):
        raise ValueError("a esa hora quedaría con más de 3 h de trabajo seguido")
    tarea |= {"obligatoria": True, "ventanas": [[desde, hasta]], "plazo": hasta, "plazo_duro": True}
    validar(nuevos)
    return nuevos


def _exigir_libre(datos: Datos, id_propio: str | None, desde: int, hasta: int) -> None:
    """Falla si [desde, hasta) pisa un evento o una pausa del día que no sea `id_propio`."""
    for evento in eventos_del_dia(datos):
        if evento["id"] != id_propio and evento["desde"] < hasta and desde < evento["hasta"]:
            raise ValueError(f"se solapan: a esa hora ya tienes «{evento['nombre']}»")


def eventos_del_dia(datos: Datos) -> Filas:
    """Los eventos y las pausas del día, en orden de hora y con sus franjas."""
    dia = validar(datos)
    filas = [
        {"id": e.id, "nombre": e.nombre, "tipo": "ocupado", "desde": e.inicio, "hasta": e.fin}
        for e in dia.eventos
    ]
    escritas = {t["id"]: t for t in datos.get("tareas", [])}
    for tarea in dia.tareas:
        if es_pausa(escritas[tarea.id]) and tarea.ventanas:
            desde, hasta = tarea.ventanas[0]
            filas.append(
                {"id": tarea.id, "nombre": tarea.nombre, "tipo": "pausa",
                 "desde": desde, "hasta": hasta}
            )
    return sorted(filas, key=lambda f: f["desde"])


def guardar_evento_del_dia(
    datos: Datos,
    id_evento: str | None,
    nombre: str,
    inicio: time,
    fin: time,
    tipo: str | None,
) -> Datos:
    """Copia de los datos con el evento o la pausa creados (sin id) o editados.

    Un evento de tipo pausa se escribe como tarea de descanso (ver `rutina`).
    """
    nombre = nombre.strip()
    if not nombre:
        raise ValueError("el evento necesita un nombre")
    if tipo is None:
        raise ValueError("elige el tipo de evento")
    inicio_dia = _inicio_del_dia(datos)
    if hora_a_franja(inicio, inicio_dia) < 0:
        raise ValueError(f"el día empieza a las {inicio_dia:%H:%M}")
    if fin <= inicio:
        raise ValueError("el evento debe terminar después de empezar")
    desde = hora_a_franja(inicio, inicio_dia)
    hasta = hora_a_franja(fin, inicio_dia, "arriba")
    _exigir_libre(datos, id_evento, desde, hasta)

    eventos = [e for e in datos.get("eventos", []) if e["id"] != id_evento]
    tareas = [t for t in datos.get("tareas", []) if t["id"] != id_evento]
    ids = _ids(datos, "eventos") | _ids(datos, "tareas")
    if tipo == "pausa":
        configuracion = Configuracion.model_validate(datos.get("configuracion", {}))
        hasta = min(hasta, configuracion.num_franjas)
        if desde >= hasta:
            raise ValueError("la pausa queda fuera del día")
        id_ = id_evento
        if id_ is None or not (id_.startswith(PREFIJO_PAUSA) or origen_guardado(id_)):
            id_ = PREFIJO_PAUSA + nuevo_id(
                nombre, {i.removeprefix(PREFIJO_PAUSA) for i in ids}, respaldo="pausa"
            )
        tareas.append(pausa_del_dia(id_, nombre, desde, hasta))
    else:
        id_ = id_evento or nuevo_id(nombre, ids, respaldo="evento")
        eventos.append(
            {"id": id_, "nombre": nombre, "inicio": f"{inicio:%H:%M}", "fin": f"{fin:%H:%M}"}
        )
    nuevos = {**datos, "eventos": eventos, "tareas": tareas}
    validar(nuevos)
    return nuevos


# --- Lo guardado -------------------------------------------------------------

DIAS_SEMANA = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")


def _horas(franjas: float) -> float:
    return round(franjas * MINUTOS_POR_FRANJA / 60, 2)


def resumen_de_tarea(tarea: TareaFrecuente) -> str:
    """Cuándo entra la tarea y cuánto dura, en una línea."""
    partes = [f"{_horas(tarea.duracion):g} h"]
    if tarea.dias_semana:
        partes.append(dias_en_palabras(tarea.dias_semana))
    else:
        partes.append("no se repite")
    if tarea.hora:
        partes.append(f"a las {tarea.hora:%H:%M}")
    elif tarea.horario == "opcional":
        partes.append("opcional")
    else:
        partes.append("flexible")
    if tarea.desde and tarea.hasta:
        partes.append(f"entre {tarea.desde:%H:%M} y {tarea.hasta:%H:%M}")
    if tarea.hora_plazo:
        partes.append(f"vence a las {tarea.hora_plazo:%H:%M}")
    if not tarea.activa:
        partes.append("desactivada")
    return " · ".join(partes)


def efecto_de_eliminar_tarea(tarea: TareaFrecuente) -> str:
    """Qué deja de pasar si se elimina la tarea frecuente."""
    if tarea.dias_semana and tarea.horario != "opcional":
        efecto = f"se quita de todos los {dias_en_palabras(tarea.dias_semana, plural=True)}"
    else:
        efecto = "deja de estar en tus tareas frecuentes"
    return f"«{tarea.nombre}» {efecto}. Lo que agregaste a mano no se toca."


def texto_de_vigencia(evento: EventoSemanal) -> str:
    """Entre qué fechas vale el evento, en palabras."""
    desde, hasta = evento.vigente_desde, evento.vigente_hasta
    if desde and hasta:
        return f"Del {desde:%d/%m/%Y} al {hasta:%d/%m/%Y}"
    if desde:
        return f"Desde el {desde:%d/%m/%Y}"
    if hasta:
        return f"Hasta el {hasta:%d/%m/%Y}"
    return "Siempre"


def dias_en_palabras(dias: Collection[int], plural: bool = False) -> str:
    """Los días de la semana como se dirían: "lunes, martes y jueves"."""
    nombres = [DIAS_SEMANA[d].lower() for d in sorted(dias)]
    if plural:
        nombres = [n if n.endswith("s") else f"{n}s" for n in nombres]
    if len(nombres) < 2:
        return "".join(nombres)
    return f"{', '.join(nombres[:-1])} y {nombres[-1]}"


def efecto_de_eliminar(evento: EventoSemanal) -> str:
    """Qué deja de pasar si se elimina el evento."""
    dias = dias_en_palabras(evento.dias_semana, plural=True)
    texto = f"«{evento.nombre}» se quita de todos los {dias}"
    vigencia = texto_de_vigencia(evento)
    if vigencia != "Siempre":
        texto += f" ({vigencia[0].lower()}{vigencia[1:]})"
    return texto + ". Lo que agregaste a mano no se toca."


def tabla_de_hechas(hechas: list[Hecha]) -> Filas:
    """Una fila por tarea hecha: lo estimado frente a lo real."""
    return [
        {
            "Fecha": f"{h.fecha:%d/%m/%Y}",
            "Tarea hecha": h.nombre,
            "Categoría": h.categoria,
            "Estimada (h)": _horas(h.estimada),
            "Real (h)": _horas(h.real),
        }
        for h in hechas
    ]


# --- Tablas ------------------------------------------------------------------


def _hora(franja: int, configuracion: Configuracion) -> str:
    return franja_a_hora(franja, configuracion.inicio_dia).strftime("%H:%M")


def _horario(inicio: int, fin: int, configuracion: Configuracion) -> str:
    return f"{_hora(inicio, configuracion)}-{_hora(fin, configuracion)}"


def tabla_de_tareas(datos: Datos) -> Filas:
    """Las tareas como se escribieron (el plazo sin redondear a franjas)."""
    dia = validar(datos)
    nombres = {t.id: t.nombre for t in dia.tareas}
    filas = []
    for tarea, escrita in zip(dia.tareas, datos.get("tareas", [])):
        plazo = escrita.get("plazo")
        if isinstance(plazo, str):
            vence = datetime.fromisoformat(plazo).strftime("%d/%m %H:%M")
        elif tarea.plazo is not None:
            vence = franja_a_fecha_hora(
                tarea.plazo, dia.fecha, dia.configuracion.inicio_dia
            ).strftime("%d/%m %H:%M")
        else:
            vence = ""
        filas.append(
            {
                "Tarea": tarea.nombre,
                "Duración (h)": tarea.duracion * MINUTOS_POR_FRANJA / 60,
                "Prioridad": tarea.prioridad,
                "Energía": tarea.energia,
                "Categoría": tarea.categoria,
                "Plazo": f"{vence} (duro)" if vence and tarea.plazo_duro else vence,
                "Obligatoria": "sí" if tarea.obligatoria else "no",
                "Depende de": ", ".join(nombres[d] for d in tarea.depende_de),
                "Horario permitido": ", ".join(
                    _horario(a, b, dia.configuracion) for a, b in tarea.ventanas or []
                ),
            }
        )
    return filas


def tabla_de_eventos(dia: Dia) -> Filas:
    """Los eventos fijos en orden de hora."""
    return [
        {
            "Evento fijo": e.nombre,
            "Inicio": _hora(e.inicio, dia.configuracion),
            "Fin": _hora(e.fin, dia.configuracion),
        }
        for e in sorted(dia.eventos, key=lambda e: e.inicio)
    ]


def filas_de_riesgo(
    dia: Dia, plan: Plan, riesgo: Mapping[str, float], umbral: float = UMBRAL_RIESGO
) -> Filas:
    """Probabilidad de cada plazo, de la más comprometida a la más segura."""
    por_id = {t.id: t for t in dia.tareas}
    en_el_plan = {a.id_tarea for a in plan.asignaciones}
    filas = []
    for i, probabilidad in sorted(riesgo.items(), key=lambda par: (par[1], par[0])):
        if i not in en_el_plan:
            estado = FUERA_DEL_PLAN
        else:
            estado = EN_RIESGO if probabilidad < umbral else A_TIEMPO
        vence = franja_a_fecha_hora(por_id[i].plazo, dia.fecha, dia.configuracion.inicio_dia)
        filas.append(
            {
                "Tarea": por_id[i].nombre,
                "Vence": vence.strftime("%d/%m %H:%M"),
                "Probabilidad": probabilidad,
                "Estado": estado,
            }
        )
    return filas


def causa_de_omision(motivo: str) -> str:
    """Resume en una palabra o dos el motivo que dio el solver."""
    for fragmento, causa in (
        ("La quitaste", "La quitaste"),
        ("tope de", "Tope de trabajo seguido"),
        ("antes de su plazo", "Plazo"),
        ("depende", "Dependencia"),
        ("ventanas", "Horario"),
        ("eventos fijos", "Horario"),
        ("el día solo tiene", "Horario"),
    ):
        if fragmento in motivo:
            return causa
    return "Falta de espacio"


def filas_de_omitidas(dia: Dia, plan: Plan) -> Filas:
    """Las tareas que quedaron fuera, con su causa y el motivo completo."""
    nombres = {t.id: t.nombre for t in dia.tareas}
    return [
        {"Tarea": nombres[i], "Causa": causa_de_omision(motivo), "Motivo": motivo}
        for i, motivo in plan.omitidas.items()
    ]


def explicacion_de_flujo(dia: Dia) -> str | None:
    """El corte mínimo, si el flujo máximo demuestra que las obligatorias no caben."""
    validacion = analizar(dia.tareas, dia.eventos, dia.configuracion)
    if not validacion.es_valido:
        return None
    flujo = comprobar_factibilidad(dia.tareas, dia.eventos, dia.configuracion, validacion)
    return flujo.explicacion(dia.tareas, dia.configuracion)


# --- Los cinco solvers -------------------------------------------------------


def comparar_solvers(dia: Dia, limite_nodos: int = LIMITE_NODOS_COMPARACION) -> list[Ejecucion]:
    """Resuelve el mismo día con los cinco solvers. Solo para días pequeños."""
    if len(dia.tareas) > MAX_TAREAS_CURSO:
        raise ValueError(
            f"los solvers del curso son para días de hasta {MAX_TAREAS_CURSO} tareas"
        )
    return [resolver_dia(dia, solver, limite_nodos) for solver in SOLVERS]


def como_termino(ejecucion: Ejecucion) -> str:
    """Si la corrida llegó al final o la cortó un límite."""
    if ejecucion.cortada_por_nodos:
        return CORTADA_POR_NODOS
    if ejecucion.solver == "cpsat" and ejecucion.plan.estado == "FEASIBLE":
        return CORTADA_POR_TIEMPO
    return COMPLETA


def filas_de_comparacion(dia: Dia, ejecuciones: list[Ejecucion]) -> Filas:
    """Una fila por solver. Las celdas sin dato se muestran como "—"."""

    def texto(valor: int | None) -> str:
        return "—" if valor is None else f"{valor:,}".replace(",", " ")

    filas = []
    for e in ejecuciones:
        hay_plan = e.plan.estado in ("OPTIMAL", "FEASIBLE")
        inicios = {a.id_tarea: a.inicio for a in e.plan.asignaciones}
        filas.append(
            {
                "Solver": NOMBRES_SOLVER[e.solver],
                "Corrida": como_termino(e),
                "Estado": e.plan.estado,
                "Tiempo (s)": round(e.segundos, 3),
                "Nodos": texto(e.nodos),
                "Reinicios": texto(e.reinicios),
                "Prioridad omitida": texto(
                    prioridad_omitida(dia.tareas, inicios) if hay_plan else None
                ),
                "Costo": texto(e.plan.costo),
                "Tareas fuera": texto(len(e.plan.omitidas) if hay_plan else None),
            }
        )
    return filas


# --- Gráficos ----------------------------------------------------------------


def filas_del_gantt(
    dia: Dia, plan: Plan, riesgo: Mapping[str, float] | None = None
) -> Filas:
    """Una barra por evento fijo y por tarea asignada, en orden de hora.

    Los eventos comparten la primera fila; cada tarea tiene la suya.
    """
    riesgo = riesgo or {}
    c = dia.configuracion
    por_id = {t.id: t for t in dia.tareas}
    repetidos = {n for n in (t.nombre for t in dia.tareas)
                 if sum(t.nombre == n for t in dia.tareas) > 1 or n == _FILA_DE_EVENTOS}

    def barra(fila: str, nombre: str, inicio: int, fin: int, tipo: str, **mas: str) -> dict:
        return {
            "fila": fila,
            "nombre": nombre,
            "inicio": franja_a_horas_decimales(inicio, c.inicio_dia),
            "fin": franja_a_horas_decimales(fin, c.inicio_dia),
            "horario": _horario(inicio, fin, c),
            "tipo": tipo,
            "prioridad": mas.get("prioridad", "—"),
            "probabilidad": mas.get("probabilidad", "—"),
        }

    filas = [
        barra(_FILA_DE_EVENTOS, e.nombre, e.inicio, e.fin, "evento fijo")
        for e in sorted(dia.eventos, key=lambda e: e.inicio)
    ]
    for a in sorted(plan.asignaciones, key=lambda a: a.inicio):
        tarea = por_id[a.id_tarea]
        fila = f"{tarea.nombre} ({tarea.id})" if tarea.nombre in repetidos else tarea.nombre
        probabilidad = f"{100 * riesgo[tarea.id]:.0f} %" if tarea.id in riesgo else "—"
        filas.append(
            barra(
                fila,
                tarea.nombre,
                a.inicio,
                a.fin,
                tarea.energia,
                prioridad=str(tarea.prioridad),
                probabilidad=probabilidad,
            )
        )
    return filas


def puntos_de_energia(configuracion: Configuracion) -> Filas:
    """E(t) franja por franja: el mismo valor que usa el solver."""
    return [
        {
            "hora": franja_a_horas_decimales(f, configuracion.inicio_dia),
            "hasta": franja_a_horas_decimales(f + 1, configuracion.inicio_dia),
            "horario": _horario(f, f + 1, configuracion),
            "energia": round(valor, 3),
        }
        for f, valor in enumerate(curva_energia(configuracion))
    ]


def _sin_marco(grafico: Any) -> Any:
    """Fondo transparente y sin borde: el marco lo pone la interfaz."""
    return grafico.configure(background="transparent").configure_view(strokeWidth=0)


def graficos_del_plan(
    dia: Dia, plan: Plan, riesgo: Mapping[str, float] | None = None, oscuro: bool = False
) -> tuple[alt.Chart, alt.LayerChart]:
    """Línea de tiempo coloreada por energía requerida y la curva E(t) para ponerle debajo.

    Son dos gráficos porque Streamlit recorta los concatenados al ajustarlos al
    ancho. Se alinean con el mismo eje de horas y el mismo margen izquierdo.
    """
    c = dia.configuracion
    barras = filas_del_gantt(dia, plan, riesgo)
    energia = puntos_de_energia(c)

    desde = franja_a_horas_decimales(0, c.inicio_dia)
    hasta = max(
        [franja_a_horas_decimales(c.num_franjas, c.inicio_dia), *(b["fin"] for b in barras)]
    )
    escala_horas = alt.Scale(domain=[desde, hasta], nice=False, zero=False)
    def eje_horas(cuadricula: bool) -> alt.Axis:
        return alt.Axis(
            values=list(range(int(-(-desde // 1)), int(hasta) + 1)),
            labelExpr=(
                "format(floor(datum.value) % 24, '02') + ':' + "
                "format(floor((datum.value % 1) * 60), '02')"
            ),
            title=None,
            labelOverlap=True,
            labelFlush=True,
            domain=False,
            ticks=False,
            grid=cuadricula,
            gridOpacity=0.5,
        )

    def eje_y(**mas: Any) -> alt.Axis:
        return alt.Axis(
            minExtent=_ANCHO_ETIQUETAS,
            maxExtent=_ANCHO_ETIQUETAS,
            labelLimit=_ANCHO_ETIQUETAS - 10,
            domain=False,
            ticks=False,
            **mas,
        )

    orden = list(dict.fromkeys(b["fila"] for b in barras))
    gantt = (
        alt.Chart(alt.Data(values=barras))
        .mark_bar(cornerRadius=0, stroke="#1f2430", strokeWidth=1.5)
        .encode(
            # La única cuadrícula del Gantt: las horas.
            x=alt.X("inicio:Q", scale=escala_horas, axis=eje_horas(True)),
            x2="fin:Q",
            y=alt.Y(
                "fila:N",
                sort=orden,
                axis=eje_y(title=None, grid=False),
                scale=alt.Scale(paddingInner=0.25),
            ),
            color=alt.Color(
                "tipo:N",
                scale=alt.Scale(domain=_TIPOS, range=_COLORES[oscuro]),
                # Dos columnas para que no se corte en una ventana estrecha.
                legend=alt.Legend(title="Energía requerida", orient="top", columns=2),
            ),
            tooltip=[
                alt.Tooltip("nombre:N", title="Tarea"),
                alt.Tooltip("horario:N", title="Horario"),
                alt.Tooltip("tipo:N", title="Energía"),
                alt.Tooltip("prioridad:N", title="Prioridad"),
                alt.Tooltip("probabilidad:N", title="Cumple el plazo"),
            ],
        )
        .properties(height=alt.Step(30))
    )

    base = alt.Chart(alt.Data(values=energia))
    y_energia = alt.Y(
        "energia:Q",
        scale=alt.Scale(domain=[0, 1]),
        # Sin título en el eje: correría el área y dejaría de coincidir con el Gantt.
        axis=eje_y(title=None, values=[0, 0.3, 0.6, 0.9], grid=True, gridOpacity=0.5),
    )
    # La curva es escalonada: el último punto se repite para cerrar la franja final.
    cierre = [*energia, {**energia[-1], "hora": energia[-1]["hasta"]}]
    linea = (
        alt.Chart(alt.Data(values=cierre))
        .mark_line(interpolate="step-after", strokeWidth=2, color=_COLOR_CURVA[oscuro])
        .encode(
            x=alt.X("hora:Q", scale=escala_horas, axis=eje_horas(False)),
            y=y_energia,
        )
    )
    # Zonas invisibles del ancho de una franja, para leer el valor al pasar el ratón.
    zonas = base.mark_rect(opacity=0).encode(
        x=alt.X("hora:Q", scale=escala_horas),
        x2="hasta:Q",
        tooltip=[
            alt.Tooltip("horario:N", title="Franja"),
            alt.Tooltip("energia:Q", title="E(t)", format=".2f"),
        ],
    )
    curva = alt.layer(linea, zonas).properties(
        height=230, title=alt.TitleParams("Energía disponible E(t)", anchor="start")
    )
    return _sin_marco(gantt), _sin_marco(curva)
