"""
test_structure.py - Pruebas de hubs, SCC (Tarjan y Kosaraju), UFDS y MST.

- Grafos pequeños hechos a mano con el resultado conocido.
- Tarjan = Kosaraju en muchos grafos aleatorios (semilla fija), y ambos coinciden
  con la definición por fuerza bruta (u y v en la misma SCC <=> se alcanzan mutuamente).
- UFDS = componentes conexas por BFS no dirigido.
- Kruskal y Prim: mismo costo, aristas = nodos - componentes, y en grafos pequeños el
  costo coincide con la fuerza bruta sobre todos los subconjuntos de aristas.
- Grafo real: ranking de hubs, mediana, componente gigante de 3 063, componentes.
"""

from collections import deque
from itertools import combinations

import pytest

from src.graph import RECTANGULO_SUDAMERICA, nodos_en_rectangulo
from src.structure import (UFDS, bosque_expansion_minima, componentes_conexas_ufds,
                           conexiones_no_dirigidas, kosaraju_scc, kruskal, mediana,
                           mediana_destinos_directos, prim, ranking_hubs, tarjan_scc)
from src.traversal import alcanzables
from utilidades import grafo_aleatorio, grafo_desde_aristas


# ======================================================================================
# Hubs
# ======================================================================================
def test_ranking_hubs_caso_pequeno():
    g = grafo_desde_aristas([("A", "B", 1), ("A", "C", 1), ("A", "D", 1),
                             ("B", "A", 1), ("C", "A", 1), ("C", "B", 1)])
    r = ranking_hubs(g)
    assert [f["iata"] for f in r] == ["A", "C", "B", "D"]
    assert r[0] == {"iata": "A", "salida": 3, "entrada": 2, "total": 5}
    assert len(ranking_hubs(g, top=2)) == 2


def test_mediana():
    assert mediana([3, 1, 2]) == 2
    assert mediana([4, 1, 2, 3]) == 2.5
    with pytest.raises(ValueError):
        mediana([])


# ======================================================================================
# SCC
# ======================================================================================
def test_scc_caso_conocido():
    # {A,B,C} ciclo, {D,E} ciclo, F suelto; C->D une componentes en un solo sentido.
    g = grafo_desde_aristas([("A", "B", 1), ("B", "C", 1), ("C", "A", 1), ("C", "D", 1),
                             ("D", "E", 1), ("E", "D", 1)], nodos=["F"])
    for metodo in (tarjan_scc, kosaraju_scc):
        r = metodo(g)
        assert r.componentes == [["A", "B", "C"], ["D", "E"], ["F"]]
        assert r.tamanos == [3, 2, 1]
        assert r.gigante == ["A", "B", "C"]
        assert r.componente_de["E"] == 1


def test_scc_sin_aristas_y_vacio():
    g = grafo_desde_aristas([], nodos=["A", "B"])
    assert tarjan_scc(g).tamanos == [1, 1]
    assert tarjan_scc(grafo_desde_aristas([])).gigante == []


def scc_fuerza_bruta(g):
    """u y v están en la misma SCC si v es alcanzable desde u y u desde v."""
    alc = {u: alcanzables(g, u) for u in g.nodos()}
    comps, asignado = [], set()
    for u in g.nodos():
        if u not in asignado:
            c = sorted(v for v in g.nodos() if v in alc[u] and u in alc[v])
            asignado.update(c)
            comps.append(c)
    comps.sort(key=lambda c: (-len(c), c[0]))
    return comps


@pytest.mark.parametrize("semilla", range(40))
def test_tarjan_igual_kosaraju_igual_fuerza_bruta(semilla):
    g = grafo_aleatorio(9, 0.18, semilla)
    t, k = tarjan_scc(g), kosaraju_scc(g)
    assert t.componentes == k.componentes == scc_fuerza_bruta(g)


def test_tarjan_no_usa_recursion():
    # Un ciclo de 5 000 nodos es una sola SCC y exigiría 5 000 llamadas recursivas.
    n = 5000
    g = grafo_desde_aristas([(i, (i + 1) % n, 1) for i in range(n)])
    assert tarjan_scc(g).tamanos == [n]
    assert kosaraju_scc(g).tamanos == [n]


# ======================================================================================
# UFDS
# ======================================================================================
def test_ufds_operaciones():
    uf = UFDS("ABCDE")
    assert uf.num_conjuntos == 5
    assert uf.unir("A", "B") and uf.unir("C", "D") and uf.unir("B", "D")
    assert not uf.unir("A", "C")             # ya estaban juntos
    assert uf.mismo_conjunto("A", "D") and not uf.mismo_conjunto("A", "E")
    assert uf.num_conjuntos == 2
    assert uf.grupos() == [["A", "B", "C", "D"], ["E"]]


def test_ufds_compresion_de_caminos():
    uf = UFDS(range(4))
    # Se arma a mano una cadena 3 -> 2 -> 1 -> 0 para ver la compresión.
    uf.padre.update({1: 0, 2: 1, 3: 2})
    assert uf.encontrar(3) == 0
    assert uf.padre[3] == 0 and uf.padre[2] == 0   # todos apuntan directo a la raíz


