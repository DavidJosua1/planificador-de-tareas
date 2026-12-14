"""Los experimentos en modo rápido y la estadística que usan."""

from pathlib import Path

import pytest

from experimentos import ablacion, comparacion, crecimiento, diagnostico_correccion, graficos
from experimentos.comun import (
    Avance,
    ajustar_holm,
    leer_argumentos,
    leer_csv,
    wilcoxon_pareado,
)


@pytest.fixture(scope="module")
def resultados(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Corre todo una vez en modo rápido, en una carpeta temporal."""
    carpeta = tmp_path_factory.mktemp("resultados")
    argumentos = ["--rapido", "--salida", str(carpeta)]
    for modulo in (comparacion, crecimiento, ablacion, graficos, diagnostico_correccion):
        modulo.main(argumentos)
    return carpeta


def test_los_exactos_coinciden_con_cpsat(resultados: Path) -> None:
    filas = leer_csv(resultados / "comparacion_solvers.csv")
    def clave(fila: dict) -> tuple[int, int]:
        return -int(fila["prioridad_incluida"]), int(fila["costo"])

    referencia = {f["instancia"]: clave(f) for f in filas if f["solver"] == "cpsat"}
    for f in filas:
        if f["costo"]:
            assert f["incumplimientos"] == "0", f
        if f["estado"] == "OPTIMAL":
            assert clave(f) == referencia[f["instancia"]], f
        elif f["solver"] == "edf" and f["costo"]:
            assert clave(f) >= referencia[f["instancia"]], f
    assert {f["solver"] for f in filas} == {*graficos.SOLVERS, "edf"}


def test_el_flujo_no_marca_dias_factibles(resultados: Path) -> None:
    filas = leer_csv(resultados / "comparacion_infactibles.csv")
    detectadas = [f for f in filas if f["resultado"] == "flujo"]
    assert detectadas
    assert all(f["ahorro_s"] for f in detectadas)
    assert all(not f["ahorro_s"] for f in filas if f["resultado"] != "flujo")


def test_la_mochila_es_cota_de_la_prioridad(resultados: Path) -> None:
    filas = leer_csv(resultados / "comparacion_mochila.csv")
    assert filas
    for f in filas:
        assert int(f["valor_cpsat"]) <= int(f["valor_mochila"]) <= int(f["valor_total"])
        assert f["mochila_programable"] in ("si", "no_cabe", "falta_dependencia")
        if f["mochila_programable"] == "si":  # entonces CP-SAT no puede quedar debajo
            assert f["valor_cpsat"] == f["valor_mochila"], f


def test_la_ablacion_tiene_las_ocho_variantes(resultados: Path) -> None:
    filas = leer_csv(resultados / "ablacion.csv")
    for instancia in {f["instancia"] for f in filas}:
        grupo = [f for f in filas if f["instancia"] == instancia]
        assert len({(f["energia"], f["correccion"], f["margen"]) for f in grupo}) == 8
        assert len({f["plazos_hoy"] for f in grupo}) == 1  # mismo denominador
    assert all(f["incumplimientos"] == "0" for f in filas)
    assert leer_csv(resultados / "ablacion_pruebas.csv")


def test_se_dibujan_todos_los_graficos(resultados: Path) -> None:
    imagenes = list(resultados.glob("*.png"))
    assert len(imagenes) == len(graficos.GRAFICOS)
    assert all(p.stat().st_size > 5_000 for p in imagenes)


def test_el_diagnostico_separa_lo_programado_de_lo_cumplido(resultados: Path) -> None:
    filas = leer_csv(resultados / "diagnostico_correccion.csv")
    assert {f["correccion"] for f in filas} == {"0", "1"}
    for f in filas:
        programadas = int(f["programadas"])
        assert 0 <= float(f["tareas_esperadas"]) <= programadas
        if programadas:
            assert float(f["cumplimiento"]) == pytest.approx(
                float(f["tareas_esperadas"]) / programadas
            )
    resumen = leer_csv(resultados / "diagnostico_correccion_resumen.csv")
    assert {r["medida"] for r in resumen} <= set(diagnostico_correccion.MEDIDAS)


def test_el_avance_se_retoma_y_descarta_la_linea_cortada(tmp_path: Path) -> None:
    ruta = tmp_path / "a.jsonl"
    avance = Avance(ruta, huella="v1")
    avance.guardar("x", [{"costo": 3, "p": None}])
    avance.guardar("y", [1])
    with ruta.open("a", encoding="utf-8") as archivo:
        archivo.write('{"clave": "z", "dat')  # el programa murió escribiendo
    assert Avance(ruta, huella="v1").hechas == {"x": [{"costo": 3, "p": None}], "y": [1]}
    Avance(ruta, huella="v1").guardar("z", [2])
    assert set(Avance(ruta, huella="v1").hechas) == {"x", "y", "z"}


def test_el_avance_no_mezcla_versiones_del_codigo(tmp_path: Path) -> None:
    ruta = tmp_path / "a.jsonl"
    Avance(ruta, huella="v1").guardar("x", [1])
    with pytest.raises(SystemExit, match="--reiniciar"):
        Avance(ruta, huella="v2")
    assert Avance(ruta, reiniciar=True, huella="v2").hechas == {}


@pytest.mark.parametrize("modulo", [crecimiento, ablacion])
def test_al_retomar_solo_calcula_lo_que_falta(
    modulo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Se interrumpe en la segunda instancia y al volver no repite la primera."""
    funcion = "_evaluar" if modulo is ablacion else "resolver_cpsat"
    original = getattr(modulo, funcion)
    llamadas: list[str] = []
    cortar_en = 0

    def espiar(*args):
        llamadas.append(args[0].nombre if modulo is ablacion else str(args[0]))
        if len(llamadas) == cortar_en:
            raise KeyboardInterrupt
        return original(*args)

    monkeypatch.setattr(modulo, funcion, espiar)
    completa = ["--rapido", "--salida", str(tmp_path / "completa")]
    modulo.main(completa)
    todas = len(llamadas)
    por_instancia = 8 if modulo is ablacion else 2  # variantes, o los dos CP-SAT

    cortada = ["--rapido", "--salida", str(tmp_path / "cortada")]
    llamadas.clear()
    cortar_en = por_instancia + 2 if modulo is ablacion else por_instancia + 3
    with pytest.raises(KeyboardInterrupt):
        modulo.main(cortada)
    llamadas.clear()
    cortar_en = 0
    modulo.main(cortada)
    # Falta todo menos la primera instancia (y el calentamiento de crecimiento se repite).
    assert len(llamadas) == todas - por_instancia
    nombre = f"{modulo.__name__.split('.')[-1]}.csv"
    assert len(leer_csv(tmp_path / "cortada" / nombre)) == len(
        leer_csv(tmp_path / "completa" / nombre)
    )


def test_el_modo_rapido_no_pisa_los_resultados_reales() -> None:
    assert leer_argumentos("x", ["--rapido"]).salida != leer_argumentos("x", []).salida


def test_wilcoxon_sin_diferencias_no_da_p() -> None:
    prueba = wilcoxon_pareado([1, 2, 3], [1, 2, 3])
    assert (prueba.pares, prueba.distintos, prueba.p) == (3, 0, None)


def test_wilcoxon_detecta_una_diferencia_constante() -> None:
    prueba = wilcoxon_pareado(list(range(10, 20)), list(range(10)))
    assert prueba.diferencia_media == 10
    assert prueba.p < 0.01


def test_holm_es_monotono_e_ignora_los_vacios() -> None:
    assert ajustar_holm([0.01, None, 0.04, 0.03]) == pytest.approx([0.03, None, 0.06, 0.06])
    assert ajustar_holm([0.9, 0.8]) == [1.0, 1.0]
