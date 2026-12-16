"""Tests de `rutina.py`: armar el día de una fecha con lo guardado."""

from datetime import date, time, timedelta
from pathlib import Path

import pytest

from planificador.almacen import Almacen, Clase, Hecha, Plantilla, Recurrente
from planificador.ejecucion import resolver_dia
from planificador.modelos import Dia
from planificador.rutina import armar_con_avisos, armar_dia, sin_hechas
from utilidades import errores_del_plan, inicios_de

LUNES = date(2026, 12, 14)


@pytest.fixture
def base(tmp_path: Path) -> Almacen:
    return Almacen(tmp_path / "prueba.db")


def recurrente(base: Almacen, nombre: str = "Repaso", **campos) -> Recurrente:
    valores = {"duracion": 2, "dias_semana": {0}}
    return base.guardar(Recurrente(nombre=nombre, **{**valores, **campos}))


def clase(base: Almacen, nombre: str = "Cálculo", **campos) -> Clase:
    valores = {
        "dia_semana": 0,
        "inicio": time(8),
        "fin": time(10),
        "vigente_desde": date(2026, 8, 1),
        "vigente_hasta": date(2026, 12, 31),
    }
    return base.guardar(Clase(nombre=nombre, **{**valores, **campos}))


def test_con_la_base_vacia_el_dia_esta_vacio(base: Almacen) -> None:
    assert armar_dia(LUNES, base) == {"fecha": "2026-12-14", "eventos": [], "tareas": []}


@pytest.mark.parametrize("dia_semana", range(7))
def test_cada_dia_recibe_solo_lo_suyo(base: Almacen, dia_semana: int) -> None:
    for d in range(7):
        recurrente(base, f"tarea {d}", dias_semana={d})
        clase(base, f"clase {d}", dia_semana=d)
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
    base.guardar(Plantilla(nombre="Leer", duracion=2))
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
