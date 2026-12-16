"""Exportar a .ics."""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from planificador import calendario_ics as ics
from planificador import dias_guardados
from planificador.semana import OCUPADO, PAUSA, TAREA, Bloque, DiaDeSemana
from planificador.tiempo import franja_a_momento

APP = str(Path(__file__).parent.parent / "app.py")
LUNES = date(2026, 12, 14)
AHORA = datetime(2026, 12, 14, 7)


def peru(momento: datetime) -> datetime:
    return momento.replace(tzinfo=timezone(timedelta(hours=-5))).astimezone(timezone.utc)


def semana() -> list[DiaDeSemana]:
    return [DiaDeSemana(LUNES, [
        Bloque(LUNES, "Clase", OCUPADO, 6, 10, "clase-1"),
        Bloque(LUNES, "Almuerzo", PAUSA, 14, 16, "clase-2"),
        Bloque(LUNES, "Repaso", TAREA, 20, 23, "recurrente-1"),
    ])]


def exportar(**opciones) -> tuple[str, int]:
    return ics.exportar(semana(), AHORA, a_utc=peru, **opciones)


@pytest.mark.parametrize(
    ("franja", "esperado"),
    [(0, datetime(2026, 12, 14, 6)), (3, datetime(2026, 12, 14, 7, 30)), (36, datetime(2026, 12, 15, 0))],
)
def test_franja_a_momento(franja: int, esperado: datetime) -> None:
    assert franja_a_momento(LUNES, franja) == esperado


def test_un_evento_por_bloque() -> None:
    texto, cuantos = exportar()
    assert cuantos == texto.count("BEGIN:VEVENT") == texto.count("END:VEVENT") == 3


def test_solo_tareas() -> None:
    texto, cuantos = exportar(solo_tareas=True)
    assert cuantos == 1 and "SUMMARY:Repaso" in texto and "Clase" not in texto


def test_las_horas_salen_en_utc() -> None:
    texto, _ = exportar(solo_tareas=True)
    assert "DTSTART:20261214T210000Z" in texto  # 16:00 en Perú
    assert "DTEND:20261214T223000Z" in texto


@pytest.mark.parametrize("minutos", [0, 10, 60])
def test_recordatorio(minutos: int) -> None:
    texto, _ = exportar(recordatorio=minutos)
    assert texto.count(f"TRIGGER:-PT{minutos}M") == 3
    assert texto.count("ACTION:DISPLAY") == 3


def test_sin_recordatorio() -> None:
    assert "VALARM" not in exportar(recordatorio=None)[0]


def test_exportar_dos_veces_da_los_mismos_uid() -> None:
    assert exportar() == exportar()


def test_lineas_con_crlf() -> None:
    texto, _ = exportar()
    assert texto.count("\n") == texto.count("\r\n")


def test_el_texto_se_escapa() -> None:
    lineas = ics.evento("x", "a, b; c\\d\ne", AHORA, AHORA, AHORA, None, peru)
    assert "SUMMARY:a\\, b\\; c\\\\d\\ne" in lineas


@pytest.mark.parametrize("nombre", ["a" * 300, "ñ" * 200, "Análisis " * 40])
def test_ninguna_linea_pasa_de_75_octetos(nombre: str) -> None:
    texto = ics.calendario([ics.evento("x", nombre, AHORA, AHORA, AHORA, 10, peru)])
    assert max(len(l.encode("utf-8")) for l in texto.split("\r\n")) <= 75
    assert f"SUMMARY:{nombre}" in texto.replace("\r\n ", "")


# --- La interfaz -------------------------------------------------------------


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch) -> AppTest:
    monkeypatch.setattr(dias_guardados, "reloj", lambda: AHORA)
    nueva = AppTest.from_file(APP, default_timeout=120)
    nueva.session_state["vista_plan"] = "Semana"
    return nueva.run()


def test_el_boton_abre_el_dialogo(app: AppTest) -> None:
    app = app.button(key="exportar_calendario").click().run()
    assert not app.exception
    assert app.session_state["dialogo"][0] == "exportar"


def test_una_semana_vacia_lo_dice(app: AppTest) -> None:
    app = app.button(key="exportar_calendario").click().run()
    assert any("nada que exportar" in i.value for i in app.info)
