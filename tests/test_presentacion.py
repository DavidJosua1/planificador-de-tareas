"""Lo que la interfaz muestra, sin Streamlit."""

import json
from datetime import date, datetime, time
from pathlib import Path

import pytest

from planificador import presentacion as vista
from planificador.__main__ import main
from planificador.ejecucion import SOLVERS, resolver_dia
from planificador.energia import curva_energia
from planificador.modelos import Asignacion, Dia, Plan, cargar_dia
from planificador.riesgo import simular_riesgo

EJEMPLOS = Path(__file__).parent.parent / "datos" / "ejemplos"
ARCHIVOS = sorted(EJEMPLOS.glob("*.json"))
FECHA = date(2026, 12, 15)


def datos_de(nombre: str) -> dict:
    return json.loads((EJEMPLOS / nombre).read_text(encoding="utf-8"))


def dia_con(*tareas: dict, eventos: tuple = (), **configuracion) -> Dia:
    return Dia.model_validate(
        {
            "fecha": FECHA.isoformat(),
            "configuracion": configuracion,
            "eventos": list(eventos),
            "tareas": [{"nombre": t["id"], "prioridad": 3, "duracion": 2, **t} for t in tareas],
        }
    )


# --- Descargar y volver a cargar ---------------------------------------------


@pytest.mark.parametrize("archivo", ARCHIVOS, ids=lambda r: r.stem)
def test_descargar_un_ejemplo_no_cambia_nada(archivo: Path) -> None:
    datos = datos_de(archivo.name)
    assert json.loads(vista.a_json(datos)) == datos
    assert vista.validar(datos) == cargar_dia(archivo)


def test_un_dia_creado_se_descarga_y_lo_lee_la_consola(tmp_path: Path, capsys) -> None:
    datos = vista.dia_vacio(FECHA)
    datos = vista.agregar_evento(datos, "Clase de Cálculo", time(8, 0), time(10, 0))
    datos = vista.agregar_tarea(
        datos,
        "Informe de Física",
        1.5,
        prioridad=5,
        energia="alta",
        plazo=datetime(2026, 12, 15, 22, 0),
        plazo_duro=True,
        obligatoria=True,
        ventana=(time(10, 0), time(18, 0)),
    )
    datos = vista.agregar_tarea(datos, "Subirlo", 0.5, depende_de=["informe-de-fisica"])
    ruta = tmp_path / "dia.json"
    ruta.write_text(vista.a_json(datos), encoding="utf-8")

    dia = cargar_dia(ruta)
    assert dia == vista.validar(datos)
    informe = dia.tareas[0]
    assert (informe.duracion, informe.plazo, informe.ventanas) == (3, 32, [(8, 24)])
    assert main([str(ruta)]) == 0
    assert "Informe de Física" in capsys.readouterr().out


# --- Modo reproducible -------------------------------------------------------


def test_el_modo_reproducible_da_mas_tiempo_sin_tocar_el_dia_original() -> None:
    dia = cargar_dia(EJEMPLOS / "dia_universitario.json")
    con = vista.con_modo_reproducible(dia, True).configuracion
    sin = vista.con_modo_reproducible(dia, False).configuracion
    assert (con.reproducible, con.limite_tiempo_s) == (True, vista.LIMITE_REPRODUCIBLE_S)
    assert sin == dia.configuracion
    assert not dia.configuracion.reproducible


# --- Editar el día -----------------------------------------------------------


def test_los_ids_no_llevan_tildes_ni_se_repiten() -> None:
    assert vista.nuevo_id("Práctica de Cálculo", set()) == "practica-de-calculo"
    assert vista.nuevo_id("Ñandú", {"nandu", "nandu-2"}) == "nandu-3"
    assert vista.nuevo_id("¿?", set()) == "tarea"


def test_agregar_no_modifica_los_datos_originales() -> None:
    datos = vista.dia_vacio(FECHA)
    vista.agregar_tarea(datos, "Leer", 1.0)
    vista.agregar_evento(datos, "Clase", time(8, 0), time(9, 0))
    assert datos == {"fecha": "2026-12-15", "eventos": [], "tareas": []}


@pytest.mark.parametrize(
    "cambio, mensaje",
    [
        ({"nombre": "  "}, "necesita un nombre"),
        ({"ventana": (time(12, 0), time(9, 0))}, "terminar después"),
        ({"depende_de": ["no-existe"]}, "que no existe"),
    ],
)
def test_una_tarea_invalida_dice_por_que(cambio: dict, mensaje: str) -> None:
    argumentos = {"nombre": "Leer", "horas": 1.0, **cambio}
    with pytest.raises(ValueError, match=mensaje):
        vista.agregar_tarea(vista.dia_vacio(FECHA), **argumentos)


