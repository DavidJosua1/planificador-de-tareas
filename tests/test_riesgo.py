"""Monte Carlo de plazos y variación de Las Vegas."""

import csv
from time import perf_counter

import pytest

from planificador.algoritmos_curso.branch_and_bound import resolver_branch_and_bound
from planificador.modelos import Asignacion, Configuracion, Plan, cargar_dia
from planificador.riesgo import medir_variacion_las_vegas, simular_riesgo
from planificador.solver_cpsat import resolver_cpsat
from utilidades import evento, instancia_aleatoria, tarea


SIN_SESGO = Configuracion(factor_sesgo_inicial=1)
EXACTO = Configuracion(factor_sesgo_inicial=1, sigma_duracion=0)


def _plan(tareas, inicios: dict[str, int]) -> Plan:
    por_id = {t.id: t for t in tareas}
    return Plan(
        estado="FEASIBLE",
        asignaciones=[
            Asignacion(id_tarea=i, inicio=s, fin=s + por_id[i].duracion)
            for i, s in inicios.items()
        ],
    )


def test_sin_varianza_la_probabilidad_es_cero_o_uno() -> None:
    tareas = [
        tarea("justa", plazo=2),
        tarea("tarde", plazo=5),  # el plan la termina en 6
        tarea("con-evento", 3, plazo=11),
    ]
    plan = _plan(tareas, {"justa": 0, "tarde": 4, "con-evento": 8})
    riesgo = simular_riesgo(plan, tareas, [evento("e", 6, 8)], EXACTO)
    assert riesgo == {"justa": 1.0, "tarde": 0.0, "con-evento": 1.0}


@pytest.mark.parametrize("nombre", ["dia_universitario", "dia_con_holgura"])
def test_sin_varianza_coincide_con_el_plan_de_un_dia_real(nombre: str) -> None:
    dia = cargar_dia(f"datos/ejemplos/{nombre}.json")
    plan = resolver_cpsat(dia.tareas, dia.eventos, dia.configuracion)
    fines = {a.id_tarea: a.fin for a in plan.asignaciones}
    conf = dia.configuracion.model_copy(update={"sigma_duracion": 0, "factor_sesgo_inicial": 1})
    riesgo = simular_riesgo(plan, dia.tareas, dia.eventos, conf)
    assert riesgo == {
        t.id: float(fines[t.id] <= t.plazo) for t in dia.tareas if t.plazo is not None
    }


def test_sin_holgura_la_probabilidad_es_un_medio() -> None:
    """La estimación es la mediana: terminar justo en el plazo es cara o sello."""
    tareas = [tarea("a", 4, plazo=4)]
    riesgo = simular_riesgo(_plan(tareas, {"a": 0}), tareas, [], SIN_SESGO)
    assert riesgo["a"] == pytest.approx(0.5, abs=0.02)


def test_el_sesgo_inicial_baja_la_probabilidad() -> None:
    """Con mediana 1.25 · d: P(Z <= -ln(1.25) / 0.3) = P(Z <= -0.744) = 0.228."""
    tareas = [tarea("a", 4, plazo=4)]
    riesgo = simular_riesgo(_plan(tareas, {"a": 0}), tareas, [])
    assert riesgo["a"] == pytest.approx(0.228, abs=0.02)


def test_el_historial_de_una_categoria_reemplaza_al_sesgo() -> None:
    tareas = [tarea("a", 4, plazo=4, categoria="estudio")]
    plan = _plan(tareas, {"a": 0})
    propio = simular_riesgo(plan, tareas, [], factores={"estudio": 1.0})["a"]
    ajeno = simular_riesgo(plan, tareas, [], factores={"salud": 1.0})["a"]
    assert propio == pytest.approx(0.5, abs=0.02)
    assert ajeno == pytest.approx(0.228, abs=0.02)


def test_sin_varianza_y_con_sesgo_sigue_siendo_cero_o_uno() -> None:
    tareas = [tarea("a", 4, plazo=4), tarea("b", 4, plazo=11)]  # duran 5 franjas
    plan = _plan(tareas, {"a": 0, "b": 4})
    conf = Configuracion(sigma_duracion=0)
    assert simular_riesgo(plan, tareas, [], conf) == {"a": 0.0, "b": 1.0}


def test_mas_holgura_da_mas_probabilidad() -> None:
    probabilidades = []
    for plazo in (4, 5, 6, 8):
        tareas = [tarea("a", 4, plazo=plazo)]
        probabilidades.append(simular_riesgo(_plan(tareas, {"a": 0}), tareas, [])["a"])
    assert probabilidades == sorted(probabilidades)
    assert probabilidades[-1] > 0.9


