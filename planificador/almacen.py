"""Persistencia local en SQLite: tareas frecuentes, eventos fijos, planes y tareas hechas.

Aquí solo se guarda y se lee. Armar un día con estos datos le toca a otro módulo,
y los solvers no saben que existe la base.

Las horas se guardan como "HH:MM", las fechas en ISO y las duraciones en franjas.
La ruta de la base es, en este orden: el argumento de `Almacen`, la variable de
entorno `PLANIFICADOR_BD` o `datos/planificador.db` dentro del proyecto.
"""

import json
import os
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import date, time, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal, TypeVar

from pydantic import Field, field_validator, model_validator

from planificador.aprendizaje import RegistroDuracion
from planificador.modelos import (
    PRIORIDAD_MAXIMA,
    Configuracion,
    Dia,
    Franja,
    Identificador,
    ModeloBase,
    NivelEnergia,
    Plan,
)
from planificador.tiempo import hora_a_franja

VARIABLE_RUTA = "PLANIFICADOR_BD"
RUTA_PREDETERMINADA = Path(__file__).resolve().parent.parent / "datos" / "planificador.db"
VERSION_ESQUEMA = 6

# Una base nueva se crea con el esquema 1 y pasa por las mismas migraciones que
# una antigua: así hay un solo camino hasta el esquema actual.
_ESQUEMA_V1 = f"""
BEGIN;
CREATE TABLE IF NOT EXISTS plantillas (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre    TEXT    NOT NULL,
    duracion  INTEGER NOT NULL CHECK (duracion >= 1),
    prioridad INTEGER NOT NULL CHECK (prioridad BETWEEN 1 AND {PRIORIDAD_MAXIMA}),
    energia   TEXT    NOT NULL CHECK (energia IN ('baja', 'media', 'alta')),
    categoria TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS recurrentes (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre        TEXT    NOT NULL,
    duracion      INTEGER NOT NULL CHECK (duracion >= 1),
    prioridad     INTEGER NOT NULL CHECK (prioridad BETWEEN 1 AND {PRIORIDAD_MAXIMA}),
    energia       TEXT    NOT NULL CHECK (energia IN ('baja', 'media', 'alta')),
    categoria     TEXT    NOT NULL,
    dias_semana   TEXT    NOT NULL,
    desde         TEXT,
    hasta         TEXT,
    hora_plazo    TEXT,
    plazo_duro    INTEGER NOT NULL,
    obligatoria   INTEGER NOT NULL,
    activa        INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS clases (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre         TEXT    NOT NULL,
    dia_semana     INTEGER NOT NULL CHECK (dia_semana BETWEEN 0 AND 6),
    inicio         TEXT    NOT NULL,
    fin            TEXT    NOT NULL,
    vigente_desde  TEXT    NOT NULL,
    vigente_hasta  TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS hechas (
    fecha     TEXT    NOT NULL,
    id_tarea  TEXT    NOT NULL,
    nombre    TEXT    NOT NULL,
    categoria TEXT    NOT NULL,
    estimada  INTEGER NOT NULL CHECK (estimada >= 1),
    real      REAL    NOT NULL CHECK (real > 0),
    origen    TEXT    NOT NULL,
    PRIMARY KEY (fecha, id_tarea)
);
PRAGMA user_version = 1;
COMMIT;
"""

