"""Solver principal: modelo CP-SAT indexado por franja.

Se optimiza en dos etapas: primero el mayor valor de prioridad que se puede
incluir y después, con ese valor fijo, el menor costo.
"""

import os
from collections.abc import Collection
from time import perf_counter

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
from planificador.tope import texto_tope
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
        self._agregar_rachas(eventos, configuracion)
        self.prioridades = {t.id: t.prioridad for t in tareas}
        self.valor = sum(t.prioridad * self.presente[t.id] for t in tareas)  # incluido
        self.cp.minimize(sum(self._objetivo))

    def fijar_valor(self, minimo: int, inicios: dict[str, int]) -> None:
        """Segunda etapa: exige `minimo` de prioridad incluida y vuelve al costo.

        `inicios` es la solución de la primera etapa y se da como sugerencia.
        """
        self.cp.add(self.valor >= minimo)
        self.cp.clear_hints()
        for i, literales in self.y.items():
            self.cp.add_hint(self.presente[i], i in inicios)
            if i in inicios:
                self.cp.add_hint(self.inicio[i], inicios[i])
                for t, v in literales.items():
                    self.cp.add_hint(v, t == inicios[i])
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

    def _agregar_rachas(
        self, eventos: list[EventoFijo], configuracion: Configuracion
    ) -> None:
        """Penalización escalonada y tope obligatorio del trabajo seguido."""
        niveles = [(m, c) for m, c in niveles_descanso(configuracion) if c > 0]
        maximo = configuracion.max_franjas_seguidas
        if not niveles and maximo is None:
            return
        ocupadas = {f for e in eventos for f in range(e.inicio, e.fin)}
        ocupadas |= {
            f
            for i, s in self.fijas.items()
            if not es_descanso(self._por_id[i], configuracion)
            for f in range(s, s + self._por_id[i].duracion)
        }
        libre = []  # trabajo de tareas por decidir: 0 o una expresión que vale 0 o 1
        for f in range(configuracion.num_franjas):
            cubren = [
                v
                for i, literales in self.y.items()
                if i not in self.fijas and not es_descanso(self._por_id[i], configuracion)
                for t, v in literales.items()
                if t <= f < t + self._por_id[i].duracion
            ]
            libre.append(sum(cubren) if cubren else 0)
        trabajo = [1 if f in ocupadas else libre[f] for f in range(configuracion.num_franjas)]
        activa = self._franjas_activas(trabajo, configuracion.franjas_descanso)
        self._penalizar_descanso(trabajo, activa, niveles)
        if maximo is not None:
            self._limitar_rachas(libre, activa, configuracion)

    def _penalizar_descanso(
        self, trabajo: list, activa: list, niveles: list[tuple[int, int]]
    ) -> None:
        """exceso_f = 1 si la franja f es de trabajo y no hubo descanso antes.

        Hay un exceso por cada nivel: "antes" son las `maximo` franjas previas.
        Es el mismo conteo que `objetivo.costo_descanso`.
        """
        for maximo, costo in niveles:
            for f in range(maximo, len(trabajo)):
                if isinstance(trabajo[f], int) and trabajo[f] == 0:
                    continue
                exceso = self.cp.new_bool_var(f"exceso_{maximo}_{f}")
                self.cp.add(exceso >= trabajo[f] + sum(activa[f - maximo : f]) - maximo)
                self._objetivo.append(costo * exceso)
                self._cota_blanda += costo

    def _limitar_rachas(self, libre: list, activa: list, configuracion: Configuracion) -> None:
        """Ninguna ventana de maximo + 1 franjas activas puede contener una tarea.

        Con la pausa de una franja, una franja activa que no es de clase es de una
        tarea, así que basta con limitar cada ventana que tenga alguna franja por
        decidir; es una restricción mucho más fuerte para el solver. Con pausas
        más largas puede ser un hueco corto entre clases, que no infringe nada, y
        hay que condicionar a que la franja tenga una tarea.
        """
        maximo = configuracion.max_franjas_seguidas
        for a in range(len(libre) - maximo):
            ventana = range(a, a + maximo + 1)
            por_decidir = [f for f in ventana if not isinstance(libre[f], int)]
            if not por_decidir:
                continue
            activas = sum(activa[f] for f in ventana)
            if configuracion.franjas_descanso == 1:
                self.cp.add(activas <= maximo)
            else:
                for f in por_decidir:
                    self.cp.add(activas + libre[f] <= maximo + 1)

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
    solver.parameters.interleave_search = configuracion.reproducible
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