def test_el_retraso_se_propaga_a_la_siguiente_tarea() -> None:
    tareas = [tarea("a", 4), tarea("b", 2, plazo=7)]
    pegada = simular_riesgo(_plan(tareas, {"a": 0, "b": 4}), tareas, [], SIN_SESGO)["b"]
    sola = simular_riesgo(_plan(tareas[1:], {"b": 4}), tareas, [], SIN_SESGO)["b"]
    assert pegada < sola - 0.05


def test_un_evento_interrumpe_la_tarea() -> None:
    """Si no acaba antes de la clase, termina después de ella: P(d <= 2) = 1/2."""
    tareas = [tarea("a", 2, plazo=3)]
    eventos = [evento("clase", 2, 6)]
    riesgo = simular_riesgo(_plan(tareas, {"a": 0}), tareas, eventos, SIN_SESGO)
    assert riesgo["a"] == pytest.approx(0.5, abs=0.02)


def test_tareas_fuera_del_plan() -> None:
    tareas = [tarea("hoy", plazo=20), tarea("luego", plazo=200), tarea("libre")]
    assert simular_riesgo(_plan(tareas, {}), tareas, []) == {"hoy": 0.0}


def test_el_margen_sube_las_probabilidades_del_dia_pequeno() -> None:
    dia = cargar_dia("datos/ejemplos/dia_pequeno.json")
    riesgos = []
    for w_margen in (0, dia.configuracion.w_margen):
        # Sin el tope: con él, en este día la lectura queda fuera (ver test_tope).
        conf = dia.configuracion.model_copy(
            update={"w_margen": w_margen, "max_franjas_seguidas": None}
        )
        plan = resolver_cpsat(dia.tareas, dia.eventos, conf)
        riesgos.append(simular_riesgo(plan, dia.tareas, dia.eventos, conf))
    sin, con = riesgos
    assert set(con) == {"informe", "subir", "estudiar", "lectura"}
    assert all(con[i] >= sin[i] - 0.01 for i in con), (sin, con)  # ruido de Monte Carlo
    assert con["informe"] > 0.9 and con["lectura"] > 0.9
    # Sigue en riesgo: antes de la clase no cabe y arrastra el retraso previo.
    assert con["estudiar"] < 0.2


def test_es_reproducible_con_la_misma_semilla() -> None:
    tareas = [tarea("a", 4, plazo=5)]
    plan = _plan(tareas, {"a": 0})
    assert simular_riesgo(plan, tareas, [], semilla=3) == simular_riesgo(
        plan, tareas, [], semilla=3
    )


@pytest.mark.parametrize("parametros", [{"factores": {"a": 0}}, {"num_simulaciones": 0}])
def test_rechaza_parametros_invalidos(parametros: dict) -> None:
    with pytest.raises(ValueError):
        simular_riesgo(Plan(estado="OPTIMAL"), [], [], **parametros)


def test_diez_mil_simulaciones_de_veinte_tareas_en_menos_de_un_segundo() -> None:
    tareas = [tarea(f"t{i}", 1, plazo=32) for i in range(20)]
    plan = _plan(tareas, {t.id: i for i, t in enumerate(tareas)})
    eventos = [evento(f"e{n}", 20 + 3 * n, 21 + 3 * n) for n in range(4)]
    comienzo = perf_counter()
    riesgo = simular_riesgo(plan, tareas, eventos, num_simulaciones=10_000)
    duracion = perf_counter() - comienzo
    print(f"\n10 000 simulaciones de 20 tareas: {duracion * 1000:.1f} ms")
    assert len(riesgo) == 20
    assert duracion < 1


def test_variacion_de_las_vegas_entre_treinta_semillas(tmp_path) -> None:
    tareas, eventos = instancia_aleatoria(3, num_tareas=5, num_franjas=12)
    conf = Configuracion(num_franjas=12)
    variacion = medir_variacion_las_vegas(tareas, eventos, conf, repeticiones=1)

    optimo = resolver_branch_and_bound(tareas, eventos, conf).plan.costo
    assert [c.semilla for c in variacion.corridas] == list(range(30))
    assert {c.costo for c in variacion.corridas} == {optimo}  # la respuesta no varía
    assert variacion.nodos.desviacion > 0  # el esfuerzo sí
    assert variacion.nodos.minimo <= variacion.nodos.mediana <= variacion.nodos.maximo
    assert variacion.tiempo_s.coeficiente_variacion > 0

    ruta = tmp_path / "sub" / "las_vegas.csv"
    variacion.guardar_csv(ruta)
    with ruta.open(encoding="utf-8") as archivo:
        filas = list(csv.DictReader(archivo))
    assert len(filas) == 30
    assert int(filas[7]["nodos"]) == variacion.corridas[7].nodos


def test_las_vegas_necesita_al_menos_dos_semillas() -> None:
    with pytest.raises(ValueError):
        medir_variacion_las_vegas([tarea("a")], [], semillas=[0])
