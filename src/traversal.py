"""
traversal.py - Recorridos del grafo: BFS (menos escalas) y DFS iterativo.

Definición usada en todo el proyecto
------------------------------------
Escalas = número de aristas (vuelos) del camino - 1.
  - LIM -> CUZ (1 vuelo) ............ 0 escalas (vuelo directo).
  - LIM -> BOG -> MAD (2 vuelos) .... 1 escala.
El "nivel" de BFS es el número de vuelos: nivel 1 = directo, nivel 2 = una escala,
igual que en el informe (57 destinos directos y 802 a una escala desde Lima).
La columna "stops" de OpenFlights NO se usa para esto.

Algoritmos
----------
BFS (búsqueda en anchura)
  Visita los nodos por capas usando una cola FIFO: primero todos los que están a 1
  vuelo, luego los que están a 2, etc. Por eso la primera vez que llega a un nodo
  lo hace por el camino con MENOS aristas, es decir, con menos escalas.
  Tiempo O(V + E), espacio O(V).

DFS (búsqueda en profundidad) ITERATIVO
  Avanza por un camino lo más lejos posible antes de retroceder. Se implementa con
  una pila explícita (lista de Python) y no con recursión: el límite de recursión
  de Python es ~1000 llamadas y un DFS sobre 3 133 nodos podría superarlo.
  Sirve para saber qué aeropuertos son alcanzables, encontrar un camino cualquiera
  y detectar ciclos. Tiempo O(V + E), espacio O(V).
"""

from collections import deque


# --------------------------------------------------------------------------------------
# Utilidades compartidas
# --------------------------------------------------------------------------------------
def reconstruir_camino(padre, origen, destino):
    """
    Arma el camino origen -> destino siguiendo el diccionario padre (hijo -> padre)
    hacia atrás desde el destino. O(longitud del camino).

    Devuelve la lista de nodos [origen, ..., destino], o None si el destino no fue
    alcanzado (no está en padre). La usan BFS, DFS y también Dijkstra.
    """
    if destino != origen and destino not in padre:
        return None
    camino = [destino]
    while camino[-1] != origen:
        camino.append(padre[camino[-1]])
    camino.reverse()   # se construyó de destino a origen; se invierte
    return camino


def num_escalas(camino):
    """
    Escalas de un camino = vuelos - 1 = len(camino) - 2.
    Un camino de un solo nodo (origen = destino) no tiene vuelos; se devuelve 0.
    None (inalcanzable) devuelve None.
    """
    if camino is None:
        return None
    return max(0, len(camino) - 2)


# --------------------------------------------------------------------------------------
# BFS
# --------------------------------------------------------------------------------------
def bfs(grafo, origen, max_nivel=None):
    """
    BFS desde origen. Devuelve (nivel, padre):
      - nivel[u]  = número mínimo de vuelos para llegar de origen a u (origen = 0).
      - padre[u]  = nodo desde el cual se llegó a u por primera vez.
    Si max_nivel se indica, no se expande más allá de ese nivel (para el BFS de
    "2 niveles" de Lima del informe).

    Tiempo O(V + E): cada nodo entra a la cola una sola vez (se marca al encolarlo)
    y cada arista se mira una sola vez al sacar su nodo de origen. Espacio O(V).
    """
    if origen not in grafo:
        raise KeyError(f"El aeropuerto {origen} no está en el grafo")

    nivel = {origen: 0}
    padre = {}
    cola = deque([origen])          # deque: popleft es O(1) (list.pop(0) sería O(n))

    while cola:
        u = cola.popleft()
        # Si ya se llegó al nivel máximo, sus vecinos estarían en max_nivel + 1.
        if max_nivel is not None and nivel[u] >= max_nivel:
            continue
        for v, _peso in grafo.vecinos(u):
            # Se marca al ENCOLAR (no al sacar) para no encolar dos veces el mismo
            # nodo; así la primera vez que se ve v queda con su nivel mínimo.
            if v not in nivel:
                nivel[v] = nivel[u] + 1
                padre[v] = u
                cola.append(v)
    return nivel, padre


def bfs_camino(grafo, origen, destino):
    """
    Camino con MENOS ESCALAS de origen a destino, o None si no hay ruta.
    Corta el BFS apenas saca el destino de la cola (no necesita explorar el resto).
    Tiempo O(V + E) en el peor caso, espacio O(V).
    """
    if origen not in grafo or destino not in grafo:
        raise KeyError("Origen o destino no están en el grafo")
    if origen == destino:
        return [origen]

    visitado = {origen}
    padre = {}
    cola = deque([origen])
    while cola:
        u = cola.popleft()
        for v, _peso in grafo.vecinos(u):
            if v not in visitado:
                visitado.add(v)
                padre[v] = u
                if v == destino:
                    # La primera vez que se descubre el destino ya es por el camino
                    # más corto en número de vuelos: se puede terminar aquí.
                    return reconstruir_camino(padre, origen, destino)
                cola.append(v)
    return None


