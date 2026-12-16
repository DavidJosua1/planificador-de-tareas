"""Tests de la persistencia en SQLite. Siempre sobre una base temporal."""

import sqlite3
from contextlib import closing
from datetime import date, time
from pathlib import Path

import pytest
from pydantic import ValidationError

from planificador import almacen as modulo
from planificador.almacen import Almacen, EventoSemanal, Hecha, TareaFrecuente
from planificador.aprendizaje import factores_por_categoria

LUNES = date(2026, 12, 14)


def Plantilla(**campos) -> TareaFrecuente:
    """Una tarea frecuente que no se repite."""
    return TareaFrecuente(**{"horario": "opcional", **campos})


Recurrente = TareaFrecuente


@pytest.fixture
def ruta(tmp_path: Path) -> Path:
    return tmp_path / "prueba.db"


@pytest.fixture
def base(ruta: Path) -> Almacen:
    return Almacen(ruta)


def clase(**campos) -> EventoSemanal:
    valores = {
        "nombre": "Cálculo",
        "dias_semana": {0},
        "tipo": "ocupado",
        "inicio": time(8),
        "fin": time(10),
        "vigente_desde": date(2026, 8, 1),
        "vigente_hasta": date(2026, 12, 31),
    }
    return EventoSemanal(**{**valores, **campos})


def hecha(id_tarea: str = "informe", **campos) -> Hecha:
    valores = {
        "fecha": LUNES,
        "nombre": "Informe",
        "categoria": "estudio",
        "estimada": 2,
        "real": 3.0,
    }
    return Hecha(id_tarea=id_tarea, **{**valores, **campos})


# --- Ruta --------------------------------------------------------------------


