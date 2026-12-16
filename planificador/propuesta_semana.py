"""La semana propuesta: hábitos y bloques por repartir, para aprobar uno por uno.

`proponer` no escribe nada. `decidir` recibe lo que el usuario contestó sobre cada
elemento: lo aprobado se comprueba con el planificador diario y se guarda si cabe,
lo rechazado se recuerda para no volver a proponerlo y lo que no se contestó queda
como estaba.

Si el usuario corrige dos veces seguidas la duración o el día de la semana de algo
al mismo valor, la siguiente propuesta ya trae ese valor.
"""

import json
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from planificador import habitos as hb
from planificador import reparto_semanal as rs
from planificador import rutina
from planificador.almacen import Almacen

DIAS = 7
CLAVE_RECHAZADAS = "propuestas_rechazadas"
CLAVE_EDICIONES = "propuestas_ediciones"
_PREFIJO_HABITO = "habito-"


@dataclass(frozen=True)
class Elemento:
    clave: str  # estable entre una propuesta y otra
    nombre: str
    fecha: date
    duracion: int  # franjas estimadas
    motivo: str
    tarea: dict[str, Any]  # la tarea del día, sin id
    prefijo_id: str
    # De qué se aprenden las ediciones: el hábito o la tarea para repartir.
    tema: str


@dataclass(frozen=True)
class Aprobado:
    fecha: date
    duracion: int


@dataclass(frozen=True)
class Resultado:
    guardados: list[str] = field(default_factory=list)
    no_entraron: list[tuple[str, str]] = field(default_factory=list)  # (nombre, motivo)


def _horas(franjas: int) -> str:
    return f"{franjas / 2:g} h"


def _ediciones(almacen: Almacen) -> dict[str, dict[str, list[int]]]:
    return json.loads(almacen.ajuste(CLAVE_EDICIONES) or "{}")


def _preferido(ediciones: Mapping[str, Any], tema: str, campo: str) -> int | None:
    valores = ediciones.get(tema, {}).get(campo, [])
    return valores[-1] if len(valores) >= 2 and valores[-1] == valores[-2] else None


def rechazadas(almacen: Almacen) -> set[str]:
    return set(json.loads(almacen.ajuste(CLAVE_RECHAZADAS) or "[]"))


def proponer(
    almacen: Almacen,
    hoy: date,
    factores: Mapping[str, float] | None = None,
    solver: str = "cpsat",
) -> list[Elemento]:
    """Lo que se sugiere para los próximos 7 días, a partir de mañana. No escribe nada."""
    fechas = [hoy + timedelta(days=i + 1) for i in range(DIAS)]
    ediciones = _ediciones(almacen)
    no = rechazadas(almacen)
    elementos: list[Elemento] = []

    for habito in hb.sugeridos(almacen, hoy):
        tema = f"habito:{habito.clave}"
        dias = sorted(habito.dias_semana)
        preferido = _preferido(ediciones, tema, "dia")
        if preferido is not None and len(dias) == 1:
            dias = [preferido]
        duracion = _preferido(ediciones, tema, "duracion") or habito.duracion
        for fecha in fechas:
            if fecha.weekday() not in dias:
                continue
            del_dia = rutina.armar_dia(fecha, almacen)["tareas"]
            if any(hb.clave_de(t["nombre"]) == habito.clave for t in del_dia):
                continue  # ya está ese día
            motivo = habito.motivo
            if preferido is not None and preferido not in habito.dias_semana:
                motivo += " Te lo pongo este día porque así lo cambiaste las últimas veces."
            elementos.append(Elemento(
                f"{tema}:{fecha.isoformat()}", habito.nombre, fecha, min(duracion, 6), motivo,
                {"nombre": habito.nombre, "prioridad": 3, "categoria": habito.categoria},
                _PREFIJO_HABITO, tema,
            ))

    pendientes = {p.id: p for p in almacen.pendientes()}
    reparto = rs.proponer(almacen, hoy, factores, solver)
    cuenta: dict[int, int] = {}
    for fecha in sorted(reparto.bloques):
        if fecha not in fechas:
            continue
        for bloque in reparto.bloques[fecha]:
            p = pendientes[rs.pendiente_de(bloque["id"])]
            cuenta[p.id] = cuenta.get(p.id, 0) + 1
            tema = f"repartir:{p.id}"
            motivo = f"Lo propongo porque tienes «{p.nombre}» por repartir ({_horas(p.duracion)} en total)"
            motivo += f" y {'vence' if p.plazo_duro else 'la quieres lista para'} el {p.plazo:%d/%m}." if p.plazo else "."
            elementos.append(Elemento(
                f"{tema}:{fecha.isoformat()}:{cuenta[p.id]}", bloque["nombre"], fecha,
                _preferido(ediciones, tema, "duracion") or bloque["duracion"], motivo,
                {k: v for k, v in bloque.items() if k not in ("id", "duracion", "depende_de")},
                f"{rs.PREFIJO}{p.id}-", tema,
            ))

    return sorted(
        (e for e in elementos if e.clave not in no), key=lambda e: (e.fecha, e.nombre, e.clave)
    )


