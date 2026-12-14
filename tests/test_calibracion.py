"""Calibración de pesos: la energía decide la hora dentro de la ventana factible."""

import pytest

from planificador.energia import curva_energia
from planificador.modelos import Configuracion, cargar_dia
from planificador.objetivo import costo_inicio, costo_omision
from planificador.solver_cpsat import resolver_cpsat
from utilidades import evento, inicios_de, tarea


def _energia_media(configuracion: Configuracion, inicio: int, duracion: int) -> float:
    return sum(curva_energia(configuracion)[inicio : inicio + duracion]) / duracion


def _dia_con_dos_huecos(primero: int, segundo: int) -> list:
    """Clases todo el día salvo dos huecos de 3 franjas."""
    bloques = [(0, primero), (primero + 3, segundo), (segundo + 3, 32)]
    return [evento(f"e{n}", a, b) for n, (a, b) in enumerate(bloques) if b > a]


@pytest.mark.parametrize(("hueco_bajo", "hueco_alto"), [(0, 12), (18, 6), (18, 12), (0, 6)])
def test_pesada_de_hoy_evita_el_hueco_de_menor_energia(hueco_bajo: int, hueco_alto: int) -> None:
    """Prioridad y urgencia no anulan la energía.

    Sin el término de descanso: el día es casi todo clase y ahí el descanso
    pesaría más que la energía (ver el test siguiente).
    """
    # Tampoco se exige el tope: cada hueco está pegado a clases.
    conf = Configuracion(w_descanso=0, w_descanso_fuerte=0, max_franjas_seguidas=None)
    assert _energia_media(conf, hueco_alto, 3) > _energia_media(conf, hueco_bajo, 3)
    eventos = _dia_con_dos_huecos(*sorted((hueco_bajo, hueco_alto)))
    informe = tarea("informe", 3, prioridad=5, energia="alta", plazo=32, plazo_duro=True)
    plan = resolver_cpsat([informe], eventos, conf)
    assert inicios_de(plan) == {"informe": hueco_alto}


def test_el_descanso_fuerte_pesa_mas_que_la_energia() -> None:
    """Decisión de diseño: antes que juntar más de 3 h, se acepta una peor hora.

    Trabajar en el hueco de las 12:00 quitaría la única pausa de la mañana.
    """
    informe = tarea("informe", 3, prioridad=5, energia="alta", plazo=32, plazo_duro=True)
    conf = Configuracion(max_franjas_seguidas=None)
    plan = resolver_cpsat([informe], _dia_con_dos_huecos(0, 12), conf)
    assert inicios_de(plan) == {"informe": 0}


def test_pesada_de_hoy_va_cerca_del_pico_en_un_dia_libre() -> None:
    conf = Configuracion()
    informe = tarea("informe", 3, prioridad=5, energia="alta", plazo=32, plazo_duro=True)
    inicio = inicios_de(resolver_cpsat([informe], [], conf))["informe"]
    mejor = max(_energia_media(conf, s, 3) for s in range(30))
    assert _energia_media(conf, inicio, 3) > mejor - 0.02


def test_el_margen_adelanta_una_tarea_que_vence_pronto() -> None:
    """La energía pide las 08:00, pero con plazo a las 09:30 conviene empezar antes."""
    informe = tarea("informe", 3, energia="alta", plazo=7)
    con = resolver_cpsat([informe], [], Configuracion())
    sin = resolver_cpsat([informe], [], Configuracion(w_margen=0))
    assert inicios_de(con)["informe"] < inicios_de(sin)["informe"]


def test_una_tarea_vencida_no_se_omite() -> None:
    vencida = tarea("vencida", 2, prioridad=1, plazo=0)
    assert resolver_cpsat([vencida], [], Configuracion()).omitidas == {}


def test_en_el_dia_de_ejemplo_el_informe_sale_del_valle() -> None:
    dia = cargar_dia("datos/ejemplos/dia_universitario.json")
    # Con el tope hay un empate exacto entre ponerlo a las 06:00 o a las 12:00.
    conf = dia.configuracion.model_copy(update={"max_franjas_seguidas": None})
    plan = resolver_cpsat(dia.tareas, dia.eventos, conf)
    assert _energia_media(dia.configuracion, inicios_de(plan)["informe-bd"], 3) > 0.6


def test_omitir_cuesta_mas_que_cualquier_colocacion() -> None:
    conf = Configuracion()
    curva = curva_energia(conf)
    peor = tarea("a", 4, prioridad=5, energia="alta", plazo=32)
    colocacion = max(costo_inicio(peor, s, curva, conf) for s in range(29))
    assert costo_omision(tarea("b", prioridad=1), conf) > colocacion
