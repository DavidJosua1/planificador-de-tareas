"""Corrección de la falacia de planificación con las duraciones reales.

Por cada categoría se guarda cuánto se estimó y cuánto tomó de verdad. El factor
es la mediana de real / estimada, que no se deja arrastrar por un día raro.

Con menos de `Configuracion.min_registros_factor` registros la categoría no
tiene factor propio: el riesgo le aplica `factor_sesgo_inicial` y el plan
respeta la estimación.

Uso: `corregir_duraciones` da las tareas para el solver y las métricas;
`simular_riesgo` recibe las tareas originales y los mismos factores.
"""

from math import floor
from pathlib import Path
from statistics import median
from typing import Annotated

from pydantic import Field, TypeAdapter

from planificador.modelos import Configuracion, ModeloBase, Tarea


class RegistroDuracion(ModeloBase):
    """Una tarea terminada: franjas estimadas y franjas que tomó."""

    categoria: str
    estimada: Annotated[int, Field(ge=1)]
    real: Annotated[float, Field(gt=0)]  # admite fracciones: 2.5 son 75 minutos


_HISTORIAL = TypeAdapter(list[RegistroDuracion])


def cargar_historial(ruta: str | Path) -> list[RegistroDuracion]:
    """Lee el historial; si el archivo no existe todavía, está vacío."""
    ruta = Path(ruta)
    if not ruta.exists():
        return []
    return _HISTORIAL.validate_json(ruta.read_bytes())


def guardar_historial(historial: list[RegistroDuracion], ruta: str | Path) -> None:
    """Escribe el historial completo en JSON."""
    Path(ruta).write_bytes(_HISTORIAL.dump_json(historial, indent=2))


def factores_por_categoria(
    historial: list[RegistroDuracion], configuracion: Configuracion | None = None
) -> dict[str, float]:
    """Factor real / estimada de las categorías con datos suficientes."""
    configuracion = configuracion or Configuracion()
    razones: dict[str, list[float]] = {}
    for registro in historial:
        razones.setdefault(registro.categoria, []).append(registro.real / registro.estimada)
    return {
        categoria: median(valores)
        for categoria, valores in razones.items()
        if len(valores) >= configuracion.min_registros_factor
    }


def corregir_duraciones(tareas: list[Tarea], factores: dict[str, float]) -> list[Tarea]:
    """Copias de las tareas con la duración multiplicada por su factor.

    Redondea a la franja más cercana (la mitad, hacia arriba), con mínimo 1.
    """
    return [
        t.model_copy(
            update={
                "duracion": max(1, floor(t.duracion * factores[t.categoria] + 0.5)),
                "duracion_corregida": True,
            }
        )
        if t.categoria in factores
        else t.model_copy()
        for t in tareas
    ]
