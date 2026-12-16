"""Replanificación estable: rehacer el resto del día moviendo lo menos posible.

Las tareas que ya empezaron quedan donde están, con su duración real si se
conoce. Las demás empiezan desde la franja actual, con este orden estricto:

1. no perder obligatorias (pesa más la de mayor prioridad),
2. no perder las demás tareas,
3. mover las menos posibles respecto al plan anterior,
4. entre esos planes, el de menor costo.

A media jornada un plan vacío no sirve: si una obligatoria ya no cabe, se
replanifica el resto y `Plan.avisos` dice cuál quedó fuera y por qué.

CP-SAT recibe además el plan anterior como sugerencia (`AddHint`).

Una tarea **fijada** es una hora elegida a mano. No es lo mismo que una ya
empezada: la fijada cumple eventos, tope, plazo duro y dependencias (solo manda
sobre su ventana). Al modelo entra como obligatoria con un único inicio posible;
si no se puede, se lanza `MovimientoRechazado` con el motivo.
"""

from collections.abc import Collection, Mapping
from dataclasses import replace

from ortools.sat.python import cp_model

from planificador.algoritmos_curso.flujo_maximo import comprobar_factibilidad
from planificador.modelos import Configuracion, EventoFijo, Plan, Tarea
from planificador.objetivo import construir_plan
from planificador.solver_cpsat import ModeloCPSAT, ejecutar
from planificador.tiempo import franja_a_hora
from planificador.tope import (
    es_descanso,
    franjas_de_eventos,
    rompe_el_tope,
    texto_tope,
)
from planificador.validacion import ResultadoValidacion, analizar, obligatorias_efectivas


def tareas_movidas(anterior: Plan, nuevo: Plan) -> list[str]:
    """Ids que estaban en el plan anterior y ahora empiezan a otra hora o salieron.

    Solo tiene sentido si `nuevo` tiene plan (estado "OPTIMAL" o "FEASIBLE").
    """
    inicios = {a.id_tarea: a.inicio for a in nuevo.asignaciones}
    return [a.id_tarea for a in anterior.asignaciones if inicios.get(a.id_tarea) != a.inicio]


class MovimientoRechazado(ValueError):
    """Una tarea no se puede fijar donde se pidió. El mensaje dice por qué."""

    def __init__(self, id_tarea: str, motivo: str) -> None:
        super().__init__(motivo)
        self.id_tarea = id_tarea


def aviso_fuera_de_ventana(
    tarea: Tarea, inicio: int, configuracion: Configuracion
) -> str | None:
    """El aviso si, empezando en `inicio`, la tarea se sale de su horario permitido."""
    fin = inicio + tarea.duracion
    if tarea.ventanas is None or any(a <= inicio and fin <= b for a, b in tarea.ventanas):
        return None

    def hora(franja: int) -> str:
        return franja_a_hora(franja, configuracion.inicio_dia).strftime("%H:%M")

    permitido = ", ".join(f"{hora(a)}-{hora(b)}" for a, b in tarea.ventanas)
    return (
        f"«{tarea.nombre}» está fijada a las {hora(inicio)}, "
        f"fuera de su horario permitido ({permitido})."
    )


def _es_pausa_clavada(tarea: Tarea, configuracion: Configuracion) -> bool:
    """Si es un descanso obligatorio con una sola hora posible, como el almuerzo."""
    ventanas = tarea.ventanas or []
    return (
        tarea.obligatoria
        and es_descanso(tarea, configuracion)
        and len(ventanas) == 1
        and ventanas[0][1] - ventanas[0][0] == tarea.duracion
    )


