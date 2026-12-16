"""Tests de `rutina.py`: armar el día de una fecha con lo guardado."""

from datetime import date, time, timedelta
from pathlib import Path

import pytest

from planificador.almacen import Almacen, EventoSemanal, Hecha, TareaFrecuente
from planificador.ejecucion import resolver_dia
from planificador.modelos import Dia
from planificador.riesgo import simular_riesgo
from planificador.rutina import armar_con_avisos, armar_dia, separar_pausas, sin_hechas
from utilidades import errores_del_plan, inicios_de

LUNES = date(2026, 12, 14)


@pytest.fixture
def base(tmp_path: Path) -> Almacen:
    return Almacen(tmp_path / "prueba.db")


def recurrente(base: Almacen, nombre: str = "Repaso", **campos) -> TareaFrecuente:
    valores = {"duracion": 2, "dias_semana": {0}}
    return base.guardar(TareaFrecuente(nombre=nombre, **{**valores, **campos}))


def clase(base: Almacen, nombre: str = "Cálculo", **campos) -> EventoSemanal:
    valores = {
        "dias_semana": {0},
        "tipo": "ocupado",
        "inicio": time(8),
        "fin": time(10),
        "vigente_desde": date(2026, 8, 1),
        "vigente_hasta": date(2026, 12, 31),
    }
    return base.guardar(EventoSemanal(nombre=nombre, **{**valores, **campos}))


def test_con_la_base_vacia_el_dia_esta_vacio(base: Almacen) -> None:
    assert armar_dia(LUNES, base) == {"fecha": "2026-12-14", "eventos": [], "tareas": []}


@pytest.mark.parametrize("dia_semana", range(7))
def test_cada_dia_recibe_solo_lo_suyo(base: Almacen, dia_semana: int) -> None:
    for d in range(7):
        recurrente(base, f"tarea {d}", dias_semana={d})
        clase(base, f"clase {d}", dias_semana={d})
    datos = armar_dia(LUNES + timedelta(days=dia_semana), base)
    assert [t["nombre"] for t in datos["tareas"]] == [f"tarea {dia_semana}"]
    assert [e["nombre"] for e in datos["eventos"]] == [f"clase {dia_semana}"]


@pytest.mark.parametrize(
    ("fecha", "aparece"),
    [
        (LUNES - timedelta(days=7), False),
        (LUNES, True),
        (LUNES + timedelta(days=14), True),
        (LUNES + timedelta(days=21), False),
    ],
    ids=["antes", "primer_dia", "ultimo_dia", "despues"],
)
def test_bordes_de_la_vigencia(base: Almacen, fecha: date, aparece: bool) -> None:
    clase(base, vigente_desde=LUNES, vigente_hasta=LUNES + timedelta(days=14))
    assert bool(armar_dia(fecha, base)["eventos"]) is aparece


def test_una_recurrente_inactiva_no_aparece(base: Almacen) -> None:
    recurrente(base, activa=False)
    assert armar_dia(LUNES, base)["tareas"] == []


def test_una_plantilla_no_aparece_sola(base: Almacen) -> None:
    base.guardar(TareaFrecuente(nombre="Leer", duracion=2, horario="opcional"))
    assert armar_dia(LUNES, base)["tareas"] == []


def test_los_eventos_salen_en_orden_de_hora(base: Almacen) -> None:
    clase(base, "Física", inicio=time(14), fin=time(16))
    clase(base, "Cálculo")
    assert [e["nombre"] for e in armar_dia(LUNES, base)["eventos"]] == ["Cálculo", "Física"]


def test_todos_los_campos_llegan_al_dia(base: Almacen) -> None:
    r = recurrente(
        base,
        prioridad=5,
        energia="alta",
        categoria="estudio",
        desde=time(16),
        hasta=time(21, 30),
        hora_plazo=time(22),
        plazo_duro=True,
        obligatoria=True,
    )
    c = clase(base)
    dia = Dia.model_validate(armar_dia(LUNES, base))
    (t,), (e,) = dia.tareas, dia.eventos
    assert t.id == f"recurrente-{r.id}"
    assert (t.nombre, t.duracion, t.prioridad) == ("Repaso", 2, 5)
    assert (t.energia, t.categoria, t.obligatoria) == ("alta", "estudio", True)
    assert (t.plazo, t.plazo_duro, t.ventanas) == (32, True, [(20, 31)])
    assert (e.id, e.inicio, e.fin) == (f"clase-{c.id}", 4, 8)


