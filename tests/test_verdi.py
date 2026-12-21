"""Verdi, la cara del planificador: su ánimo según el plan y su dibujo."""

import base64
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from planificador import verdi

RAIZ = Path(__file__).parent.parent


@pytest.mark.parametrize(
    ("argumentos", "animo", "dice"),
    [
        ((3, None), verdi.SALUDA, "Planificar"),
        ((0, None), verdi.PENSANDO, "vacío"),
        ((3, "INFEASIBLE"), verdi.SUSTO, "no cabe"),
        ((3, "UNKNOWN"), verdi.SUSTO, "No encontré"),
        ((10, "OPTIMAL", 10, 0), verdi.CONTENTO, "las 10 tareas"),
        ((1, "OPTIMAL", 1, 0), verdi.CONTENTO, "tu tarea"),
        ((0, "OPTIMAL", 0, 0), verdi.CONTENTO, "No hay tareas"),
        ((10, "OPTIMAL", 8, 0), verdi.PREOCUPADO, "8 de 10"),
        ((10, "FEASIBLE", 10, 1), verdi.PREOCUPADO, "1 plazo en riesgo"),
        ((10, "OPTIMAL", 8, 2), verdi.PREOCUPADO, "2 plazos en riesgo"),
    ],
)
def test_el_animo_y_la_frase_siguen_al_plan(argumentos: tuple, animo: str, dice: str) -> None:
    obtenido, frase = verdi.mensaje(*argumentos)
    assert obtenido == animo
    assert dice in frase


@pytest.mark.parametrize("animo", verdi.ANIMOS)
def test_cada_animo_se_dibuja_como_svg_valido(animo: str) -> None:
    raiz = ET.fromstring(verdi.dibujar(animo))
    assert raiz.tag.endswith("svg")
    codificado = verdi.imagen(animo).removeprefix("data:image/svg+xml;base64,")
    assert base64.b64decode(codificado).decode("utf-8") == verdi.dibujar(animo)


def test_cada_animo_tiene_su_propia_cara() -> None:
    assert len({verdi.dibujar(a) for a in verdi.ANIMOS}) == len(verdi.ANIMOS)


def test_un_animo_desconocido_se_rechaza() -> None:
    with pytest.raises(ValueError):
        verdi.dibujar("dormido")


def test_la_cabecera_escapa_la_frase_y_lleva_el_titulo() -> None:
    pagina = verdi.cabecera(verdi.SALUDA, "<script>")
    assert verdi.TITULO in pagina
    assert "<script>" not in pagina and "&lt;script&gt;" in pagina


def test_el_logo_guardado_es_el_mismo_verdi_que_dibuja_el_codigo() -> None:
    assert (RAIZ / "assets" / "verdi.svg").read_text(encoding="utf-8") == verdi.dibujar()


def test_la_app_arranca_con_verdi_y_cambia_de_cara_al_planificar() -> None:
    def cabecera(app: AppTest) -> str:
        return next(h.proto.body for h in app.get("html") if verdi.TITULO in h.proto.body)

    app = AppTest.from_file(str(RAIZ / "app.py"), default_timeout=60).run()
    assert not app.exception
    assert verdi.imagen(verdi.SALUDA) in cabecera(app)

    app.button(key="planificar").click().run()
    assert not app.exception
    assert verdi.imagen(verdi.SALUDA) not in cabecera(app)
    assert "Entran" in cabecera(app)
