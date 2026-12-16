"""Tareas para repartir: persistencia y planificación en dos niveles."""

import sqlite3
from contextlib import closing
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pytest

from planificador import almacen as modulo
from planificador import dias_guardados as dg
from planificador import duraciones, hechas, semana
from planificador import reparto_semanal as rs
from planificador.almacen import Almacen, EventoSemanal, Hecha, Pendiente, TareaFrecuente
from planificador.modelos import Dia
from planificador.rutina import armar_dia

HOY = date(2026, 12, 13)
LUNES = date(2026, 12, 14)


@pytest.fixture(autouse=True)
def reloj(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dg, "reloj", lambda: datetime(2026, 12, 13, 9))


@pytest.fixture
def a() -> Almacen:
    return Almacen()


def nueva(a: Almacen, nombre: str = "Tesis", duracion: int = 16, **campos) -> Pendiente:
    return a.guardar_pendiente(Pendiente(nombre=nombre, duracion=duracion, **campos))


def proponer(a: Almacen, horizonte: int = 7, detalle: int = 7, **opciones) -> rs.Propuesta:
    return rs.proponer(a, HOY, solver="edf", horizonte=horizonte, detalle=detalle, **opciones)


# --- Persistencia ------------------------------------------------------------


def test_guardar_editar_y_listar(a: Almacen) -> None:
    p = nueva(a, plazo=date(2026, 12, 20), plazo_duro=True)
    assert a.pendientes() == [p]
    cambiada = a.guardar_pendiente(p.model_copy(update={"duracion": 4}))
    assert a.pendientes() == [cambiada]


def test_borrar_quita_tambien_las_dependencias_hacia_ella(a: Almacen) -> None:
    p = nueva(a)
    nueva(a, "Exposición", 4, depende_de=[p.id])
    assert a.borrar_pendiente(p.id)
    assert [(x.nombre, x.depende_de) for x in a.pendientes()] == [("Exposición", [])]


def test_un_ciclo_se_rechaza(a: Almacen) -> None:
    p = nueva(a)
    q = nueva(a, "Otra", 4, depende_de=[p.id])
    with pytest.raises(ValueError, match="círculo"):
        a.guardar_pendiente(p.model_copy(update={"depende_de": [q.id]}))


def test_plazo_duro_exige_fecha() -> None:
    with pytest.raises(ValueError, match="fecha límite"):
        Pendiente(nombre="x", duracion=2, plazo_duro=True)


def test_la_migracion_al_esquema_6_deja_copia(tmp_path: Path) -> None:
    ruta = tmp_path / "v5.db"
    with closing(sqlite3.connect(ruta, isolation_level=None)) as c:
        c.executescript(modulo._ESQUEMA_V1)
        for s in (*modulo._MIGRACION_V2, *modulo._MIGRACION_V3, *modulo._MIGRACION_V4, *modulo._MIGRACION_V5):
            c.execute(s)
    assert Almacen(ruta).pendientes() == []
    assert (tmp_path / "v5.db.v5.bak").exists()


# --- La propuesta ------------------------------------------------------------


def test_proponer_no_escribe_nada(a: Almacen) -> None:
    nueva(a)
    p = proponer(a)
    assert p.bloques
    assert a.bloques_agregados(rs.PREFIJO) == []
    assert all(a.plan_guardado(f) is None for f in p.bloques)


def test_ocho_horas_salen_en_bloques_de_tres_o_menos(a: Almacen) -> None:
    nueva(a, duracion=16)
    bloques = [t for dia in proponer(a).bloques.values() for t in dia]
    assert sum(t["duracion"] for t in bloques) == 16
    assert max(t["duracion"] for t in bloques) <= 6


def test_el_horizonte_empieza_manana(a: Almacen) -> None:
    nueva(a)
    assert min(proponer(a).bloques) > HOY


def test_nada_despues_de_un_plazo_duro(a: Almacen) -> None:
    nueva(a, duracion=12, plazo=date(2026, 12, 15), plazo_duro=True)
    assert max(proponer(a).bloques) <= date(2026, 12, 15)


def test_lo_que_no_cabe_se_informa_con_motivo(a: Almacen) -> None:
    nueva(a, duracion=60, plazo=LUNES, plazo_duro=True)
    p = proponer(a)
    assert not p.bloques and "solo hay" in p.fuera["Tesis"]


def test_la_dependencia_no_va_antes(a: Almacen) -> None:
    previa = nueva(a, duracion=8)
    nueva(a, "Exposición", 4, depende_de=[previa.id])
    fechas: dict[int, list[date]] = {}
    for fecha, tareas in proponer(a).bloques.items():
        for t in tareas:
            fechas.setdefault(rs.pendiente_de(t["id"]), []).append(fecha)
    assert min(fechas[2]) > max(fechas[1])


def test_solo_los_dias_de_detalle_traen_plan(a: Almacen) -> None:
    previa = nueva(a, duracion=4)
    nueva(a, "Segunda", 4, depende_de=[previa.id])
    nueva(a, "Tercera", 4, depende_de=[2])
    p = proponer(a, horizonte=10, detalle=1)
    assert set(p.planes) <= {LUNES}
    assert any(f > LUNES for f in p.bloques)