def contar_por_nivel(nivel):
    """
    Cuántos nodos hay en cada nivel: {0: 1, 1: 57, 2: 802, ...}. O(V).
    Para Lima: nivel 1 = destinos directos, nivel 2 = a una escala.
    """
    conteo = {}
    for n in nivel.values():
        conteo[n] = conteo.get(n, 0) + 1
    return dict(sorted(conteo.items()))


# --------------------------------------------------------------------------------------
# DFS iterativo
# --------------------------------------------------------------------------------------
def dfs(grafo, origen):
    """
    DFS iterativo con pila explícita. Devuelve (orden, padre):
      - orden: nodos en el orden en que se visitaron (preorden).
      - padre: árbol DFS (hijo -> padre), sirve para reconstruir un camino.

    En la pila se guardan pares (nodo, de_donde_vino). Un nodo se marca como
    visitado al SACARLO de la pila; si ya estaba visitado se descarta. Los vecinos
    se apilan en orden inverso para que se visiten en el mismo orden en que lo haría
    la versión recursiva (el primer vecino queda arriba de la pila).

    Tiempo O(V + E): cada arista se apila a lo sumo una vez. Espacio O(V + E) en el
    peor caso por las entradas repetidas en la pila (sigue siendo lineal).
    """
    if origen not in grafo:
        raise KeyError(f"El aeropuerto {origen} no está en el grafo")

    visitado = set()
    orden = []
    padre = {}
    pila = [(origen, None)]
    while pila:
        u, p = pila.pop()             # LIFO: se toma el último agregado
        if u in visitado:
            continue
        visitado.add(u)
        orden.append(u)
        if p is not None:
            padre[u] = p
        # reversed(...) para respetar el orden de los vecinos al sacarlos.
        for v, _peso in reversed(list(grafo.vecinos(u))):
            if v not in visitado:
                pila.append((v, u))
    return orden, padre


def alcanzables(grafo, origen):
    """Conjunto de aeropuertos a los que se puede llegar desde origen. O(V + E)."""
    orden, _ = dfs(grafo, origen)
    return set(orden)


def dfs_camino(grafo, origen, destino):
    """
    Un camino cualquiera de origen a destino encontrado por DFS (no necesariamente
    el de menos escalas ni el más corto), o None si no existe. Sirve para mostrar
    rutas alternativas y para comprobar alcanzabilidad. O(V + E).
    """
    if destino not in grafo:
        raise KeyError(f"El aeropuerto {destino} no está en el grafo")
    _, padre = dfs(grafo, origen)
    return reconstruir_camino(padre, origen, destino)


def detectar_ciclo(grafo):
    """
    Busca un ciclo dirigido con DFS iterativo y lo devuelve como lista
    [a, b, ..., a], o None si el grafo no tiene ciclos.

    Usa tres colores (técnica clásica de DFS):
      BLANCO = no visitado, GRIS = en el camino actual (en la pila de recursión),
      NEGRO  = terminado (ya se exploraron todos sus descendientes).
    Si desde un nodo GRIS se encuentra una arista hacia otro nodo GRIS, esa arista
    "vuelve hacia atrás" en el camino actual: hay un ciclo.

    Para simular la recursión sin recursión, en la pila se guarda (nodo, iterador de
    sus vecinos): así se puede retomar el nodo donde se quedó.
    Tiempo O(V + E), espacio O(V).
    """
    BLANCO, GRIS, NEGRO = 0, 1, 2
    color = {u: BLANCO for u in grafo.nodos()}
    padre = {}

    for inicio in grafo.nodos():
        if color[inicio] != BLANCO:
            continue
        color[inicio] = GRIS
        pila = [(inicio, iter(grafo.vecinos(inicio)))]
        while pila:
            u, it = pila[-1]
            avanzo = False
            for v, _peso in it:          # retoma el iterador donde quedó
                if color[v] == BLANCO:
                    color[v] = GRIS
                    padre[v] = u
                    pila.append((v, iter(grafo.vecinos(v))))
                    avanzo = True
                    break                # "llamada recursiva": se baja a v
                if color[v] == GRIS:
                    # Arista hacia atrás u -> v: se arma el ciclo v -> ... -> u -> v.
                    ciclo = [u]
                    while ciclo[-1] != v:
                        ciclo.append(padre[ciclo[-1]])
                    ciclo.reverse()
                    ciclo.append(v)
                    return ciclo
            if not avanzo:
                # Se agotaron los vecinos de u: termina ("retorno de la recursión").
                color[u] = NEGRO
                pila.pop()
    return None
