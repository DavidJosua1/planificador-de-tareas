"""El comando `python -m planificador`."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from planificador.__main__ import SOLVERS, main

RAIZ = Path(__file__).parent.parent
EJEMPLOS = RAIZ / "datos" / "ejemplos"
PEQUENO = str(EJEMPLOS / "dia_pequeno.json")
INFACTIBLE = str(EJEMPLOS / "dia_infactible.json")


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
