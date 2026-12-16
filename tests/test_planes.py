"""Tests de los planes guardados por fecha. Siempre sobre una base temporal."""

import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from planificador import almacen as modulo
from planificador.almacen import Almacen, PlanGuardado, TareaFrecuente
from planificador.ejecucion import con_modo_reproducible, resolver_dia
from planificador.modelos import Asignacion, Dia, Plan
from planificador.riesgo import simular_riesgo

FECHA = date(2026, 12, 16)
EJEMPLOS = Path(__file__).resolve().parent.parent / "datos" / "ejemplos"


@pytest.fixture
def ruta(tmp_path: Path) -> Path:
    return tmp_path / "prueba.db"


@pytest.fixture
def base(ruta: Path) -> Almacen:
    return Almacen(ruta)


def guardado(**campos: Any) -> PlanGuardado:
    datos = {
        "fecha": FECHA.isoformat(),
        "tareas": [
            {"id": "leer", "nombre": "Leer", "duracion": 2, "prioridad": 3,
             "plazo": "2026-12-16T20:00"},
            {"id": "correr", "nombre": "Correr", "duracion": 1, "prioridad": 2},
        ],
        "eventos": [{"id": "clase", "nombre": "Cálculo", "inicio": "08:00", "fin": "10:00"}],
    }
    valores = {
        "datos": datos,
        "dia": Dia.model_validate(datos),
        "plan": Plan(
            estado="OPTIMAL",
            asignaciones=[Asignacion(id_tarea="leer", inicio=8, fin=10)],
            omitidas={"correr": "no hay espacio"},
            avisos=["un aviso"],
            costo=123,
        ),
        "riesgo": {"leer": 0.8731},
        "solver": "cpsat",
        "segundos": 0.42,
    }
    return PlanGuardado(**{**valores, **campos})


# --- Guardar y leer ----------------------------------------------------------


def test_sin_nada_guardado_no_hay_plan(base: Almacen) -> None:
    assert base.plan_guardado(FECHA) is None


@pytest.mark.parametrize(
    "campos",
    [
        {},
        {"solver": "las_vegas", "nodos": 512, "reinicios": 3},
        {"fijadas": {"leer": 8}, "quitadas": ["correr"]},
        {"riesgo": {}},
    ],
    ids=["minimo", "solver_de_busqueda", "editado", "sin_riesgo"],
)
def test_se_lee_igual_tras_reabrir(ruta: Path, campos: dict) -> None:
    original = guardado(**campos)
    Almacen(ruta).guardar_plan(original)
    assert Almacen(ruta).plan_guardado(FECHA) == original


@pytest.mark.parametrize(
    "nombre", ["dia_con_holgura.json", "dia_pequeno.json", "dia_universitario.json"]
)
def test_un_plan_real_se_lee_identico(ruta: Path, nombre: str) -> None:
    dia = con_modo_reproducible(
        Dia.model_validate_json((EJEMPLOS / nombre).read_text(encoding="utf-8")), True
    )
    ejecucion = resolver_dia(dia, "edf")
    riesgo = simular_riesgo(ejecucion.plan, dia.tareas, dia.eventos, dia.configuracion)
    original = PlanGuardado(
        datos={}, dia=dia, plan=ejecucion.plan, riesgo=riesgo,
        solver="edf", segundos=ejecucion.segundos,
    )
    Almacen(ruta).guardar_plan(original)
    assert Almacen(ruta).plan_guardado(dia.fecha) == original


def test_guardar_otra_vez_la_misma_fecha_reemplaza(base: Almacen) -> None:
    base.guardar_plan(guardado())
    nuevo = guardado(segundos=2.0, fijadas={"leer": 8})
    base.guardar_plan(nuevo)
    assert base.plan_guardado(FECHA) == nuevo


