"""
test_multicriterio.py - Pruebas de la DP multicriterio (frente de Pareto) y del
backtracking con límite de escalas.

- Caso hecho a mano con un frente de 3 puntos.
- Frente de Pareto contra fuerza bruta (todos los caminos simples) en grafos aleatorios.
- Primer punto del frente = número de escalas de BFS; último = distancia de Dijkstra
  cuando K alcanza.
- Backtracking con límite = DP para cada límite L (dos métodos independientes).
- Casos límite: origen = destino, inalcanzable, K insuficiente.
- Grafo real: LIM -> NRT, LIM -> CPT y pares al azar.
Complejidad: dominada por la fuerza bruta, O((n-2)! · n) con n = 7.
"""

import random
from itertools import permutations
from math import inf

import pytest

from src.multicriterio import (backtracking_limite, camino_capa, dp_por_capas, frente_pareto,
                               menor_distancia_con_limite)
from src.shortest_path import dijkstra_camino, distancia_camino
from src.traversal import bfs, num_escalas
from utilidades import grafo_aleatorio, grafo_desde_aristas


def frente_fuerza_bruta(g, o, d, max_escalas):
    """
    Enumera TODOS los caminos simples o -> d (permutaciones de intermedios), guarda la
    menor distancia por número de vuelos y deja los puntos que mejoran estrictamente.
    """
    mejor_por_vuelos = {}
    intermedios = [u for u in g.nodos() if u not in (o, d)]
    for r in range(min(len(intermedios), max_escalas) + 1):
        for perm in permutations(intermedios, r):
            camino = [o, *perm, d]
            if all(g.tiene_arista(a, b) for a, b in zip(camino, camino[1:])):
                km = distancia_camino(g, camino)
                v = len(camino) - 1
                mejor_por_vuelos[v] = min(mejor_por_vuelos.get(v, inf), km)
    frente, mejor = [], inf
    for v in sorted(mejor_por_vuelos):
        if mejor_por_vuelos[v] < mejor:
            mejor = mejor_por_vuelos[v]
            frente.append((v - 1, mejor))
    return frente


@pytest.fixture
def g():
    """
    A -> D directo 100 km; A -> B -> D = 10 + 50 = 60; A -> B -> C -> D = 10 + 10 + 10 = 30.
    Frente: (0 escalas, 100), (1 escala, 60), (2 escalas, 30). E no conecta con nadie.
    """
    return grafo_desde_aristas([("A", "D", 100), ("A", "B", 10), ("B", "D", 50),
                                ("B", "C", 10), ("C", "D", 10)], nodos=["E"])


# ------------------------------- DP por capas ------------------------------------
def test_frente_caso_conocido(g):
    r = frente_pareto(g, "A", "D", max_escalas=5)
    assert [(p["escalas"], p["km"], p["camino"]) for p in r.frente] == [
        (0, 100.0, ["A", "D"]), (1, 60.0, ["A", "B", "D"]), (2, 30.0, ["A", "B", "C", "D"])]
    assert r.convergio


def test_frente_con_k_insuficiente(g):
    r = frente_pareto(g, "A", "D", max_escalas=1)
    assert [(p["escalas"], p["km"]) for p in r.frente] == [(0, 100.0), (1, 60.0)]
    assert menor_distancia_con_limite(g, "A", "D", 1) == (60.0, ["A", "B", "D"])
    # Si el destino necesita más escalas que el límite, el frente sale vacío.
    cadena = grafo_desde_aristas([("A", "B", 1), ("B", "C", 1), ("C", "D", 1)])
    assert frente_pareto(cadena, "A", "D", max_escalas=1).frente == []
    assert menor_distancia_con_limite(cadena, "A", "D", 1) == (inf, None)


def test_frente_origen_igual_destino_e_inalcanzable(g):
    assert frente_pareto(g, "A", "A").frente[0]["camino"] == ["A"]
    assert frente_pareto(g, "A", "E").frente == []
    assert frente_pareto(g, "D", "A").frente == []          # dirigido
    with pytest.raises(KeyError):
        frente_pareto(g, "A", "ZZZ")
    with pytest.raises(ValueError):
        frente_pareto(g, "A", "D", max_escalas=-1)


def test_capas_no_usan_mas_vuelos_que_k(g):
    capas = dp_por_capas(g, "A", 3)
    for k in range(len(capas.capas_dist)):
        for v in capas.capas_dist[k]:
            assert len(camino_capa(capas, v, k)) - 1 <= k


