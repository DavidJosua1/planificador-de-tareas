"""El caso de demostración trae todo lo que se quiere enseñar, sea cual sea el día."""

import sqlite3
from contextlib import closing
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from planificador import almacen as alm
from planificador import demo, dias_guardados, duraciones, habitos, reparto_semanal, rutina, semana
from planificador.almacen import Almacen, EventoSemanal, TareaFrecuente
from planificador.tiempo import hora_a_franja

LUNES = date(2026, 12, 14)
MIERCOLES = LUNES + timedelta(days=2)


# Con fechas relativas, lo que funciona un miércoles puede romperse un domingo.
@pytest.fixture(
    scope="module", params=range(7),
    ids=["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"],
)
def caso(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory):
    hoy = LUNES + timedelta(days=request.param)
    ruta = tmp_path_factory.mktemp("demo") / "demo.db"
    demo.crear(ruta, hoy)
    return hoy, Almacen(ruta)


def planes(hoy: date, a: Almacen):
    lunes = semana.lunes_de(hoy)
    return [p for i in range(7) if (p := a.plan_guardado(lunes + timedelta(days=i)))]


def test_clases_de_lunes_a_viernes_y_almuerzo_como_pausa(caso) -> None:
    _, a = caso
    eventos = a.listar(EventoSemanal)
    clases = set().union(*(e.dias_semana for e in eventos if e.tipo == "ocupado"))
    assert clases == set(range(5))
    assert [(e.nombre, e.dias_semana) for e in eventos if e.tipo == "pausa"] == [
        ("Almuerzo", frozenset(range(5)))
    ]


def test_una_tarea_frecuente_de_cada_horario(caso) -> None:
    _, a = caso
    por_horario = {t.horario: t for t in a.listar(TareaFrecuente)}
    assert por_horario.keys() == {"fijo", "flexible", "opcional"}
    gimnasio = por_horario["fijo"]
    assert (gimnasio.nombre, gimnasio.dias_semana, gimnasio.hora) == ("Gimnasio", {0, 2, 4}, time(18))


def test_tarea_para_repartir_de_8_horas(caso) -> None:
    hoy, a = caso
    (pendiente,) = a.pendientes()
    assert pendiente.duracion == 16
    assert hoy < pendiente.plazo
    if hoy.weekday() < 6:  # en domingo ya no queda semana
        assert pendiente.plazo == semana.lunes_de(hoy) + timedelta(days=6)


def test_la_tarea_para_repartir_cabe_antes_de_su_plazo(caso) -> None:
    hoy, a = caso
    propuesta = reparto_semanal.proponer(a, hoy, duraciones.factores_del_historial(a))
    assert propuesta.fuera == {}
    assert propuesta.bloques and max(propuesta.bloques) <= a.pendientes()[0].plazo


def test_tres_planes_guardados_esta_semana_y_vigentes(caso) -> None:
    hoy, a = caso
    guardados = planes(hoy, a)
    assert [p.fecha for p in guardados] == demo.dias_con_plan(hoy)
    for p in guardados:
        assert not dias_guardados.desactualizado(p, rutina.armar_dia(p.fecha, a))


def test_un_plan_tiene_una_tarea_fijada_a_las_11(caso) -> None:
    hoy, a = caso
    ((plan, fijadas),) = [(p, p.fijadas) for p in planes(hoy, a) if p.fijadas]
    assert fijadas == {"demo-grafos": hora_a_franja(time(11))}
    asignada = next(x for x in plan.plan.asignaciones if x.id_tarea == "demo-grafos")
    assert asignada.inicio == fijadas["demo-grafos"]


def test_la_semana_se_ve_con_tareas(caso) -> None:
    hoy, a = caso
    dias = semana.leer_semana(semana.lunes_de(hoy), a)
    con_tareas = [d for d in dias if any(b.tipo in (semana.TAREA, semana.HECHA) for b in d.bloques)]
    assert len(con_tareas) >= 3


def test_tres_semanas_de_historial(caso) -> None:
    hoy, a = caso
    fechas = {h.fecha for h in a.hechas()}
    assert max(fechas) < hoy
    assert (hoy - min(fechas)).days >= 19


def test_se_nota_el_aprendizaje(caso) -> None:
    hoy, a = caso
    assert any(h.real > h.estimada for h in a.hechas())
    assert duraciones.factores_del_historial(a)["estudio"] == pytest.approx(1.5)
    corregidas = [p for p in planes(hoy, a) if p.estimadas]
    assert corregidas, "algún plan debe haberse armado con duraciones aprendidas"


def test_habito_de_los_martes(caso) -> None:
    hoy, a = caso
    (habito,) = habitos.sugeridos(a, hoy)
    assert habito.nombre == demo.HABITO
    assert habito.dias_semana == {1}
    assert "3 martes seguidos" in habito.motivo


