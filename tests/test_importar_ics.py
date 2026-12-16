"""Importar eventos desde un .ics o desde la dirección iCal."""

import io
import traceback
import urllib.error
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from planificador import dias_guardados
from planificador import importar_ics as imp
from planificador.almacen import Almacen, EventoSemanal
from planificador.rutina import armar_dia

APP = str(Path(__file__).parent.parent / "app.py")
HOY = date(2026, 12, 14)
SECRETO = "private-0123456789abcdef"
URL = f"https://calendar.google.com/calendar/ical/alguien/{SECRETO}/basic.ics"


def peru(momento: datetime) -> datetime:
    return momento.astimezone(timezone(timedelta(hours=-5))).replace(tzinfo=None)


def ics(*lineas: str) -> str:
    return "\r\n".join(["BEGIN:VCALENDAR", "BEGIN:VEVENT", *lineas, "END:VEVENT", "END:VCALENDAR"])


def leer(*lineas: str) -> imp.Lectura:
    return imp.leer(ics(*lineas), HOY, peru)


def puntual(inicio: str = "20261216T150000Z", fin: str = "20261216T163000Z") -> imp.Lectura:
    return leer("SUMMARY:Dentista", f"DTSTART:{inicio}", f"DTEND:{fin}")


def semanal(regla: str, *extra: str) -> imp.Lectura:
    return leer("SUMMARY:Clase", "DTSTART:20261214T140000Z", "DTEND:20261214T160000Z",
                f"RRULE:{regla}", *extra)


# --- Leer --------------------------------------------------------------------


def test_un_evento_puntual_pasa_a_evento_del_dia() -> None:
    assert puntual().propuestas == [imp.Propuesta("Dentista", time(10), time(11, 30), fecha=date(2026, 12, 16))]


@pytest.mark.parametrize(
    ("regla", "dias", "hasta"),
    [
        ("FREQ=WEEKLY", {0}, None),
        ("FREQ=WEEKLY;BYDAY=MO,WE,FR", {0, 2, 4}, None),
        ("FREQ=DAILY", set(range(7)), None),
        ("FREQ=WEEKLY;UNTIL=20270115", {0}, date(2027, 1, 15)),
        ("FREQ=WEEKLY;BYDAY=MO,WE;COUNT=3", {0, 2}, date(2026, 12, 21)),
    ],
)
def test_lo_que_se_repite_por_semanas_pasa_a_evento_fijo(regla, dias, hasta) -> None:
    (p,) = semanal(regla).propuestas
    assert p.fecha is None and p.dias_semana == dias and p.hasta == hasta
    assert (p.inicio, p.fin, p.desde) == (time(9), time(11), HOY)


@pytest.mark.parametrize(
    ("regla", "motivo"),
    [("FREQ=MONTHLY", "cada mes"), ("FREQ=YEARLY", "cada año"),
     ("FREQ=WEEKLY;INTERVAL=2", "saltándose"), ("FREQ=WEEKLY;BYDAY=2MO", "semanal simple")],
)
def test_repeticiones_que_no_se_importan_dicen_por_que(regla: str, motivo: str) -> None:
    ((nombre, razon),) = semanal(regla).descartados
    assert nombre == "Clase" and motivo in razon


@pytest.mark.parametrize(
    ("lineas", "motivo"),
    [
        (["DTSTART;VALUE=DATE:20261216", "DTEND;VALUE=DATE:20261217"], "todo el día"),
        (["DTSTART:20261216T150000Z", "DTEND:20261216T160000Z", "STATUS:CANCELLED"], "cancelado"),
        (["DTSTART:20261216T150000Z"], "no tiene hora de fin"),
        (["DTSTART;TZID=Marte/Base:20261216T100000", "DTEND;TZID=Marte/Base:20261216T110000"], "zona horaria"),
        (["DTSTART:20261216T230000", "DTEND:20261217T013000"], "medianoche"),
        (["DTSTART:20261216T030000", "DTEND:20261216T040000"], "fuera del día"),
        (["DTSTART:basura", "DTEND:basura"], "no se pudo leer"),
    ],
)
def test_lo_que_no_se_puede_importar(lineas: list[str], motivo: str) -> None:
    ((_, razon),) = leer("SUMMARY:X", *lineas).descartados
    assert motivo in razon


def test_lo_que_ya_paso_solo_se_cuenta() -> None:
    lectura = puntual("20261201T150000Z", "20261201T160000Z")
    assert lectura.pasados == 1 and not lectura.propuestas and not lectura.descartados
    assert semanal("FREQ=WEEKLY;UNTIL=20261201").pasados == 1


