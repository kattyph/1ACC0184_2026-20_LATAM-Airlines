"""
shortest_path.py - Caminos de menor distancia: Dijkstra y Floyd-Warshall.

Algoritmos
----------
Dijkstra (algoritmo voraz)
  Calcula la menor distancia en km desde un origen a todos los demás aeropuertos.
  En cada paso toma el nodo no definitivo con menor distancia acumulada (decisión
  voraz) y "relaja" sus aristas: si pasando por él se llega más barato a un vecino,
  actualiza la distancia del vecino. Es correcto porque los pesos (km) no son
  negativos: una vez que un nodo sale con la menor distancia, ningún camino
  posterior puede mejorarla.
  Con cola de prioridad (heapq, montículo binario):
      Tiempo O((V + E) log V), espacio O(V + E).

Floyd-Warshall (programación dinámica)
  Calcula la menor distancia entre TODOS los pares de un grafo. dist[i][j] se
  mejora permitiendo, uno por uno, que cada nodo k sea intermedio:
      dist[i][j] = min(dist[i][j], dist[i][k] + dist[k][j])
  Tiempo O(V³), espacio O(V²). Por eso se usa solo en subgrafos (Sudamérica, 306
  nodos), tal como indica el informe; en el grafo completo serían ~3·10¹⁰ pasos.

matriz_caminos_minimos
  Para el itinerario multicidad (Held-Karp, tsp.py) se necesita la distancia
  mínima REAL por la red entre cada par de aeropuertos elegidos, no la distancia
  en línea recta. Se corre Dijkstra desde cada uno de los k aeropuertos:
      Tiempo O(k · (V + E) log V), espacio O(k² + V).
"""

import heapq
from math import inf
from typing import NamedTuple

from src.traversal import reconstruir_camino


# --------------------------------------------------------------------------------------
# Dijkstra
# --------------------------------------------------------------------------------------
def dijkstra(grafo, origen, destino=None, contador=None):
    """
    Dijkstra desde origen. Devuelve (dist, padre):
      - dist[u]  = menor distancia en km de origen a u (solo nodos alcanzados).
      - padre[u] = nodo anterior a u en ese camino mínimo.
    Si se indica destino, se detiene apenas ese nodo se vuelve definitivo (las
    distancias de los demás nodos pueden quedar incompletas en ese caso).
    contador (opcional): diccionario donde se suman "nodos" (nodos que se vuelven
    definitivos) y "relajaciones" (aristas revisadas). Sirve para medir el trabajo
    en el benchmark y en divide y vencerás; no cambia el resultado.

    "grafo" puede ser cualquier objeto con "in" y vecinos(u) -> pares (v, peso).

    Detalle de implementación ("borrado perezoso"):
      heapq no permite disminuir la prioridad de un elemento. En lugar de eso, cada
      vez que mejora la distancia de v se inserta una nueva entrada (dist, v). Al
      sacar una entrada cuya distancia ya no coincide con dist[v] se descarta
      porque es vieja. Esto mantiene la complejidad O((V + E) log V).
    """
    if origen not in grafo:
        raise KeyError(f"El aeropuerto {origen} no está en el grafo")

    dist = {origen: 0.0}
    padre = {}
    definitivo = set()
    heap = [(0.0, origen)]          # (distancia acumulada, nodo)

    while heap:
        d, u = heapq.heappop(heap)  # nodo con menor distancia: O(log V)
        if u in definitivo:
            continue                # entrada vieja (ya se procesó con menor distancia)
        definitivo.add(u)
        if contador is not None:
            contador["nodos"] = contador.get("nodos", 0) + 1
        if u == destino:
            break                   # el destino ya tiene su distancia mínima
        for v, peso in grafo.vecinos(u):
            if contador is not None:
                contador["relajaciones"] = contador.get("relajaciones", 0) + 1
            nueva = d + peso
            # Relajación: si pasar por u mejora el mejor valor conocido para v.
            if nueva < dist.get(v, inf):
                dist[v] = nueva
                padre[v] = u
                heapq.heappush(heap, (nueva, v))
    return dist, padre


def dijkstra_camino(grafo, origen, destino):
    """
    Camino de MENOR DISTANCIA de origen a destino.
    Devuelve (distancia_km, camino), o (inf, None) si el destino es inalcanzable.
    Si origen == destino devuelve (0.0, [origen]).
    """
    if destino not in grafo:
        raise KeyError(f"El aeropuerto {destino} no está en el grafo")
    dist, padre = dijkstra(grafo, origen, destino)
    if destino not in dist:
        return inf, None
    return dist[destino], reconstruir_camino(padre, origen, destino)


def distancia_camino(grafo, camino):
    """
    Suma de los pesos de las aristas de un camino [a, b, c, ...]. O(longitud).
    Lanza ValueError si alguna arista no existe (sirve para validar caminos).
    """
    total = 0.0
    for u, v in zip(camino, camino[1:]):
        p = grafo.peso(u, v)
        if p is None:
            raise ValueError(f"La arista {u}->{v} no existe")
        total += p
    return total


