"""Lo editado solo para una fecha y las pausas agregadas a un día."""

from datetime import date, time
from pathlib import Path

import pytest

from planificador import rutina
from planificador.almacen import Almacen, EventoSemanal, TareaFrecuente

LUNES = date(2026, 12, 14)
OTRO_LUNES = date(2026, 12, 21)


@pytest.fixture
def base(tmp_path: Path) -> Almacen:
    return Almacen(tmp_path / "editados.db")


def _editar(base: Almacen, id_: str, **cambios) -> None:
    antes = rutina.armar_dia(LUNES, base)
    despues = {
        **antes,
        "tareas": [{**t, **cambios} if t["id"] == id_ else t for t in antes["tareas"]],
    }
    base.registrar_cambios(LUNES, antes, despues)


@pytest.fixture
def repaso(base: Almacen) -> str:
    guardada = base.guardar(TareaFrecuente(nombre="Repaso", duracion=2, dias_semana={0}))
    return f"recurrente-{guardada.id}"


def test_la_edicion_reemplaza_a_la_original_con_su_mismo_id(base: Almacen, repaso: str) -> None:
    _editar(base, repaso, duracion=4)
    tareas = rutina.armar_dia(LUNES, base)["tareas"]
    assert [(t["id"], t["duracion"]) for t in tareas] == [(repaso, 4)]
    assert base.agregados(LUNES)["tareas"] == []


def test_no_toca_otras_fechas_ni_la_tarea_frecuente(base: Almacen, repaso: str) -> None:
    _editar(base, repaso, duracion=4)
    assert rutina.armar_dia(OTRO_LUNES, base)["tareas"][0]["duracion"] == 2
    assert base.listar(TareaFrecuente)[0].duracion == 2


def test_editar_dos_veces_deja_una_sola_version(base: Almacen, repaso: str) -> None:
    _editar(base, repaso, duracion=4)
    _editar(base, repaso, duracion=5)
    assert [t["duracion"] for t in rutina.armar_dia(LUNES, base)["tareas"]] == [5]


def test_restaurar_los_quitados_no_toca_lo_editado(base: Almacen, repaso: str) -> None:
    _editar(base, repaso, duracion=4)
    base.restaurar_quitados(LUNES)
    assert [t["duracion"] for t in rutina.armar_dia(LUNES, base)["tareas"]] == [4]


def test_restaurar_el_original(base: Almacen, repaso: str) -> None:
    _editar(base, repaso, duracion=4)
    assert base.restaurar_original(LUNES, repaso)
    assert rutina.armar_dia(LUNES, base)["tareas"][0]["duracion"] == 2
    assert not base.restaurar_original(LUNES, repaso)


def test_eliminar_solo_este_dia_algo_editado(base: Almacen, repaso: str) -> None:
    _editar(base, repaso, duracion=4)
    antes = rutina.armar_dia(LUNES, base)
    base.registrar_cambios(LUNES, antes, {**antes, "tareas": []})
    assert rutina.armar_dia(LUNES, base)["tareas"] == []
    base.restaurar_quitados(LUNES)
    assert rutina.armar_dia(LUNES, base)["tareas"][0]["duracion"] == 2


def test_la_edicion_no_se_pierde_si_la_original_se_elimina_desde_su_pestana(base: Almacen, repaso: str) -> None:
    _editar(base, repaso, duracion=4)
    base.borrar(TareaFrecuente, 1)
    assert [t["duracion"] for t in rutina.armar_dia(LUNES, base)["tareas"]] == [4]


def test_una_dependencia_hacia_lo_editado_se_conserva(base: Almacen, repaso: str) -> None:
    antes = rutina.armar_dia(LUNES, base)
    nueva = {"id": "resumen", "nombre": "Resumen", "duracion": 1, "prioridad": 3,
             "depende_de": [repaso]}
    base.registrar_cambios(LUNES, antes, {**antes, "tareas": [*antes["tareas"], nueva]})
    _editar(base, repaso, duracion=4)
    tareas = rutina.armar_dia(LUNES, base)["tareas"]
    assert next(t for t in tareas if t["nombre"] == "Resumen")["depende_de"] == [repaso]


