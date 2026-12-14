"""Lo que comparten los experimentos: rutas, CSV, argumentos y estadística."""

import argparse
import csv
import hashlib
import json
import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.stats import wilcoxon

from planificador.generador_instancias import Instancia, Rechazada, generar_instancias

RESULTADOS = Path(__file__).parent / "resultados"
RAPIDO = RESULTADOS / "rapido"  # ignorada por git: no pisa los resultados reales


# (tareas, carga, cantidad). Con 20 tareas no existe la carga holgada.
GRUPOS = [
    *[(n, carga, 10) for n in (5, 10, 15) for carga in ("holgado", "justo", "sobrecargado")],
    (20, "justo", 15),
    (20, "sobrecargado", 15),
]
GRUPOS_RAPIDOS = [(5, "justo", 1), (5, "sobrecargado", 2)]


def construir_instancias(rapido: bool = False) -> tuple[list[Instancia], list[Rechazada]]:
    """El conjunto que usan la comparación y la ablación."""
    aceptadas: list[Instancia] = []
    rechazadas: list[Rechazada] = []
    for posicion, (n, carga, cantidad) in enumerate(GRUPOS_RAPIDOS if rapido else GRUPOS):
        buenas, malas = generar_instancias(n, cantidad, carga, semilla_base=1000 * posicion)
        aceptadas += buenas
        rechazadas += malas
    return aceptadas, rechazadas


def escribir_csv(ruta: Path, filas: Sequence[dict]) -> None:
    """Una fila por diccionario; las columnas salen de la primera."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("w", newline="", encoding="utf-8") as archivo:
        if not filas:
            return
        escritor = csv.DictWriter(archivo, fieldnames=list(filas[0]))
        escritor.writeheader()
        escritor.writerows(filas)


def leer_csv(ruta: Path) -> list[dict[str, str]]:
    """Filas como texto; las celdas vacías son valores que no aplican."""
    with ruta.open(newline="", encoding="utf-8") as archivo:
        return list(csv.DictReader(archivo))


def huella_del_codigo() -> str:
    """Cambia si cambia algo que pueda alterar los resultados."""
    raiz = Path(__file__).parent.parent
    resumen = hashlib.sha256()
    for carpeta in ("planificador", "experimentos"):
        for archivo in sorted((raiz / carpeta).rglob("*.py")):
            if archivo.name == "graficos.py":  # solo dibuja
                continue
            resumen.update(archivo.relative_to(raiz).as_posix().encode())
            resumen.update(archivo.read_bytes().replace(b"\r\n", b"\n"))
    return resumen.hexdigest()[:16]


class Avance:
    """Lo ya calculado, guardado tras cada instancia para poder retomar.

    Es un archivo de líneas JSON: la primera lleva la huella del código y cada una
    de las siguientes, una unidad de trabajo terminada. Si el programa muere a
    mitad de una línea, esa unidad se repite.
    """

    def __init__(self, ruta: Path, reiniciar: bool = False, huella: str | None = None) -> None:
        self.ruta = ruta
        self.huella = huella or huella_del_codigo()
        self.hechas: dict[str, object] = {}
        ruta.parent.mkdir(parents=True, exist_ok=True)
        if ruta.exists() and not reiniciar:
            self._leer()
        # Reescribir quita una última línea cortada y deja el archivo listo para añadir.
        temporal = ruta.with_suffix(".tmp")
        with temporal.open("w", encoding="utf-8") as archivo:
            archivo.write(json.dumps({"huella": self.huella}) + "\n")
            for clave, datos in self.hechas.items():
                archivo.write(json.dumps({"clave": clave, "datos": datos}) + "\n")
        os.replace(temporal, ruta)

    def _leer(self) -> None:
        lineas = []
        for linea in self.ruta.read_text(encoding="utf-8").splitlines():
            try:
                lineas.append(json.loads(linea))
            except json.JSONDecodeError:
                break
        if not lineas:
            return
        if lineas[0].get("huella") != self.huella:
            raise SystemExit(
                f"{self.ruta} se generó con otra versión del código. "
                "Usa --reiniciar para descartarlo y empezar de cero."
            )
        self.hechas = {linea["clave"]: linea["datos"] for linea in lineas[1:]}

    def guardar(self, clave: str, datos: object) -> None:
        """Añade una unidad terminada y la lleva al disco."""
        self.hechas[clave] = datos
        with self.ruta.open("a", encoding="utf-8") as archivo:
            archivo.write(json.dumps({"clave": clave, "datos": datos}) + "\n")
            archivo.flush()
            os.fsync(archivo.fileno())


@dataclass(frozen=True)
class Prueba:
    """Prueba de Wilcoxon pareada de `a` contra `b`."""

    pares: int
    distintos: int  # pares con diferencia distinta de cero
    diferencia_media: float  # media de a - b
    diferencia_mediana: float
    p: float | None  # None si no hay ninguna diferencia que probar


def wilcoxon_pareado(a: Sequence[float], b: Sequence[float]) -> Prueba:
    """Rangos con signo, bilateral. Los empates exactos se descartan."""
    if len(a) != len(b):
        raise ValueError("las muestras pareadas deben tener el mismo largo")
    diferencias = np.asarray(a, dtype=float) - np.asarray(b, dtype=float)
    diferencias[np.abs(diferencias) < 1e-12] = 0.0
    distintos = int(np.count_nonzero(diferencias))
    p = float(wilcoxon(diferencias).pvalue) if distintos else None
    hay = len(diferencias) > 0
    return Prueba(
        pares=len(diferencias),
        distintos=distintos,
        diferencia_media=float(np.mean(diferencias)) if hay else 0.0,
        diferencia_mediana=float(np.median(diferencias)) if hay else 0.0,
        p=p,
    )


def ajustar_holm(valores_p: Sequence[float | None]) -> list[float | None]:
    """Corrección de Holm por comparaciones múltiples; None no cuenta."""
    validos = sorted((p, i) for i, p in enumerate(valores_p) if p is not None)
    ajustados: list[float | None] = [None] * len(valores_p)
    maximo = 0.0
    for posicion, (p, i) in enumerate(validos):
        maximo = max(maximo, min(1.0, (len(validos) - posicion) * p))
        ajustados[i] = maximo
    return ajustados


def filas_de_pruebas(familia: dict[str, str], pruebas: list[tuple[dict, Prueba]]) -> list[dict]:
    """Filas para CSV con la corrección de Holm aplicada dentro de la familia."""
    ajustados = ajustar_holm([prueba.p for _, prueba in pruebas])
    return [
        {
            **familia,
            **etiqueta,
            "pares": prueba.pares,
            "distintos": prueba.distintos,
            "diferencia_media": prueba.diferencia_media,
            "diferencia_mediana": prueba.diferencia_mediana,
            "p": prueba.p,
            "p_holm": ajustado,
        }
        for (etiqueta, prueba), ajustado in zip(pruebas, ajustados)
    ]


def leer_argumentos(descripcion: str, argumentos: Sequence[str] | None = None) -> argparse.Namespace:
    """Opciones iguales en todos los experimentos.

    `--reiniciar` solo afecta a los que guardan avance (crecimiento y ablación).
    """
    lector = argparse.ArgumentParser(description=descripcion)
    lector.add_argument("--rapido", action="store_true", help="instancias mínimas, para probar")
    lector.add_argument("--salida", type=Path, help="carpeta de resultados")
    lector.add_argument("--reiniciar", action="store_true", help="descarta el avance guardado")
    opciones = lector.parse_args(argumentos)
    opciones.salida = opciones.salida or (RAPIDO if opciones.rapido else RESULTADOS)
    return opciones
