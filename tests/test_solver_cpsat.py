"""Tests del solver CP-SAT."""

import random
import time
from statistics import median

import pytest
from ortools.sat.python import cp_model

from planificador.modelos import (
    Configuracion,
    EventoFijo,
    ParametrosEnergia,
    Tarea,
    cargar_dia,
)
from planificador.objetivo import clave_plan
from planificador.solver_cpsat import resolver_cpsat
from utilidades import (
    errores_del_plan,
    evento,
    inicios_de,
    instancia_aleatoria,
    planes_validos,
    tarea,
)

DIA = Configuracion(num_franjas=10, limite_tiempo_s=5)


def test_dia_de_ejemplo_es_factible() -> None:
    dia = cargar_dia("datos/ejemplos/dia_universitario.json")
    assert (len(dia.tareas), len(dia.eventos)) == (10, 3)
    plan = resolver_cpsat(dia.tareas, dia.eventos, dia.configuracion)
    assert plan.estado in ("OPTIMAL", "FEASIBLE")
    n = dia.configuracion.num_franjas
    assert errores_del_plan(inicios_de(plan), dia.tareas, dia.eventos, n) == []
    # El día está lleno: con la pausa obligatoria, la lectura ya no entra.
    assert list(plan.omitidas) == ["lectura"]
    assert "tope de 3 h" in plan.omitidas["lectura"]


def test_dia_con_holgura_respeta_el_tope_sin_omitir_nada() -> None:
    dia = cargar_dia("datos/ejemplos/dia_con_holgura.json")
    plan = resolver_cpsat(dia.tareas, dia.eventos, dia.configuracion)
    assert plan.omitidas == {}


@pytest.mark.parametrize("semilla", range(60))
def test_coincide_con_la_fuerza_bruta(semilla: int) -> None:
    """Sin solapes, plazos duros cumplidos y el mejor plan posible."""
    tareas, eventos = instancia_aleatoria(semilla)
    plan = resolver_cpsat(tareas, eventos, DIA)
    validos = planes_validos(tareas, eventos, 10, DIA)
    claves = [clave_plan(tareas, eventos, p, DIA) for p in validos]
    if not claves:
        assert plan.estado == "INFEASIBLE"
        assert plan.asignaciones == [] and plan.motivo
        return
    assert plan.estado == "OPTIMAL"
    assert errores_del_plan(inicios_de(plan), tareas, eventos, 10) == []
    assert clave_plan(tareas, eventos, inicios_de(plan), DIA) == min(claves)
    assert plan.costo == min(claves)[1]


def test_obligatorias_que_no_caben_juntas() -> None:
    tareas = [tarea("a", 6, obligatoria=True), tarea("b", 6, obligatoria=True)]
    plan = resolver_cpsat(tareas, [], DIA)
    assert plan.estado == "INFEASIBLE"
    assert plan.asignaciones == []
    assert "no caben juntas" in plan.motivo


def test_entrada_invalida_devuelve_el_motivo() -> None:
    plan = resolver_cpsat([tarea("a", depende_de=["a"])], [], DIA)
    assert plan.estado == "INFEASIBLE"
    assert "circular" in plan.motivo


def test_sin_tareas() -> None:
    assert resolver_cpsat([], [evento("c", 0, 2)], DIA).estado == "OPTIMAL"


def test_explica_las_omitidas() -> None:
    tareas = [
        tarea("grande", 8, prioridad=5),
        tarea("chica", 5, prioridad=1),
        tarea("sucesora", 1, depende_de=["chica"]),
        tarea("imposible", 11),
    ]
    plan = resolver_cpsat(tareas, [], DIA.model_copy(update={"max_franjas_seguidas": None}))
    assert set(plan.omitidas) == {"chica", "sucesora", "imposible"}
    assert "no cupo" in plan.omitidas["chica"]
    assert "depende de 'chica'" in plan.omitidas["sucesora"]
    assert "solo tiene 10" in plan.omitidas["imposible"]


def test_evita_dos_tareas_pesadas_seguidas() -> None:
    plana = ParametrosEnergia(
        base=1, amplitud_circadiana=0, amplitud_semicircadiana=0, caida_por_hora=0
    )
    tareas = [tarea("a", energia="alta"), tarea("b", energia="alta")]
    con = DIA.model_copy(update={"energia": plana, "w_fatiga": 5.0})
    sin = con.model_copy(update={"w_fatiga": 0.0})

    def separacion(configuracion: Configuracion) -> int:
        primera, segunda = resolver_cpsat(tareas, [], configuracion).asignaciones
        return segunda.inicio - primera.fin

    assert separacion(sin) == 0
    assert separacion(con) > 0


def test_la_energia_lleva_la_tarea_pesada_al_pico() -> None:
    conf = Configuracion(w_energia=10, w_prioridad=0.1, w_urgencia=0)
    plan = resolver_cpsat([tarea("a", 4, energia="alta")], [], conf)
    assert 6 <= plan.asignaciones[0].inicio <= 10  # entre las 09:00 y las 11:00


def test_usa_el_respaldo_edf_si_no_hay_solucion_a_tiempo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cp_model.CpSolver, "solve", lambda *_: cp_model.UNKNOWN)
    plan = resolver_cpsat([tarea("a")], [], DIA)
    assert plan.estado == "FEASIBLE"
    assert "EDF" in plan.motivo


