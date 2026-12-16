"""Configuración común de los tests."""

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def base_temporal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Ningún test lee ni escribe la base real: cada uno recibe la suya."""
    ruta = tmp_path / "planificador.db"
    monkeypatch.setenv("PLANIFICADOR_BD", str(ruta))
    return ruta