# Esquema 2: plantillas y recurrentes pasan a una sola tabla, y los eventos fijos
# admiten no tener vigencia y contar como descanso. Las recurrentes conservan su
# id, porque de él sale el id de la tarea en el día.
_MIGRACION_V2 = (
    f"""CREATE TABLE tareas_guardadas (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        nombre      TEXT    NOT NULL,
        duracion    INTEGER NOT NULL CHECK (duracion >= 1),
        prioridad   INTEGER NOT NULL CHECK (prioridad BETWEEN 1 AND {PRIORIDAD_MAXIMA}),
        energia     TEXT    NOT NULL CHECK (energia IN ('baja', 'media', 'alta')),
        categoria   TEXT    NOT NULL,
        dias_semana TEXT    NOT NULL DEFAULT '',
        horario     TEXT    NOT NULL CHECK (horario IN ('fijo', 'flexible', 'opcional')),
        hora        TEXT,
        desde       TEXT,
        hasta       TEXT,
        hora_plazo  TEXT,
        plazo_duro  INTEGER NOT NULL DEFAULT 0,
        obligatoria INTEGER NOT NULL DEFAULT 0,
        activa      INTEGER NOT NULL DEFAULT 1
    )""",
    """INSERT INTO tareas_guardadas
        (id, nombre, duracion, prioridad, energia, categoria, dias_semana, horario,
         desde, hasta, hora_plazo, plazo_duro, obligatoria, activa)
    SELECT id, nombre, duracion, prioridad, energia, categoria, dias_semana, 'flexible',
           desde, hasta, hora_plazo, plazo_duro, obligatoria, activa
    FROM recurrentes""",
    # Los ids borrados de recurrentes tampoco se reutilizan.
    """UPDATE sqlite_sequence
    SET seq = MAX(seq, (SELECT seq FROM sqlite_sequence WHERE name = 'recurrentes'))
    WHERE name = 'tareas_guardadas'
      AND EXISTS (SELECT 1 FROM sqlite_sequence WHERE name = 'recurrentes')""",
    """INSERT INTO sqlite_sequence (name, seq)
    SELECT 'tareas_guardadas', seq FROM sqlite_sequence
    WHERE name = 'recurrentes'
      AND NOT EXISTS (SELECT 1 FROM sqlite_sequence WHERE name = 'tareas_guardadas')""",
    """INSERT INTO tareas_guardadas (nombre, duracion, prioridad, energia, categoria, horario)
    SELECT nombre, duracion, prioridad, energia, categoria, 'opcional'
    FROM plantillas ORDER BY id""",
    "DROP TABLE recurrentes",
    "DROP TABLE plantillas",
    "ALTER TABLE clases RENAME TO clases_v1",
    """CREATE TABLE clases (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        nombre        TEXT    NOT NULL,
        dia_semana    INTEGER NOT NULL CHECK (dia_semana BETWEEN 0 AND 6),
        inicio        TEXT    NOT NULL,
        fin           TEXT    NOT NULL,
        vigente_desde TEXT,
        vigente_hasta TEXT,
        descanso      INTEGER NOT NULL DEFAULT 0
    )""",
    """INSERT INTO clases (id, nombre, dia_semana, inicio, fin, vigente_desde, vigente_hasta)
    SELECT id, nombre, dia_semana, inicio, fin, vigente_desde, vigente_hasta FROM clases_v1""",
    "DROP TABLE clases_v1",
    "PRAGMA user_version = 2",
)

# Esquema 3: un evento fijo puede tocar varios días de la semana, y la marca de
# descanso pasa a ser su tipo.
_MIGRACION_V3 = (
    "ALTER TABLE clases RENAME TO clases_v2",
    """CREATE TABLE clases (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        nombre        TEXT    NOT NULL,
        dias_semana   TEXT    NOT NULL,
        inicio        TEXT    NOT NULL,
        fin           TEXT    NOT NULL,
        vigente_desde TEXT,
        vigente_hasta TEXT,
        tipo          TEXT    NOT NULL CHECK (tipo IN ('ocupado', 'pausa'))
    )""",
    """INSERT INTO clases
    SELECT id, nombre, CAST(dia_semana AS TEXT), inicio, fin, vigente_desde, vigente_hasta,
           CASE WHEN descanso THEN 'pausa' ELSE 'ocupado' END
    FROM clases_v2""",
    # Los ids borrados siguen sin reutilizarse.
    """UPDATE sqlite_sequence
    SET seq = MAX(seq, (SELECT seq FROM sqlite_sequence WHERE name = 'clases_v2'))
    WHERE name = 'clases'
      AND EXISTS (SELECT 1 FROM sqlite_sequence WHERE name = 'clases_v2')""",
    """INSERT INTO sqlite_sequence (name, seq)
    SELECT 'clases', seq FROM sqlite_sequence
    WHERE name = 'clases_v2'
      AND NOT EXISTS (SELECT 1 FROM sqlite_sequence WHERE name = 'clases')""",
    "DROP TABLE clases_v2",
    "PRAGMA user_version = 3",
)

# Esquema 4: el plan guardado de cada fecha, entero en un documento.
_MIGRACION_V4 = (
    """CREATE TABLE planes (
        fecha     TEXT PRIMARY KEY,
        contenido TEXT NOT NULL
    )""",
    "PRAGMA user_version = 4",
)

# Esquema 5: la hora a la que estaba planificada una tarea hecha (para detectar
# hábitos) y los ajustes locales de la app.
_MIGRACION_V5 = (
    "ALTER TABLE hechas ADD COLUMN inicio TEXT",
    """CREATE TABLE ajustes (
        clave TEXT PRIMARY KEY,
        valor TEXT NOT NULL
    )""",
    "PRAGMA user_version = 5",
)

# Esquema 6: tareas para repartir entre varios días (fase 8).
_MIGRACION_V6 = (
    """CREATE TABLE pendientes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        datos TEXT NOT NULL
    )""",
    "PRAGMA user_version = 6",
)