def _revisar_fijadas(
    fijadas: Mapping[str, int],
    pendientes: list[Tarea],
    eventos: list[EventoFijo],
    configuracion: Configuracion,
    empezadas: dict[str, int],
    por_id: dict[str, Tarea],
    ahora: int,
) -> dict[str, int]:
    """Las fijadas que hay que imponer, o `MovimientoRechazado` con el motivo.

    Se revisan en el orden en que vienen, cada una contra las anteriores: si dos
    no pueden convivir, se culpa a la última.
    """

    def hora(franja: int) -> str:
        return franja_a_hora(franja, configuracion.inicio_dia).strftime("%H:%M")

    pausas = {
        t.id: t.ventanas[0][0]
        for t in pendientes
        if t.id not in fijadas and _es_pausa_clavada(t, configuracion) and t.ventanas
    }

    def franjas(id_: str, inicio: int) -> set[int]:
        return set(range(inicio, inicio + por_id[id_].duracion))

    def trabajo_de(inicios: Mapping[str, int]) -> set[int]:
        return {
            f
            for i, s in inicios.items()
            if not es_descanso(por_id[i], configuracion)
            for f in franjas(i, s)
        }

    clases = franjas_de_eventos(eventos, configuracion) | trabajo_de(empezadas)
    aceptadas: dict[str, int] = {}
    for i, s in fijadas.items():
        if i not in por_id:
            raise ValueError(f"la tarea '{i}' no es de este día")
        tarea = por_id[i]
        nombre = f"«{tarea.nombre}»"
        if i in empezadas:
            if empezadas[i] != s:
                raise MovimientoRechazado(i, f"{nombre} ya empezó: no se puede mover.")
            continue

        def rechazar(motivo: str) -> MovimientoRechazado:
            return MovimientoRechazado(i, f"{nombre} no se puede poner a las {hora(s)}: {motivo}.")

        fin = s + tarea.duracion
        propias = franjas(i, s)
        if s < ahora:
            raise rechazar(f"es antes de las {hora(ahora)}, que es la hora actual")
        if fin > configuracion.num_franjas:
            raise rechazar("no cabe antes del final del día")
        for e in eventos:
            if propias & set(range(e.inicio, e.fin)):
                raise rechazar(f"choca con «{e.nombre}» ({hora(e.inicio)}-{hora(e.fin)})")
        antes = {**empezadas, **aceptadas}
        for d in tarea.depende_de:
            if d in antes and antes[d] + por_id[d].duracion > s:
                raise rechazar(
                    f"depende de «{por_id[d].nombre}», que termina a las "
                    f"{hora(antes[d] + por_id[d].duracion)}"
                )
        for j, otra in aceptadas.items():
            if i in por_id[j].depende_de and fin > otra:
                raise rechazar(
                    f"«{por_id[j].nombre}», que está fijada a las {hora(otra)}, "
                    "depende de esta tarea y necesita que termine antes"
                )
        for j, otra in empezadas.items():
            if propias & franjas(j, otra):
                raise rechazar(f"choca con «{por_id[j].nombre}», que ya empezó")
        for j, otra in aceptadas.items():
            if propias & franjas(j, otra):
                raise rechazar(f"choca con «{por_id[j].nombre}», que está fijada a las {hora(otra)}")
        for j, otra in pausas.items():
            if propias & franjas(j, otra):
                raise rechazar(f"choca con la pausa «{por_id[j].nombre}»")
        if tarea.plazo_duro and tarea.plazo is not None and fin > tarea.plazo:
            raise rechazar(f"terminaría después de su plazo obligatorio ({hora(tarea.plazo)})")
        if not es_descanso(tarea, configuracion) and rompe_el_tope(
            trabajo_de(aceptadas) | propias, clases, configuracion
        ):
            raise rechazar(f"quedarían más de {texto_tope(configuracion)}")
        aceptadas[i] = s
    return aceptadas