def test_una_fija_guardada_cede_su_hora_a_una_fija_editada(base: Almacen) -> None:
    base.guardar(TareaFrecuente(nombre="Gimnasio", duracion=2, dias_semana={0},
                                horario="fijo", hora=time(18)))
    base.guardar(TareaFrecuente(nombre="Piano", duracion=2, dias_semana={0},
                                horario="fijo", hora=time(20)))
    _editar(base, "recurrente-2", ventanas=[[24, 26]], plazo=26)
    datos, avisos = rutina.armar_con_avisos(LUNES, base)
    assert [t["nombre"] for t in datos["tareas"]] == ["Piano"]
    assert any("Gimnasio" in a for a in avisos)


def test_una_pausa_agregada_se_conserva_y_es_pausa(base: Almacen) -> None:
    antes = rutina.armar_dia(LUNES, base)
    pausa = rutina.pausa_del_dia(f"{rutina.PREFIJO_PAUSA}siesta", "Siesta", 14, 16)
    base.registrar_cambios(LUNES, antes, {**antes, "tareas": [pausa]})
    (guardada,) = rutina.armar_dia(LUNES, Almacen(base.ruta))["tareas"]
    assert rutina.es_pausa(guardada)


def test_una_pausa_agregada_gana_a_un_evento_guardado(base: Almacen) -> None:
    antes = rutina.armar_dia(LUNES, base)
    pausa = rutina.pausa_del_dia(f"{rutina.PREFIJO_PAUSA}siesta", "Siesta", 14, 16)
    base.registrar_cambios(LUNES, antes, {**antes, "tareas": [pausa]})
    base.guardar(EventoSemanal(nombre="Trabajo", dias_semana={0}, tipo="ocupado",
                               inicio=time(13), fin=time(15)))
    datos, avisos = rutina.armar_con_avisos(LUNES, base)
    assert datos["eventos"] == []
    assert any("«Trabajo» no aparece este día" in a and "Siesta" in a for a in avisos)


def test_un_evento_guardado_puede_ser_pausa_solo_hoy(base: Almacen) -> None:
    base.guardar(EventoSemanal(nombre="Café", dias_semana={0}, tipo="ocupado",
                               inicio=time(13), fin=time(14)))
    antes = rutina.armar_dia(LUNES, base)
    pausa = rutina.pausa_del_dia("clase-1", "Café", 14, 16)
    base.registrar_cambios(LUNES, antes, {**antes, "eventos": [], "tareas": [pausa]})
    datos = rutina.armar_dia(LUNES, base)
    assert datos["eventos"] == [] and rutina.es_pausa(datos["tareas"][0])
    assert base.quitados(LUNES) == {"tareas": set(), "eventos": set()}
    assert rutina.armar_dia(OTRO_LUNES, base)["eventos"][0]["nombre"] == "Café"


def test_eliminar_en_todos_los_dias_solo_toca_ese_elemento(base: Almacen, repaso: str) -> None:
    base.guardar(TareaFrecuente(nombre="Gimnasio", duracion=2, dias_semana={0}))
    _editar(base, repaso, duracion=4)
    _editar(base, "recurrente-2", duracion=3)
    base.eliminar_en_todos_los_dias(TareaFrecuente, 1, repaso)
    assert set(base.editados(LUNES)) == {"recurrente-2"}
    assert [t.nombre for t in base.listar(TareaFrecuente)] == ["Gimnasio"]


@pytest.mark.parametrize(
    ("id_", "esperado"),
    [("recurrente-3", (TareaFrecuente, 3)), ("clase-12", (EventoSemanal, 12)),
     ("leer~ab12cd34", None), ("pausa-fija-siesta", None), ("clase-de-piano", None)],
)
def test_origen_guardado(id_: str, esperado) -> None:
    assert rutina.origen_guardado(id_) == esperado