# --------------------------------------------------------------------------------------
# Floyd-Warshall
# --------------------------------------------------------------------------------------
class ResultadoFloyd(NamedTuple):
    """Matrices de Floyd-Warshall y el índice de cada nodo en ellas."""
    nodos: list        # nodos[i] = IATA de la fila/columna i
    indice: dict       # IATA -> i
    dist: list         # dist[i][j] = menor distancia de nodos[i] a nodos[j] (inf si no hay)
    siguiente: list    # siguiente[i][j] = índice del 2.º nodo del camino i -> j (None si no hay)


def floyd_warshall(grafo):
    """
    Distancias mínimas entre todos los pares del grafo dado (usar con subgrafos).
    Tiempo O(V³), espacio O(V²).

    Pasos:
      1. Inicializa dist con 0 en la diagonal, el peso en las aristas directas e inf
         en el resto. siguiente[i][j] = j cuando hay arista directa.
      2. Para cada k (nodo intermedio permitido), para cada par (i, j): si ir de i a
         k y de k a j es más corto que lo conocido, actualiza dist y siguiente.
         Al terminar el paso k, dist[i][j] es el mínimo usando solo intermedios
         entre los primeros k+1 nodos (esa es la subestructura de la DP).
    """
    nodos = grafo.nodos()
    indice = {u: i for i, u in enumerate(nodos)}
    n = len(nodos)

    dist = [[inf] * n for _ in range(n)]
    siguiente = [[None] * n for _ in range(n)]
    for i in range(n):
        dist[i][i] = 0.0
        siguiente[i][i] = i
    for u, v, p in grafo.aristas():
        i, j = indice[u], indice[v]
        dist[i][j] = p
        siguiente[i][j] = j

    for k in range(n):
        fila_k = dist[k]                # se guarda la fila k en una variable local:
        for i in range(n):              # evita indexar dist[k] en el bucle interno
            d_ik = dist[i][k]
            if d_ik == inf:
                continue                # si i no llega a k, k no puede mejorar nada de i
            fila_i = dist[i]
            sig_i = siguiente[i]
            sig_ik = sig_i[k]
            for j in range(n):
                nueva = d_ik + fila_k[j]
                if nueva < fila_i[j]:
                    fila_i[j] = nueva
                    # El camino i -> j ahora empieza igual que el camino i -> k.
                    sig_i[j] = sig_ik
    return ResultadoFloyd(nodos, indice, dist, siguiente)


def camino_floyd(resultado, origen, destino):
    """
    Reconstruye el camino origen -> destino con la matriz siguiente. O(longitud).
    Devuelve None si no hay camino.
    """
    i, j = resultado.indice[origen], resultado.indice[destino]
    if resultado.siguiente[i][j] is None:
        return None
    camino = [origen]
    while i != j:
        i = resultado.siguiente[i][j]
        camino.append(resultado.nodos[i])
    return camino


# --------------------------------------------------------------------------------------
# Matriz de caminos mínimos para el itinerario multicidad (Held-Karp, tsp.py)
# --------------------------------------------------------------------------------------
class MatrizCaminos(NamedTuple):
    aeropuertos: list   # aeropuertos[i] = IATA de la fila/columna i
    dist: list          # dist[i][j] = menor distancia por la red (inf si no hay ruta)
    caminos: dict       # (i, j) -> lista de IATA del camino mínimo (None si no hay)


def matriz_caminos_minimos(grafo, aeropuertos):
    """
    Corre Dijkstra desde cada aeropuerto de la lista y arma la matriz k x k de
    distancias mínimas por la red, junto con el camino real de cada par (para
    dibujarlo en el mapa con sus escalas).

    Como el grafo es dirigido, la matriz NO es necesariamente simétrica:
    dist[i][j] puede ser distinto de dist[j][i].

    Tiempo O(k · (V + E) log V), espacio O(k² + V) (más los caminos guardados).
    """
    aeropuertos = list(aeropuertos)
    if len(set(aeropuertos)) != len(aeropuertos):
        raise ValueError("Hay aeropuertos repetidos en la lista")
    k = len(aeropuertos)
    dist = [[inf] * k for _ in range(k)]
    caminos = {}
    for i, origen in enumerate(aeropuertos):
        # Un solo Dijkstra completo por origen sirve para todos sus destinos.
        d, padre = dijkstra(grafo, origen)
        for j, destino in enumerate(aeropuertos):
            if destino in d:
                dist[i][j] = d[destino]
                caminos[(i, j)] = reconstruir_camino(padre, origen, destino)
            else:
                caminos[(i, j)] = None
    return MatrizCaminos(aeropuertos, dist, caminos)
