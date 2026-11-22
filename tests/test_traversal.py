"""
test_traversal.py - Pruebas de BFS y DFS iterativo.

- Casos pequeños hechos a mano (resultado conocido).
- BFS validado contra fuerza bruta (menor número de aristas) en grafos aleatorios.
- Casos límite: origen = destino, inalcanzable, grafo desconectado, ciclos.
- Grafo real: BFS desde LIM reproduce 57 directos y 802 a una escala.
Complejidad: la fuerza bruta es O((n-2)! · n) con n = 6; el resto O(V + E).
"""

import sys

import pytest

from src.traversal import (alcanzables, bfs, bfs_camino, contar_por_nivel, detectar_ciclo,
                           dfs, dfs_camino, num_escalas)
from utilidades import fuerza_bruta_caminos, grafo_aleatorio, grafo_desde_aristas


@pytest.fixture
def g():
    """
    A -> B -> D -> E      Camino de menos escalas A->E: A, C, E (2 vuelos, 1 escala).
    A -> C -> E           F y G forman otra componente (desconectada de A).
    F -> G
    """
    return grafo_desde_aristas([("A", "B", 1), ("B", "D", 1), ("D", "E", 1),
                                ("A", "C", 9), ("C", "E", 9), ("F", "G", 1)])


# ------------------------------- BFS ----------------------------------------------
def test_bfs_niveles(g):
    nivel, _ = bfs(g, "A")
    assert nivel == {"A": 0, "B": 1, "C": 1, "D": 2, "E": 2}
    assert contar_por_nivel(nivel) == {0: 1, 1: 2, 2: 2}


def test_bfs_max_nivel(g):
    nivel, _ = bfs(g, "A", max_nivel=1)
    assert set(nivel) == {"A", "B", "C"}


def test_bfs_camino_menos_escalas_ignora_pesos(g):
    # BFS cuenta vuelos, no km: A-C-E pesa 18 pero tiene menos vuelos que A-B-D-E (3 km).
    camino = bfs_camino(g, "A", "E")
    assert camino == ["A", "C", "E"]
    assert num_escalas(camino) == 1


def test_escalas_definicion():
    assert num_escalas(["LIM", "CUZ"]) == 0            # directo
    assert num_escalas(["LIM", "BOG", "MAD"]) == 1     # una escala
    assert num_escalas(["LIM"]) == 0                   # origen = destino
    assert num_escalas(None) is None                   # inalcanzable


def test_bfs_origen_igual_destino(g):
    assert bfs_camino(g, "A", "A") == ["A"]


def test_bfs_inalcanzable_y_desconectado(g):
    assert bfs_camino(g, "A", "F") is None
    assert bfs_camino(g, "E", "A") is None             # dirigido: no hay vuelta
    assert "F" not in bfs(g, "A")[0]


def test_bfs_nodo_inexistente(g):
    with pytest.raises(KeyError):
        bfs_camino(g, "A", "ZZZ")


def test_bfs_con_ciclo_termina():
    g = grafo_desde_aristas([("A", "B", 1), ("B", "C", 1), ("C", "A", 1), ("C", "D", 1)])
    assert bfs_camino(g, "A", "D") == ["A", "B", "C", "D"]


@pytest.mark.parametrize("semilla", range(15))
def test_bfs_contra_fuerza_bruta(semilla):
    g = grafo_aleatorio(6, 0.35, semilla)
    for o in g.nodos():
        nivel, _ = bfs(g, o)
        for d in g.nodos():
            min_aristas, _ = fuerza_bruta_caminos(g, o, d)
            camino = bfs_camino(g, o, d)
            if min_aristas is None:
                assert camino is None and d not in nivel
            else:
                assert len(camino) - 1 == min_aristas == nivel[d]


# ------------------------------- DFS ----------------------------------------------
def test_dfs_orden_y_alcanzables(g):
    orden, _ = dfs(g, "A")
    # Mismo orden que el DFS recursivo: A, luego B (primer vecino) hasta el fondo.
    assert orden == ["A", "B", "D", "E", "C"]
    assert alcanzables(g, "A") == {"A", "B", "C", "D", "E"}
    assert alcanzables(g, "F") == {"F", "G"}


def test_dfs_camino_valido(g):
    camino = dfs_camino(g, "A", "E")
    assert camino[0] == "A" and camino[-1] == "E"
    assert all(g.tiene_arista(u, v) for u, v in zip(camino, camino[1:]))
    assert dfs_camino(g, "A", "A") == ["A"]
    assert dfs_camino(g, "A", "G") is None


def test_dfs_no_usa_recursion():
    # Una cadena de 5 000 nodos superaría el límite de recursión (~1000) si el DFS
    # fuera recursivo. El iterativo la recorre sin problema.
    n = 5000
    assert n > sys.getrecursionlimit()
    g = grafo_desde_aristas([(i, i + 1, 1) for i in range(n - 1)])
    orden, _ = dfs(g, 0)
    assert len(orden) == n
    assert dfs_camino(g, 0, n - 1)[-1] == n - 1


@pytest.mark.parametrize("semilla", range(15))
def test_alcanzables_contra_fuerza_bruta(semilla):
    g = grafo_aleatorio(6, 0.3, semilla)
    for o in g.nodos():
        esperado = {d for d in g.nodos() if fuerza_bruta_caminos(g, o, d)[0] is not None}
        assert alcanzables(g, o) == esperado


def test_detectar_ciclo():
    sin_ciclo = grafo_desde_aristas([("A", "B", 1), ("B", "C", 1), ("A", "C", 1)])
    assert detectar_ciclo(sin_ciclo) is None

    con_ciclo = grafo_desde_aristas([("A", "B", 1), ("B", "C", 1), ("C", "A", 1)])
    ciclo = detectar_ciclo(con_ciclo)
    assert ciclo[0] == ciclo[-1]
    assert all(con_ciclo.tiene_arista(u, v) for u, v in zip(ciclo, ciclo[1:]))


# ---------------------------- grafo real ------------------------------------------
def test_bfs_lima_reproduce_informe(grafo_real):
    nivel, _ = bfs(grafo_real, "LIM", max_nivel=2)
    conteo = contar_por_nivel(nivel)
    assert conteo[1] == 57      # destinos directos
    assert conteo[2] == 802     # aeropuertos a una escala


def test_bfs_y_dfs_alcanzan_lo_mismo(grafo_real):
    nivel, _ = bfs(grafo_real, "LIM")
    assert set(nivel) == alcanzables(grafo_real, "LIM")


def test_bfs_camino_real_coherente_con_niveles(grafo_real):
    nivel, _ = bfs(grafo_real, "LIM")
    for destino in ["CUZ", "MAD", "NRT", "SYD"]:
        camino = bfs_camino(grafo_real, "LIM", destino)
        assert len(camino) - 1 == nivel[destino]
        assert all(grafo_real.tiene_arista(u, v) for u, v in zip(camino, camino[1:]))
