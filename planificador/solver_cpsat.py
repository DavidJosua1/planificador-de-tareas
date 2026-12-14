"""Solver principal: modelo CP-SAT indexado por franja."""

import os
from collections.abc import Collection

from ortools.sat.python import cp_model

from planificador.algoritmos_curso.flujo_maximo import comprobar_factibilidad
from planificador.energia import curva_energia
from planificador.modelos import Configuracion, EventoFijo, Plan, Tarea
from planificador.objetivo import (
    construir_plan,
    costo_inicio,
    costo_omision,
    costo_par_pesado,
    es_descanso,
    niveles_descanso,
)
from planificador.solver_edf import resolver_edf
from planificador.validacion import ResultadoValidacion, analizar


class ModeloCPSAT:
    """Variables, restricciones y objetivo de un día.

    Las tareas `fijas` (id -> inicio) son hechos, no decisiones: ya empezaron.
    Están siempre presentes y no se les exige nada, aunque un retraso las haga
    chocar con un evento o pasar su plazo. Quien las pasa debe haber quitado de
    los dominios de las demás las franjas que ocupan.
    """

    def __init__(
        self,
        tareas: list[Tarea],
        eventos: list[EventoFijo],
        configuracion: Configuracion,
        validacion: ResultadoValidacion,
        fijas: dict[str, int] | None = None,
    ) -> None:
        self.cp = cp_model.CpModel()
        self.fijas = fijas or {}
        self._cota_blanda = 0  # máximo del costo normal de cualquier solución
        self.presente: dict[str, cp_model.IntVar] = {}  # o_i
        self.inicio: dict[str, cp_model.IntVar] = {}  # s_i
        self.y: dict[str, dict[int, cp_model.IntVar]] = {}  # y[i][t]
        self._por_id = {t.id: t for t in tareas}
        self._objetivo: list = []

        intervalos = [
            self.cp.new_fixed_size_interval_var(e.inicio, e.fin - e.inicio, f"evento_{e.id}")
            for e in eventos
        ]
        curva = curva_energia(configuracion)
        for tarea in tareas:
            intervalos += self._agregar_tarea(tarea, curva, configuracion, validacion)
        self.cp.add_no_overlap(intervalos)

        self._agregar_dependencias(tareas)
        self._agregar_capacidad_por_franja(configuracion.num_franjas)
        self._agregar_fatiga(configuracion)
        self._agregar_descanso(eventos, configuracion)
        self.cp.minimize(sum(self._objetivo))

    def _agregar_tarea(
        self,
        tarea: Tarea,
        curva: list[float],
        configuracion: Configuracion,
        validacion: ResultadoValidacion,
    ) -> list[cp_model.IntervalVar]:
        i, d = tarea.id, tarea.duracion
        presente = self.cp.new_bool_var(f"presente_{i}")
        self.presente[i] = presente
        omision = costo_omision(tarea, configuracion)
        self._objetivo.append(omision * (1 - presente))
        if i in validacion.obligatorias or i in self.fijas:
            self.cp.add(presente == 1)

        dominio = [self.fijas[i]] if i in self.fijas else validacion.dominios[i]
        if not dominio:
            self.cp.add(presente == 0)
            return []

        inicio = self.cp.new_int_var_from_domain(
            cp_model.Domain.from_values(dominio), f"inicio_{i}"
        )
        self.inicio[i] = inicio
        self.y[i] = {t: self.cp.new_bool_var(f"y_{i}_{t}") for t in dominio}
        # Exactamente un inicio si la tarea está presente, ninguno si no.
        self.cp.add(sum(self.y[i].values()) == presente)
        self.cp.add(inicio == sum(t * v for t, v in self.y[i].items())).only_enforce_if(presente)
        costos = {t: costo_inicio(tarea, t, curva, configuracion) for t in dominio}
        self._objetivo += [costos[t] * v for t, v in self.y[i].items()]
        self._cota_blanda += max(omision, *costos.values())
        if i in self.fijas:
            return []
        if tarea.plazo_duro and tarea.plazo is not None:
            self.cp.add(inicio + d <= tarea.plazo).only_enforce_if(presente)
        return [
            self.cp.new_optional_fixed_size_interval_var(inicio, d, presente, f"intervalo_{i}")
        ]

    def _agregar_dependencias(self, tareas: list[Tarea]) -> None:
        for tarea in tareas:
            j = tarea.id
            if j in self.fijas:
                continue
            for d in dict.fromkeys(tarea.depende_de):
                self.cp.add_implication(self.presente[j], self.presente[d])
                if j in self.inicio and d in self.inicio:
                    self.cp.add(
                        self.inicio[j] >= self.inicio[d] + self._por_id[d].duracion
                    ).only_enforce_if(self.presente[j])

    def _agregar_capacidad_por_franja(self, num_franjas: int) -> None:
        """Restricción redundante: cada franja tiene a lo más una tarea.

        No cambia las soluciones, pero mejora mucho la cota de la relajación
        lineal y con ella el tiempo para probar el óptimo.
        """
        for franja in range(num_franjas):
            cubren = [
                v
                for i, literales in self.y.items()
                if i not in self.fijas
                for t, v in literales.items()
                if t <= franja < t + self._por_id[i].duracion
            ]
            if len(cubren) > 1:
                self.cp.add_at_most_one(cubren)

    def _agregar_fatiga(self, configuracion: Configuracion) -> None:
        """z_f = 1 si en la frontera f termina una tarea pesada y empieza otra."""
        costo = costo_par_pesado(configuracion)
        pesadas = [i for i in self.y if self._por_id[i].energia == "alta"]
        if costo == 0 or len(pesadas) < 2:
            return
        for f in range(1, configuracion.num_franjas):
            terminan = [
                self.y[i][f - self._por_id[i].duracion]
                for i in pesadas
                if f - self._por_id[i].duracion in self.y[i]
            ]
            empiezan = [self.y[i][f] for i in pesadas if f in self.y[i]]
            if terminan and empiezan:
                z = self.cp.new_bool_var(f"seguidas_{f}")
                self.cp.add(z >= sum(terminan) + sum(empiezan) - 1)
                self._objetivo.append(costo * z)
                self._cota_blanda += costo

    def _agregar_descanso(
        self, eventos: list[EventoFijo], configuracion: Configuracion
    ) -> None:
        """exceso_f = 1 si la franja f es de trabajo y no hubo descanso antes.

        Hay un exceso por cada nivel: "antes" son las `maximo` franjas previas.
        Es el mismo conteo que `objetivo.costo_descanso`.
        """
        niveles = [(m, c) for m, c in niveles_descanso(configuracion) if c > 0]
        if not niveles:
            return
        num_franjas = configuracion.num_franjas
        ocupadas = {f for e in eventos for f in range(e.inicio, e.fin)}
        ocupadas |= {
            f
            for i, s in self.fijas.items()
            if not es_descanso(self._por_id[i], configuracion)
            for f in range(s, s + self._por_id[i].duracion)
        }
        trabajo = []  # 1, 0 o una expresión que vale 0 o 1
        for f in range(num_franjas):
            cubren = [
                v
                for i, literales in self.y.items()
                if i not in self.fijas and not es_descanso(self._por_id[i], configuracion)
                for t, v in literales.items()
                if t <= f < t + self._por_id[i].duracion
            ]
            trabajo.append(1 if f in ocupadas else sum(cubren))

        activa = self._franjas_activas(trabajo, configuracion.franjas_descanso)
        for maximo, costo in niveles:
            for f in range(maximo, num_franjas):
                if isinstance(trabajo[f], int) and trabajo[f] == 0:
                    continue
                exceso = self.cp.new_bool_var(f"exceso_{maximo}_{f}")
                self.cp.add(exceso >= trabajo[f] + sum(activa[f - maximo : f]) - maximo)
                self._objetivo.append(costo * exceso)
                self._cota_blanda += costo

    def priorizar_estabilidad(
        self, previos: dict[str, int], obligatorias: Collection[str] = ()
    ) -> None:
        """Cambia el objetivo para replanificar respecto a los inicios `previos`.

        El orden es estricto: primero no perder `obligatorias`, luego no perder
        las demás, luego mover las menos posibles y al final el costo normal.
        Cada nivel pesa más que todo lo que pueden sumar los siguientes. Aquí las
        obligatorias no son restricción dura: si no caben, el plan sale sin ellas.
        También sugiere el plan anterior al solver.
        """
        mover = self._cota_blanda + 1
        omitir = mover * (len(self.presente) + 1)
        opcionales = sum(
            self._por_id[i].prioridad for i in self.presente if i not in obligatorias
        )
        exigir = omitir * (opcionales + 1)
        for i, presente in self.presente.items():
            if i in self.fijas:
                continue
            peso = exigir if i in obligatorias else omitir
            self._objetivo.append(peso * self._por_id[i].prioridad * (1 - presente))
            if i not in previos:
                continue
            anterior = previos[i]
            literales = self.y.get(i, {})
            self._objetivo.append(mover * (presente - literales.get(anterior, 0)))
            if anterior in literales:
                self.cp.add_hint(presente, 1)
                self.cp.add_hint(self.inicio[i], anterior)
                for t, v in literales.items():
                    self.cp.add_hint(v, t == anterior)
        self.cp.minimize(sum(self._objetivo))

    def _franjas_activas(self, trabajo: list, minimo_descanso: int) -> list:
        """Franjas que forman parte de una racha: trabajo o huecos demasiado cortos."""
        if minimo_descanso == 1:
            return trabajo
        num_franjas = len(trabajo)
        # pausa[j] = 1 solo si [j, j + minimo_descanso) está libre; fuera del día lo está.
        pausa = {}
        for j in range(1 - minimo_descanso, num_franjas):
            pausa[j] = self.cp.new_bool_var(f"pausa_{j}")
            for f in range(max(0, j), min(num_franjas, j + minimo_descanso)):
                self.cp.add(pausa[j] + trabajo[f] <= 1)
        activa = []
        for f in range(num_franjas):
            a = self.cp.new_bool_var(f"activa_{f}")
            self.cp.add(a + sum(pausa[j] for j in range(f - minimo_descanso + 1, f + 1)) >= 1)
            activa.append(a)
        return activa


