"""Ruta crítica con Bellman-Ford.

El camino más largo se obtiene negando los pesos y buscando el más corto. Un
origen ficticio llega a toda tarea con peso 0 y cada arco d -> j pesa
-duración(d). La distancia a una tarea es menos su inicio más temprano.

Bellman-Ford admite pesos negativos. Aquí no puede haber ciclos negativos salvo
que las dependencias sean circulares, y en ese caso los detecta.

Complejidad temporal: O(V·E), con V tareas y E dependencias. La versión por orden
topológico de `validacion.calcular_ruta_critica` es O(V + E) porque aprovecha que
el grafo es acíclico.
"""

from planificador.modelos import Tarea
from planificador.validacion import ErrorDependencias, RutaCritica


def ruta_critica_bellman_ford(tareas: list[Tarea]) -> RutaCritica:
    """Mismo resultado que `calcular_ruta_critica`, con relajación de arcos."""
    por_id = {t.id: t for t in tareas}
    arcos = []
    for t in tareas:
        for d in dict.fromkeys(t.depende_de):
            if d not in por_id:
                raise ErrorDependencias(f"'{t.id}' depende de '{d}', que no existe")
            arcos.append((d, t.id, -por_id[d].duracion))

    distancia = {i: 0 for i in por_id}  # ya relajados los arcos del origen ficticio
    previa: dict[str, str | None] = {i: None for i in por_id}
    # V pasadas bastan (hay V + 1 nodos); si la última aún mejora, hay un ciclo.
    for _ in range(len(por_id) + 1):
        hubo_cambios = False
        for u, v, peso in arcos:
            if distancia[u] + peso < distancia[v]:
                distancia[v] = distancia[u] + peso
                previa[v] = u
                hubo_cambios = True
        if not hubo_cambios:
            break
    else:
        raise ErrorDependencias("Hay dependencias circulares")

    inicio = {i: -d for i, d in distancia.items()}
    if not inicio:
        return RutaCritica({}, [], 0)
    ultima = max(inicio, key=lambda i: inicio[i] + por_id[i].duracion)
    camino: list[str] = []
    actual: str | None = ultima
    while actual is not None:
        camino.append(actual)
        actual = previa[actual]
    return RutaCritica(inicio, camino[::-1], inicio[ultima] + por_id[ultima].duracion)
