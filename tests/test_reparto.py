"""El experimento CP-SAT frente a First Fit Decreasing."""

import csv
from pathlib import Path

from experimentos import reparto


def test_la_instancia_depende_solo_de_la_semilla() -> None:
    assert reparto.instancia(10, 3) == reparto.instancia(10, 3)
    assert reparto.instancia(10, 3) != reparto.instancia(10, 4)


def test_corre_los_dos_metodos_sobre_las_mismas_instancias() -> None:
    filas = reparto.correr((5,), 2)
    assert [(f["semilla"], f["metodo"]) for f in filas] == [
        (0, "cpsat"), (0, "first_fit_decreasing"), (1, "cpsat"), (1, "first_fit_decreasing"),
    ]


def test_escribe_los_dos_csv(tmp_path: Path, monkeypatch) -> None:
    original = reparto.correr
    monkeypatch.setattr(reparto, "correr", lambda *_: original((5,), 2))
    reparto.main(["--rapido", "--salida", str(tmp_path)])
    with (tmp_path / "reparto_resumen.csv").open(encoding="utf-8") as archivo:
        assert [f["metodo"] for f in csv.DictReader(archivo)] == ["cpsat", "first_fit_decreasing"]
    assert (tmp_path / "reparto.csv").exists()