def test_una_ventana_fuera_de_la_media_hora_se_redondea_hacia_dentro(base: Almacen) -> None:
    recurrente(base, desde=time(9, 15), hasta=time(11, 45))
    assert armar_dia(LUNES, base)["tareas"][0]["ventanas"] == [[7, 11]]


def test_el_plazo_es_de_la_fecha_que_se_arma(base: Almacen) -> None:
    recurrente(base, hora_plazo=time(20))
    otro_lunes = LUNES + timedelta(days=7)
    assert armar_dia(otro_lunes, base)["tareas"][0]["plazo"] == "2026-12-21T20:00"


def test_armar_dos_veces_da_lo_mismo(base: Almacen) -> None:
    recurrente(base)
    clase(base)
    assert armar_dia(LUNES, base) == armar_dia(LUNES, base)


def test_una_tarea_hecha_no_reaparece_ese_dia(base: Almacen) -> None:
    hecha = recurrente(base, "Repaso")
    recurrente(base, "Gimnasio")
    base.marcar_hecha(
        Hecha(
            fecha=LUNES,
            id_tarea=f"recurrente-{hecha.id}",
            nombre="Repaso",
            categoria="general",
            estimada=2,
            real=3,
        )
    )
    assert [t["nombre"] for t in armar_dia(LUNES, base)["tareas"]] == ["Gimnasio"]
    siguiente = armar_dia(LUNES + timedelta(days=7), base)
    assert [t["nombre"] for t in siguiente["tareas"]] == ["Repaso", "Gimnasio"]


def test_sin_hechas_quita_tambien_las_dependencias() -> None:
    datos = {
        "fecha": "2026-12-14",
        "tareas": [
            {"id": "a"},
            {"id": "b", "depende_de": ["a"]},
            {"id": "c", "depende_de": ["a", "b"]},
        ],
    }
    assert sin_hechas(datos, {"a"})["tareas"] == [
        {"id": "b", "depende_de": []},
        {"id": "c", "depende_de": ["b"]},
    ]
    assert datos["tareas"][1]["depende_de"] == ["a"]  # el original no cambia


def test_el_dia_armado_se_puede_planificar(base: Almacen) -> None:
    recurrente(base, obligatoria=True, desde=time(14), hasta=time(18))
    clase(base)
    dia = Dia.model_validate(armar_dia(LUNES, base))
    plan = resolver_dia(dia).plan
    assert len(plan.asignaciones) == 1
    assert errores_del_plan(inicios_de(plan), dia.tareas, dia.eventos, 32) == []


def _con(tareas: list | None = None, eventos: list | None = None) -> dict:
    return {"tareas": tareas or [], "eventos": eventos or []}


def test_lo_agregado_va_despues_de_lo_guardado(base: Almacen) -> None:
    recurrente(base)
    base.registrar_cambios(LUNES, _con(), _con([{"id": "x", "nombre": "A mano", "duracion": 1, "prioridad": 3}]))
    assert [t["nombre"] for t in armar_dia(LUNES, base)["tareas"]] == ["Repaso", "A mano"]


def test_dos_agregados_con_el_mismo_id_no_se_pisan(base: Almacen) -> None:
    tarea_ = {"id": "x", "nombre": "A mano", "duracion": 1, "prioridad": 3}
    base.registrar_cambios(LUNES, _con(), _con([tarea_]))
    base.registrar_cambios(LUNES, _con(), _con([tarea_]))
    ids = [t["id"] for t in armar_dia(LUNES, base)["tareas"]]
    assert len(set(ids)) == 2


