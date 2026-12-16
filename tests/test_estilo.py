"""El aspecto de la interfaz: el tema, la hoja de estilos y los textos de estado."""

import re
import tomllib
from pathlib import Path

import pytest

from planificador import presentacion as vista

RAIZ = Path(__file__).parent.parent


def hoja_de_estilos() -> str:
    """El CSS sin sus comentarios."""
    css = (RAIZ / "assets" / "styles.css").read_text(encoding="utf-8")
    return re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)


@pytest.mark.parametrize("modo", ["light", "dark"])
def test_el_acento_del_tema_sale_de_la_rampa_del_gantt(modo: str) -> None:
    tema = tomllib.loads((RAIZ / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    assert tema["theme"][modo]["primaryColor"] in vista.RAMPA_AZUL


def test_los_selectores_usan_data_testid_y_no_clases_generadas() -> None:
    css = hoja_de_estilos()
    assert "st-emotion" not in css
    assert "gradient" not in css
    selectores = [
        selector.strip()
        for bloque in re.findall(r"([^{}]+)\{", css)
        if not bloque.strip().startswith("@")
        for selector in bloque.split(",\n")
    ]
    assert selectores
    assert all("[data-testid=" in selector for selector in selectores), selectores


@pytest.mark.parametrize(
    "regla",
    [
        "font-variant-numeric: tabular-nums",
        ":focus-visible",
        "150ms",
        "prefers-reduced-motion: reduce",
        "box-shadow: none",
    ],
)
def test_la_hoja_de_estilos_cubre_lo_que_el_tema_no(regla: str) -> None:
    assert regla in hoja_de_estilos()


def test_los_estados_se_escriben_sin_simbolos() -> None:
    for texto in (
        vista.EN_RIESGO,
        vista.A_TIEMPO,
        vista.FUERA_DEL_PLAN,
        vista.CORTADA_POR_NODOS,
        vista.CORTADA_POR_TIEMPO,
    ):
        assert re.fullmatch(r"[\w ]+", texto), texto


def test_las_opciones_de_horario_dicen_lo_mismo_en_todas_partes() -> None:
    import interfaz_datos
    import interfaz_dia

    automatico, a_mano = "Que el planificador elija la hora", "Elegir yo la hora"
    assert interfaz_dia.HORARIOS == [automatico, a_mano]
    assert interfaz_datos.HORARIOS["flexible"] == automatico
    assert interfaz_datos.HORARIOS["fijo"] == a_mano
