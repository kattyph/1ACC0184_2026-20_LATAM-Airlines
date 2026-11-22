"""
utilidades.py - Ayudas para las pruebas: grafos pequeños y fuerza bruta de caminos.

fuerza_bruta_caminos enumera TODOS los caminos simples posibles entre dos nodos
probando cada permutación de cada subconjunto de nodos intermedios. Es la forma
más ingenua posible (no usa ninguna idea de BFS ni de Dijkstra), por eso sirve de
referencia independiente para validar los algoritmos en grafos pequeños.

Complejidad de la fuerza bruta: hay Σ_{r=0}^{n-2} (n-2)!/(n-2-r)! permutaciones,
es decir O((n-2)! · e) caminos candidatos, y validar cada uno cuesta O(n).
Con n ≤ 7 son a lo sumo ~330 caminos, instantáneo.
"""

import random
from itertools import permutations
from math import inf

from src.graph import Grafo


def grafo_desde_aristas(aristas, nodos=()):
    """Crea un Grafo a partir de una lista [(u, v, peso), ...] y nodos sueltos extra."""
    g = Grafo()
    for u in nodos:
        g.agregar_nodo(u)
    for u, v, p in aristas:
        g.agregar_arista(u, v, p)
    return g


def fuerza_bruta_caminos(grafo, origen, destino):
    """
    Devuelve (min_aristas, min_distancia) entre origen y destino probando todos los
    caminos simples. (None, inf) si no hay ninguno. Si origen == destino: (0, 0.0).
    """
    if origen == destino:
        return 0, 0.0
    intermedios = [u for u in grafo.nodos() if u not in (origen, destino)]
    mejor_aristas, mejor_dist = None, inf
    for r in range(len(intermedios) + 1):
        for perm in permutations(intermedios, r):
            camino = [origen, *perm, destino]
            # El camino es válido solo si TODAS sus aristas existen en el grafo.
            if all(grafo.tiene_arista(a, b) for a, b in zip(camino, camino[1:])):
                d = sum(grafo.peso(a, b) for a, b in zip(camino, camino[1:]))
                aristas = len(camino) - 1
                if mejor_aristas is None or aristas < mejor_aristas:
                    mejor_aristas = aristas
                mejor_dist = min(mejor_dist, d)
    return mejor_aristas, mejor_dist


def grafo_aleatorio(n, prob, semilla):
    """Grafo dirigido aleatorio de n nodos "N0".."N{n-1}" con pesos enteros 1..100."""
    rnd = random.Random(semilla)       # semilla fija: las pruebas son reproducibles
    nodos = [f"N{i}" for i in range(n)]
    aristas = [(u, v, rnd.randint(1, 100)) for u in nodos for v in nodos
               if u != v and rnd.random() < prob]
    return grafo_desde_aristas(aristas, nodos)
