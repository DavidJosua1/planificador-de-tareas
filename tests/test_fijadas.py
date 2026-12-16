"""Replanificar con tareas fijadas a mano: se respetan o el movimiento se rechaza."""

import pytest

from planificador.modelos import Asignacion, Configuracion, Plan
from planificador.replanificacion import MovimientoRechazado, replanificar, tareas_movidas
from utilidades import errores_del_plan, evento, inicios_de, tarea

DIA = Configuracion(num_franjas=16, limite_tiempo_s=10)


def _plan(tareas, inicios: dict[str, int]) -> Plan:
    por_id = {t.id: t for t in tareas}
    return Plan(
        estado="FEASIBLE",
        asignaciones=[
            Asignacion(id_tarea=i, inicio=s, fin=s + por_id[i].duracion)
            for i, s in inicios.items()
        ],
    )


def _mover(tareas, inicios, fijadas, eventos=(), ahora=0, conf=DIA) -> Plan:
    return replanificar(
        _plan(tareas, inicios), tareas, list(eventos), ahora, conf, fijadas=fijadas
    )


# --- Lo que se acepta --------------------------------------------------------


def test_la_fijada_queda_a_su_hora_y_nada_mas_se_mueve() -> None:
    tareas = [tarea(i, 2) for i in "abc"]
    inicios = {"a": 0, "b": 4, "c": 8}
    plan = _mover(tareas, inicios, {"a": 12})
    assert inicios_de(plan) == {"a": 12, "b": 4, "c": 8}
    assert tareas_movidas(_plan(tareas, inicios), plan) == ["a"]


def test_quien_ocupaba_esa_hora_se_aparta() -> None:
    tareas = [tarea(i, 2) for i in "abc"]
    inicios = {"a": 0, "b": 4, "c": 9}
    plan = _mover(tareas, inicios, {"a": 4})
    nuevos = inicios_de(plan)
    assert nuevos["a"] == 4 and nuevos["c"] == 9 and nuevos["b"] != 4
    assert errores_del_plan(nuevos, tareas, [], DIA.num_franjas, DIA) == []


def test_una_fijada_opcional_no_se_sacrifica_por_una_obligatoria() -> None:
    conf = Configuracion(num_franjas=4, max_franjas_seguidas=None)
    tareas = [tarea("a", 3, prioridad=1), tarea("b", 2, prioridad=5, obligatoria=True)]
    plan = _mover(tareas, {"b": 0}, {"a": 0}, conf=conf)
    assert inicios_de(plan) == {"a": 0}
    assert plan.avisos[0].startswith("La tarea obligatoria 'B' quedó fuera")


def test_varias_fijadas_a_la_vez() -> None:
    tareas = [tarea(i, 2) for i in "abc"]
    plan = _mover(tareas, {"a": 0, "b": 4, "c": 8}, {"a": 12, "b": 0})
    assert inicios_de(plan) == {"a": 12, "b": 0, "c": 8}


def test_un_plazo_blando_no_impide_fijar() -> None:
    tareas = [tarea("a", 2, plazo=6)]
    assert inicios_de(_mover(tareas, {"a": 0}, {"a": 10})) == {"a": 10}


def test_la_sucesora_se_va_despues_de_la_fijada() -> None:
    tareas = [tarea("a", 2), tarea("b", 2, depende_de=["a"])]
    nuevos = inicios_de(_mover(tareas, {"a": 0, "b": 3}, {"a": 8}))
    assert nuevos["a"] == 8 and nuevos["b"] >= 10


def test_la_predecesora_se_adelanta_a_la_fijada() -> None:
    tareas = [tarea("a", 2), tarea("b", 2, depende_de=["a"])]
    nuevos = inicios_de(_mover(tareas, {"a": 8, "b": 11}, {"b": 5}))
    assert nuevos["b"] == 5 and nuevos["a"] + 2 <= 5


def test_fijar_lo_empezado_donde_ya_esta_no_es_un_movimiento() -> None:
    tareas = [tarea("a", 2), tarea("b", 2)]
    plan = _mover(tareas, {"a": 0, "b": 8}, {"a": 0}, ahora=4)
    assert inicios_de(plan) == {"a": 0, "b": 8}


@pytest.mark.parametrize("fijadas", [None, {}], ids=["none", "vacio"])
def test_sin_fijadas_es_la_replanificacion_de_siempre(fijadas) -> None:
    tareas = [tarea(i, 2) for i in "abcd"]
    anterior = _plan(tareas, {"a": 0, "b": 2, "c": 6, "d": 9})
    esperado = replanificar(anterior, tareas, [], 2, DIA, duraciones={"a": 3})
    obtenido = replanificar(anterior, tareas, [], 2, DIA, duraciones={"a": 3}, fijadas=fijadas)
    assert obtenido == esperado


# --- Fuera de la ventana: se avisa, no se impide -----------------------------


def test_fuera_de_su_ventana_se_fija_y_se_avisa() -> None:
    tareas = [tarea("a", 2, ventanas=[(0, 6)])]
    plan = _mover(tareas, {"a": 0}, {"a": 10})
    assert inicios_de(plan) == {"a": 10}
    assert plan.avisos == ["«A» está fijada a las 11:00, fuera de su horario permitido (06:00-09:00)."]


def test_dentro_de_su_ventana_no_hay_aviso() -> None:
    tareas = [tarea("a", 2, ventanas=[(0, 6)])]
    assert _mover(tareas, {"a": 0}, {"a": 4}).avisos == []