# Lo que se cambió a mano en una fecha: lo agregado (con sus datos, en el formato
# de los JSON), lo guardado que se quitó solo de ese día y lo guardado que se
# editó solo para ese día. Un editado conserva el id del original, al que
# reemplaza, y puede cambiar de tipo (un evento que pasa a ser pausa es una tarea).
_ESQUEMA_A_MANO = """
BEGIN;
CREATE TABLE IF NOT EXISTS agregados (
    fecha TEXT NOT NULL,
    tipo  TEXT NOT NULL CHECK (tipo IN ('tareas', 'eventos')),
    id    TEXT NOT NULL,
    datos TEXT NOT NULL,
    PRIMARY KEY (fecha, tipo, id)
);
CREATE TABLE IF NOT EXISTS quitados (
    fecha TEXT NOT NULL,
    tipo  TEXT NOT NULL CHECK (tipo IN ('tareas', 'eventos')),
    id    TEXT NOT NULL,
    PRIMARY KEY (fecha, tipo, id)
);
CREATE TABLE IF NOT EXISTS editados (
    fecha TEXT NOT NULL,
    id    TEXT NOT NULL,
    tipo  TEXT NOT NULL CHECK (tipo IN ('tareas', 'eventos')),
    datos TEXT NOT NULL,
    PRIMARY KEY (fecha, id)
);
COMMIT;
"""
TIPOS_DEL_DIA = ("tareas", "eventos")

Nombre = Annotated[str, Field(min_length=1)]
DiaSemana = Annotated[int, Field(ge=0, le=6)]  # 0 es lunes, como `date.weekday()`


class TareaFrecuente(ModeloBase):
    """Tarea que se guarda para usarla muchas veces. `id` es None hasta que se guarda.

    Sin días de la semana no se repite. El horario dice cómo entra al día: "fijo" a
    su `hora`, "flexible" donde decida el solver (dentro de `desde`-`hasta`, si se
    dan) y "opcional" solo cuando el usuario la agrega.
    """

    id: int | None = None
    nombre: Nombre
    duracion: Annotated[int, Field(ge=1)]  # en franjas
    prioridad: Annotated[int, Field(ge=1, le=PRIORIDAD_MAXIMA)] = 3
    energia: NivelEnergia = "media"
    categoria: Nombre = "general"
    dias_semana: frozenset[DiaSemana] = frozenset()
    horario: Literal["fijo", "flexible", "opcional"] = "flexible"
    hora: time | None = None  # solo con horario fijo
    desde: time | None = None  # ventana opcional: `desde` y `hasta` van juntos
    hasta: time | None = None
    hora_plazo: time | None = None  # vence ese mismo día a esta hora
    plazo_duro: bool = False
    obligatoria: bool = False
    activa: bool = True

    @field_validator("nombre", "categoria", mode="before")
    @classmethod
    def _sin_espacios(cls, valor: Any) -> Any:
        return valor.strip() if isinstance(valor, str) else valor

    @model_validator(mode="after")
    def _revisar_horario(self) -> "TareaFrecuente":
        if self.horario == "fijo":
            if self.hora is None:
                raise ValueError("una tarea de horario fijo necesita su hora")
            if self.desde or self.hasta or self.hora_plazo:
                raise ValueError("una tarea de horario fijo no lleva ventana ni plazo")
            inicio = hora_a_franja(self.hora)
            if inicio < 0 or inicio + self.duracion > Configuracion().num_franjas:
                raise ValueError("la tarea no cabe en el día a esa hora")
        elif self.hora is not None:
            raise ValueError("solo una tarea de horario fijo lleva hora")
        if (self.desde is None) != (self.hasta is None):
            raise ValueError("la ventana necesita hora de inicio y hora de fin")
        if self.desde is not None and self.hasta is not None:
            if self.hasta <= self.desde:
                raise ValueError("la ventana debe terminar después de empezar")
            if hora_a_franja(self.desde) < 0:
                raise ValueError("la ventana empieza antes del inicio del día")
            primera = hora_a_franja(self.desde, redondeo="arriba")
            if hora_a_franja(self.hasta) - primera < self.duracion:
                raise ValueError("la tarea no cabe entera en su ventana")
        if self.plazo_duro and self.hora_plazo is None:
            raise ValueError("un plazo duro necesita una hora de plazo")
        if self.hora_plazo is not None and hora_a_franja(self.hora_plazo) < 1:
            raise ValueError("el plazo debe ser posterior al inicio del día")
        return self