def test_cada_fecha_tiene_su_plan(base: Almacen) -> None:
    hoy = guardado()
    manana = FECHA + timedelta(days=1)
    otro = guardado(dia=hoy.dia.model_copy(update={"fecha": manana}), segundos=9.0)
    base.guardar_plan(hoy)
    base.guardar_plan(otro)
    assert base.plan_guardado(FECHA) == hoy
    assert base.plan_guardado(manana) == otro


def test_borrar_plan(base: Almacen) -> None:
    base.guardar_plan(guardado())
    assert base.borrar_plan(FECHA)
    assert base.plan_guardado(FECHA) is None
    assert not base.borrar_plan(FECHA)


# --- Validación --------------------------------------------------------------


@pytest.mark.parametrize(
    "campos",
    [
        {"plan": Plan(estado="INFEASIBLE", motivo="no cabe")},
        {"plan": Plan(estado="UNKNOWN")},
        {"fijadas": {"no-existe": 4}},
        {"quitadas": ["no-existe"]},
        {"fijadas": {"leer": -1}},
        {"fijadas": {"leer": 8}, "quitadas": ["leer"]},
    ],
    ids=["infactible", "sin_respuesta", "fijada_ajena", "quitada_ajena",
         "franja_negativa", "fijada_y_quitada"],
)
def test_planes_que_no_se_pueden_guardar(campos: dict) -> None:
    with pytest.raises(ValidationError):
        guardado(**campos)


def test_guardar_valida_tambien_las_copias(base: Almacen) -> None:
    copia = guardado().model_copy(update={"quitadas": ["no-existe"]})
    with pytest.raises(ValidationError):
        base.guardar_plan(copia)
    assert base.plan_guardado(FECHA) is None


# --- Migración ---------------------------------------------------------------


def base_v3(ruta: Path) -> None:
    """Una base como la que dejaba la etapa A, con algo guardado."""
    with closing(sqlite3.connect(ruta, isolation_level=None)) as conexion:
        conexion.executescript(modulo._ESQUEMA_V1)
        for sentencia in (*modulo._MIGRACION_V2, *modulo._MIGRACION_V3):
            conexion.execute(sentencia)
        conexion.executescript(modulo._ESQUEMA_A_MANO)
        conexion.execute(
            "INSERT INTO tareas_guardadas (nombre, duracion, prioridad, energia, categoria, horario) "
            "VALUES ('Leer paper', 3, 4, 'baja', 'lectura', 'opcional')"
        )
        conexion.execute(
            "INSERT INTO quitados VALUES (?, 'tareas', 'algo')", (FECHA.isoformat(),)
        )


def test_la_migracion_al_esquema_4_conserva_lo_guardado(ruta: Path) -> None:
    base_v3(ruta)
    base = Almacen(ruta)
    assert [t.nombre for t in base.listar(TareaFrecuente)] == ["Leer paper"]
    assert base.quitados(FECHA)["tareas"] == {"algo"}
    base.guardar_plan(guardado())
    assert base.plan_guardado(FECHA) == guardado()


def test_antes_de_migrar_al_esquema_4_queda_una_copia(ruta: Path) -> None:
    base_v3(ruta)
    Almacen(ruta)
    with closing(sqlite3.connect(ruta.with_name("prueba.db.v3.bak"))) as copia:
        assert copia.execute("PRAGMA user_version").fetchone()[0] == 3
        tablas = {f[0] for f in copia.execute("SELECT name FROM sqlite_master")}
        assert "planes" not in tablas


def test_si_falla_la_migracion_al_esquema_4_la_base_queda_en_3(
    ruta: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base_v3(ruta)
    monkeypatch.setattr(
        modulo, "_MIGRACION_V4", (*modulo._MIGRACION_V4[:-1], "ESTO NO ES SQL")
    )
    with pytest.raises(sqlite3.OperationalError):
        Almacen(ruta)
    with closing(sqlite3.connect(ruta)) as conexion:
        assert conexion.execute("PRAGMA user_version").fetchone()[0] == 3
        tablas = {f[0] for f in conexion.execute("SELECT name FROM sqlite_master")}
        assert "planes" not in tablas
