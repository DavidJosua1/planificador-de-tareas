"""Modelos de datos del planificador. Los tiempos se expresan en franjas."""

from datetime import time
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from planificador.tiempo import FRANJAS_POR_DIA, INICIO_DIA_PREDETERMINADO

NivelEnergia = Literal["baja", "media", "alta"]
EstadoPlan = Literal["OPTIMAL", "FEASIBLE", "INFEASIBLE", "UNKNOWN"]

ENERGIA_REQUERIDA: dict[NivelEnergia, float] = {"baja": 0.3, "media": 0.6, "alta": 0.9}

Franja = Annotated[int, Field(ge=0)]
Identificador = Annotated[str, Field(min_length=1)]
Peso = Annotated[float, Field(ge=0)]


class ModeloBase(BaseModel):
    """Base común: rechaza campos desconocidos para detectar errores en el JSON."""

    model_config = ConfigDict(extra="forbid")


class Tarea(ModeloBase):
    """Tarea que el solver puede ubicar en el día."""

    id: Identificador
    nombre: str
    duracion: Annotated[int, Field(ge=1)]
    prioridad: Annotated[int, Field(ge=1, le=5)]
    plazo: Franja | None = None
    plazo_duro: bool = False
    energia: NivelEnergia = "media"
    categoria: str = "general"
    depende_de: list[str] = Field(default_factory=list)
    obligatoria: bool = False
    # Cada ventana es [inicio, fin): la tarea debe caber entera dentro de una.
    ventanas: Annotated[list[tuple[Franja, Franja]], Field(min_length=1)] | None = None

    @model_validator(mode="after")
    def _revisar_ventanas(self) -> "Tarea":
        for inicio, fin in self.ventanas or []:
            if fin <= inicio:
                raise ValueError(f"ventana inválida ({inicio}, {fin}): fin debe superar a inicio")
        return self


class EventoFijo(ModeloBase):
    """Clase o evento inamovible que ocupa las franjas [inicio, fin)."""

    id: Identificador
    nombre: str
    inicio: Franja
    fin: Franja

    @model_validator(mode="after")
    def _revisar_orden(self) -> "EventoFijo":
        if self.fin <= self.inicio:
            raise ValueError(f"evento '{self.id}': fin debe ser mayor que inicio")
        return self


class ParametrosEnergia(ModeloBase):
    """Parámetros de la curva E(t). Las fases y horas van en hora del reloj."""

    base: float = 0.6
    amplitud_circadiana: float = 0.15
    fase_circadiana: float = 15.0
    amplitud_semicircadiana: float = 0.2
    fase_semicircadiana: float = 10.0
    caida_por_hora: float = 0.01
    hora_despertar: float = 6.0


class Configuracion(ModeloBase):
    """Configuración del día, de los pesos del objetivo y del solver."""

    inicio_dia: time = INICIO_DIA_PREDETERMINADO
    num_franjas: Annotated[int, Field(ge=1, le=FRANJAS_POR_DIA)] = 32
    w_prioridad: Peso = 1.0
    w_urgencia: Peso = 0.8
    w_energia: Peso = 0.6
    w_fatiga: Peso = 0.3
    w_omitir: Peso = 10.0
    energia: ParametrosEnergia = Field(default_factory=ParametrosEnergia)
    max_franjas_sin_descanso: Annotated[int, Field(ge=1)] = 4
    franjas_descanso: Annotated[int, Field(ge=1)] = 1
    limite_tiempo_s: Annotated[float, Field(gt=0)] = 1.0
    num_trabajadores: Annotated[int, Field(ge=1)] | None = None  # None: según los núcleos


class Asignacion(ModeloBase):
    """Franjas [inicio, fin) asignadas a una tarea."""

    id_tarea: Identificador
    inicio: Franja
    fin: Franja


class Plan(ModeloBase):
    """Resultado de la planificación."""

    estado: EstadoPlan
    asignaciones: list[Asignacion] = Field(default_factory=list)
    omitidas: dict[str, str] = Field(default_factory=dict)  # id de tarea -> motivo
    motivo: str | None = None
