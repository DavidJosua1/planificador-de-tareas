"""El comando `python -m planificador`."""

import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from planificador import __main__ as principal
from planificador.__main__ import SOLVERS, main
from planificador.ejecucion import AVISO_REPRODUCIBLE_CORTADO

RAIZ = Path(__file__).parent.parent
EJEMPLOS = RAIZ / "datos" / "ejemplos"
PEQUENO = str(EJEMPLOS / "dia_pequeno.json")
INFACTIBLE = str(EJEMPLOS / "dia_infactible.json")
UNIVERSITARIO = str(EJEMPLOS / "dia_universitario.json")


@pytest.mark.parametrize("solver", SOLVERS)
def test_muestra_el_plan_con_cada_solver(solver: str, capsys) -> None:
    assert main([PEQUENO, "--solver", solver, "--limite-nodos", "20000"]) == 0
    salida = capsys.readouterr().out
    assert f"solver {solver}" in salida
    for texto in (
        "Hora",
        "Energía",
        "Clase (fijo)",
        "Probabilidad de cumplir cada plazo",
        "Quedaron fuera",
        "Tiempo del solver:",
    ):
        assert texto in salida


def test_cada_fila_del_plan_lleva_hora_tarea_y_energia(capsys) -> None:
    main([PEQUENO])
    filas = [l for l in capsys.readouterr().out.splitlines() if "Informe" in l]
    assert filas[0].split() == ["06:00-07:30", "Informe", "alta"]


def test_por_defecto_usa_cpsat_y_dice_el_motivo_de_las_omitidas(capsys) -> None:
    assert main([PEQUENO]) == 0
    salida = capsys.readouterr().out
    assert "solver cpsat · OPTIMAL" in salida
    assert "- Lectura: quedó fuera por el tope de 3 h de trabajo seguido" in salida


def test_el_dia_infactible_explica_con_el_flujo_maximo(capsys) -> None:
    assert main([INFACTIBLE]) == 1
    salida = capsys.readouterr().out
    assert "INFEASIBLE" in salida
    assert "'Informe de laboratorio', 'Práctica de Cálculo', 'Preparar la exposición'" in salida
    assert "necesitan 12 franjas (6 h)" in salida
    assert "solo tienen 10 franjas (5 h)" in salida
    assert "Faltan 2 franjas (1 h)" in salida


def test_una_tarea_de_mas_de_3_h_pide_dividirla(tmp_path: Path, capsys) -> None:
    dia = {
        "fecha": "2026-12-15",
        "tareas": [
            {"id": "tesis", "nombre": "Avanzar la tesis", "duracion": 8, "prioridad": 5,
             "energia": "alta"},
        ],
    }
    ruta = tmp_path / "dia.json"
    ruta.write_text(json.dumps(dia), encoding="utf-8")
    assert main([str(ruta)]) == 0
    assert "divídela en bloques de máximo 3 h" in capsys.readouterr().out


@pytest.mark.parametrize("contenido", [None, "{", '{"fecha": "ayer"}'])
def test_un_dia_ilegible_se_dice_sin_traza(tmp_path: Path, capsys, contenido) -> None:
    ruta = tmp_path / "dia.json"
    if contenido is not None:
        ruta.write_text(contenido, encoding="utf-8")
    assert main([str(ruta)]) == 2
    assert "No se pudo leer el día" in capsys.readouterr().err


def test_funciona_como_modulo_con_la_salida_redirigida() -> None:
    proceso = subprocess.run(
        [sys.executable, "-m", "planificador", PEQUENO],
        cwd=RAIZ,
        capture_output=True,
        timeout=120,
    )
    assert proceso.returncode == 0, proceso.stderr
    assert b"Tiempo del solver:" in proceso.stdout


def test_reproducible_da_el_mismo_plan_dos_veces(capsys) -> None:
    salidas = []
    for _ in range(2):
        assert main([UNIVERSITARIO, "--reproducible"]) == 0
        salidas.append(capsys.readouterr().out.split("Tiempo del solver:")[0])
    assert "solver cpsat · OPTIMAL" in salidas[0]
    assert salidas[0] == salidas[1]


@pytest.mark.parametrize(
    "opciones, reproducible, limite", [([], False, 1.0), (["--reproducible"], True, 10.0)]
)
def test_reproducible_configura_el_solver_como_la_interfaz(
    monkeypatch, opciones: list[str], reproducible: bool, limite: float
) -> None:
    vistas = []
    original = principal.resolver_dia

    def espiar(dia, solver, limite_nodos):
        vistas.append(dia.configuracion)
        return original(dia, solver, limite_nodos)

    monkeypatch.setattr(principal, "resolver_dia", espiar)
    assert main([PEQUENO, *opciones]) == 0
    assert vistas[0].reproducible is reproducible
    assert vistas[0].limite_tiempo_s == limite


@pytest.mark.parametrize("opciones, avisa", [([], False), (["--reproducible"], True)])
def test_avisa_si_el_plan_reproducible_se_corta_por_tiempo(
    monkeypatch, capsys, opciones: list[str], avisa: bool
) -> None:
    original = principal.resolver_dia

    def cortar(dia, solver, limite_nodos):
        ejecucion = original(dia, solver, limite_nodos)
        plan = ejecucion.plan.model_copy(update={"estado": "FEASIBLE"})
        return replace(ejecucion, plan=plan)

    monkeypatch.setattr(principal, "resolver_dia", cortar)
    assert main([PEQUENO, *opciones]) == 0
    assert (AVISO_REPRODUCIBLE_CORTADO in capsys.readouterr().out) is avisa
