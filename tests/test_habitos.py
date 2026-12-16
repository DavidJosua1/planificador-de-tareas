"""Detección de hábitos en el historial."""

from datetime import date, time, timedelta

import pytest

from planificador import habitos as hb
from planificador.almacen import Almacen, Hecha, TareaFrecuente

HOY = date(2026, 12, 16)  # miércoles
MARTES = date(2026, 12, 15)


def hecha(fecha: date, nombre: str = "Gimnasio", inicio: time | None = None, estimada: int = 2) -> Hecha:
    return Hecha(fecha=fecha, id_tarea=f"{nombre}-{fecha}", nombre=nombre, categoria="salud",
                 estimada=estimada, real=2.0, inicio=inicio)


def martes(*semanas_atras: int, **campos) -> list[Hecha]:
    return [hecha(MARTES - timedelta(weeks=k), **campos) for k in semanas_atras]


def test_tres_martes_seguidos() -> None:
    (h,) = hb.detectar(martes(0, 1, 2), HOY)
    assert h.dias_semana == {1}
    assert h.motivo == "Lo sugiero porque lo hiciste 3 martes seguidos."


def test_tres_de_seis_sin_ser_seguidos() -> None:
    (h,) = hb.detectar(martes(0, 2, 4), HOY)
    assert h.motivo == "Lo sugiero porque lo hiciste 3 de los últimos 6 martes."


@pytest.mark.parametrize("semanas", [(), (0,), (0, 1), (6, 7, 8)], ids=["nada", "una", "dos", "viejas"])
def test_sin_patron_no_hay_habito(semanas: tuple[int, ...]) -> None:
    assert hb.detectar(martes(*semanas), HOY) == []


def test_tareas_sueltas_en_dias_distintos_no_son_habito() -> None:
    sueltas = [hecha(MARTES - timedelta(days=9 * k)) for k in range(5)]
    assert hb.detectar(sueltas, HOY) == []


def test_lo_de_hoy_todavia_no_cuenta() -> None:
    assert hb.detectar(martes(0, 1, 2), MARTES) == []


def test_dos_dias_de_la_semana_en_una_sola_sugerencia() -> None:
    jueves = [hecha(date(2026, 12, 10) - timedelta(weeks=k)) for k in range(3)]
    (h,) = hb.detectar([*martes(0, 1, 2), *jueves], HOY)
    assert h.dias_semana == {1, 3}
    assert "3 martes seguidos y lo hiciste 3 jueves seguidos" in h.motivo


def test_el_nombre_se_compara_sin_tildes_mayusculas_ni_partes() -> None:
    registros = [hecha(MARTES, "Análisis (1 de 2)"), hecha(MARTES - timedelta(weeks=1), "analisis"),
                 hecha(MARTES - timedelta(weeks=2), "ANÁLISIS ")]
    assert len(hb.detectar(registros, HOY)) == 1


def test_la_duracion_es_la_mediana() -> None:
    registros = [hecha(MARTES - timedelta(weeks=k), estimada=e) for k, e in enumerate([2, 3, 10])]
    assert hb.detectar(registros, HOY)[0].duracion == 3


def test_con_hora_habitual_propone_una_ventana() -> None:
    (h,) = hb.detectar(martes(0, 1, 2, inicio=time(18)), HOY)
    assert (h.desde, h.hasta) == (time(17), time(20))


@pytest.mark.parametrize("horas", [[time(8), time(13), time(19)], [time(8), None, None]], ids=["dispersa", "pocas"])
def test_sin_hora_habitual_no_hay_ventana(horas: list[time | None]) -> None:
    registros = [hecha(MARTES - timedelta(weeks=k), inicio=h) for k, h in enumerate(horas)]
    assert hb.detectar(registros, HOY)[0].desde is None


def test_lo_que_ya_es_tarea_frecuente_no_se_sugiere() -> None:
    frecuente = TareaFrecuente(nombre="gimnasio", duracion=2, dias_semana={1})
    assert hb.detectar(martes(0, 1, 2), HOY, [frecuente]) == []


def test_determinista_aunque_cambie_el_orden() -> None:
    registros = martes(0, 1, 2, inicio=time(18))
    assert hb.detectar(registros, HOY) == hb.detectar(registros[::-1], HOY)


# --- Con la base -------------------------------------------------------------


@pytest.fixture
def a() -> Almacen:
    almacen = Almacen()
    for h in martes(0, 1, 2, inicio=time(18)):
        almacen.marcar_hecha(h)
    return almacen


def test_sugerir_no_crea_nada(a: Almacen) -> None:
    assert hb.sugeridos(a, HOY)
    assert a.listar(TareaFrecuente) == []


def test_convertir_crea_la_tarea_frecuente(a: Almacen) -> None:
    (h,) = hb.sugeridos(a, HOY)
    hb.convertir(h, a)
    (f,) = a.listar(TareaFrecuente)
    assert (f.nombre, f.dias_semana, f.duracion, f.desde) == ("Gimnasio", {1}, 2, time(17))
    assert hb.sugeridos(a, HOY) == []


def test_un_habito_rechazado_no_vuelve(a: Almacen) -> None:
    hb.rechazar(a, hb.sugeridos(a, HOY)[0].clave)
    assert hb.sugeridos(a, HOY) == []
    hb.olvidar_rechazos(a)
    assert hb.sugeridos(a, HOY)