@pytest.mark.parametrize(
    "inicio, fin, mensaje",
    [
        (time(5, 0), time(7, 0), "el día empieza a las 06:00"),
        (time(10, 0), time(9, 0), "terminar después"),
        (time(8, 30), time(11, 0), "se solapan"),
    ],
)
def test_un_evento_invalido_dice_por_que(inicio: time, fin: time, mensaje: str) -> None:
    datos = vista.agregar_evento(vista.dia_vacio(FECHA), "Clase", time(8, 0), time(9, 0))
    with pytest.raises(ValueError, match=mensaje):
        vista.agregar_evento(datos, "Otra", inicio, fin)


def test_quitar_una_tarea_quita_las_dependencias_de_ella() -> None:
    datos = vista.quitar_tarea(datos_de("dia_pequeno.json"), "informe")
    dia = vista.validar(datos)
    assert "informe" not in {t.id for t in dia.tareas}
    assert all("informe" not in t.depende_de for t in dia.tareas)


def test_quitar_un_evento() -> None:
    datos = vista.quitar_evento(datos_de("dia_pequeno.json"), "clase")
    assert datos["eventos"] == []


def test_un_dia_invalido_se_explica_sin_la_traza_de_pydantic() -> None:
    with pytest.raises(ValueError) as error:
        vista.validar({"fecha": "2026-12-15", "tareas": [{"id": "a", "nombre": "A"}]})
    assert "tareas.0.duracion" in str(error.value)
    assert "https://" not in str(error.value)


def test_la_tabla_de_tareas_muestra_el_plazo_como_se_escribio() -> None:
    filas = vista.tabla_de_tareas(datos_de("dia_universitario.json"))
    ada = next(f for f in filas if f["Tarea"] == "Estudiar ADA")
    assert (ada["Plazo"], ada["Duración (h)"]) == ("18/12 23:59", 2)


# --- Causa de cada omisión, con los motivos que da el solver -----------------


@pytest.mark.parametrize(
    "dia, omitida, causa",
    [
        (cargar_dia(EJEMPLOS / "dia_pequeno.json"), "lectura", "Tope de trabajo seguido"),
        (dia_con({"id": "a", "duracion": 8}), "a", "Tope de trabajo seguido"),
        (dia_con({"id": "a", "plazo": 1, "plazo_duro": True}), "a", "Plazo"),
        (
            dia_con(
                {"id": "a", "plazo": 1, "plazo_duro": True},
                {"id": "b", "depende_de": ["a"]},
            ),
            "b",
            "Dependencia",
        ),
        (dia_con({"id": "a", "ventanas": [[0, 1]]}), "a", "Horario"),
        (
            dia_con(
                {"id": "a"},
                eventos=({"id": "e", "nombre": "E", "inicio": 1, "fin": 4},),
                num_franjas=4,
            ),
            "a",
            "Horario",
        ),
        (
            dia_con(
                {"id": "a", "duracion": 3, "prioridad": 5},
                {"id": "b", "duracion": 3, "prioridad": 1},
                num_franjas=4,
            ),
            "b",
            "Falta de espacio",
        ),
    ],
)
def test_cada_motivo_del_solver_tiene_su_causa(dia: Dia, omitida: str, causa: str) -> None:
    plan = resolver_dia(dia).plan
    nombre = next(t.nombre for t in dia.tareas if t.id == omitida)
    fila = next(f for f in vista.filas_de_omitidas(dia, plan) if f["Tarea"] == nombre)
    assert fila["Causa"] == causa, fila["Motivo"]


def test_el_flujo_maximo_explica_solo_el_dia_en_que_las_obligatorias_no_caben() -> None:
    explicacion = vista.explicacion_de_flujo(cargar_dia(EJEMPLOS / "dia_infactible.json"))
    assert "Faltan 2 franjas (1 h)" in explicacion
    assert vista.explicacion_de_flujo(cargar_dia(EJEMPLOS / "dia_pequeno.json")) is None


# --- Riesgo ------------------------------------------------------------------


def test_la_tabla_de_riesgo_distingue_en_riesgo_a_tiempo_y_fuera() -> None:
    dia = dia_con(
        {"id": "justa", "plazo": 2}, {"id": "holgada", "plazo": 30}, {"id": "fuera", "plazo": 20}
    )
    plan = Plan(
        estado="FEASIBLE",
        asignaciones=[
            Asignacion(id_tarea="justa", inicio=0, fin=2),
            Asignacion(id_tarea="holgada", inicio=4, fin=6),
        ],
    )
    riesgo = simular_riesgo(plan, dia.tareas, dia.eventos, dia.configuracion)
    filas = vista.filas_de_riesgo(dia, plan, riesgo, 0.8)
    assert [(f["Tarea"], f["Estado"]) for f in filas] == [
        ("fuera", vista.FUERA_DEL_PLAN),
        ("justa", vista.EN_RIESGO),
        ("holgada", vista.A_TIEMPO),
    ]


