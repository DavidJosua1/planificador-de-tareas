"""La vista semanal: lo que se lee de cada día y la vista «Semana» de la pestaña «Plan»."""

from datetime import date, datetime, time, timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from planificador import dias_guardados, semana
from planificador.almacen import Almacen, EventoSemanal, Hecha, PlanGuardado, TareaFrecuente
from planificador.ejecucion import resolver_dia
from planificador.modelos import Dia
from planificador.rutina import armar_dia

APP = str(Path(__file__).parent.parent / "app.py")
LUNES = date(2026, 12, 14)


@pytest.fixture(autouse=True)
def reloj(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dias_guardados, "reloj", lambda: datetime(2026, 12, 13, 12))


@pytest.fixture
def base() -> Almacen:
    a = Almacen()
    a.guardar(EventoSemanal(nombre="Clase", dias_semana={0}, tipo="ocupado", inicio=time(9), fin=time(11)))
    a.guardar(EventoSemanal(nombre="Almuerzo", dias_semana={0}, tipo="pausa", inicio=time(13), fin=time(14)))
    a.guardar(TareaFrecuente(nombre="Repaso", duracion=2, dias_semana={0}))
    return a


def guardar_plan(a: Almacen, fecha: date = LUNES) -> None:
    datos = armar_dia(fecha, a)
    dia = Dia.model_validate(datos)
    plan = resolver_dia(dia, "edf").plan
    a.guardar_plan(PlanGuardado(datos=datos, dia=dia, plan=plan, riesgo={}, solver="edf", segundos=0))


@pytest.mark.parametrize("dias", range(7))
def test_lunes_de(dias: int) -> None:
    assert semana.lunes_de(LUNES + timedelta(days=dias)) == LUNES


def test_la_semana_va_de_lunes_a_domingo(base: Almacen) -> None:
    fechas = [d.fecha for d in semana.leer_semana(LUNES, base)]
    assert fechas == [LUNES + timedelta(days=i) for i in range(7)]


def test_ocupado_y_pausa_se_distinguen(base: Almacen) -> None:
    tipos = {b.nombre: b.tipo for b in semana.leer_dia(LUNES, base).bloques}
    assert tipos == {"Clase": semana.OCUPADO, "Almuerzo": semana.PAUSA}


def test_sin_plan_las_tareas_no_tienen_hora(base: Almacen) -> None:
    dia = semana.leer_dia(LUNES, base)
    assert not dia.con_plan and dia.pendientes == 1
    assert semana.estado_del_dia(dia) == "Sin plan (1 sin hora)"


def test_con_plan_las_tareas_aparecen(base: Almacen) -> None:
    guardar_plan(base)
    dia = semana.leer_dia(LUNES, base)
    assert dia.con_plan and dia.pendientes == 0
    assert [b.tipo for b in dia.bloques if b.nombre == "Repaso"] == [semana.TAREA]
    assert [b.nombre for b in dia.bloques].count("Almuerzo") == 1


def test_una_tarea_hecha_se_marca(base: Almacen) -> None:
    guardar_plan(base)
    base.marcar_hecha(Hecha(fecha=LUNES, id_tarea="recurrente-1", nombre="Repaso",
                            categoria="general", estimada=2, real=3))
    tipos = {b.nombre: b.tipo for b in semana.leer_dia(LUNES, base).bloques}
    assert tipos["Repaso"] == semana.HECHA


def test_una_tarea_eliminada_despues_de_guardar_no_aparece(base: Almacen) -> None:
    guardar_plan(base)
    base.borrar(TareaFrecuente, 1)
    assert "Repaso" not in {b.nombre for b in semana.leer_dia(LUNES, base).bloques}


def test_un_dia_vacio(base: Almacen) -> None:
    dia = semana.leer_dia(LUNES + timedelta(days=2), base)
    assert dia.bloques == [] and semana.estado_del_dia(dia) == "Sin plan"


@pytest.mark.parametrize("oscuro", [False, True])
def test_el_grafico_se_construye(base: Almacen, oscuro: bool) -> None:
    guardar_plan(base)
    especificacion = semana.grafico(semana.leer_semana(LUNES, base), oscuro).to_dict()
    assert len(especificacion["layer"]) == 3


def test_el_grafico_de_una_semana_vacia() -> None:
    especificacion = semana.grafico(semana.leer_semana(LUNES, Almacen())).to_dict()
    assert len(especificacion["layer"]) == 1


def semana_con(*bloques: tuple[int, int]) -> list[semana.DiaDeSemana]:
    return [semana.DiaDeSemana(
        LUNES, [semana.Bloque(LUNES, "x", semana.TAREA, a, b, str(a)) for a, b in bloques]
    )]


@pytest.mark.parametrize(
    ("bloques", "todas", "esperado"),
    [
        ([(8, 12), (20, 24)], False, (10, 18)),  # solo las horas con algo
        ([(9, 10)], False, (10, 11)),  # de 10:30 a 11:00: se redondea a horas enteras
        ([(8, 12), (20, 24)], True, (6, 22)),
        ([(30, 34)], True, (6, 23)),  # todas las horas nunca recorta lo que hay
        ([], False, (6, 22)),
    ],
)
def test_rango_de_horas(bloques: list, todas: bool, esperado: tuple[int, int]) -> None:
    assert semana.rango_de_horas(semana_con(*bloques), todas) == esperado


@pytest.mark.parametrize("bloques", [[(8, 12)], [(2, 30)]])
def test_cada_hora_mide_lo_mismo_sea_cual_sea_el_rango(bloques: list) -> None:
    dias = semana_con(*bloques)
    desde, hasta = semana.rango_de_horas(dias)
    assert semana.grafico(dias).to_dict()["height"] == (hasta - desde) * semana.ALTO_HORA


def test_el_nombre_completo_sale_tambien_sobre_el_texto(base: Almacen) -> None:
    capas = semana.grafico(semana.leer_semana(LUNES, base)).to_dict()["layer"]
    texto = next(c for c in capas if c["mark"]["type"] == "text")
    assert "nombre" in [t["field"] for t in texto["encoding"]["tooltip"]]


# --- La vista ----------------------------------------------------------------


def app_nueva() -> AppTest:
    app = AppTest.from_file(APP, default_timeout=120)
    app.session_state["vista_plan"] = "Semana"
    app.run()
    assert not app.exception
    return app


def pulsar(app: AppTest, clave: str) -> AppTest:
    app = app.button(key=clave).click().run()
    assert not app.exception
    return app


def test_la_vista_semana_se_muestra() -> None:
    assert "Semana del 07/12 al 13/12/2026" in [s.value for s in app_nueva().subheader]


@pytest.mark.parametrize(
    ("clave", "esperado"),
    [("semana_anterior", date(2026, 11, 30)), ("semana_siguiente", date(2026, 12, 14)),
     ("semana_actual", date(2026, 12, 7))],
)
def test_navegar_entre_semanas(clave: str, esperado: date) -> None:
    assert pulsar(app_nueva(), clave).session_state["semana_lunes"] == esperado


def test_pulsar_un_dia_lo_abre_en_la_pestana_plan() -> None:
    app = pulsar(app_nueva(), "abrir_2026-12-10")
    assert app.session_state["origen"] == "Mi día"
    assert app.session_state["datos"]["fecha"] == "2026-12-10"
    assert app.session_state["vista_plan"] == "Día"