class EventoSemanal(ModeloBase):
    """Evento fijo de cada semana, en uno o varios días.

    La vigencia es opcional y sus fechas están incluidas. Un evento de tipo "pausa"
    (almuerzo, descanso) no cuenta como trabajo; uno "ocupado", sí.
    """

    id: int | None = None
    nombre: Nombre
    dias_semana: Annotated[frozenset[DiaSemana], Field(min_length=1)]
    inicio: time
    fin: time
    tipo: Literal["ocupado", "pausa"]
    vigente_desde: date | None = None
    vigente_hasta: date | None = None

    @field_validator("nombre", mode="before")
    @classmethod
    def _sin_espacios(cls, valor: Any) -> Any:
        return valor.strip() if isinstance(valor, str) else valor

    @model_validator(mode="after")
    def _revisar(self) -> "EventoSemanal":
        if self.fin <= self.inicio:
            raise ValueError("el evento debe terminar después de empezar")
        if hora_a_franja(self.inicio) < 0:
            raise ValueError("el evento empieza antes del inicio del día")
        if not _ocurre_alguna_vez(self.dias_semana, self.vigente_desde, self.vigente_hasta):
            raise ValueError("la vigencia no contiene ningún día de ese evento")
        return self

    def vigente_en(self, fecha: date) -> bool:
        """Si el evento ocurre en esa fecha."""
        return (
            fecha.weekday() in self.dias_semana
            and (self.vigente_desde is None or self.vigente_desde <= fecha)
            and (self.vigente_hasta is None or fecha <= self.vigente_hasta)
        )

    def choca_con(self, otro: "EventoSemanal") -> bool:
        """Si algún día ambos ocupan una misma franja, con el redondeo de `Dia`."""
        inicios = [f for f in (self.vigente_desde, otro.vigente_desde) if f]
        finales = [f for f in (self.vigente_hasta, otro.vigente_hasta) if f]
        comunes = self.dias_semana & otro.dias_semana
        if not _ocurre_alguna_vez(comunes, max(inicios, default=None), min(finales, default=None)):
            return False
        return hora_a_franja(self.inicio) < hora_a_franja(
            otro.fin, redondeo="arriba"
        ) and hora_a_franja(otro.inicio) < hora_a_franja(self.fin, redondeo="arriba")


class Pendiente(ModeloBase):
    """Una tarea para repartir entre varios días. Puede durar más que un bloque de 3 h."""

    id: int | None = None
    nombre: Nombre
    duracion: Annotated[int, Field(ge=1, le=400)]  # en franjas
    prioridad: Annotated[int, Field(ge=1, le=PRIORIDAD_MAXIMA)] = 3
    energia: NivelEnergia = "media"
    categoria: Nombre = "general"
    plazo: date | None = None  # último día en que se puede trabajar en ella
    plazo_duro: bool = False
    depende_de: list[int] = Field(default_factory=list)

    @field_validator("nombre", "categoria", mode="before")
    @classmethod
    def _sin_espacios(cls, valor: Any) -> Any:
        return valor.strip() if isinstance(valor, str) else valor

    @model_validator(mode="after")
    def _revisar(self) -> "Pendiente":
        if self.plazo_duro and self.plazo is None:
            raise ValueError("para que el plazo sea obligatorio, elige una fecha límite")
        return self


class Hecha(ModeloBase):
    """Tarea terminada un día. `estimada` es la original, sin corregir."""

    fecha: date
    id_tarea: Identificador
    nombre: str
    categoria: str
    estimada: Annotated[int, Field(ge=1)]
    real: Annotated[float, Field(gt=0, allow_inf_nan=False)]  # en franjas, admite fracciones
    origen: str = "manual"
    inicio: time | None = None  # a qué hora estaba planificada, si lo estaba


class PlanGuardado(ModeloBase):
    """El plan de una fecha, con lo necesario para mostrarlo sin volver a calcularlo.

    `dia` es el día tal como se resolvió, con su configuración. `datos` es ese día
    en el formato de los JSON, para saber después si cambió. `fijadas` son las
    tareas movidas a mano (id -> franja de inicio) y `quitadas`, las sacadas de
    este plan sin borrarlas del día.
    """

    datos: dict[str, Any]
    dia: Dia
    plan: Plan
    riesgo: dict[str, float]
    solver: str
    segundos: Annotated[float, Field(ge=0, allow_inf_nan=False)]
    nodos: int | None = None
    reinicios: int | None = None
    fijadas: dict[str, Franja] = Field(default_factory=dict)
    quitadas: list[str] = Field(default_factory=list)
    # Con duraciones aprendidas: la estimación original de cada tarea corregida y
    # los factores por categoría con los que se simuló el riesgo.
    estimadas: dict[str, int] = Field(default_factory=dict)
    factores: dict[str, float] = Field(default_factory=dict)

    @property
    def fecha(self) -> date:
        return self.dia.fecha

    @model_validator(mode="after")
    def _revisar(self) -> "PlanGuardado":
        if self.plan.estado not in ("OPTIMAL", "FEASIBLE"):
            raise ValueError("solo se guarda un día que tiene plan")
        ids = {t.id for t in self.dia.tareas}
        ajenas = (self.fijadas.keys() | set(self.quitadas)) - ids
        if ajenas:
            raise ValueError(f"tareas que no son de este día: {', '.join(sorted(ajenas))}")
        ambas = self.fijadas.keys() & set(self.quitadas)
        if ambas:
            raise ValueError(f"tareas fijadas y quitadas a la vez: {', '.join(sorted(ambas))}")
        return self