def test_un_plazo_ajustado_con_riesgo_menor_que_1(caso) -> None:
    hoy, a = caso
    plan = a.plan_guardado(demo.dias_con_plan(hoy)[0])
    assert "demo-redes" in {x.id_tarea for x in plan.plan.asignaciones}
    # Menor que 1, y lo bastante lejos de 0 y de 80 % para que se vea «en riesgo».
    assert 0.2 < plan.riesgo["demo-redes"] < 0.8


def test_la_app_abre_con_la_base(caso, monkeypatch: pytest.MonkeyPatch) -> None:
    hoy, a = caso
    if hoy != MIERCOLES:
        pytest.skip("basta abrirla una vez")
    monkeypatch.setenv("PLANIFICADOR_BD", str(a.ruta))
    monkeypatch.setattr(dias_guardados, "reloj", lambda: datetime.combine(hoy, time(7)))
    app = AppTest.from_file(str(Path(__file__).parent.parent / "app.py"), default_timeout=120)
    app.session_state["vista_plan"] = "Semana"
    app.run()
    assert not app.exception
    assert "Semana del 14/12 al 20/12/2026" in [s.value for s in app.subheader]


# --- Qué archivos puede tocar ------------------------------------------------


@pytest.fixture
def base_ajena(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Hace de base del usuario, con un contenido que se puede comparar después."""
    ruta = tmp_path / "planificador.db"
    ruta.write_bytes(b"lo del usuario")
    monkeypatch.setattr(alm, "RUTA_PREDETERMINADA", ruta)
    return ruta


@pytest.fixture
def sin_resolver(monkeypatch: pytest.MonkeyPatch) -> None:
    """Para probar las rutas no hace falta armar el caso entero."""

    def crear(ruta: Path, hoy: date) -> None:
        Almacen(ruta).guardar_ajuste(demo.MARCA, hoy.isoformat())

    monkeypatch.setattr(demo, "crear", crear)


def test_por_defecto_va_a_datos_demo_db() -> None:
    assert demo.RUTA_DEMO.parts[-2:] == ("datos", "demo.db")


@pytest.mark.parametrize("opciones", [[], ["--reiniciar"]])
def test_nunca_escribe_en_la_base_del_usuario(base_ajena: Path, opciones: list[str]) -> None:
    assert demo.main(["--bd", str(base_ajena), *opciones]) == 1
    assert base_ajena.read_bytes() == b"lo del usuario"


def test_la_reconoce_aunque_la_ruta_venga_escrita_de_otra_forma(base_ajena: Path) -> None:
    rodeo = base_ajena.parent / "x" / ".." / base_ajena.name
    assert demo.es_la_base_del_usuario(rodeo)


@pytest.mark.usefixtures("sin_resolver")
def test_la_variable_de_entorno_no_cambia_el_destino(
    base_ajena: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    destino = base_ajena.with_name("demo.db")
    monkeypatch.setattr(demo, "RUTA_DEMO", destino)
    monkeypatch.setenv("PLANIFICADOR_BD", str(base_ajena))
    assert demo.main([]) == 0
    assert demo.es_de_demostracion(destino)
    assert base_ajena.read_bytes() == b"lo del usuario"


@pytest.mark.usefixtures("sin_resolver")
def test_sin_reiniciar_no_toca_la_que_ya_existe(tmp_path: Path) -> None:
    ruta = tmp_path / "demo.db"
    assert demo.main(["--bd", str(ruta)]) == 0
    antes = ruta.read_bytes()
    assert demo.main(["--bd", str(ruta)]) == 1
    assert ruta.read_bytes() == antes


@pytest.mark.usefixtures("sin_resolver")
def test_reiniciar_la_regenera_desde_cero(tmp_path: Path) -> None:
    ruta = tmp_path / "demo.db"
    assert demo.main(["--bd", str(ruta)]) == 0
    Almacen(ruta).guardar_ajuste("algo_de_la_exposicion_anterior", "1")
    assert demo.main(["--bd", str(ruta), "--reiniciar"]) == 0
    assert Almacen(ruta).ajuste("algo_de_la_exposicion_anterior") is None


def test_reiniciar_no_reemplaza_una_base_que_no_es_de_demostracion(tmp_path: Path) -> None:
    ruta = tmp_path / "otra.db"
    with closing(sqlite3.connect(ruta)) as conexion:
        conexion.execute("CREATE TABLE cosas (x)")
    antes = ruta.read_bytes()
    assert demo.main(["--bd", str(ruta), "--reiniciar"]) == 1
    assert ruta.read_bytes() == antes


def test_si_falla_a_medias_la_anterior_queda_intacta(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ruta = tmp_path / "demo.db"
    Almacen(ruta).guardar_ajuste(demo.MARCA, "antes")

    def falla(nueva: Path, hoy: date) -> None:
        Almacen(nueva)
        raise RuntimeError("se cortó")

    monkeypatch.setattr(demo, "crear", falla)
    with pytest.raises(RuntimeError):
        demo.generar(ruta, MIERCOLES, reiniciar=True)
    assert Almacen(ruta).ajuste(demo.MARCA) == "antes"
    assert [p.name for p in tmp_path.iterdir()] == ["demo.db"]