def test_asomarse_fuera_de_la_ventana_tambien_avisa() -> None:
    tareas = [tarea("a", 2, ventanas=[(0, 6)])]
    assert "fuera de su horario permitido" in _mover(tareas, {"a": 0}, {"a": 5}).avisos[0]


# --- Lo que se rechaza -------------------------------------------------------


def _rechazo(tareas, inicios, fijadas, **opciones) -> MovimientoRechazado:
    with pytest.raises(MovimientoRechazado) as info:
        _mover(tareas, inicios, fijadas, **opciones)
    return info.value


def test_encima_de_un_evento() -> None:
    error = _rechazo([tarea("a", 2)], {"a": 0}, {"a": 7}, eventos=[evento("clase", 8, 10)])
    assert error.id_tarea == "a"
    assert "choca con «" in str(error) and "10:00-11:00" in str(error)


def test_encima_de_una_pausa() -> None:
    almuerzo = tarea("almuerzo", 2, categoria="descanso", obligatoria=True, ventanas=[(12, 14)])
    error = _rechazo([tarea("a", 2), almuerzo], {"a": 0, "almuerzo": 12}, {"a": 13})
    assert "choca con la pausa «" in str(error)


def test_encima_de_otra_fijada_se_culpa_a_la_ultima() -> None:
    tareas = [tarea("a", 2), tarea("b", 2)]
    error = _rechazo(tareas, {"a": 0, "b": 6}, {"b": 6, "a": 7})
    assert error.id_tarea == "a"
    assert "choca con «B», que está fijada" in str(error)


def test_encima_de_algo_que_ya_empezo() -> None:
    tareas = [tarea("a", 2), tarea("b", 4)]
    error = _rechazo(tareas, {"a": 10, "b": 2}, {"a": 5}, ahora=4)
    assert "choca con «B», que ya empezó" in str(error)


def test_antes_de_la_hora_actual() -> None:
    error = _rechazo([tarea("a", 2)], {"a": 10}, {"a": 3}, ahora=6)
    assert "antes de las 09:00" in str(error)


def test_mover_lo_que_ya_empezo() -> None:
    error = _rechazo([tarea("a", 2)], {"a": 2}, {"a": 10}, ahora=6)
    assert "ya empezó" in str(error)


def test_fuera_del_dia() -> None:
    error = _rechazo([tarea("a", 2)], {"a": 0}, {"a": 15})
    assert "no cabe antes del final del día" in str(error)


def test_pasar_un_plazo_duro() -> None:
    error = _rechazo([tarea("a", 2, plazo=8, plazo_duro=True)], {"a": 0}, {"a": 7})
    assert "plazo obligatorio" in str(error) and "10:00" in str(error)


def test_romper_el_tope_con_eventos() -> None:
    error = _rechazo([tarea("a", 3)], {"a": 0}, {"a": 8}, eventos=[evento("clase", 4, 8)])
    assert "3 h de trabajo seguido" in str(error)


def test_romper_el_tope_con_otra_fijada() -> None:
    tareas = [tarea("a", 4), tarea("b", 3)]
    error = _rechazo(tareas, {"a": 0, "b": 10}, {"a": 0, "b": 4})
    assert error.id_tarea == "b" and "3 h de trabajo seguido" in str(error)


def test_una_pausa_fijada_no_cuenta_para_el_tope() -> None:
    tareas = [tarea("a", 4), tarea("siesta", 3, categoria="descanso")]
    plan = _mover(tareas, {"a": 0, "siesta": 10}, {"a": 0, "siesta": 4})
    assert inicios_de(plan) == {"a": 0, "siesta": 4}


def test_antes_de_una_predecesora_fijada() -> None:
    tareas = [tarea("a", 2), tarea("b", 2, depende_de=["a"])]
    error = _rechazo(tareas, {"a": 6, "b": 10}, {"a": 6, "b": 7})
    assert error.id_tarea == "b" and "depende de «A»" in str(error)


def test_despues_de_una_sucesora_fijada() -> None:
    tareas = [tarea("a", 2), tarea("b", 2, depende_de=["a"])]
    error = _rechazo(tareas, {"a": 0, "b": 6}, {"b": 6, "a": 7})
    assert error.id_tarea == "a" and "«B»" in str(error)


def test_antes_del_fin_de_una_predecesora_ya_empezada() -> None:
    tareas = [tarea("a", 6), tarea("b", 2, depende_de=["a"])]
    error = _rechazo(tareas, {"a": 0, "b": 10}, {"b": 4}, ahora=2)
    assert "depende de «A»" in str(error)


def test_sin_tiempo_antes_para_una_predecesora_pendiente() -> None:
    tareas = [tarea("a", 4), tarea("b", 2, depende_de=["a"])]
    error = _rechazo(tareas, {"a": 0, "b": 10}, {"b": 2})
    assert error.id_tarea == "b"


def test_la_predecesora_cabria_por_horas_pero_no_por_los_huecos() -> None:
    """Pasa los chequeos previos y es el modelo el que demuestra que no hay forma."""
    tareas = [tarea("a", 3), tarea("b", 2, depende_de=["a"]), tarea("c", 2)]
    error = _rechazo(tareas, {"a": 9, "b": 13, "c": 0}, {"c": 2, "b": 6})
    assert error.id_tarea == "b"


def test_una_tarea_que_no_esta_en_el_dia() -> None:
    with pytest.raises(ValueError, match="no es de este día"):
        _mover([tarea("a", 2)], {"a": 0}, {"fantasma": 3})
