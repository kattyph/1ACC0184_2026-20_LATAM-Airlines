"""
test_shortest_path.py - Pruebas de Dijkstra, Floyd-Warshall y la matriz de caminos.

- Casos pequeños con solución conocida y casos límite.
- Dijkstra y Floyd-Warshall validados contra fuerza bruta en grafos aleatorios.
- Subgrafo de Sudamérica (306 nodos): Dijkstra desde cada nodo = Floyd-Warshall.
- Desigualdad: camino mínimo <= arista directa cuando la arista existe.
Complejidad: Floyd en Sudamérica O(306³) ≈ 2,9·10⁷ pasos (unos segundos).
"""

from math import inf

import pytest

from src.graph import RECTANGULO_SUDAMERICA, nodos_en_rectangulo
from src.shortest_path import (camino_floyd, dijkstra, dijkstra_camino, distancia_camino,
                               floyd_warshall, matriz_caminos_minimos)
from utilidades import fuerza_bruta_caminos, grafo_aleatorio, grafo_desde_aristas


@pytest.fixture
def g():
    """
    A -> B (4), A -> C (1), C -> B (2), B -> D (1), C -> D (6), E aislado.
    Menor distancia A -> D: A, C, B, D = 1 + 2 + 1 = 4 (la directa por C cuesta 7).
    """
    return grafo_desde_aristas([("A", "B", 4), ("A", "C", 1), ("C", "B", 2),
                                ("B", "D", 1), ("C", "D", 6)], nodos=["E"])


# ------------------------------- Dijkstra -----------------------------------------
def test_dijkstra_caso_conocido(g):
    dist, _ = dijkstra(g, "A")
    assert dist == {"A": 0.0, "C": 1.0, "B": 3.0, "D": 4.0}
    assert dijkstra_camino(g, "A", "D") == (4.0, ["A", "C", "B", "D"])


def test_dijkstra_origen_igual_destino(g):
    assert dijkstra_camino(g, "A", "A") == (0.0, ["A"])


def test_dijkstra_inalcanzable(g):
    assert dijkstra_camino(g, "A", "E") == (inf, None)
    assert dijkstra_camino(g, "D", "A") == (inf, None)   # dirigido


def test_dijkstra_con_ciclo():
    g = grafo_desde_aristas([("A", "B", 1), ("B", "A", 1), ("B", "C", 5), ("C", "A", 1)])
    assert dijkstra_camino(g, "A", "C") == (6.0, ["A", "B", "C"])


def test_distancia_camino(g):
    assert distancia_camino(g, ["A", "C", "B", "D"]) == 4.0
    with pytest.raises(ValueError):
        distancia_camino(g, ["A", "D"])


@pytest.mark.parametrize("semilla", range(20))
def test_dijkstra_y_floyd_contra_fuerza_bruta(semilla):
    g = grafo_aleatorio(6, 0.35, semilla)
    fw = floyd_warshall(g)
    for o in g.nodos():
        for d in g.nodos():
            _, esperado = fuerza_bruta_caminos(g, o, d)
            km, camino = dijkstra_camino(g, o, d)
            assert km == esperado
            assert fw.dist[fw.indice[o]][fw.indice[d]] == esperado
            if camino is not None:
                assert distancia_camino(g, camino) == esperado
                assert distancia_camino(g, camino_floyd(fw, o, d)) == esperado
            else:
                assert camino_floyd(fw, o, d) is None


# ---------------------------- Floyd-Warshall --------------------------------------
def test_floyd_caso_conocido(g):
    fw = floyd_warshall(g)
    i = fw.indice
    assert fw.dist[i["A"]][i["D"]] == 4.0
    assert fw.dist[i["E"]][i["E"]] == 0.0
    assert fw.dist[i["A"]][i["E"]] == inf
    assert camino_floyd(fw, "A", "D") == ["A", "C", "B", "D"]
    assert camino_floyd(fw, "A", "A") == ["A"]
    assert camino_floyd(fw, "D", "A") is None


# ------------------------------ Sudamérica ----------------------------------------
@pytest.fixture(scope="module")
def sudamerica(grafo_real, dataset_limpio):
    return grafo_real.subgrafo(nodos_en_rectangulo(dataset_limpio.aeropuertos,
                                                   RECTANGULO_SUDAMERICA))


def test_dijkstra_igual_floyd_en_sudamerica(sudamerica):
    assert sudamerica.num_nodos() == 306
    fw = floyd_warshall(sudamerica)
    for o in sudamerica.nodos():
        dist, _ = dijkstra(sudamerica, o)
        fila = fw.dist[fw.indice[o]]
        for d in sudamerica.nodos():
            esperado = dist.get(d, inf)
            assert fila[fw.indice[d]] == pytest.approx(esperado)


def test_camino_minimo_no_supera_arista_directa(sudamerica, grafo_real):
    # En Sudamérica se revisan TODAS las aristas; en el grafo completo, las salidas
    # de algunos hubs. Si la arista u->v existe, el camino mínimo no puede ser mayor.
    fw = floyd_warshall(sudamerica)
    for u, v, peso in sudamerica.aristas():
        assert fw.dist[fw.indice[u]][fw.indice[v]] <= peso + 1e-9
    for u in ["LIM", "FRA", "ATL", "SIN"]:
        dist, _ = dijkstra(grafo_real, u)
        for v, peso in grafo_real.vecinos(u):
            assert dist[v] <= peso + 1e-9


# ------------------------- matriz para Held-Karp ----------------------------------
def test_matriz_caminos_minimos(grafo_real):
    ciudades = ["LIM", "CUZ", "BOG", "SCL", "GRU"]
    m = matriz_caminos_minimos(grafo_real, ciudades)
    for i, o in enumerate(ciudades):
        assert m.dist[i][i] == 0.0
        for j, d in enumerate(ciudades):
            km, _ = dijkstra_camino(grafo_real, o, d)
            assert m.dist[i][j] == pytest.approx(km)
            assert distancia_camino(grafo_real, m.caminos[(i, j)]) == pytest.approx(km)


def test_matriz_con_inalcanzable_y_repetidos(g):
    m = matriz_caminos_minimos(g, ["A", "D", "E"])
    assert m.dist[0][1] == 4.0
    assert m.dist[0][2] == inf and m.caminos[(0, 2)] is None
    with pytest.raises(ValueError):
        matriz_caminos_minimos(g, ["A", "A"])