def ejecutar_por_etapas(
    modelo: ModeloCPSAT, configuracion: Configuracion
) -> tuple[int, dict[str, int]]:
    """Maximiza la prioridad incluida y, sin perderla, minimiza el costo.

    El límite de tiempo es para las dos etapas juntas; a la segunda se le deja al
    menos un 10 %. Es "OPTIMAL" solo si se probaron las dos. Modifica el modelo,
    así que sirve para una sola resolución.
    """
    modelo.cp.maximize(modelo.valor)
    comienzo = perf_counter()
    estado, inicios = ejecutar(modelo, configuracion)
    if estado not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return estado, {}
    modelo.fijar_valor(sum(modelo.prioridades[i] for i in inicios), inicios)
    limite = configuracion.limite_tiempo_s
    restante = max(limite - (perf_counter() - comienzo), limite / 10)
    segundo, mejores = ejecutar(
        modelo, configuracion.model_copy(update={"limite_tiempo_s": restante})
    )
    if segundo not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return cp_model.FEASIBLE, inicios
    optimo = estado == segundo == cp_model.OPTIMAL
    return (cp_model.OPTIMAL if optimo else cp_model.FEASIBLE), mejores


def _el_tope_impide(
    tareas: list[Tarea], eventos: list[EventoFijo], configuracion: Configuracion
) -> bool:
    """Si un día sin solución la tendría al quitar el tope."""
    if configuracion.max_franjas_seguidas is None:
        return False
    sin_tope = configuracion.model_copy(update={"max_franjas_seguidas": None})
    validacion = analizar(tareas, eventos, sin_tope)
    if not validacion.es_valido:
        return False
    estado, _ = ejecutar(ModeloCPSAT(tareas, eventos, sin_tope, validacion), sin_tope)
    return estado in (cp_model.OPTIMAL, cp_model.FEASIBLE)


def _fuera_por_el_tope(
    tareas: list[Tarea],
    eventos: list[EventoFijo],
    configuracion: Configuracion,
    inicios: dict[str, int],
    pendientes: list[str],
) -> set[str]:
    """Pendientes que entrarían, sin el tope, en un plan de más prioridad que este."""
    sin_tope = configuracion.model_copy(update={"max_franjas_seguidas": None})
    modelo = ModeloCPSAT(tareas, eventos, sin_tope, analizar(tareas, eventos, sin_tope))
    modelo.cp.add(modelo.valor > sum(modelo.prioridades[i] for i in inicios))
    faltan = set(pendientes)
    while faltan:
        modelo.cp.maximize(sum(modelo.presente[i] for i in faltan))
        _, libres = ejecutar(modelo, sin_tope)
        nuevas = faltan & libres.keys()
        if not nuevas:
            break
        faltan -= nuevas
    return set(pendientes) - faltan


def resolver_cpsat(
    tareas: list[Tarea],
    eventos: list[EventoFijo],
    configuracion: Configuracion | None = None,
) -> Plan:
    """Arma el plan que más prioridad incluye y, entre esos, el de menor costo.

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
        motivo = flujo.explicacion(tareas, configuracion)
        if configuracion.max_franjas_seguidas is not None:
            sin_tope = configuracion.model_copy(update={"max_franjas_seguidas": None})
            if comprobar_factibilidad(tareas, eventos, sin_tope).factible:
                motivo += f" Cuenta el tope de {texto_tope(configuracion)}."
        return Plan(estado="INFEASIBLE", motivo=motivo)

    modelo = ModeloCPSAT(tareas, eventos, configuracion, validacion)
    estado, inicios = ejecutar_por_etapas(modelo, configuracion)

    if estado == cp_model.INFEASIBLE:
        motivo = "Las tareas obligatorias no caben juntas respetando las restricciones"
        if _el_tope_impide(tareas, eventos, configuracion):
            motivo = f"Las tareas obligatorias no caben sin pasar el tope de {texto_tope(configuracion)}"
        return Plan(estado="INFEASIBLE", motivo=motivo)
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
        explicar=lambda pendientes: _fuera_por_el_tope(
            tareas, eventos, configuracion, inicios, pendientes
        ),
    )