def _dia_de_veinte_tareas() -> tuple[list[Tarea], list[EventoFijo]]:
    azar = random.Random(1)
    tareas = [
        tarea(
            f"t{i}",
            1,
            prioridad=azar.randint(1, 5),
            energia=azar.choice(["baja", "media", "alta"]),
            plazo=azar.choice([None, 20, 32, 80]),
            depende_de=[f"t{i - 1}"] if i % 5 == 4 else [],
            obligatoria=i < 4,
        )
        for i in range(20)
    ]
    return tareas, [evento("c1", 4, 8), evento("c2", 20, 24)]


def test_veinte_tareas() -> None:
    """El plan, sin medir tiempo: el límite holgado evita depender de la máquina."""
    tareas, eventos = _dia_de_veinte_tareas()
    plan = resolver_cpsat(tareas, eventos, Configuracion(limite_tiempo_s=10))
    assert plan.estado == "OPTIMAL"
    # Con las pausas obligatorias solo entran 19 entre las clases.
    assert len(plan.asignaciones) == 19
    assert "tope" in next(iter(plan.omitidas.values()))
    assert errores_del_plan(inicios_de(plan), tareas, eventos, 32) == []


@pytest.mark.rendimiento
def test_veinte_tareas_en_menos_de_segundo_y_medio() -> None:
    """Mediana de 5 corridas con la configuración predeterminada (límite de 1 s)."""
    tareas, eventos = _dia_de_veinte_tareas()
    tiempos = []
    for _ in range(5):
        inicio = time.perf_counter()
        plan = resolver_cpsat(tareas, eventos, Configuracion())
        tiempos.append(time.perf_counter() - inicio)
        assert plan.estado in ("OPTIMAL", "FEASIBLE")
    detalle = f"mediana {median(tiempos):.2f} s (corridas: {', '.join(f'{s:.2f}' for s in tiempos)})"
    print(f"\n{detalle}")
    assert median(tiempos) < 1.5, detalle


@pytest.mark.parametrize("minimo_descanso", [1, 2, 3])
@pytest.mark.parametrize("semilla", range(20))
def test_el_descanso_coincide_con_la_fuerza_bruta(semilla: int, minimo_descanso: int) -> None:
    tareas, eventos = instancia_aleatoria(semilla)
    tareas[0].categoria = "comida"
    conf = DIA.model_copy(
        update={
            "max_franjas_sin_descanso": 2,
            "franjas_descanso": minimo_descanso,
            "w_descanso": 1.5,
            "max_franjas_sin_descanso_fuerte": 3 + semilla % 3,
            "w_descanso_fuerte": 2.0,
        }
    )
    plan = resolver_cpsat(tareas, eventos, conf)
    validos = planes_validos(tareas, eventos, 10, conf)
    claves = [clave_plan(tareas, eventos, p, conf) for p in validos]
    if not claves:
        assert plan.estado == "INFEASIBLE"
        return
    assert plan.estado == "OPTIMAL"
    assert clave_plan(tareas, eventos, inicios_de(plan), conf) == min(claves)


def test_descansar_nunca_justifica_omitir_una_tarea() -> None:
    """Día lleno: 4 h de clase seguidas y opcionales de prioridad 1."""
    tareas = [tarea(f"t{i}", 2, prioridad=1) for i in range(4)]
    conf = Configuracion(num_franjas=16, max_franjas_seguidas=None)
    plan = resolver_cpsat(tareas, [evento("clase", 0, 8)], conf)
    assert plan.omitidas == {}


@pytest.mark.parametrize("w_descanso_fuerte", [1.0, 100.0])
def test_ningun_termino_blando_deja_fuera_lo_que_cabe(w_descanso_fuerte: float) -> None:
    """Con un solo objetivo, el descanso llegaba a costar más que omitir."""
    conf = Configuracion(
        num_franjas=16,
        w_descanso_fuerte=w_descanso_fuerte,
        w_omitir=0,
        max_franjas_seguidas=None,
    )
    tareas = [tarea(f"t{i}", 2, prioridad=1) for i in range(4)]
    plan = resolver_cpsat(tareas, [evento("clase", 0, 8)], conf)
    assert plan.estado == "OPTIMAL"
    assert plan.omitidas == {}


def test_incluye_mas_prioridad_aunque_cueste_mas() -> None:
    """Dos de prioridad 2 valen más que una de 3, aunque queden dos pesadas seguidas."""
    conf = Configuracion(num_franjas=8, w_fatiga=100.0, max_franjas_seguidas=None)
    tareas = [
        tarea("sola", 8, prioridad=3),
        tarea("a", 4, prioridad=2, energia="alta"),
        tarea("b", 4, prioridad=2, energia="alta"),
    ]
    plan = resolver_cpsat(tareas, [], conf)
    assert set(plan.omitidas) == {"sola"}


@pytest.mark.parametrize("minimo_descanso", [1, 2])
def test_deja_un_descanso_entre_tareas_largas(minimo_descanso: int) -> None:
    conf = DIA.model_copy(update={"w_descanso": 5.0, "franjas_descanso": minimo_descanso})
    plan = resolver_cpsat([tarea("a", 3), tarea("b", 3)], [], conf)
    primera, segunda = plan.asignaciones
    assert segunda.inicio - primera.fin >= minimo_descanso