def _validar_pendientes(
    pendientes: list[Tarea],
    eventos: list[EventoFijo],
    configuracion: Configuracion,
    fijas: dict[str, int],
    por_id: dict[str, Tarea],
    ahora: int,
) -> ResultadoValidacion:
    """Dominios de lo que falta: desde `ahora` y sin tocar lo que ya empezó.

    `obligatorias` del resultado son las que se deberían cumplir y aún tienen
    sitio; ninguna invalida el día.
    """
    # Una dependencia ya empezada no se revisa: solo obliga a esperar su fin.
    reducidas = [
        t.model_copy(update={"depende_de": [d for d in t.depende_de if d not in fijas]})
        for t in pendientes
    ]
    # Se analiza sin marcas de obligatoria: así la poda no reserva sitio para una
    # sucesora que quizá no se haga.
    validacion = analizar(
        [t.model_copy(update={"obligatoria": False}) for t in reducidas], eventos, configuracion
    )
    if not validacion.dominios and reducidas:  # ids, referencias o ciclos inválidos
        return validacion

    ocupadas = {f for i, s in fijas.items() for f in range(s, s + por_id[i].duracion)}
    hora = franja_a_hora(ahora, configuracion.inicio_dia).strftime("%H:%M")
    for t in pendientes:
        fines = [fijas[d] + por_id[d].duracion for d in t.depende_de if d in fijas]
        minimo = max([ahora, *fines])
        validacion.dominios[t.id] = [
            s
            for s in validacion.dominios[t.id]
            if s >= minimo and ocupadas.isdisjoint(range(s, s + t.duracion))
        ]

    # Lo nuevo tampoco puede alargar una racha de clases y tareas empezadas.
    hechas = franjas_de_eventos(eventos, configuracion) | {
        f
        for i, s in fijas.items()
        if not es_descanso(por_id[i], configuracion)
        for f in range(s, s + por_id[i].duracion)
    }
    for t in pendientes:
        antes = validacion.dominios[t.id]
        if es_descanso(t, configuracion) or not antes:
            continue
        validacion.dominios[t.id] = [
            s
            for s in antes
            if not rompe_el_tope(set(range(s, s + t.duracion)), hechas, configuracion)
        ]
        if not validacion.dominios[t.id]:
            validacion.sin_hueco[t.id] = (
                f"desde las {hora} cualquier hueco pasa el tope de {texto_tope(configuracion)}"
            )

    # Tras recortar, cada sucesora vuelve a esperar a lo que aún puede hacerse.
    motivo = (
        f"desde las {hora} no hay un hueco que respete lo ya empezado, "
        "sus ventanas, plazos y dependencias"
    )
    dependencias = {t.id: t.depende_de for t in reducidas}
    for i in validacion.orden:
        for d in dependencias[i]:
            previas = validacion.dominios[d]
            minimo = previas[0] + por_id[d].duracion if previas else None
            validacion.dominios[i] = [
                s for s in validacion.dominios[i] if minimo is not None and s >= minimo
            ]
        if not validacion.dominios[i]:
            validacion.sin_hueco.setdefault(i, motivo)

    con_sitio = [
        t.model_copy(update={"obligatoria": t.obligatoria and bool(validacion.dominios[t.id])})
        for t in reducidas
    ]
    validacion.obligatorias = {
        i for i in obligatorias_efectivas(con_sitio) if validacion.dominios[i]
    }
    return validacion


