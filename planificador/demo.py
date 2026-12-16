"""Caso de demostración: llena una base aparte con la semana de un estudiante.

    python -m planificador.demo               # crea datos/demo.db
    python -m planificador.demo --reiniciar   # la regenera desde cero

Todas las fechas son relativas al día en que se ejecuta. La base se arma en un
archivo temporal y solo reemplaza al destino cuando está completa. Nunca escribe
en la base del usuario, y `--reiniciar` solo reemplaza una base creada aquí.
"""

import argparse
import os
import sqlite3
import sys
import tempfile
from collections.abc import Sequence
from contextlib import closing
from datetime import date, time, timedelta
from pathlib import Path
from typing import Any

from planificador import almacen as alm
from planificador import dias_guardados, duraciones, reparto_semanal, rutina
from planificador.almacen import Almacen, EventoSemanal, Hecha, Pendiente, TareaFrecuente
from planificador.semana import lunes_de
from planificador.tiempo import hora_a_franja

RUTA_DEMO = alm.RUTA_PREDETERMINADA.with_name("demo.db")
MARCA = "base_de_demostracion"

PARA_REPARTIR = "Informe final de Algoritmos"
CON_PLAZO_AJUSTADO = "Entregar la práctica de Redes"
FIJADA = "Laboratorio de grafos"
HABITO = "Programación competitiva"


def dias_con_plan(hoy: date) -> list[date]:
    """Tres días de clase de esta semana: de hoy en adelante y, si faltan, los últimos."""
    lunes = lunes_de(hoy)
    clase = [lunes + timedelta(days=i) for i in range(5)]
    elegidos = sorted(clase, key=lambda f: (f < hoy, abs((f - hoy).days)))[:3]
    return sorted(elegidos)


def plazo_para_repartir(hoy: date) -> date:
    """El domingo de esta semana. Si hoy ya es domingo, el miércoles que viene."""
    domingo = lunes_de(hoy) + timedelta(days=6)
    return domingo if hoy < domingo else hoy + timedelta(days=3)


def _rutina(almacen: Almacen) -> tuple[TareaFrecuente, TareaFrecuente]:
    """Eventos fijos y tareas frecuentes. Devuelve el gimnasio y el repaso."""
    for nombre, dias, inicio, fin in (
        ("Algoritmos", {0, 2}, time(8), time(10)),
        ("Base de datos", {1, 3}, time(8), time(10, 30)),
        ("Redes", {4}, time(8), time(10, 30)),
        ("Estadística", {0, 2}, time(15), time(16, 30)),
        ("Inglés", {1, 3}, time(15), time(16, 30)),
    ):
        almacen.guardar(EventoSemanal(
            nombre=nombre, dias_semana=dias, inicio=inicio, fin=fin, tipo="ocupado"
        ))
    almacen.guardar(EventoSemanal(
        nombre="Almuerzo", dias_semana=set(range(5)), inicio=time(13), fin=time(14), tipo="pausa"
    ))
    gimnasio = almacen.guardar(TareaFrecuente(
        nombre="Gimnasio", duracion=2, categoria="salud", energia="media",
        dias_semana={0, 2, 4}, horario="fijo", hora=time(18),
    ))
    repaso = almacen.guardar(TareaFrecuente(
        nombre="Repasar apuntes", duracion=2, categoria="estudio", energia="media",
        dias_semana=set(range(5)), horario="flexible",
    ))
    almacen.guardar(TareaFrecuente(
        nombre="Leer un artículo", duracion=1, prioridad=2, categoria="lectura",
        energia="baja", horario="opcional",
    ))
    return gimnasio, repaso


def _historial(
    almacen: Almacen, hoy: date, gimnasio: TareaFrecuente, repaso: TareaFrecuente
) -> None:
    """Tres semanas de tareas hechas. El repaso suele tardar un 50 % más de lo estimado."""
    reales_del_repaso = (3, 3, 2, 4, 3)
    for atras in range(21, 0, -1):
        fecha = hoy - timedelta(days=atras)
        dia = fecha.weekday()
        if dia in repaso.dias_semana:
            almacen.marcar_hecha(Hecha(
                fecha=fecha, id_tarea=f"recurrente-{repaso.id}", nombre=repaso.nombre,
                categoria=repaso.categoria, estimada=repaso.duracion,
                real=reales_del_repaso[dia], inicio=time(16, 30),
            ))
        if dia in gimnasio.dias_semana:
            almacen.marcar_hecha(Hecha(
                fecha=fecha, id_tarea=f"recurrente-{gimnasio.id}", nombre=gimnasio.nombre,
                categoria=gimnasio.categoria, estimada=2, real=2, inicio=time(18),
            ))
        if dia == 1:  # los tres últimos martes: el hábito
            almacen.marcar_hecha(Hecha(
                fecha=fecha, id_tarea="demo-competitiva", nombre=HABITO,
                categoria="programación", estimada=3, real=3, inicio=time(17, 30),
            ))


def _tarea(
    id_: str, nombre: str, duracion: int, prioridad: int, categoria: str, energia: str
) -> dict[str, Any]:
    return {
        "id": f"demo-{id_}", "nombre": nombre, "duracion": duracion,
        "prioridad": prioridad, "categoria": categoria, "energia": energia,
    }