def _ocurre_alguna_vez(dias: frozenset[int], desde: date | None, hasta: date | None) -> bool:
    """Si alguno de esos días de la semana cae entre las dos fechas (None: sin límite)."""
    if desde is None or hasta is None:
        return bool(dias)
    return any(_primera_fecha(d, desde) <= hasta for d in dias)


def _primera_fecha(dia_semana: int, desde: date) -> date:
    """La primera fecha, de `desde` en adelante, que cae en ese día de la semana."""
    return desde + timedelta(days=(dia_semana - desde.weekday()) % 7)


def ruta_configurada() -> Path:
    """La ruta de `PLANIFICADOR_BD` o, si no está definida, la predeterminada."""
    valor = os.environ.get(VARIABLE_RUTA, "").strip()
    return Path(valor).expanduser() if valor else RUTA_PREDETERMINADA


Guardable = TypeVar("Guardable", TareaFrecuente, EventoSemanal)
_TABLAS: dict[type, str] = {TareaFrecuente: "tareas_guardadas", EventoSemanal: "clases"}


def _a_columna(valor: Any) -> Any:
    if isinstance(valor, time):
        return valor.strftime("%H:%M")
    if isinstance(valor, date):
        return valor.isoformat()
    if isinstance(valor, frozenset):
        return ",".join(str(d) for d in sorted(valor))
    return valor


def _desde_fila(tipo: type[Guardable], fila: sqlite3.Row) -> Guardable:
    # La tabla puede tener columnas que este tipo no usa.
    datos = {campo: fila[campo] for campo in tipo.model_fields}
    if "dias_semana" in datos:
        dias = datos["dias_semana"]  # vacío: no se repite
        datos["dias_semana"] = dias.split(",") if dias else []
    return tipo.model_validate(datos)