def replanificar(
    anterior: Plan,
    tareas: list[Tarea],
    eventos: list[EventoFijo],
    ahora: int,
    configuracion: Configuracion | None = None,
    duraciones: Mapping[str, int] | None = None,
    sin_empezar: Collection[str] = (),
    fijadas: Mapping[str, int] | None = None,
) -> Plan:
    """Rehace el plan a partir de la franja `ahora`.

    `tareas` son las del plan anterior más las nuevas. `duraciones` cambia la
    duración total de una tarea (p. ej., la que se está alargando). Se da por
    empezada toda tarea planificada antes de `ahora`, salvo las de `sin_empezar`.

    `fijadas` (id -> franja) son las tareas con hora elegida a mano. Quedan
    exactamente ahí o se lanza `MovimientoRechazado`; la última es la que se culpa
    si no pueden convivir.

    Si una obligatoria (o algo de lo que depende) ya no cabe, el plan sale sin
    ella, con el motivo en `omitidas` y un texto en `avisos`.
    """
    configuracion = configuracion or Configuracion()
    duraciones = duraciones or {}
    if ahora < 0 or any(d < 1 for d in duraciones.values()):
        raise ValueError("'ahora' no puede ser negativo y las duraciones deben ser al menos 1")

    previas = {a.id_tarea: a for a in anterior.asignaciones}
    empezadas = {
        i: a.inicio for i, a in previas.items() if a.inicio < ahora and i not in sin_empezar
    }
    actuales = []
    for t in tareas:
        # Lo empezado conserva el largo que tenía en el plan, salvo aviso.
        base = previas[t.id].fin - previas[t.id].inicio if t.id in empezadas else t.duracion
        actuales.append(t.model_copy(update={"duracion": duraciones.get(t.id, base)}))
    por_id = {t.id: t for t in actuales}
    fijas = {i: s for i, s in empezadas.items() if i in por_id}
    pendientes = [t for t in actuales if t.id not in fijas]

    impuestas: dict[str, int] = {}
    avisos_de_ventana: list[str] = []
    if fijadas:
        impuestas = _revisar_fijadas(
            fijadas, pendientes, eventos, configuracion, fijas, por_id, ahora
        )
        avisos_de_ventana = [
            aviso
            for i, s in impuestas.items()
            if (aviso := aviso_fuera_de_ventana(por_id[i], s, configuracion))
        ]
        # La hora elegida reemplaza a la ventana: queda un único inicio posible.
        actuales = [
            t.model_copy(update={"ventanas": [(impuestas[t.id], impuestas[t.id] + t.duracion)]})
            if t.id in impuestas
            else t
            for t in actuales
        ]
        por_id = {t.id: t for t in actuales}
        pendientes = [t for t in actuales if t.id not in fijas]

    validacion = _validar_pendientes(pendientes, eventos, configuracion, fijas, por_id, ahora)
    if not validacion.es_valido:
        return Plan(estado="INFEASIBLE", motivo="; ".join(validacion.errores))
    for i, s in impuestas.items():
        if s not in validacion.dominios[i]:
            raise MovimientoRechazado(
                i,
                f"«{por_id[i].nombre}» no se puede poner a las "
                f"{franja_a_hora(s, configuracion.inicio_dia):%H:%M}: antes no queda tiempo "
                "para hacer las tareas de las que depende.",
            )
    flujo = comprobar_factibilidad(pendientes, eventos, configuracion, validacion)

    # Solo las fijadas son obligatorias duras; sin ellas siempre hay una solución.
    blanda = replace(validacion, obligatorias=set(impuestas))
    modelo = ModeloCPSAT(actuales, eventos, configuracion, blanda, fijas)
    modelo.priorizar_estabilidad(
        {i: a.inicio for i, a in previas.items() if i not in fijas}, validacion.obligatorias
    )
    estado, inicios = ejecutar(modelo, configuracion)
    if estado == cp_model.INFEASIBLE and impuestas:
        ultima = list(impuestas)[-1]
        raise MovimientoRechazado(
            ultima,
            f"«{por_id[ultima].nombre}» no se puede poner a las "
            f"{franja_a_hora(impuestas[ultima], configuracion.inicio_dia):%H:%M}: no hay forma "
            "de acomodar antes las tareas de las que dependen las fijadas.",
        )
    if estado not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return Plan(estado="UNKNOWN", motivo="No se encontró un plan dentro del tiempo límite")
    # Para explicar las omitidas: los mismos dominios, sin exigir el tope.
    sin_tope = configuracion.model_copy(update={"max_franjas_seguidas": None})
    libres = _validar_pendientes(pendientes, eventos, sin_tope, fijas, por_id, ahora).dominios
    libres |= {i: [s] for i, s in fijas.items()}
    plan = construir_plan(
        # Para explicar las omitidas, una fijada no se puede cambiar por otra.
        [t.model_copy(update={"obligatoria": True}) if t.id in impuestas else t for t in actuales],
        eventos,
        inicios,
        validacion.sin_hueco,
        configuracion,
        estado="OPTIMAL" if estado == cp_model.OPTIMAL else "FEASIBLE",
        dominios_sin_tope=libres,
    )
    exigidas = obligatorias_efectivas(
        [t.model_copy(update={"depende_de": [d for d in t.depende_de if d not in fijas]})
         for t in pendientes]
    )
    plan.avisos = [
        f"La tarea obligatoria '{t.nombre}' quedó fuera: {plan.omitidas[t.id]}"
        for t in pendientes
        if t.id in exigidas and t.id not in inicios
    ]
    if plan.avisos and not flujo.factible:
        plan.avisos.append(flujo.explicacion(pendientes, configuracion))
    plan.avisos += avisos_de_ventana
    return plan