def test_lo_quitado_es_solo_de_esa_fecha(base: Almacen) -> None:
    recurrente(base)
    base.registrar_cambios(LUNES, armar_dia(LUNES, base), _con())
    assert armar_dia(LUNES, base)["tareas"] == []
    assert len(armar_dia(LUNES + timedelta(days=7), base)["tareas"]) == 1


def test_una_dependencia_hacia_algo_que_ya_no_esta_se_quita(base: Almacen) -> None:
    r = recurrente(base)
    antes = armar_dia(LUNES, base)
    nueva = {"id": "x", "nombre": "A mano", "duracion": 1, "prioridad": 3,
             "depende_de": [f"recurrente-{r.id}"]}
    base.registrar_cambios(LUNES, antes, {**antes, "tareas": [*antes["tareas"], nueva]})
    base.guardar(r.model_copy(update={"activa": False}))
    assert armar_dia(LUNES, base)["tareas"][0]["depende_de"] == []


@pytest.mark.parametrize(("ventana", "avisa"), [([4, 8], True), ([4, 10], False)])
def test_avisa_si_una_tarea_a_mano_no_cabe_entre_las_clases(
    base: Almacen, ventana: list[int], avisa: bool
) -> None:
    clase(base)  # 08:00 a 10:00, franjas 4 a 8
    nueva = {"id": "x", "nombre": "Trámite", "duracion": 2, "prioridad": 3, "ventanas": [ventana]}
    antes = armar_dia(LUNES, base)
    base.registrar_cambios(LUNES, antes, {**antes, "tareas": [nueva]})
    datos, avisos = armar_con_avisos(LUNES, base)
    assert [t["nombre"] for t in datos["tareas"]] == ["Trámite"]
    assert any("choca con tus eventos" in a for a in avisos) is avisa


# --- Eventos que cuentan como descanso ---------------------------------------


def _manana_larga(base: Almacen, descanso: bool) -> Dia:
    """Trabajo de 10 a 13, almuerzo de 13 a 14 y un repaso que solo puede ir a las 14."""
    clase(base, "Trabajo", inicio=time(10), fin=time(13))
    clase(base, "Almuerzo", inicio=time(13), fin=time(14),
          tipo="pausa" if descanso else "ocupado")
    recurrente(base, desde=time(14), hasta=time(15), hora_plazo=time(18))
    return Dia.model_validate(armar_dia(LUNES, base))


def test_sin_marcar_descanso_el_almuerzo_cuenta_como_trabajo(base: Almacen) -> None:
    plan = resolver_dia(_manana_larga(base, descanso=False)).plan
    assert "tope" in next(iter(plan.omitidas.values()))


@pytest.mark.parametrize("solver", ["cpsat", "edf"])
def test_un_evento_de_descanso_corta_la_racha(base: Almacen, solver: str) -> None:
    dia = _manana_larga(base, descanso=True)
    plan = resolver_dia(dia, solver).plan
    inicios = inicios_de(plan)
    assert inicios == {"recurrente-1": 16, "clase-2": 14}


def test_el_descanso_vuelve_a_ser_evento_para_mostrar_y_simular(base: Almacen) -> None:
    dia = _manana_larga(base, descanso=True)
    visible, plan = separar_pausas(dia, resolver_dia(dia).plan)
    assert [t.nombre for t in visible.tareas] == ["Repaso"]
    assert [a.id_tarea for a in plan.asignaciones] == ["recurrente-1"]
    assert {e.nombre: (e.inicio, e.fin) for e in visible.eventos} == {
        "Trabajo": (8, 14),
        "Almuerzo": (14, 16),
    }


def test_el_riesgo_no_alarga_el_descanso(base: Almacen) -> None:
    dia = _manana_larga(base, descanso=True)
    visible, plan = separar_pausas(dia, resolver_dia(dia).plan)
    riesgo = simular_riesgo(plan, visible.tareas, visible.eventos, visible.configuracion)
    assert set(riesgo) == {"recurrente-1"}