def _anotar_edicion(almacen: Almacen, elemento: Elemento, aprobado: Aprobado) -> None:
    ediciones = _ediciones(almacen)
    suyas = ediciones.setdefault(elemento.tema, {})
    if aprobado.duracion != elemento.duracion:
        suyas["duracion"] = [*suyas.get("duracion", []), aprobado.duracion][-5:]
    if aprobado.fecha != elemento.fecha:
        suyas["dia"] = [*suyas.get("dia", []), aprobado.fecha.weekday()][-5:]
    almacen.guardar_ajuste(CLAVE_EDICIONES, json.dumps(ediciones))


def decidir(
    elementos: Sequence[Elemento],
    aprobados: Mapping[str, Aprobado],
    descartados: set[str],
    almacen: Almacen,
    hoy: date,
    factores: Mapping[str, float] | None = None,
    solver: str = "cpsat",
) -> Resultado:
    """Guarda lo aprobado que cabe y recuerda lo rechazado. El resto no se toca."""
    factores = factores or {}
    for aprobado in aprobados.values():
        if aprobado.fecha <= hoy:
            raise ValueError("solo se puede poner de mañana en adelante")
        if not 1 <= aprobado.duracion <= 6:
            raise ValueError("cada bloque debe durar entre 30 minutos y 3 horas")

    por_fecha: dict[date, list[dict[str, Any]]] = {}
    for e in elementos:
        if e.clave in aprobados:
            a = aprobados[e.clave]
            por_fecha.setdefault(a.fecha, []).append({
                **e.tarea, "id": f"{e.prefijo_id}{uuid.uuid4().hex[:8]}", "duracion": a.duracion
            })

    guardados: list[str] = []
    no_entraron: list[tuple[str, str]] = []
    bloques: dict[date, list[dict[str, Any]]] = {}
    planes, antes = {}, {}
    for fecha, nuevas in sorted(por_fecha.items()):
        original = rutina.armar_dia(fecha, almacen)
        ya_cabian = rs._programadas(
            rs._resolver_dia(fecha, original, almacen, factores, solver, hoy)
        )
        aceptadas: list[dict[str, Any]] = []
        plan = None
        for tarea in nuevas:  # de una en una: la que no cabe no arrastra a las demás
            datos = {**original, "tareas": [*original["tareas"], *aceptadas, tarea]}
            intento = rs._resolver_dia(fecha, datos, almacen, factores, solver, hoy)
            puestas = rs._programadas(intento)
            perdidas = ya_cabian - puestas
            if tarea["id"] not in puestas:
                motivo = next(
                    (m for i, m in intento.plan.omitidas.items() if i.split("~parte")[0] == tarea["id"]),
                    "no hay sitio ese día",
                )
                no_entraron.append((tarea["nombre"], f"el {fecha:%d/%m} no cabe: {motivo}"))
            elif perdidas or not {t["id"] for t in aceptadas} <= puestas:
                nombres = {t["id"]: t["nombre"] for t in [*original["tareas"], *aceptadas]}
                fuera = sorted(nombres.get(i, i) for i in perdidas) or ["otra tarea que aprobaste"]
                no_entraron.append(
                    (tarea["nombre"], f"el {fecha:%d/%m} dejaría fuera: {', '.join(fuera)}")
                )
            else:
                aceptadas.append(tarea)
                plan = intento
                guardados.append(tarea["nombre"])
        if aceptadas:
            bloques[fecha], planes[fecha], antes[fecha] = aceptadas, plan, original

    if bloques:
        rs.aplicar(rs.Propuesta(bloques=bloques, planes=planes, antes=antes), almacen)
    for e in elementos:
        if e.clave in aprobados:
            _anotar_edicion(almacen, e, aprobados[e.clave])
    if descartados:
        almacen.guardar_ajuste(
            CLAVE_RECHAZADAS, json.dumps(sorted(rechazadas(almacen) | descartados))
        )
    return Resultado(guardados, no_entraron)
