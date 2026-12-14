"""Mochila 0/1 con programación dinámica para elegir las tareas opcionales.

Capacidad = franjas libres que dejan los eventos y las obligatorias; peso =
duración; valor = prioridad.

mejor[i][c] = mayor valor con los primeros i objetos y capacidad c:
    mejor[i][c] = max(mejor[i-1][c], mejor[i-1][c - peso_i] + valor_i)
La selección se reconstruye recorriendo la tabla desde el final.

Es una línea base: solo cuenta franjas, así que no garantiza que las elegidas
quepan de forma contigua ni respeta ventanas, plazos, dependencias o el tope de
trabajo seguido.

Complejidad temporal y espacial: O(n·C), con n objetos y capacidad C. Es
pseudopolinomial: polinomial en el valor de C, no en sus dígitos.
"""

from planificador.estructuras.arbol_intervalos import ArbolIntervalos
from planificador.modelos import Configuracion, EventoFijo, Tarea
from planificador.validacion import analizar


def mochila(pesos: list[int], valores: list[int], capacidad: int) -> tuple[int, list[int]]:
    """Devuelve el mayor valor posible y los índices de los objetos elegidos."""
    if len(pesos) != len(valores):
        raise ValueError("pesos y valores deben tener el mismo largo")
    if capacidad < 0 or any(p < 0 for p in pesos):
        raise ValueError("la capacidad y los pesos no pueden ser negativos")

    mejor = [[0] * (capacidad + 1)]
    for peso, valor in zip(pesos, valores):
        anterior = mejor[-1]
        mejor.append(
            [
                max(anterior[c], anterior[c - peso] + valor) if c >= peso else anterior[c]
                for c in range(capacidad + 1)
            ]
        )

    elegidos: list[int] = []
    c = capacidad
    for i in range(len(pesos), 0, -1):
        if mejor[i][c] != mejor[i - 1][c]:  # el objeto i-1 está en la solución
            elegidos.append(i - 1)
            c -= pesos[i - 1]
    return mejor[-1][capacidad], elegidos[::-1]


def franjas_libres(eventos: list[EventoFijo], num_franjas: int) -> int:
    """Franjas del día que no ocupa ningún evento."""
    arbol = ArbolIntervalos((e.inicio, e.fin) for e in eventos)
    return sum(fin - inicio for inicio, fin in arbol.huecos_libres(0, num_franjas))


def seleccionar_opcionales(
    tareas: list[Tarea], eventos: list[EventoFijo], configuracion: Configuracion | None = None
) -> list[str]:
    """Ids de las opcionales que maximizan la prioridad total sin pasar la capacidad.

    Quedan fuera las que no tienen ningún inicio posible.
    """
    configuracion = configuracion or Configuracion()
    validacion = analizar(tareas, eventos, configuracion)
    if tareas and not validacion.dominios:  # ids, referencias o ciclos inválidos
        raise ValueError("; ".join(validacion.errores))

    obligatorias = validacion.obligatorias
    ocupan = sum(t.duracion for t in tareas if t.id in obligatorias)
    capacidad = max(0, franjas_libres(eventos, configuracion.num_franjas) - ocupan)
    opcionales = [t for t in tareas if t.id not in obligatorias and validacion.dominios[t.id]]
    _, elegidos = mochila(
        [t.duracion for t in opcionales], [t.prioridad for t in opcionales], capacidad
    )
    return [opcionales[i].id for i in elegidos]