def test_el_umbral_decide_que_esta_en_riesgo() -> None:
    dia = dia_con({"id": "a", "plazo": 3})
    plan = Plan(estado="FEASIBLE", asignaciones=[Asignacion(id_tarea="a", inicio=0, fin=2)])
    assert vista.filas_de_riesgo(dia, plan, {"a": 0.7}, 0.6)[0]["Estado"] == vista.A_TIEMPO
    assert vista.filas_de_riesgo(dia, plan, {"a": 0.7}, 0.8)[0]["Estado"] == vista.EN_RIESGO


# --- Gráficos ----------------------------------------------------------------


def test_el_gantt_tiene_una_barra_por_clase_y_por_tarea_asignada() -> None:
    dia = cargar_dia(EJEMPLOS / "dia_pequeno.json")
    plan = resolver_dia(dia).plan
    barras = vista.filas_del_gantt(dia, plan)
    assert len(barras) == len(dia.eventos) + len(plan.asignaciones)
    clase = barras[0]
    assert (clase["tipo"], clase["inicio"], clase["fin"]) == ("evento fijo", 9.0, 11.0)
    informe = next(b for b in barras if b["nombre"] == "Informe")
    assert (informe["tipo"], informe["horario"]) == ("alta", "06:00-07:30")


def test_dos_tareas_con_el_mismo_nombre_no_comparten_fila() -> None:
    dia = dia_con({"id": "a", "nombre": "Leer"}, {"id": "b", "nombre": "Leer"})
    barras = vista.filas_del_gantt(dia, resolver_dia(dia).plan)
    assert sorted(b["fila"] for b in barras) == ["Leer (a)", "Leer (b)"]


def test_la_curva_es_la_misma_que_usa_el_solver() -> None:
    dia = cargar_dia(EJEMPLOS / "dia_universitario.json")
    puntos = vista.puntos_de_energia(dia.configuracion)
    assert [p["energia"] for p in puntos] == [round(e, 3) for e in curva_energia(dia.configuracion)]
    assert (puntos[0]["hora"], puntos[-1]["hasta"]) == (6.0, 22.0)


@pytest.mark.parametrize("oscuro", [False, True])
def test_los_dos_graficos_comparten_horas_y_margen(oscuro: bool) -> None:
    dia = cargar_dia(EJEMPLOS / "dia_universitario.json")
    plan = resolver_dia(dia).plan
    gantt, curva = (g.to_dict() for g in vista.graficos_del_plan(dia, plan, {}, oscuro))
    linea = curva["layer"][0]["encoding"]
    assert gantt["encoding"]["x"]["scale"]["domain"] == linea["x"]["scale"]["domain"] == [6.0, 22.0]
    assert gantt["encoding"]["y"]["axis"]["minExtent"] == linea["y"]["axis"]["minExtent"]
    assert gantt["encoding"]["color"]["scale"]["domain"] == ["baja", "media", "alta", "evento fijo"]


# --- Los cinco solvers -------------------------------------------------------


def test_compara_los_cinco_solvers_en_el_dia_pequeno() -> None:
    dia = cargar_dia(EJEMPLOS / "dia_pequeno.json")
    filas = vista.filas_de_comparacion(dia, vista.comparar_solvers(dia))
    assert [f["Solver"] for f in filas] == [vista.NOMBRES_SOLVER[s] for s in SOLVERS]
    assert {f["Corrida"] for f in filas} == {vista.COMPLETA}
    exactos = [f for f in filas if f["Solver"] != vista.NOMBRES_SOLVER["edf"]]
    assert len({(f["Prioridad omitida"], f["Costo"]) for f in exactos}) == 1
    assert [f["Nodos"] for f in filas[:2]] == ["—", "—"]


def test_las_corridas_cortadas_quedan_marcadas() -> None:
    dia = cargar_dia(EJEMPLOS / "dia_universitario.json")
    filas = vista.filas_de_comparacion(dia, vista.comparar_solvers(dia, limite_nodos=1000))
    cortadas = [f["Solver"] for f in filas if f["Corrida"] == vista.CORTADA_POR_NODOS]
    assert cortadas == ["Backtracking", "Ramificación y poda", "Las Vegas"]


def test_el_limite_de_la_interfaz_es_de_200_000_nodos() -> None:
    assert vista.LIMITE_NODOS_COMPARACION == 200_000


def test_no_compara_dias_grandes() -> None:
    dia = dia_con(*({"id": f"t{i}"} for i in range(vista.MAX_TAREAS_CURSO + 1)))
    with pytest.raises(ValueError, match="hasta 10 tareas"):
        vista.comparar_solvers(dia)