class Almacen:
    """Acceso a la base. Abre una conexión por operación, así que sirve entre hilos."""

    def __init__(self, ruta: str | Path | None = None) -> None:
        self.ruta = Path(ruta) if ruta is not None else ruta_configurada()
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        version = self._version()
        if version > VERSION_ESQUEMA:
            raise ValueError(
                f"la base '{self.ruta}' es de una versión más nueva del planificador "
                f"(esquema {version}; esta entiende hasta el {VERSION_ESQUEMA})"
            )
        if version < 1:
            with closing(sqlite3.connect(self.ruta)) as conexion:
                conexion.executescript(_ESQUEMA_V1)
        elif version < VERSION_ESQUEMA:
            self._respaldar(version)
        if version < VERSION_ESQUEMA:
            with self._transaccion() as conexion:
                # Se mira con la escritura tomada: otro hilo pudo migrar. Todas las
                # migraciones pendientes van en la misma transacción.
                actual = conexion.execute("PRAGMA user_version").fetchone()[0]
                migraciones = ((2, _MIGRACION_V2), (3, _MIGRACION_V3), (4, _MIGRACION_V4), (5, _MIGRACION_V5), (6, _MIGRACION_V6))
                for destino, sentencias in migraciones:
                    if actual < destino:
                        for sentencia in sentencias:
                            conexion.execute(sentencia)
        with closing(sqlite3.connect(self.ruta)) as conexion:
            conexion.executescript(_ESQUEMA_A_MANO)

    def _version(self) -> int:
        with closing(sqlite3.connect(self.ruta)) as conexion:
            return conexion.execute("PRAGMA user_version").fetchone()[0]

    def _respaldar(self, version: int) -> None:
        """Copia la base antes de migrarla. Una copia que ya existe no se pisa."""
        copia = self.ruta.with_name(f"{self.ruta.name}.v{version}.bak")
        if copia.exists():
            return
        with (
            closing(sqlite3.connect(self.ruta)) as origen,
            closing(sqlite3.connect(copia)) as destino,
        ):
            origen.backup(destino)

    @contextmanager
    def _transaccion(self) -> Iterator[sqlite3.Connection]:
        """Una conexión con la escritura tomada; confirma al salir o deshace si falla."""
        with closing(sqlite3.connect(self.ruta, isolation_level=None)) as conexion:
            conexion.row_factory = sqlite3.Row
            conexion.execute("BEGIN IMMEDIATE")
            try:
                yield conexion
            except BaseException:
                conexion.rollback()
                raise
            conexion.commit()

    def _leer(self, consulta: str, parametros: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        with closing(sqlite3.connect(self.ruta)) as conexion:
            conexion.row_factory = sqlite3.Row
            return conexion.execute(consulta, parametros).fetchall()

    # --- Tareas frecuentes y eventos fijos ------------------------------------

    def guardar(self, elemento: Guardable) -> Guardable:
        """Crea el elemento (sin `id`) o lo reemplaza (con `id`). Devuelve lo guardado."""
        tipo = type(elemento)
        tabla = _TABLAS[tipo]
        # Se valida otra vez: `model_copy(update=...)` no valida.
        elemento = tipo.model_validate(elemento.model_dump())
        datos = {c: _a_columna(v) for c, v in elemento if c != "id"}
        with self._transaccion() as conexion:
            if isinstance(elemento, EventoSemanal):
                for fila in conexion.execute(
                    "SELECT * FROM clases WHERE id IS NOT ?", (elemento.id,)
                ):
                    otra = _desde_fila(EventoSemanal, fila)
                    if elemento.choca_con(otra):
                        raise ValueError(
                            f"el evento se solapa con '{otra.nombre}' "
                            f"({otra.inicio:%H:%M}-{otra.fin:%H:%M})"
                        )
            if elemento.id is None:
                cursor = conexion.execute(
                    f"INSERT INTO {tabla} ({', '.join(datos)}) "
                    f"VALUES ({', '.join('?' * len(datos))})",
                    tuple(datos.values()),
                )
                return elemento.model_copy(update={"id": cursor.lastrowid})
            cursor = conexion.execute(
                f"UPDATE {tabla} SET {', '.join(f'{c} = ?' for c in datos)} "
                "WHERE id = ?",
                (*datos.values(), elemento.id),
            )
            if cursor.rowcount == 0:
                raise ValueError(f"no existe el id {elemento.id} en {tabla}")
        return elemento

    def listar(self, tipo: type[Guardable]) -> list[Guardable]:
        """Todos los elementos de ese tipo, en el orden en que se crearon."""
        filas = self._leer(f"SELECT * FROM {_TABLAS[tipo]} ORDER BY id")
        return [_desde_fila(tipo, fila) for fila in filas]

    def borrar(self, tipo: type[Guardable], id: int) -> bool:
        """Borra el elemento. Devuelve False si no existía."""
        with self._transaccion() as conexion:
            cursor = conexion.execute(
                f"DELETE FROM {_TABLAS[tipo]} WHERE id = ?", (id,)
            )
            return cursor.rowcount > 0

    # --- Cambios a mano en un día --------------------------------------------

    def agregados(self, fecha: date) -> dict[str, list[dict[str, Any]]]:
        """Las tareas y los eventos agregados a mano en esa fecha, en orden."""
        resultado: dict[str, list[dict[str, Any]]] = {t: [] for t in TIPOS_DEL_DIA}
        for fila in self._leer(
            "SELECT tipo, datos FROM agregados WHERE fecha = ? ORDER BY rowid", (fecha.isoformat(),)
        ):
            resultado[fila["tipo"]].append(json.loads(fila["datos"]))
        return resultado

    def quitados(self, fecha: date) -> dict[str, set[str]]:
        """Los ids de lo guardado que se quitó de esa fecha."""
        resultado: dict[str, set[str]] = {t: set() for t in TIPOS_DEL_DIA}
        for fila in self._leer("SELECT tipo, id FROM quitados WHERE fecha = ?", (fecha.isoformat(),)):
            resultado[fila["tipo"]].add(fila["id"])
        return resultado

    def editados(self, fecha: date) -> dict[str, tuple[str, dict[str, Any]]]:
        """Lo guardado que se editó solo para esa fecha: id -> (tipo, datos)."""
        filas = self._leer(
            "SELECT id, tipo, datos FROM editados WHERE fecha = ? ORDER BY rowid",
            (fecha.isoformat(),),
        )
        return {f["id"]: (f["tipo"], json.loads(f["datos"])) for f in filas}

    def restaurar_original(self, fecha: date, id_: str) -> bool:
        """Descarta la edición de esa fecha. Devuelve False si no había ninguna."""
        with self._transaccion() as conexion:
            cursor = conexion.execute(
                "DELETE FROM editados WHERE fecha = ? AND id = ?", (fecha.isoformat(), id_)
            )
            return cursor.rowcount > 0

    def eliminar_en_todos_los_dias(self, tipo: type[Guardable], id: int, id_en_el_dia: str) -> None:
        """Borra el elemento guardado y sus versiones editadas, de todas las fechas."""
        with self._transaccion() as conexion:
            conexion.execute(f"DELETE FROM {_TABLAS[tipo]} WHERE id = ?", (id,))
            conexion.execute("DELETE FROM editados WHERE id = ?", (id_en_el_dia,))

    def registrar_cambios(
        self, fecha: date, antes: dict[str, Any], despues: dict[str, Any]
    ) -> None:
        """Guarda la diferencia entre dos versiones del día que el usuario editó.

        Lo nuevo queda como agregado a mano, con un id que no puede repetirse. Lo que
        desaparece se borra si era agregado a mano y se anota como quitado si no. Lo
        que cambia se actualiza si era agregado a mano; si venía de lo guardado, queda
        como editado solo para esa fecha. Un elemento se reconoce por su id aunque
        pase de evento a pausa o al revés.
        """
        dia = fecha.isoformat()

        def por_id(datos: dict[str, Any]) -> dict[str, tuple[str, dict[str, Any]]]:
            return {e["id"]: (t, e) for t in TIPOS_DEL_DIA for e in datos.get(t, [])}

        viejos, nuevos = por_id(antes), por_id(despues)
        with self._transaccion() as conexion:
            a_mano = {
                fila["id"]
                for fila in conexion.execute("SELECT id FROM agregados WHERE fecha = ?", (dia,))
            }
            for id_, (tipo, elemento) in nuevos.items():
                texto = json.dumps(elemento)
                if id_ not in viejos:
                    propio = f"{id_}~{uuid.uuid4().hex[:8]}"
                    conexion.execute(
                        "INSERT INTO agregados VALUES (?, ?, ?, ?)",
                        (dia, tipo, propio, json.dumps({**elemento, "id": propio})),
                    )
                elif viejos[id_] == (tipo, elemento):
                    continue
                elif id_ in a_mano:
                    conexion.execute(
                        "UPDATE agregados SET tipo = ?, datos = ? WHERE fecha = ? AND id = ?",
                        (tipo, texto, dia, id_),
                    )
                else:
                    conexion.execute(
                        "INSERT INTO editados VALUES (?, ?, ?, ?) ON CONFLICT (fecha, id) "
                        "DO UPDATE SET tipo = excluded.tipo, datos = excluded.datos",
                        (dia, id_, tipo, texto),
                    )
            for id_ in viejos.keys() - nuevos.keys():
                if id_ in a_mano:
                    conexion.execute("DELETE FROM agregados WHERE fecha = ? AND id = ?", (dia, id_))
                else:
                    conexion.execute("DELETE FROM editados WHERE fecha = ? AND id = ?", (dia, id_))
                    conexion.execute(
                        "INSERT OR IGNORE INTO quitados VALUES (?, ?, ?)",
                        (dia, viejos[id_][0], id_),
                    )

    def restaurar_quitados(self, fecha: date) -> None:
        """Vuelve a traer lo guardado que se quitó de esa fecha. No toca lo agregado."""
        with self._transaccion() as conexion:
            conexion.execute("DELETE FROM quitados WHERE fecha = ?", (fecha.isoformat(),))

    # --- Tareas para repartir ------------------------------------------------

    def pendientes(self) -> list[Pendiente]:
        return [
            Pendiente.model_validate({**json.loads(f["datos"]), "id": f["id"]})
            for f in self._leer("SELECT id, datos FROM pendientes ORDER BY id")
        ]

    def guardar_pendiente(self, pendiente: Pendiente) -> Pendiente:
        """Crea la tarea si no tiene id, o la reemplaza si lo tiene."""
        grafo = {p.id: p.depende_de for p in self.pendientes() if p.id != pendiente.id}
        por_ver, vistas = list(pendiente.depende_de), set()
        while por_ver:
            i = por_ver.pop()
            if pendiente.id is not None and i == pendiente.id:
                raise ValueError("esas dependencias forman un círculo")
            if i not in vistas:
                vistas.add(i)
                por_ver += grafo.get(i, [])
        datos = pendiente.model_dump_json(exclude={"id"})
        with self._transaccion() as conexion:
            if pendiente.id is None:
                cursor = conexion.execute("INSERT INTO pendientes (datos) VALUES (?)", (datos,))
                return pendiente.model_copy(update={"id": cursor.lastrowid})
            conexion.execute("UPDATE pendientes SET datos = ? WHERE id = ?", (datos, pendiente.id))
        return pendiente

    def borrar_pendiente(self, id: int) -> bool:
        """Borra la tarea y la quita de las dependencias de las demás."""
        otras = [p for p in self.pendientes() if id in p.depende_de]
        with self._transaccion() as conexion:
            for p in otras:
                libre = p.model_copy(update={"depende_de": [d for d in p.depende_de if d != id]})
                conexion.execute(
                    "UPDATE pendientes SET datos = ? WHERE id = ?",
                    (libre.model_dump_json(exclude={"id"}), p.id),
                )
            return conexion.execute("DELETE FROM pendientes WHERE id = ?", (id,)).rowcount > 0

    def bloques_agregados(self, prefijo: str) -> list[tuple[date, dict[str, Any]]]:
        """(fecha, tarea) de todo lo agregado a algún día cuyo id empieza por `prefijo`."""
        return [
            (date.fromisoformat(f["fecha"]), json.loads(f["datos"]))
            for f in self._leer(
                "SELECT fecha, datos FROM agregados WHERE tipo = 'tareas' "
                "AND substr(id, 1, ?) = ? ORDER BY fecha",
                (len(prefijo), prefijo),
            )
        ]

    def agregar_bloques(self, bloques: dict[date, list[dict[str, Any]]]) -> None:
        """Agrega esas tareas a sus días, con el id que traen, todas o ninguna."""
        with self._transaccion() as conexion:
            for fecha, tareas in bloques.items():
                for tarea in tareas:
                    conexion.execute(
                        "INSERT INTO agregados VALUES (?, 'tareas', ?, ?)",
                        (fecha.isoformat(), tarea["id"], json.dumps(tarea)),
                    )

    def borrar_bloques(self, bloques: list[tuple[date, str]]) -> None:
        with self._transaccion() as conexion:
            conexion.executemany(
                "DELETE FROM agregados WHERE fecha = ? AND id = ?",
                [(fecha.isoformat(), id_) for fecha, id_ in bloques],
            )

    # --- Ajustes locales -----------------------------------------------------

    def ajuste(self, clave: str) -> str | None:
        """El valor guardado con esa clave, o None."""
        filas = self._leer("SELECT valor FROM ajustes WHERE clave = ?", (clave,))
        return filas[0]["valor"] if filas else None

    def guardar_ajuste(self, clave: str, valor: str | None) -> None:
        """Guarda el valor; con None, lo borra."""
        with self._transaccion() as conexion:
            if valor is None:
                conexion.execute("DELETE FROM ajustes WHERE clave = ?", (clave,))
            else:
                conexion.execute(
                    "INSERT INTO ajustes VALUES (?, ?) "
                    "ON CONFLICT (clave) DO UPDATE SET valor = excluded.valor",
                    (clave, valor),
                )

    # --- Planes guardados ----------------------------------------------------

    def guardar_plan(self, guardado: PlanGuardado) -> None:
        """Guarda el plan de su fecha. Si esa fecha ya tenía uno, lo reemplaza."""
        # Se valida otra vez: `model_copy(update=...)` no valida.
        guardado = PlanGuardado.model_validate(guardado.model_dump())
        with self._transaccion() as conexion:
            conexion.execute(
                "INSERT INTO planes VALUES (?, ?) "
                "ON CONFLICT (fecha) DO UPDATE SET contenido = excluded.contenido",
                (guardado.fecha.isoformat(), guardado.model_dump_json()),
            )

    def plan_guardado(self, fecha: date) -> PlanGuardado | None:
        """El plan guardado de esa fecha, o None si no hay."""
        filas = self._leer("SELECT contenido FROM planes WHERE fecha = ?", (fecha.isoformat(),))
        return PlanGuardado.model_validate_json(filas[0]["contenido"]) if filas else None

    def borrar_plan(self, fecha: date) -> bool:
        """Borra el plan de esa fecha. Devuelve False si no había ninguno."""
        with self._transaccion() as conexion:
            cursor = conexion.execute("DELETE FROM planes WHERE fecha = ?", (fecha.isoformat(),))
            return cursor.rowcount > 0

    # --- Tareas hechas -------------------------------------------------------

    def marcar_hecha(self, hecha: Hecha) -> None:
        """Registra la tarea. Si ya estaba marcada ese día, solo corrige la duración real.

        La estimada del primer registro no se pisa: es la original.
        """
        with self._transaccion() as conexion:
            conexion.execute(
                "INSERT INTO hechas "
                "(fecha, id_tarea, nombre, categoria, estimada, real, origen, inicio) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (fecha, id_tarea) DO UPDATE SET real = excluded.real",
                tuple(_a_columna(v) for _, v in hecha),
            )

    def deshacer_hecha(self, fecha: date, id_tarea: str) -> bool:
        """Quita el registro. Devuelve False si no existía."""
        with self._transaccion() as conexion:
            cursor = conexion.execute(
                "DELETE FROM hechas WHERE fecha = ? AND id_tarea = ?", (fecha.isoformat(), id_tarea)
            )
            return cursor.rowcount > 0

    def hechas(self, fecha: date | None = None) -> list[Hecha]:
        """Las tareas hechas, por fecha; con `fecha`, solo las de ese día."""
        consulta = "SELECT * FROM hechas"
        parametros: tuple[Any, ...] = ()
        if fecha is not None:
            consulta += " WHERE fecha = ?"
            parametros = (fecha.isoformat(),)
        filas = self._leer(consulta + " ORDER BY fecha, id_tarea", parametros)
        return [Hecha.model_validate(dict(fila)) for fila in filas]

    def historial(self) -> list[RegistroDuracion]:
        """Las tareas hechas en el formato que recibe `aprendizaje.py`."""
        return [
            RegistroDuracion(categoria=h.categoria, estimada=h.estimada, real=h.real)
            for h in self.hechas()
        ]