def test_se_redondea_a_medias_horas_y_lo_dice() -> None:
    (p,) = puntual("20261216T151000Z", "20261216T162000Z").propuestas
    assert (p.inicio, p.fin) == (time(10), time(11, 30))
    assert "redondeó" in p.notas[0]


def test_se_recorta_al_dia() -> None:
    (p,) = leer("SUMMARY:X", "DTSTART:20261216T050000", "DTEND:20261216T070000").propuestas
    assert (p.inicio, p.fin) == (time(6), time(7)) and "recortó" in p.notas[0]


def test_el_cambio_de_zona_corre_el_dia_de_la_semana() -> None:
    # Martes 02:00 UTC es lunes 21:00 en Perú.
    (p,) = leer("SUMMARY:X", "DTSTART:20261215T020000Z", "DTEND:20261215T030000Z",
                "RRULE:FREQ=WEEKLY;BYDAY=TU").propuestas
    assert p.dias_semana == {0} and p.inicio == time(21)


def test_con_tzid() -> None:
    (p,) = leer("SUMMARY:X", "DTSTART;TZID=America/Lima:20261216T100000",
                "DTEND;TZID=America/Lima:20261216T110000").propuestas
    assert (p.inicio, p.fin) == (time(10), time(11))


def test_duration_en_vez_de_dtend() -> None:
    (p,) = leer("SUMMARY:X", "DTSTART:20261216T100000", "DURATION:PT1H30M").propuestas
    assert p.fin == time(11, 30)


def test_las_excepciones_se_avisan() -> None:
    (p,) = semanal("FREQ=WEEKLY", "EXDATE:20261221T140000Z").propuestas
    assert any("exceptuadas" in n for n in p.notas)


def test_lineas_plegadas_escapes_y_alarmas() -> None:
    lectura = leer("SUMMARY:Reuni", " ón\\, equipo", "DTSTART:20261216T100000", "DTEND:20261216T110000",
                   "BEGIN:VALARM", "SUMMARY:otra cosa", "END:VALARM")
    assert [p.nombre for p in lectura.propuestas] == ["Reunión, equipo"]


def test_algo_que_no_es_un_calendario() -> None:
    with pytest.raises(ValueError, match="formato iCal"):
        imp.leer("hola", HOY)


def test_leer_no_guarda_nada() -> None:
    semanal("FREQ=WEEKLY")
    assert Almacen().listar(EventoSemanal) == []


# --- Aplicar -----------------------------------------------------------------


def test_aplicar_un_semanal() -> None:
    a = Almacen()
    assert imp.aplicar(semanal("FREQ=WEEKLY").propuestas, a) == (1, [])
    (e,) = a.listar(EventoSemanal)
    assert (e.nombre, e.tipo, e.inicio) == ("Clase", "ocupado", time(9))


def test_aplicar_uno_puntual() -> None:
    a = Almacen()
    assert imp.aplicar(puntual().propuestas, a) == (1, [])
    assert [e["nombre"] for e in armar_dia(date(2026, 12, 16), a)["eventos"]] == ["Dentista"]


@pytest.mark.parametrize("lectura", [puntual(), semanal("FREQ=WEEKLY")], ids=["puntual", "semanal"])
def test_importar_dos_veces_no_duplica(lectura: imp.Lectura) -> None:
    a = Almacen()
    imp.aplicar(lectura.propuestas, a)
    importados, ((_, motivo),) = imp.aplicar(lectura.propuestas, a)
    assert importados == 0 and "ya lo tienes" in motivo


def test_un_choque_no_pisa_lo_que_ya_estaba() -> None:
    a = Almacen()
    imp.aplicar(puntual().propuestas, a)
    otra = imp.Propuesta("Otra", time(11), time(12), fecha=date(2026, 12, 16))
    importados, ((_, motivo),) = imp.aplicar([otra], a)
    assert importados == 0 and "choca con «Dentista»" in motivo


# --- La dirección secreta ----------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [f"http://calendar.google.com/calendar/ical/{SECRETO}/basic.ics",
     f"https://otro.example/calendar/ical/{SECRETO}/basic.ics",
     f"https://calendar.google.com.otro.example/calendar/ical/{SECRETO}",
     f"https://calendar.google.com@otro.example/calendar/ical/{SECRETO}",
     f"file:///calendar/ical/{SECRETO}", SECRETO, ""],
)
def test_solo_se_acepta_la_direccion_de_google(url: str) -> None:
    with pytest.raises(ValueError) as fallo:
        imp.validar_url(url)
    assert SECRETO not in str(fallo.value)