def componentes_bfs_no_dirigido(g):
    """Componentes conexas con BFS ignorando el sentido (referencia independiente)."""
    ady = {u: set() for u in g.nodos()}
    for u, v, _ in g.aristas():
        ady[u].add(v)
        ady[v].add(u)
    vistos, comps = set(), []
    for s in ady:
        if s in vistos:
            continue
        cola, comp = deque([s]), []
        vistos.add(s)
        while cola:
            u = cola.popleft()
            comp.append(u)
            for v in ady[u]:
                if v not in vistos:
                    vistos.add(v)
                    cola.append(v)
        comps.append(sorted(comp))
    comps.sort(key=lambda c: (-len(c), c[0]))
    return comps


@pytest.mark.parametrize("semilla", range(30))
def test_ufds_igual_bfs_no_dirigido(semilla):
    g = grafo_aleatorio(10, 0.08, semilla)
    assert componentes_conexas_ufds(g) == componentes_bfs_no_dirigido(g)


# ======================================================================================
# MST
# ======================================================================================
def test_conexiones_no_dirigidas_peso_minimo():
    g = grafo_desde_aristas([("A", "B", 5), ("B", "A", 3), ("B", "C", 2)])
    assert conexiones_no_dirigidas(g) == {("A", "B"): 3.0, ("B", "C"): 2.0}


def test_mst_caso_conocido():
    # Cuadrado A-B-C-D con diagonal; MST = AB(1) + BC(2) + CD(3) = 6.
    g = grafo_desde_aristas([("A", "B", 1), ("B", "C", 2), ("C", "D", 3),
                             ("D", "A", 4), ("A", "C", 5)])
    for metodo in ("kruskal", "prim"):
        r = bosque_expansion_minima(g, metodo)
        assert r.costo_total == 6.0 and r.num_aristas == 3 and r.num_componentes == 1


def test_bosque_no_conexo():
    # Dos islas {A,B,C} y {D,E} más F aislado: 6 nodos, 3 componentes, 3 aristas.
    g = grafo_desde_aristas([("A", "B", 1), ("B", "C", 1), ("C", "A", 9), ("D", "E", 4)],
                            nodos=["F"])
    for metodo in ("kruskal", "prim"):
        r = bosque_expansion_minima(g, metodo)
        assert r.num_componentes == 3
        assert r.num_aristas == r.num_nodos - r.num_componentes == 3
        assert r.costo_total == 6.0


def mst_fuerza_bruta(nodos, conexiones):
    """
    Prueba todos los subconjuntos de (V - c) conexiones y se queda con el más barato
    que no forma ciclos (un bosque con esa cantidad de aristas abarca todo).
    """
    c = UFDS(nodos)
    for u, v in conexiones:
        c.unir(u, v)
    objetivo = len(nodos) - c.num_conjuntos
    mejor = None
    for sub in combinations(conexiones.items(), objetivo):
        uf = UFDS(nodos)
        if all(uf.unir(u, v) for (u, v), _ in sub):
            costo = sum(p for _, p in sub)
            mejor = costo if mejor is None else min(mejor, costo)
    return mejor if mejor is not None else 0.0


@pytest.mark.parametrize("semilla", range(25))
def test_kruskal_igual_prim_igual_fuerza_bruta(semilla):
    g = grafo_aleatorio(6, 0.3, semilla)
    con = conexiones_no_dirigidas(g)
    k, p = kruskal(g.nodos(), con), prim(g.nodos(), con)
    assert k.costo_total == p.costo_total == mst_fuerza_bruta(g.nodos(), con)
    assert k.num_aristas == p.num_aristas == k.num_nodos - k.num_componentes
    assert k.num_componentes == p.num_componentes == len(componentes_conexas_ufds(g))


# ======================================================================================
# Grafo real
# ======================================================================================
def test_hubs_reales(grafo_real):
    top = ranking_hubs(grafo_real, top=3)
    assert [(f["iata"], f["salida"]) for f in top] == [("FRA", 226), ("CDG", 224), ("AMS", 222)]
    assert mediana_destinos_directos(grafo_real) == 3


def test_scc_red_completa(grafo_real):
    t = tarjan_scc(grafo_real)
    assert t.componentes == kosaraju_scc(grafo_real).componentes
    assert len(t.gigante) == 3063 and "FRA" in t.gigante
    assert len(t.componentes) == 51
    assert sum(t.tamanos) == 3133


def test_ufds_red_completa(grafo_real):
    grupos = componentes_conexas_ufds(grafo_real)
    assert len(grupos) == 7
    assert len(grupos[0]) == 3107
    assert len(conexiones_no_dirigidas(grafo_real)) == 17891


def test_mst_red_y_sudamerica(grafo_real, dataset_limpio):
    sa = grafo_real.subgrafo(nodos_en_rectangulo(dataset_limpio.aeropuertos,
                                                 RECTANGULO_SUDAMERICA))
    for g, nodos, comps in [(grafo_real, 3133, 7), (sa, 306, 3)]:
        k = bosque_expansion_minima(g, "kruskal")
        p = bosque_expansion_minima(g, "prim")
        assert k.costo_total == pytest.approx(p.costo_total)
        assert k.num_nodos == nodos and k.num_componentes == p.num_componentes == comps
        assert k.num_aristas == p.num_aristas == nodos - comps