def _tareas_de_la_semana(fechas: Sequence[date]) -> dict[date, list[dict[str, Any]]]:
    once = hora_a_franja(time(11))
    una = hora_a_franja(time(13))
    ajustada = {
        **_tarea("redes", CON_PLAZO_AJUSTADO, 3, 5, "entregas", "alta"),
        "obligatoria": True,
        "ventanas": [[once, una]],
        "plazo": f"{fechas[0].isoformat()}T13:00",
        "plazo_duro": True,
    }
    return {
        fechas[0]: [ajustada, {
            **_tarea("paper", "Leer sobre Monte Carlo", 2, 3, "lectura", "baja"),
            "ventanas": [[hora_a_franja(time(16, 30)), hora_a_franja(time(22))]],
        }],
        fechas[1]: [
            _tarea("grafos", FIJADA, 3, 4, "programación", "alta"),
            _tarea("sql", "Ejercicios de SQL", 2, 3, "tareas", "media"),
        ],
        fechas[2]: [
            _tarea("exposicion", "Preparar la exposición", 4, 5, "proyecto", "alta"),
            _tarea("estadistica", "Problemas de Estadística", 2, 3, "tareas", "media"),
        ],
    }


def _planes(almacen: Almacen, hoy: date, fechas: Sequence[date]) -> None:
    factores = duraciones.factores_del_historial(almacen)
    for fecha in fechas:
        datos = rutina.armar_dia(fecha, almacen)
        guardado = reparto_semanal._resolver_dia(fecha, datos, almacen, factores, "cpsat", hoy)
        if fecha == fechas[1]:
            # Como si el usuario hubiera movido el laboratorio a las 11:00. Sin mirar el
            # reloj: el día puede ser hoy por la tarde o haber pasado ya.
            guardado = dias_guardados._rehacer(
                guardado.dia, datos, guardado.plan,
                {"demo-grafos": hora_a_franja(time(11))}, [], ahora=0,
                estimadas=guardado.estimadas, factores=guardado.factores,
            )
        almacen.guardar_plan(guardado)


def crear(ruta: Path, hoy: date) -> None:
    """Escribe el caso completo en `ruta`, que no debe existir."""
    if ruta.exists():
        raise FileExistsError(ruta)
    almacen = Almacen(ruta)
    gimnasio, repaso = _rutina(almacen)
    _historial(almacen, hoy, gimnasio, repaso)
    fechas = dias_con_plan(hoy)
    almacen.agregar_bloques(_tareas_de_la_semana(fechas))
    almacen.guardar_pendiente(Pendiente(
        nombre=PARA_REPARTIR, duracion=16, prioridad=5, energia="alta", categoria="proyecto",
        plazo=plazo_para_repartir(hoy), plazo_duro=True,
    ))
    _planes(almacen, hoy, fechas)
    almacen.guardar_ajuste(MARCA, hoy.isoformat())


def es_la_base_del_usuario(ruta: Path) -> bool:
    propia = alm.RUTA_PREDETERMINADA
    if os.path.normcase(ruta.resolve()) == os.path.normcase(propia.resolve()):
        return True
    return ruta.exists() and propia.exists() and os.path.samefile(ruta, propia)


def es_de_demostracion(ruta: Path) -> bool:
    """Si ese archivo lo creó este módulo. Lo abre solo para leer."""
    try:
        uri = f"{ruta.resolve().as_uri()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as conexion:
            fila = conexion.execute("SELECT 1 FROM ajustes WHERE clave = ?", (MARCA,)).fetchone()
            return fila is not None
    except sqlite3.Error:
        return False


def generar(ruta: Path, hoy: date, reiniciar: bool = False) -> None:
    """Deja el caso en `ruta`. Lanza `ValueError` si hacerlo pisaría algo."""
    if es_la_base_del_usuario(ruta):
        raise ValueError(f"'{ruta}' es tu base de datos. La demostración va en otro archivo.")
    if ruta.exists():
        if not reiniciar:
            raise ValueError(f"'{ruta}' ya existe. Para regenerarla: --reiniciar")
        if not es_de_demostracion(ruta):
            raise ValueError(
                f"'{ruta}' existe y no es una base de demostración: no se va a reemplazar."
            )
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ruta.parent, prefix=".demo-") as carpeta:
        nueva = Path(carpeta) / "demo.db"
        crear(nueva, hoy)
        try:
            os.replace(nueva, ruta)
        except PermissionError:
            raise ValueError(
                f"no se pudo reemplazar '{ruta}'. Si la app está abierta con ella, ciérrala."
            ) from None


def main(argumentos: Sequence[str] | None = None) -> int:
    analizador = argparse.ArgumentParser(
        prog="python -m planificador.demo", description=__doc__.splitlines()[0]
    )
    analizador.add_argument(
        "--bd", type=Path, default=RUTA_DEMO, help="dónde crearla (por defecto, datos/demo.db)"
    )
    analizador.add_argument(
        "--reiniciar", action="store_true", help="regenera desde cero una base de demostración"
    )
    opciones = analizador.parse_args(argumentos)
    try:
        generar(opciones.bd, date.today(), opciones.reiniciar)
    except ValueError as fallo:
        print(f"Error: {fallo}", file=sys.stderr)
        return 1
    print(f"Listo: {opciones.bd.resolve()}\n")
    print("Para abrir la app con esta base (PowerShell):")
    print(f'  $env:PLANIFICADOR_BD = "{opciones.bd.resolve()}"')
    print("  .venv\\Scripts\\streamlit run app.py\n")
    print("Para volver a tu base en esa misma terminal:")
    print("  Remove-Item Env:PLANIFICADOR_BD")
    return 0


if __name__ == "__main__":
    sys.exit(main())
