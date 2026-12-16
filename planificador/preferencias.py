"""Preferencias aprendidas de lo que el usuario cambia en sus planes.

Tres pesos del objetivo tienen un multiplicador que se mueve con cada edición
guardada, por media móvil exponencial:

    m ← (1 − α) · m + α · objetivo,   acotado a [MINIMO, MAXIMO]

- mover una tarea a una hora de más energía sube `w_energia`; a una de menos, lo baja;
- moverla más temprano sube `w_prioridad` (el empuje a empezar antes); más tarde, lo baja;
- quitar una tarea que formaba parte de 2 h o más de trabajo seguido sube `w_descanso`.

Con α = 0.15 una sola edición mueve poco, y por más que se repita un multiplicador
no sale de [0.5, 2]. Sin ediciones todos valen 1 y el plan es el de siempre.
"""

import json
from collections.abc import Mapping

from planificador import rutina
from planificador.almacen import Almacen, PlanGuardado
from planificador.energia import curva_energia
from planificador.modelos import Dia

ALFA = 0.15
MINIMO = 0.5
MAXIMO = 2.0
SUBIR = 1.5
BAJAR = 1 / 1.5
PESOS = ("w_energia", "w_prioridad", "w_descanso")
CLAVE = "preferencias"
CLAVE_USAR = "usar_preferencias"
_UMBRAL_ENERGIA = 0.05
_RACHA_LARGA = 4  # franjas


def neutras() -> dict[str, float]:
    return dict.fromkeys(PESOS, 1.0)


def actualizar(multiplicadores: Mapping[str, float], peso: str, objetivo: float) -> dict[str, float]:
    nuevos = dict(multiplicadores)
    valor = (1 - ALFA) * nuevos[peso] + ALFA * objetivo
    nuevos[peso] = min(max(valor, MINIMO), MAXIMO)
    return nuevos


def _racha_de(guardado: PlanGuardado, id_tarea: str) -> int:
    """Franjas seguidas de trabajo, sin contar pausas, en las que está esa tarea."""
    visible, plan = rutina.separar_pausas(guardado.dia, guardado.plan)
    suya = next((a for a in plan.asignaciones if a.id_tarea == id_tarea), None)
    if suya is None:
        return 0
    ocupadas = {f for a in plan.asignaciones for f in range(a.inicio, a.fin)}
    inicio, fin = suya.inicio, suya.fin
    while inicio - 1 in ocupadas:
        inicio -= 1
    while fin in ocupadas:
        fin += 1
    return fin - inicio


def senales(antes: PlanGuardado, despues: PlanGuardado) -> list[tuple[str, float]]:
    """Qué pesos empuja la diferencia entre dos versiones de un plan, y hacia dónde."""
    resultado: list[tuple[str, float]] = []
    previas = {a.id_tarea: a for a in antes.plan.asignaciones}
    tareas = {t.id: t for t in antes.dia.tareas}
    for id_, inicio in despues.fijadas.items():
        if antes.fijadas.get(id_) == inicio or id_ not in previas:
            continue
        previa = previas[id_]
        if previa.inicio == inicio:
            continue
        duracion = previa.fin - previa.inicio
        curva = curva_energia(antes.dia.configuracion)
        cambio = (sum(curva[inicio : inicio + duracion]) - sum(curva[previa.inicio : previa.fin])) / duracion
        if tareas[id_].energia != "baja" and abs(cambio) > _UMBRAL_ENERGIA:
            resultado.append(("w_energia", SUBIR if cambio > 0 else BAJAR))
        resultado.append(("w_prioridad", SUBIR if inicio < previa.inicio else BAJAR))
    for id_ in set(despues.quitadas) - set(antes.quitadas):
        if _racha_de(antes, id_) >= _RACHA_LARGA:
            resultado.append(("w_descanso", SUBIR))
    return resultado


def leer(almacen: Almacen) -> dict[str, float]:
    crudo = json.loads(almacen.ajuste(CLAVE) or "{}")
    return {p: min(max(float(crudo.get(p, 1.0)), MINIMO), MAXIMO) for p in PESOS}


def aprender(almacen: Almacen, antes: PlanGuardado, despues: PlanGuardado) -> None:
    """Actualiza lo aprendido con un cambio de plan que ya se guardó."""
    nuevas = senales(antes, despues)
    if not nuevas:
        return
    multiplicadores = leer(almacen)
    for peso, objetivo in nuevas:
        multiplicadores = actualizar(multiplicadores, peso, objetivo)
    almacen.guardar_ajuste(CLAVE, json.dumps(multiplicadores))


def olvidar(almacen: Almacen) -> None:
    almacen.guardar_ajuste(CLAVE, None)


def en_uso(almacen: Almacen) -> bool:
    return almacen.ajuste(CLAVE_USAR) != "no"


def usar(almacen: Almacen, valor: bool) -> None:
    almacen.guardar_ajuste(CLAVE_USAR, None if valor else "no")


def aplicar(dia: Dia, multiplicadores: Mapping[str, float]) -> Dia:
    """El día con los pesos ajustados. Con multiplicadores neutros, el mismo día."""
    if all(multiplicadores.get(p, 1.0) == 1.0 for p in PESOS):
        return dia
    conf = dia.configuracion
    pesos = {p: getattr(conf, p) * multiplicadores.get(p, 1.0) for p in PESOS}
    # La calibración del proyecto: en la colocación, la energía no pesa menos que la prioridad.
    pesos["w_energia"] = max(pesos["w_energia"], pesos["w_prioridad"])
    return dia.model_copy(update={"configuracion": conf.model_copy(update=pesos)})


def vigentes(almacen: Almacen) -> dict[str, float]:
    """Los multiplicadores con los que se debe planificar ahora."""
    return leer(almacen) if en_uso(almacen) else neutras()


def descripcion(multiplicadores: Mapping[str, float]) -> list[str]:
    """Lo aprendido, en frases."""
    frases = {
        "w_energia": ("la hora de más energía", "tu curva de energía"),
        "w_prioridad": ("empezar temprano lo importante", "empezar temprano lo importante"),
        "w_descanso": ("no juntar mucho trabajo seguido", "no juntar mucho trabajo seguido"),
    }
    lineas = []
    for peso, valor in multiplicadores.items():
        if abs(valor - 1) >= 0.01:
            mas, menos = frases[peso]
            sentido = f"Le doy más peso a {mas}" if valor > 1 else f"Le doy menos peso a {menos}"
            lineas.append(f"{sentido} ({valor - 1:+.0%}).")
    return lineas