def test_un_descanso_fuera_del_dia_no_lo_vuelve_infactible(base: Almacen) -> None:
    clase(base, "Cena", inicio=time(22, 30), fin=time(23, 30), tipo="pausa")
    datos = armar_dia(LUNES, base)
    assert datos["tareas"] == []
    assert [e["nombre"] for e in datos["eventos"]] == ["Cena"]


def test_un_descanso_que_pasa_el_final_del_dia_se_recorta(base: Almacen) -> None:
    clase(base, "Cena", inicio=time(21, 30), fin=time(22, 30), tipo="pausa")
    assert armar_dia(LUNES, base)["tareas"][0]["ventanas"] == [[31, 32]]


def test_un_descanso_quitado_del_dia_no_vuelve(base: Almacen) -> None:
    clase(base, "Almuerzo", tipo="pausa")
    antes = armar_dia(LUNES, base)
    base.registrar_cambios(LUNES, antes, {**antes, "tareas": []})
    assert armar_dia(LUNES, base)["tareas"] == []


def test_un_evento_de_varios_dias_aparece_en_cada_uno(base: Almacen) -> None:
    clase(base, "Almuerzo", dias_semana={0, 2, 4}, tipo="pausa")
    presentes = [bool(armar_dia(LUNES + timedelta(days=d), base)["tareas"]) for d in range(7)]
    assert presentes == [True, False, True, False, True, False, False]


# --- Tareas de horario fijo y opcionales -------------------------------------


def fija(base: Almacen, nombre: str = "Gimnasio", hora: time = time(18), **campos) -> TareaFrecuente:
    return recurrente(base, nombre, horario="fijo", hora=hora, **campos)


@pytest.mark.parametrize("solver", ["cpsat", "edf"])
def test_una_tarea_fija_entra_a_su_hora(base: Almacen, solver: str) -> None:
    fija(base)
    recurrente(base, "Repaso")
    dia = Dia.model_validate(armar_dia(LUNES, base))
    assert inicios_de(resolver_dia(dia, solver).plan)["recurrente-1"] == 24


def test_una_tarea_fija_no_muestra_plazo_ni_riesgo(base: Almacen) -> None:
    fija(base)
    dia = Dia.model_validate(armar_dia(LUNES, base))
    visible, plan = separar_pausas(dia, resolver_dia(dia).plan)
    assert [(t.nombre, t.plazo) for t in visible.tareas] == [("Gimnasio", None)]
    assert simular_riesgo(plan, visible.tareas, visible.eventos, visible.configuracion) == {}


def test_una_tarea_fija_que_choca_con_un_evento_se_avisa(base: Almacen) -> None:
    clase(base, "Cita", inicio=time(18), fin=time(19))
    fija(base)
    datos, avisos = armar_con_avisos(LUNES, base)
    assert datos["tareas"] == []
    assert avisos == ["«Gimnasio» no entra este día: a las 18:00 ya tienes otra cosa."]


def test_de_dos_fijas_a_la_misma_hora_entra_la_primera(base: Almacen) -> None:
    fija(base)
    fija(base, "Natación")
    datos, avisos = armar_con_avisos(LUNES, base)
    assert [t["nombre"] for t in datos["tareas"]] == ["Gimnasio"]
    assert len(avisos) == 1


def test_una_tarea_fija_que_romperia_el_tope_se_avisa(base: Almacen) -> None:
    clase(base, "Trabajo", inicio=time(15), fin=time(18))
    fija(base)
    datos, avisos = armar_con_avisos(LUNES, base)
    assert datos["tareas"] == []
    assert "más de 3 h de trabajo seguido" in avisos[0]
    assert resolver_dia(Dia.model_validate(datos)).plan.estado == "OPTIMAL"


def test_una_fija_de_categoria_pausa_no_cuenta_para_el_tope(base: Almacen) -> None:
    clase(base, "Trabajo", inicio=time(15), fin=time(18))
    fija(base, "Cena", categoria="comida")
    assert armar_con_avisos(LUNES, base)[1] == []


def test_una_opcional_no_entra_sola_aunque_tenga_dias(base: Almacen) -> None:
    recurrente(base, "Leer", horario="opcional")
    assert armar_dia(LUNES, base)["tareas"] == []
