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
) -> Plan:
    """Rehace el plan a partir de la franja `ahora`.

    `tareas` son las del plan anterior más las nuevas. `duraciones` cambia la
    duración total de una tarea (p. ej., la que se está alargando). Se da por
    empezada toda tarea planificada antes de `ahora`, salvo las de `sin_empezar`.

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

    validacion = _validar_pendientes(pendientes, eventos, configuracion, fijas, por_id, ahora)
    if not validacion.es_valido:
        return Plan(estado="INFEASIBLE", motivo="; ".join(validacion.errores))
    flujo = comprobar_factibilidad(pendientes, eventos, configuracion, validacion)

    # Sin obligatorias duras en el modelo, siempre hay una solución.
    blanda = replace(validacion, obligatorias=set())
    modelo = ModeloCPSAT(actuales, eventos, configuracion, blanda, fijas)
    modelo.priorizar_estabilidad(
        {i: a.inicio for i, a in previas.items() if i not in fijas}, validacion.obligatorias
    )
    estado, inicios = ejecutar(modelo, configuracion)
    if estado not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return Plan(estado="UNKNOWN", motivo="No se encontró un plan dentro del tiempo límite")
    # Para explicar las omitidas: los mismos dominios, sin exigir el tope.
    sin_tope = configuracion.model_copy(update={"max_franjas_seguidas": None})
    libres = _validar_pendientes(pendientes, eventos, sin_tope, fijas, por_id, ahora).dominios
    libres |= {i: [s] for i, s in fijas.items()}
    plan = construir_plan(
        actuales,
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
    return plan