def test_la_ruta_sale_de_la_variable_de_entorno(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    destino = tmp_path / "otra" / "mis_datos.db"
    monkeypatch.setenv("PLANIFICADOR_BD", str(destino))
    assert Almacen().ruta == destino
    assert destino.exists()


@pytest.mark.parametrize("valor", [None, "", "   "])
def test_sin_variable_se_usa_la_ruta_predeterminada(
    valor: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    if valor is None:
        monkeypatch.delenv("PLANIFICADOR_BD", raising=False)
    else:
        monkeypatch.setenv("PLANIFICADOR_BD", valor)
    esperada = Path(__file__).resolve().parent.parent / "datos" / "planificador.db"
    assert modulo.ruta_configurada() == esperada


def test_el_argumento_gana_a_la_variable(
    tmp_path: Path, ruta: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PLANIFICADOR_BD", str(tmp_path / "no_usar.db"))
    assert Almacen(ruta).ruta == ruta
    assert not (tmp_path / "no_usar.db").exists()


# --- Esquema -----------------------------------------------------------------


def test_abrir_dos_veces_no_borra_nada(ruta: Path) -> None:
    Almacen(ruta).guardar(Plantilla(nombre="Leer", duracion=2))
    assert [p.nombre for p in Almacen(ruta).listar(TareaFrecuente)] == ["Leer"]


def test_rechaza_una_base_de_una_version_mas_nueva(ruta: Path) -> None:
    with closing(sqlite3.connect(ruta)) as conexion:
        conexion.execute("PRAGMA user_version = 99")
    with pytest.raises(ValueError, match="versión más nueva"):
        Almacen(ruta)


def base_v1(ruta: Path) -> None:
    """Una base como la que dejaba la primera versión, con datos."""
    with closing(sqlite3.connect(ruta)) as conexion:
        conexion.executescript(modulo._ESQUEMA_V1)
        with conexion:
            conexion.execute(
                "INSERT INTO plantillas VALUES (1, 'Leer paper', 3, 4, 'baja', 'lectura')"
            )
            conexion.execute(
                "INSERT INTO recurrentes VALUES "
                "(1, 'Repaso', 2, 3, 'alta', 'estudio', '1,3', '16:00', '21:00', '22:00', 1, 1, 1),"
                "(5, 'Gimnasio', 3, 2, 'media', 'salud', '0', NULL, NULL, NULL, 0, 0, 0)"
            )
            conexion.execute(
                "INSERT INTO clases VALUES (2, 'Cálculo', 1, '08:00', '10:00', "
                "'2026-08-01', '2026-12-31')"
            )
            conexion.execute(
                "INSERT INTO hechas VALUES "
                "('2026-12-14', 'informe', 'Informe', 'estudio', 2, 3.0, 'manual')"
            )


def test_la_migracion_conserva_todo(ruta: Path) -> None:
    base_v1(ruta)
    base = Almacen(ruta)
    assert base.listar(TareaFrecuente) == [
        TareaFrecuente(
            id=1, nombre="Repaso", duracion=2, prioridad=3, energia="alta", categoria="estudio",
            dias_semana={1, 3}, desde=time(16), hasta=time(21), hora_plazo=time(22),
            plazo_duro=True, obligatoria=True,
        ),
        TareaFrecuente(
            id=5, nombre="Gimnasio", duracion=3, prioridad=2, categoria="salud",
            dias_semana={0}, activa=False,
        ),
        TareaFrecuente(
            id=6, nombre="Leer paper", duracion=3, prioridad=4, energia="baja",
            categoria="lectura", horario="opcional",
        ),
    ]
    assert base.listar(EventoSemanal) == [clase(id=2, dias_semana={1})]
    assert base.hechas() == [hecha()]


def test_antes_de_migrar_queda_una_copia(ruta: Path) -> None:
    base_v1(ruta)
    Almacen(ruta)
    with closing(sqlite3.connect(ruta.with_name("prueba.db.v1.bak"))) as copia:
        assert copia.execute("PRAGMA user_version").fetchone()[0] == 1
        assert copia.execute("SELECT nombre FROM plantillas").fetchall() == [("Leer paper",)]


def test_una_base_nueva_no_deja_copia(ruta: Path) -> None:
    Almacen(ruta)
    assert not list(ruta.parent.glob("*.bak"))


def test_migrar_dos_veces_no_duplica(ruta: Path) -> None:
    base_v1(ruta)
    Almacen(ruta)
    assert len(Almacen(ruta).listar(TareaFrecuente)) == 3


def test_una_migracion_que_falla_no_deja_nada_a_medias(
    ruta: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base_v1(ruta)
    monkeypatch.setattr(
        modulo, "_MIGRACION_V2", (*modulo._MIGRACION_V2[:-1], "ESTO NO ES SQL")
    )
    with pytest.raises(sqlite3.OperationalError):
        Almacen(ruta)
    with closing(sqlite3.connect(ruta)) as conexion:
        assert conexion.execute("PRAGMA user_version").fetchone()[0] == 1
        assert conexion.execute("SELECT COUNT(*) FROM recurrentes").fetchone()[0] == 2


def test_un_id_de_recurrente_borrado_antes_de_migrar_no_se_reutiliza(ruta: Path) -> None:
    base_v1(ruta)
    with closing(sqlite3.connect(ruta)) as conexion, conexion:
        conexion.execute("DELETE FROM recurrentes WHERE id = 5")
    nueva = Almacen(ruta).guardar(Recurrente(nombre="Nueva", duracion=1, dias_semana={0}))
    assert nueva.id > 5


# --- CRUD --------------------------------------------------------------------


@pytest.mark.parametrize(
    "elemento",
    [
        Plantilla(nombre="Leer", duracion=2, prioridad=4, energia="baja", categoria="lectura"),
        Recurrente(nombre="Gimnasio", duracion=3, dias_semana={0, 2, 4}),
        Recurrente(
            nombre="Repaso",
            duracion=2,
            dias_semana={6},
            desde=time(16),
            hasta=time(21, 30),
            hora_plazo=time(22),
            plazo_duro=True,
            obligatoria=True,
            activa=False,
        ),
        clase(),
    ],
    ids=["plantilla", "recurrente_minima", "recurrente_completa", "clase"],
)
def test_lo_guardado_se_lee_igual_tras_reabrir(ruta: Path, elemento) -> None:
    guardado = Almacen(ruta).guardar(elemento)
    assert guardado.id is not None
    assert guardado == elemento.model_copy(update={"id": guardado.id})
    assert Almacen(ruta).listar(type(elemento)) == [guardado]


def test_guardar_con_id_reemplaza(base: Almacen) -> None:
    guardada = base.guardar(Plantilla(nombre="Leer", duracion=2))
    base.guardar(guardada.model_copy(update={"duracion": 4}))
    assert base.listar(TareaFrecuente) == [guardada.model_copy(update={"duracion": 4})]


def test_guardar_con_un_id_inexistente_falla(base: Almacen) -> None:
    with pytest.raises(ValueError, match="no existe el id 7"):
        base.guardar(Plantilla(id=7, nombre="Leer", duracion=2))


def test_guardar_valida_tambien_las_copias(base: Almacen) -> None:
    copia = Plantilla(nombre="Leer", duracion=2).model_copy(update={"duracion": 0})
    with pytest.raises(ValidationError):
        base.guardar(copia)


def test_borrar(base: Almacen) -> None:
    guardada = base.guardar(Plantilla(nombre="Leer", duracion=2))
    assert base.borrar(TareaFrecuente, guardada.id)
    assert base.listar(TareaFrecuente) == []
    assert not base.borrar(TareaFrecuente, guardada.id)


def test_un_id_borrado_no_se_reutiliza(base: Almacen) -> None:
    primera = base.guardar(Plantilla(nombre="Leer", duracion=2))
    base.borrar(TareaFrecuente, primera.id)
    assert base.guardar(Plantilla(nombre="Correr", duracion=1)).id != primera.id


def test_un_nombre_con_comillas_se_guarda_tal_cual(base: Almacen) -> None:
    nombre = "Leer 'Rayuela'; DROP TABLE plantillas; --"
    base.guardar(Plantilla(nombre=nombre, duracion=2))
    assert [p.nombre for p in base.listar(TareaFrecuente)] == [nombre]


# --- Validación --------------------------------------------------------------


@pytest.mark.parametrize(
    "campos",
    [
        {"nombre": "   "},
        {"duracion": 0},
        {"prioridad": 6},
        {"energia": "enorme"},
        {"dias_semana": {7}},
        {"horario": "fijo"},
        {"horario": "fijo", "hora": time(5)},
        {"horario": "fijo", "hora": time(21, 30), "duracion": 2},
        {"horario": "fijo", "hora": time(18), "hora_plazo": time(20)},
        {"horario": "flexible", "hora": time(18)},
        {"desde": time(9)},
        {"desde": time(11), "hasta": time(9)},
        {"plazo_duro": True},
        {"desde": time(5), "hasta": time(9)},
        {"duracion": 4, "desde": time(9), "hasta": time(10, 30)},
        # Hay una hora, pero solo una franja entera: de 09:30 a 10:00.
        {"duracion": 2, "desde": time(9, 15), "hasta": time(10, 15)},
        {"hora_plazo": time(1)},
        {"hora_plazo": time(6)},
    ],
)
def test_recurrentes_invalidas(campos: dict) -> None:
    with pytest.raises(ValidationError):
        Recurrente(**{"nombre": "x", "duracion": 1, "dias_semana": {0}, **campos})


@pytest.mark.parametrize(
    "campos",
    [
        {"fin": time(8)},
        {"inicio": time(5)},
        {"dias_semana": {7}},
        {"dias_semana": set()},
        {"tipo": "otro"},
        {"vigente_hasta": date(2026, 7, 1)},
        # De martes a viernes: no contiene ningún lunes.
        {"vigente_desde": date(2026, 12, 15), "vigente_hasta": date(2026, 12, 18)},
    ],
)
def test_clases_invalidas(campos: dict) -> None:
    with pytest.raises(ValidationError):
        clase(**campos)


@pytest.mark.parametrize("real", [0, -1, float("inf"), float("nan")])
def test_duracion_real_invalida(real: float) -> None:
    with pytest.raises(ValidationError):
        hecha(real=real)


# --- Clases solapadas --------------------------------------------------------


@pytest.mark.parametrize(
    "campos",
    [
        {},
        {"inicio": time(9), "fin": time(11)},
        {"inicio": time(8, 30), "fin": time(9)},
        # Se tocan a las 10:15, que `Dia` redondea a la misma franja.
        {"inicio": time(10, 15), "fin": time(12)},
        {"vigente_desde": date(2026, 12, 28), "vigente_hasta": date(2027, 6, 1)},
    ],
    ids=["identica", "parcial", "contenida", "misma_franja", "un_lunes_en_comun"],
)
def test_rechaza_clases_solapadas(base: Almacen, campos: dict) -> None:
    primera = base.guardar(clase(fin=time(10, 15) if "inicio" in campos else time(10)))
    with pytest.raises(ValueError, match="se solapa con 'Cálculo'"):
        base.guardar(clase(nombre="Física", **campos))
    assert base.listar(EventoSemanal) == [primera]


@pytest.mark.parametrize(
    "campos",
    [
        {"inicio": time(10), "fin": time(12)},
        {"dias_semana": {1}},
        {"vigente_desde": date(2027, 3, 1), "vigente_hasta": date(2027, 7, 1)},
    ],
    ids=["consecutiva", "otro_dia", "otro_semestre"],
)
def test_admite_clases_que_no_se_solapan(base: Almacen, campos: dict) -> None:
    base.guardar(clase())
    base.guardar(clase(nombre="Física", **campos))
    assert len(base.listar(EventoSemanal)) == 2


def test_vigencias_que_se_cruzan_sin_compartir_ese_dia(base: Almacen) -> None:
    base.guardar(clase(vigente_hasta=date(2026, 12, 18)))
    # Se cruzan del martes 15 al viernes 18: ningún lunes en común.
    base.guardar(clase(vigente_desde=date(2026, 12, 15), vigente_hasta=date(2027, 6, 1)))
    assert len(base.listar(EventoSemanal)) == 2


def test_editar_una_clase_no_choca_consigo_misma(base: Almacen) -> None:
    guardada = base.guardar(clase())
    base.guardar(guardada.model_copy(update={"fin": time(11)}))
    assert base.listar(EventoSemanal)[0].fin == time(11)


def test_editar_una_clase_hasta_pisar_otra_no_cambia_nada(base: Almacen) -> None:
    base.guardar(clase())
    segunda = base.guardar(clase(nombre="Física", inicio=time(10), fin=time(12)))
    with pytest.raises(ValueError, match="se solapa"):
        base.guardar(segunda.model_copy(update={"inicio": time(9)}))
    assert base.listar(EventoSemanal)[1] == segunda


# --- Tareas hechas -----------------------------------------------------------


def test_la_tarea_hecha_persiste(ruta: Path) -> None:
    Almacen(ruta).marcar_hecha(hecha())
    assert Almacen(ruta).hechas() == [hecha()]


def test_marcar_dos_veces_deja_un_solo_registro(base: Almacen) -> None:
    base.marcar_hecha(hecha())
    base.marcar_hecha(hecha())
    assert base.hechas() == [hecha()]


def test_volver_a_marcar_corrige_la_real_y_conserva_la_estimada(base: Almacen) -> None:
    base.marcar_hecha(hecha())
    base.marcar_hecha(hecha(estimada=3, real=2.5))
    assert base.hechas() == [hecha(estimada=2, real=2.5)]


def test_la_misma_tarea_otro_dia_es_otro_registro(base: Almacen) -> None:
    base.marcar_hecha(hecha())
    base.marcar_hecha(hecha(fecha=date(2026, 12, 15)))
    assert len(base.hechas()) == 2
    assert base.hechas(LUNES) == [hecha()]


def test_deshacer(base: Almacen) -> None:
    base.marcar_hecha(hecha())
    assert base.deshacer_hecha(LUNES, "informe")
    assert base.hechas() == []
    assert not base.deshacer_hecha(LUNES, "informe")


def test_el_historial_alimenta_a_aprendizaje(base: Almacen) -> None:
    base.marcar_hecha(hecha("a", real=2.5))
    base.marcar_hecha(hecha("b", real=3.0))
    assert factores_por_categoria(base.historial()) == {}  # dos no alcanzan
    base.marcar_hecha(hecha("c", real=4.0))
    assert factores_por_categoria(base.historial()) == {"estudio": 1.5}


# --- Vigencia opcional y descanso --------------------------------------------


@pytest.mark.parametrize(
    ("desde", "hasta", "fecha", "vigente"),
    [
        (None, None, date(2040, 1, 2), True),
        (LUNES, None, date(2040, 1, 2), True),
        (LUNES, None, date(2026, 12, 7), False),
        (None, LUNES, date(2026, 12, 7), True),
        (None, LUNES, date(2026, 12, 21), False),
        (None, None, date(2026, 12, 15), False),
    ],
)
def test_vigencia_opcional(
    desde: date | None, hasta: date | None, fecha: date, vigente: bool
) -> None:
    assert clase(vigente_desde=desde, vigente_hasta=hasta).vigente_en(fecha) is vigente


def test_se_guardan_la_vigencia_vacia_el_tipo_y_varios_dias(ruta: Path) -> None:
    guardado = Almacen(ruta).guardar(
        clase(
            nombre="Almuerzo", dias_semana={0, 1, 2, 3, 4}, tipo="pausa",
            vigente_desde=None, vigente_hasta=None,
        )
    )
    assert Almacen(ruta).listar(EventoSemanal) == [guardado]


def test_un_tipo_es_obligatorio() -> None:
    with pytest.raises(ValidationError, match="tipo"):
        EventoSemanal(nombre="x", dias_semana={0}, inicio=time(8), fin=time(9))


@pytest.mark.parametrize(("dias", "choca"), [({0, 2}, True), ({1, 3}, False), ({4, 0}, True)])
def test_choques_entre_eventos_de_varios_dias(dias: set[int], choca: bool) -> None:
    assert clase(dias_semana={0, 5}).choca_con(clase(dias_semana=dias)) is choca


@pytest.mark.parametrize(("descanso", "tipo"), [(0, "ocupado"), (1, "pausa")])
def test_la_migracion_al_esquema_3_convierte_el_descanso_en_tipo(
    ruta: Path, descanso: int, tipo: str
) -> None:
    base_v1(ruta)
    with closing(sqlite3.connect(ruta, isolation_level=None)) as conexion:
        for sentencia in modulo._MIGRACION_V2:
            conexion.execute(sentencia)
        conexion.execute("UPDATE clases SET descanso = ?", (descanso,))
    assert Almacen(ruta).listar(EventoSemanal) == [clase(id=2, dias_semana={1}, tipo=tipo)]
    with closing(sqlite3.connect(ruta.with_name("prueba.db.v2.bak"))) as copia:
        assert copia.execute("PRAGMA user_version").fetchone()[0] == 2


@pytest.mark.parametrize(
    ("campos", "choca"),
    [
        ({"vigente_desde": None, "vigente_hasta": None}, True),
        ({"vigente_desde": date(2030, 1, 1), "vigente_hasta": None}, False),
        ({"vigente_desde": None, "vigente_hasta": date(2026, 7, 1)}, False),
        ({"vigente_desde": date(2026, 12, 1), "vigente_hasta": None}, True),
    ],
)
def test_choques_con_vigencia_abierta(campos: dict, choca: bool) -> None:
    assert clase().choca_con(clase(**campos)) is choca
    assert clase(**campos).choca_con(clase()) is choca


def test_una_tarea_de_horario_fijo_se_lee_igual(ruta: Path) -> None:
    guardada = Almacen(ruta).guardar(
        TareaFrecuente(nombre="Gimnasio", duracion=2, dias_semana={0, 2}, horario="fijo", hora=time(18))
    )
    assert Almacen(ruta).listar(TareaFrecuente) == [guardada]