def test_la_capacidad_descuenta_eventos_y_tareas(a: Almacen) -> None:
    vacio = rs.capacidad(armar_dia(LUNES, a))
    a.guardar(EventoSemanal(nombre="Trabajo", dias_semana={0}, tipo="ocupado", inicio=time(8), fin=time(15)))
    a.guardar(TareaFrecuente(nombre="Leer", duracion=2, dias_semana={0}))
    assert rs.capacidad(armar_dia(LUNES, a)) == (32 - 14 - 2) * 6 // 7 < vacio


def test_si_el_dia_en_detalle_no_puede_se_reasigna(a: Almacen) -> None:
    # El lunes parece tener 3 h libres, pero son medias horas sueltas.
    for h in range(6, 22):
        if h not in (7, 10, 13):
            a.guardar(EventoSemanal(nombre=f"e{h}", dias_semana={0}, tipo="ocupado", inicio=time(h), fin=time(h, 30)))
            a.guardar(EventoSemanal(nombre=f"f{h}", dias_semana={0}, tipo="ocupado", inicio=time(h, 30), fin=time(h + 1)))
        else:
            a.guardar(EventoSemanal(nombre=f"e{h}", dias_semana={0}, tipo="ocupado", inicio=time(h, 30), fin=time(h + 1)))
    nueva(a, duracion=2)
    a.guardar(EventoSemanal(nombre="martes", dias_semana={2, 3, 4, 5, 6}, tipo="ocupado", inicio=time(6), fin=time(22)))
    p = proponer(a)
    assert list(p.bloques) == [LUNES + timedelta(days=1)]


# --- Aplicar -----------------------------------------------------------------


def test_aplicar_guarda_bloques_y_planes(a: Almacen) -> None:
    nueva(a, duracion=8)
    p = proponer(a)
    rs.aplicar(p, a)
    for fecha, tareas in p.bloques.items():
        ids = {t["id"] for t in armar_dia(fecha, a)["tareas"]}
        assert {t["id"] for t in tareas} <= ids
        guardado = a.plan_guardado(fecha)
        assert not dg.desactualizado(guardado, armar_dia(fecha, a))


def test_volver_a_proponer_no_duplica(a: Almacen) -> None:
    nueva(a, duracion=8)
    rs.aplicar(proponer(a), a)
    assert proponer(a).bloques == {}


def test_un_bloque_pasado_sin_hacer_se_vuelve_a_repartir(a: Almacen) -> None:
    nueva(a, duracion=4)
    a.agregar_bloques({HOY - timedelta(days=2): [{"id": "semana-1-viejo", "nombre": "Tesis", "duracion": 4, "prioridad": 3}]})
    assert proponer(a).bloques
    a.marcar_hecha(Hecha(fecha=HOY - timedelta(days=2), id_tarea="semana-1-viejo", nombre="Tesis",
                         categoria="general", estimada=4, real=4))
    assert not proponer(a).bloques


def test_si_el_dia_cambio_no_se_aplica(a: Almacen) -> None:
    nueva(a, duracion=4)
    p = proponer(a)
    fecha = min(p.bloques)
    a.guardar(TareaFrecuente(nombre="Nueva", duracion=1, dias_semana={fecha.weekday()}))
    with pytest.raises(ValueError, match="cambió desde que se calculó"):
        rs.aplicar(p, a)
    assert a.bloques_agregados(rs.PREFIJO) == []


def test_lo_fijado_a_mano_en_un_plan_guardado_se_conserva(a: Almacen) -> None:
    a.guardar(TareaFrecuente(nombre="Leer", duracion=2, dias_semana={0}))
    datos = armar_dia(LUNES, a)
    base = rs._resolver_dia(LUNES, datos, a, {}, "cpsat", HOY)
    a.guardar_plan(dg.mover(base, "recurrente-1", 20))
    nueva(a, duracion=4, plazo=LUNES, plazo_duro=True)
    rs.aplicar(rs.proponer(a, HOY, horizonte=1, detalle=1), a)
    guardado = a.plan_guardado(LUNES)
    assert guardado.fijadas == {"recurrente-1": 20}
    assert {x.id_tarea: x.inicio for x in guardado.plan.asignaciones}["recurrente-1"] == 20


def test_quitar_bloques_futuros(a: Almacen) -> None:
    p = nueva(a, duracion=8)
    rs.aplicar(proponer(a), a)
    assert rs.quitar_bloques_futuros(a, p.id, HOY) > 0
    assert a.bloques_agregados(rs.PREFIJO) == []


# --- Partir en el día (reemplaza la opción A) --------------------------------


def dia_con(*tareas: dict) -> Dia:
    return Dia.model_validate({"fecha": LUNES.isoformat(), "tareas": list(tareas)})


def tarea(id_: str = "a", duracion: int = 5, **campos) -> dict:
    return {"id": id_, "nombre": id_.upper(), "duracion": duracion, "prioridad": 3,
            "categoria": "estudio", **campos}