def ejecutar(modelo: ModeloCPSAT, configuracion: Configuracion) -> tuple[int, dict[str, int]]:
    """Resuelve el modelo. Devuelve el estado de CP-SAT y los inicios elegidos."""
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = configuracion.limite_tiempo_s
    solver.parameters.num_workers = configuracion.num_trabajadores or os.cpu_count() or 1
    estado = solver.solve(modelo.cp)
    if estado == cp_model.MODEL_INVALID:
        raise RuntimeError(f"Modelo CP-SAT inválido: {modelo.cp.validate()}")
    if estado not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return estado, {}
    return estado, {
        i: solver.value(modelo.inicio[i])
        for i in modelo.inicio
        if solver.boolean_value(modelo.presente[i])
    }


def resolver_cpsat(
    tareas: list[Tarea],
    eventos: list[EventoFijo],
    configuracion: Configuracion | None = None,
) -> Plan:
    """Arma el plan de menor costo.

    El estado es "OPTIMAL" si se probó el óptimo y "FEASIBLE" si se cortó por
    tiempo. Sin solución posible devuelve un plan vacío con el motivo. Si no
    encuentra ninguna solución a tiempo, usa el respaldo EDF.
    """
    configuracion = configuracion or Configuracion()
    validacion = analizar(tareas, eventos, configuracion)
    if not validacion.es_valido:
        return Plan(estado="INFEASIBLE", motivo="; ".join(validacion.errores))
    # Chequeo rápido: si el flujo no alcanza, se explica sin construir el modelo.
    flujo = comprobar_factibilidad(tareas, eventos, configuracion, validacion)
    if not flujo.factible:
        return Plan(estado="INFEASIBLE", motivo=flujo.explicacion(tareas, configuracion))

    modelo = ModeloCPSAT(tareas, eventos, configuracion, validacion)
    estado, inicios = ejecutar(modelo, configuracion)

    if estado == cp_model.INFEASIBLE:
        return Plan(
            estado="INFEASIBLE",
            motivo="Las tareas obligatorias no caben juntas respetando las restricciones",
        )
    if estado == cp_model.UNKNOWN:
        respaldo = resolver_edf(tareas, eventos, configuracion)
        if respaldo.estado != "FEASIBLE":
            return Plan(estado="UNKNOWN", motivo="No se encontró un plan dentro del tiempo límite")
        respaldo.motivo = "CP-SAT no halló solución a tiempo: plan de respaldo EDF"
        return respaldo
    return construir_plan(
        tareas,
        eventos,
        inicios,
        validacion.sin_hueco,
        configuracion,
        estado="OPTIMAL" if estado == cp_model.OPTIMAL else "FEASIBLE",
    )