def test_webcal_pasa_a_https() -> None:
    assert imp.validar_url(URL.replace("https://", "webcal://")) == URL


@pytest.mark.parametrize(
    "error",
    [urllib.error.HTTPError(URL, 404, URL, {}, None), urllib.error.URLError(URL),
     TimeoutError(URL), ValueError(f"unknown url type: {URL}")],
    ids=["404", "red", "tiempo", "otro"],
)
def test_ningun_error_de_descarga_muestra_la_direccion(error: Exception) -> None:
    def falla(_: str):
        raise error

    with pytest.raises(ValueError) as fallo:
        imp.descargar(URL, falla)
    impreso = "".join(traceback.format_exception(fallo.value))
    assert SECRETO not in impreso


def test_descarga_correcta() -> None:
    assert imp.descargar(URL, lambda _: io.BytesIO(b"BEGIN:VCALENDAR")) == "BEGIN:VCALENDAR"


def test_un_calendario_enorme_se_rechaza() -> None:
    with pytest.raises(ValueError, match="5 MB"):
        imp.descargar(URL, lambda _: io.BytesIO(b"x" * (imp.MAXIMO_BYTES + 1)))


def test_no_sigue_redirecciones() -> None:
    assert imp._SinRedirecciones().redirect_request(None, None, 302, "", {}, "https://otro.example") is None


# --- La interfaz -------------------------------------------------------------


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch) -> AppTest:
    monkeypatch.setattr(dias_guardados, "reloj", lambda: datetime(2026, 12, 14, 7))
    futuro = ics("SUMMARY:Dentista", "DTSTART:20261216T100000", "DTEND:20261216T110000")
    monkeypatch.setattr(imp, "descargar", lambda url: futuro)
    nueva = AppTest.from_file(APP, default_timeout=120)
    nueva.session_state["vista_plan"] = "Semana"
    return nueva.run().button(key="importar_calendario").click().run()


def campo(app: AppTest, nombre: str) -> str:
    return f"importar_dialogo_{app.session_state['dialogo'][3]}_{nombre}"


def pulsar(app: AppTest, nombre: str) -> AppTest:
    app = app.button(key=campo(app, nombre)).click().run()
    assert not app.exception
    return app


def con_direccion(app: AppTest, recordar: bool = True) -> AppTest:
    app.text_input(key=campo(app, "url")).set_value(URL)
    app.checkbox(key=campo(app, "recordar")).set_value(recordar)
    return pulsar(app, "traer")


def test_la_direccion_se_escribe_oculta(app: AppTest) -> None:
    assert app.text_input(key=campo(app, "url")).proto.type == 1  # PASSWORD


def test_traer_muestra_la_vista_previa_sin_guardar_nada(app: AppTest) -> None:
    app = con_direccion(app)
    assert any("Dentista" in c.label for c in app.checkbox)
    assert armar_dia(date(2026, 12, 16), Almacen())["eventos"] == []


def test_confirmar_importa(app: AppTest) -> None:
    pulsar(con_direccion(app), "confirmar")
    assert [e["nombre"] for e in armar_dia(date(2026, 12, 16), Almacen())["eventos"]] == ["Dentista"]


def test_desmarcado_no_entra(app: AppTest) -> None:
    app = con_direccion(app)
    next(c for c in app.checkbox if "Dentista" in c.label).uncheck()
    app = pulsar(app.run(), "confirmar")
    assert armar_dia(date(2026, 12, 16), Almacen())["eventos"] == []


def test_recordar_guarda_la_direccion_en_la_base(app: AppTest) -> None:
    con_direccion(app)
    assert Almacen().ajuste(imp.CLAVE_URL) == URL


def test_sin_recordar_no_se_guarda(app: AppTest) -> None:
    con_direccion(app, recordar=False)
    assert Almacen().ajuste(imp.CLAVE_URL) is None


def test_la_direccion_guardada_no_se_muestra(app: AppTest) -> None:
    Almacen().guardar_ajuste(imp.CLAVE_URL, URL)
    app = app.run()
    assert not app.text_input
    textos = [e.value for tipo in ("markdown", "caption", "info", "success") for e in app.get(tipo)]
    assert not any(SECRETO in str(t) for t in textos)


def test_olvidar_la_direccion(app: AppTest) -> None:
    Almacen().guardar_ajuste(imp.CLAVE_URL, URL)
    pulsar(app.run(), "olvidar")
    assert Almacen().ajuste(imp.CLAVE_URL) is None
