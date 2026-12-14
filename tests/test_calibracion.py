"""Calibración de pesos: la energía decide la hora dentro de la ventana factible."""

import pytest

from planificador.energia import curva_energia
from planificador.modelos import Configuracion, cargar_dia
from planificador.objetivo import costo_inicio, costo_omision
from planificador.solver_cpsat import resolver_cpsat
from utilidades import evento, inicios_de, tarea


def _energia_media(configuracion: Configuracion, inicio: int, duracion: int) -> float:
    return sum(curva_energia(configuracion)[inicio : inicio + duracion]) / duracion


@pytest.mark.parametrize(("hueco_bajo", "hueco_alto"), [(0, 12), (18, 6), (18, 12), (0, 6)])
def test_pesada_de_hoy_evita_el_hueco_de_menor_energia(hueco_bajo: int, hueco_alto: int) -> None:
    conf = Configuracion()
    assert _energia_media(conf, hueco_alto, 3) > _energia_media(conf, hueco_bajo, 3)
    primero, segundo = sorted((hueco_bajo, hueco_alto))
    bloques = [(0, primero), (primero + 3, segundo), (segundo + 3, 32)]
    eventos = [evento(f"e{n}", a, b) for n, (a, b) in enumerate(bloques) if b > a]
    informe = tarea("informe", 3, prioridad=5, energia="alta", plazo=32, plazo_duro=True)
    plan = resolver_cpsat([informe], eventos, conf)
    assert inicios_de(plan) == {"informe": hueco_alto}


def test_pesada_de_hoy_va_cerca_del_pico_en_un_dia_libre() -> None:
    conf = Configuracion()
    informe = tarea("informe", 3, prioridad=5, energia="alta", plazo=32, plazo_duro=True)
    inicio = inicios_de(resolver_cpsat([informe], [], conf))["informe"]
    mejor = max(_energia_media(conf, s, 3) for s in range(30))
    assert _energia_media(conf, inicio, 3) > mejor - 0.02


def test_en_el_dia_de_ejemplo_el_informe_sale_del_valle() -> None:
    dia = cargar_dia("datos/ejemplos/dia_universitario.json")
    plan = resolver_cpsat(dia.tareas, dia.eventos, dia.configuracion)
    assert _energia_media(dia.configuracion, inicios_de(plan)["informe-bd"], 3) > 0.6


def test_omitir_cuesta_mas_que_cualquier_colocacion() -> None:
    conf = Configuracion()
    curva = curva_energia(conf)
    peor = tarea("a", 4, prioridad=5, energia="alta", plazo=32)
    colocacion = max(costo_inicio(peor, s, curva, conf) for s in range(29))
    assert costo_omision(tarea("b", prioridad=1), conf) > colocacion