@pytest.mark.parametrize("semilla", range(25))
@pytest.mark.parametrize("max_escalas", [0, 1, 2, 5])
def test_frente_contra_fuerza_bruta(semilla, max_escalas):
    g = grafo_aleatorio(7, 0.35, semilla)
    for o in g.nodos():
        for d in g.nodos():
            if o == d:
                continue
            r = frente_pareto(g, o, d, max_escalas)
            assert [(p["escalas"], p["km"]) for p in r.frente] == frente_fuerza_bruta(g, o, d, max_escalas)
            for p in r.frente:      # cada camino es real y suma lo que dice
                assert p["camino"][0] == o and p["camino"][-1] == d
                assert distancia_camino(g, p["camino"]) == p["km"]
                assert num_escalas(p["camino"]) == p["escalas"]


@pytest.mark.parametrize("semilla", range(20))
def test_extremos_del_frente_son_bfs_y_dijkstra(semilla):
    g = grafo_aleatorio(9, 0.25, semilla)
    for o in g.nodos():
        nivel, _ = bfs(g, o)
        for d in g.nodos():
            if o == d:
                continue
            r = frente_pareto(g, o, d, max_escalas=8)        # K = 9 >= V: alcanza siempre
            km_dij, _ = dijkstra_camino(g, o, d)
            if d not in nivel:
                assert r.frente == [] and km_dij == inf
                continue
            assert r.frente[0]["vuelos"] == nivel[d]          # menos escalas = BFS
            assert r.frente[-1]["km"] == km_dij               # menor distancia = Dijkstra


# --------------------------- backtracking con límite ------------------------------
@pytest.mark.parametrize("semilla", range(25))
def test_backtracking_igual_dp_para_cada_limite(semilla):
    g = grafo_aleatorio(8, 0.3, semilla)
    for o in g.nodos():
        for d in g.nodos():
            for limite in range(0, 6):
                km_dp, _ = menor_distancia_con_limite(g, o, d, limite)
                bt = backtracking_limite(g, o, d, limite)
                assert bt.km == km_dp
                if bt.camino is not None:
                    assert num_escalas(bt.camino) <= limite
                    assert distancia_camino(g, bt.camino) == bt.km
                    assert len(set(bt.camino)) == len(bt.camino)     # camino simple


def test_backtracking_casos_limite(g):
    assert backtracking_limite(g, "A", "A", 0).camino == ["A"]
    assert backtracking_limite(g, "A", "E", 3).camino is None
    r = backtracking_limite(g, "A", "D", 1)
    assert r.km == 60.0 and r.camino == ["A", "B", "D"]


# ------------------------------- grafo real ---------------------------------------
@pytest.fixture(scope="module")
def coords(dataset_limpio):
    return {i: (a.latitud, a.longitud) for i, a in dataset_limpio.aeropuertos.items()}


def test_lim_nrt(grafo_real, coords):
    r = frente_pareto(grafo_real, "LIM", "NRT", 6)
    # Un solo punto: con 1 escala ya se obtiene la menor distancia (por LAX).
    assert [(p["escalas"], round(p["km"], 1), p["camino"]) for p in r.frente] == [
        (1, 15474.4, ["LIM", "LAX", "NRT"])]
    assert backtracking_limite(grafo_real, "LIM", "NRT", 1, coords).camino == ["LIM", "LAX", "NRT"]


def test_lim_cpt_frente_de_dos_puntos(grafo_real):
    r = frente_pareto(grafo_real, "LIM", "CPT", 6)
    assert [(p["escalas"], round(p["km"], 1)) for p in r.frente] == [(1, 20207.0), (2, 12184.9)]
    assert r.frente[-1]["km"] == pytest.approx(dijkstra_camino(grafo_real, "LIM", "CPT")[0])


def test_backtracking_igual_dp_en_red_real(grafo_real, coords):
    nodos = sorted(grafo_real.nodos())
    rnd = random.Random(7)
    for _ in range(15):
        o, d = rnd.sample(nodos, 2)
        for limite in (0, 1, 2):
            km_dp, _ = menor_distancia_con_limite(grafo_real, o, d, limite)
            assert backtracking_limite(grafo_real, o, d, limite, coords).km == pytest.approx(km_dp)
