"""Modelos de datos del planificador. Los tiempos se expresan en franjas."""

from datetime import date, datetime, time
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from planificador.tiempo import (
    FRANJAS_POR_DIA,
    INICIO_DIA_PREDETERMINADO,
    fecha_hora_a_franja,
    hora_a_franja,
)

NivelEnergia = Literal["baja", "media", "alta"]
EstadoPlan = Literal["OPTIMAL", "FEASIBLE", "INFEASIBLE", "UNKNOWN"]

PRIORIDAD_MAXIMA = 5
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
    prioridad: Annotated[int, Field(ge=1, le=PRIORIDAD_MAXIMA)]
    plazo: Franja | None = None
    plazo_duro: bool = False
    energia: NivelEnergia = "media"
    categoria: str = "general"
    depende_de: list[str] = Field(default_factory=list)
    obligatoria: bool = False
    # Cada ventana es [inicio, fin): la tarea debe caber entera dentro de una.
    ventanas: Annotated[list[tuple[Franja, Franja]], Field(min_length=1)] | None = None
    # La duración ya incluye el factor aprendido: el margen no lo vuelve a aplicar.
    duracion_corregida: bool = False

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
    # Los pesos multiplican términos normalizados a [0, 1] (ver objetivo.py).
    w_prioridad: Peso = 0.3
    w_urgencia: Peso = 0.2
    w_energia: Peso = 3.0
    w_fatiga: Peso = 0.3
    # Descanso escalonado, por cada franja que excede cada umbral. Pasado el
    # umbral fuerte se pagan los dos pesos.
    w_descanso: Peso = 0.2
    w_descanso_fuerte: Peso = 1.0
    w_omitir: Peso = 50.0
    w_margen: Peso = 3.0
    energia: ParametrosEnergia = Field(default_factory=ParametrosEnergia)
    max_franjas_sin_descanso: Annotated[int, Field(ge=1)] = 4  # 2 h: penaliza leve
    max_franjas_sin_descanso_fuerte: Annotated[int, Field(ge=1)] = 6  # 3 h: penaliza fuerte
    franjas_descanso: Annotated[int, Field(ge=1)] = 1  # pausa que corta una racha
    # Tope obligatorio de las rachas que incluyen alguna tarea (ver tope.py): 3 h.
    # None lo quita.
    max_franjas_seguidas: Annotated[int, Field(ge=1)] | None = 6
    # Las tareas de estas categorías cuentan como pausa, no como trabajo.
    categorias_descanso: list[str] = Field(default_factory=lambda: ["comida", "descanso"])
    # Riesgo (Monte Carlo): la duración real es log-normal.
    # Desviación estándar del logaritmo de la duración; 0 la hace determinista.
    sigma_duracion: Annotated[float, Field(ge=0)] = 0.3
    # Falacia de planificación: mediana de real / estimada que se supone para una
    # categoría sin historial. 1 significa estimar sin sesgo.
    factor_sesgo_inicial: Annotated[float, Field(gt=0)] = 1.25
    # Registros de una categoría para confiar en su factor aprendido.
    min_registros_factor: Annotated[int, Field(ge=1)] = 3
    limite_tiempo_s: Annotated[float, Field(gt=0)] = 1.0
    num_trabajadores: Annotated[int, Field(ge=1)] | None = None  # None: según los núcleos
    # Búsqueda paralela determinista: con los mismos trabajadores sale siempre el
    # mismo plan (si no se corta por tiempo), a cambio de tardar más.
    reproducible: bool = False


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
    avisos: list[str] = Field(default_factory=list)  # el plan existe, pero hay que saberlo
    motivo: str | None = None
    # Valor del objetivo blando, en centésimas. Solo compara planes que incluyen
    # la misma prioridad.
    costo: int | None = None


def _plazo_a_franja(valor: Any, fecha: date, inicio_dia: time) -> Any:
    """Convierte un plazo ISO en franja. Un plazo ya vencido queda en 0."""
    if not isinstance(valor, str):
        return valor
    if "T" not in valor:
        raise ValueError(f"el plazo '{valor}' debe incluir fecha y hora (AAAA-MM-DDTHH:MM)")
    momento = datetime.fromisoformat(valor)
    if momento.tzinfo is not None:
        raise ValueError(f"el plazo '{valor}' no debe incluir zona horaria")
    return max(0, fecha_hora_a_franja(momento, fecha, inicio_dia))


def _hora_de_evento(valor: Any, inicio_dia: time, es_fin: bool) -> Any:
    """Convierte una hora "HH:MM" de un evento en franja."""
    if not isinstance(valor, str):
        return valor
    redondeo = "arriba" if es_fin else "abajo"
    return hora_a_franja(time.fromisoformat(valor), inicio_dia, redondeo)


class Dia(ModeloBase):
    """Entrada completa de un día.

    En JSON, los plazos se escriben como fecha y hora ISO, y las horas de los
    eventos como "HH:MM" o como número de franja.
    """

    fecha: date
    tareas: list[Tarea] = Field(default_factory=list)
    eventos: list[EventoFijo] = Field(default_factory=list)
    configuracion: Configuracion = Field(default_factory=Configuracion)

    @model_validator(mode="before")
    @classmethod
    def _convertir_horas(cls, datos: Any) -> Any:
        if not isinstance(datos, dict) or "fecha" not in datos:
            return datos
        fecha = datos["fecha"]
        if isinstance(fecha, str):
            fecha = date.fromisoformat(fecha)
        inicio = Configuracion.model_validate(datos.get("configuracion", {})).inicio_dia

        datos = dict(datos)
        datos["tareas"] = [
            {**t, "plazo": _plazo_a_franja(t.get("plazo"), fecha, inicio)}
            if isinstance(t, dict)
            else t
            for t in datos.get("tareas", [])
        ]
        datos["eventos"] = [
            {
                **e,
                **{
                    campo: _hora_de_evento(e[campo], inicio, es_fin=campo == "fin")
                    for campo in ("inicio", "fin")
                    if campo in e
                },
            }
            if isinstance(e, dict)
            else e
            for e in datos.get("eventos", [])
        ]
        return datos


def cargar_dia(ruta: str | Path) -> Dia:
    """Lee y valida un día desde un archivo JSON."""
    return Dia.model_validate_json(Path(ruta).read_text(encoding="utf-8"))