def test_lo_que_la_correccion_pasa_del_tope_se_parte() -> None:
    p = duraciones.preparar(dia_con(tarea()), {"estudio": 1.5}, partir=True)
    assert [(t.id, t.nombre, t.duracion, t.depende_de) for t in p.dia.tareas] == [
        ("a~parte1", "A (1 de 2)", 4, []), ("a~parte2", "A (2 de 2)", 4, ["a~parte1"]),
    ]
    assert p.estimadas == {"a~parte1": 3, "a~parte2": 2} and p.avisos == []


def test_quien_dependia_de_ella_depende_de_la_ultima_parte() -> None:
    dia = dia_con(tarea(), tarea("b", 1, categoria="otra", depende_de=["a"]))
    p = duraciones.preparar(dia, {"estudio": 1.5}, partir=True)
    assert p.dia.tareas[-1].depende_de == ["a~parte2"]


def test_las_partes_se_programan_con_una_pausa_en_medio() -> None:
    r = duraciones.resolver(dia_con(tarea()), {"estudio": 1.5}, "cpsat", 1000, partir=True)
    x, y = sorted(r.ejecucion.plan.asignaciones, key=lambda s: s.inicio)
    assert (x.id_tarea, y.id_tarea) == ("a~parte1", "a~parte2") and y.inicio >= x.fin + 1


@pytest.mark.parametrize(("id_", "esperado"), [("a~parte2", "a"), ("a", "a"), ("x~b12f~parte1", "x~b12f")])
def test_id_original(id_: str, esperado: str) -> None:
    assert duraciones.id_original(id_) == esperado


@pytest.fixture
def partida(a: Almacen) -> Almacen:
    a.guardar(TareaFrecuente(nombre="Ensayo", duracion=5, dias_semana={0}, categoria="estudio"))
    a.guardar(TareaFrecuente(nombre="Leer", duracion=2, dias_semana={0}))
    a.guardar_plan(rs._resolver_dia(LUNES, armar_dia(LUNES, a), a, {"estudio": 1.5}, "cpsat", HOY))
    return a


def test_la_semana_muestra_las_dos_partes(partida: Almacen) -> None:
    nombres = sorted(b.nombre for b in semana.leer_dia(LUNES, partida).bloques)
    assert nombres == ["Ensayo (1 de 2)", "Ensayo (2 de 2)", "Leer"]


def test_marcar_hecha_la_tarea_marca_sus_partes(partida: Almacen) -> None:
    registro = hechas.marcar(partida, LUNES, "recurrente-1", 240)
    assert registro.inicio is not None and registro.estimada == 5
    tipos = {b.nombre: b.tipo for b in semana.leer_dia(LUNES, partida).bloques}
    assert tipos["Ensayo (1 de 2)"] == tipos["Ensayo (2 de 2)"] == semana.HECHA


def test_al_mover_otra_las_partes_hechas_se_quedan(partida: Almacen) -> None:
    hechas.marcar(partida, LUNES, "recurrente-1", 240)
    guardado = partida.plan_guardado(LUNES)
    antes = {x.id_tarea: x.inicio for x in guardado.plan.asignaciones if "parte" in x.id_tarea}
    ocupadas = {f for x in guardado.plan.asignaciones for f in range(x.inicio - 1, x.fin + 1)}
    libre = next(s for s in range(30) if not {s, s + 1} & ocupadas)
    nuevo = dg.mover(guardado, "recurrente-2", libre, hechas={"recurrente-1"})
    despues = {x.id_tarea: x.inicio for x in nuevo.plan.asignaciones if "parte" in x.id_tarea}
    assert despues == antes


def test_lo_que_falla_por_primera_vez_en_el_ultimo_intento_tambien_se_informa(
    a: Almacen, monkeypatch: pytest.MonkeyPatch
) -> None:
    from planificador.modelos import Asignacion, Plan

    fallos = 0

    def planificador_diario(fecha, datos, *_):
        nonlocal fallos
        puestas = []
        for t in datos["tareas"]:
            if t["nombre"] == "Tesis":  # no cabe ningún día
                fallos += 1
            elif fallos < rs.INTENTOS:  # la otra deja de caber justo al final
                puestas.append(Asignacion(id_tarea=t["id"], inicio=0, fin=t["duracion"]))
        return modulo.PlanGuardado(
            datos=datos, dia=Dia.model_validate(datos),
            plan=Plan(estado="FEASIBLE", asignaciones=puestas), riesgo={}, solver="edf", segundos=0,
        )

    monkeypatch.setattr(rs, "_resolver_dia", planificador_diario)
    monkeypatch.setattr(rs, "capacidad", lambda datos: 6)
    nueva(a, "Tesis", 6, prioridad=5)
    nueva(a, "Informe", 6, prioridad=1)
    p = proponer(a, horizonte=20, detalle=20)
    for fecha, tareas in p.bloques.items():
        programadas = {x.id_tarea for x in p.planes[fecha].plan.asignaciones}
        assert {t["id"] for t in tareas} <= programadas
    assert p.fuera.keys() == {"Tesis", "Informe"}
