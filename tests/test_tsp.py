"""
test_tsp.py - Pruebas del itinerario multicidad (TSP).

- Los tres algoritmos exactos (fuerza bruta, backtracking, Held-Karp) dan el mismo
  costo óptimo en muchas matrices aleatorias con semilla fija, n = 2..8, simétricas
  y asimétricas, en ciclo cerrado y en ruta abierta (con y sin destino fijo).
- La heurística nunca da un costo menor que el óptimo.
- Casos límite: n = 1, n = 2, instancia inviable, superar el tope.
- Ejemplo real con 8 aeropuertos sudamericanos.
- Haversine directo subestima el costo real (justifica usar caminos mínimos de la red).
Complejidad: dominada por la fuerza bruta, O(n · n!) con n <= 8 (5 040 órdenes).
"""

import random
from math import inf, perm

import pytest

from src.geo import haversine
from src.shortest_path import matriz_caminos_minimos
from src.tsp import (MAX_HELD_KARP, TamanoExcedido, backtracking, costo_orden,
                     diagnosticar_inviabilidad, fuerza_bruta, held_karp, heuristica,
                     planificar_itinerario, vecino_mas_cercano)
from utilidades import grafo_aleatorio, grafo_desde_aristas

EXACTOS = [fuerza_bruta, backtracking, held_karp]


def matriz_aleatoria(n, semilla, simetrica=False):
    """Matriz n x n con costos enteros 1..1000 (enteros: comparación exacta)."""
    rnd = random.Random(semilla)
    d = [[0] * n for _ in range(n)]
    for i in range(n):
        for j in range(n):
            if i != j:
                d[i][j] = rnd.randint(1, 1000)
    if simetrica:
        for i in range(n):
            for j in range(i):
                d[i][j] = d[j][i]
    return d


def modos(n):
    """Todos los modos a probar: cerrado, abierta libre y abierta con cada destino."""
    yield True, None
    yield False, None
    for fin in range(1, n):
        yield False, fin


# ======================================================================================
# Los exactos coinciden entre sí; la heurística nunca es mejor que el óptimo
# ======================================================================================
@pytest.mark.parametrize("n", range(2, 9))
@pytest.mark.parametrize("semilla", range(6))
@pytest.mark.parametrize("simetrica", [False, True])
def test_exactos_coinciden_y_heuristica_no_mejora(n, semilla, simetrica):
    d = matriz_aleatoria(n, semilla * 100 + n, simetrica)
    for cerrado, fin in modos(n):
        sols = [alg(d, cerrado, fin) for alg in EXACTOS]
        optimo = sols[0].costo
        for s in sols:
            assert s.costo == optimo
            # El orden devuelto es válido y su costo es el informado.
            assert s.orden[0] == 0 and sorted(s.orden) == list(range(n))
            if fin is not None:
                assert s.orden[-1] == fin
            assert costo_orden(d, s.orden, cerrado) == s.costo
        h = heuristica(d, cerrado, fin)
        assert h.costo >= optimo
        assert costo_orden(d, h.orden, cerrado) == h.costo


def test_asimetria_importa():
    """
    Ir 0->1->2->0 cuesta 3, pero el sentido contrario 0->2->1->0 cuesta 300.
    Un algoritmo que supusiera simetría podría elegir mal.
    """
    d = [[0, 1, 100],
         [100, 0, 1],
         [1, 100, 0]]
    for alg in EXACTOS:
        s = alg(d, True, None)
        assert s.costo == 3 and s.orden == [0, 1, 2]


def test_backtracking_poda():
    """En una matriz de 8 el backtracking visita menos nodos que el árbol completo."""
    d = matriz_aleatoria(8, 7)
    nodos_arbol_completo = sum(perm(7, k) for k in range(8))   # 1 + 7 + 7·6 + ... + 7!
    assert backtracking(d).evaluados < nodos_arbol_completo


# ======================================================================================
# Casos límite
# ======================================================================================
def test_n1():
    for alg in EXACTOS + [heuristica]:
        s = alg([[0]])
        assert s.costo == 0.0 and s.orden == [0]


def test_n2():
    d = [[0, 5], [7, 0]]
    for alg in EXACTOS + [heuristica]:
        assert alg(d, True).costo == 12           # ida + vuelta (asimétrico)
        assert alg(d, False).costo == 5
        assert alg(d, False, 1).orden == [0, 1]


def test_matriz_inviable_devuelve_inf():
    # El 2 no puede volver a nadie: no existe ciclo cerrado.
    d = [[0, 1, 1], [1, 0, 1], [inf, inf, 0]]
    for alg in EXACTOS + [heuristica]:
        s = alg(d, True)
        assert s.costo == inf and s.orden is None
    # Pero sí hay ruta abierta que termina en 2.
    for alg in EXACTOS + [heuristica]:
        assert alg(d, False).costo == 2


def test_superar_topes():
    d = matriz_aleatoria(MAX_HELD_KARP + 1, 1)
    with pytest.raises(TamanoExcedido, match="heurística"):
        held_karp(d)
    with pytest.raises(TamanoExcedido):
        fuerza_bruta(matriz_aleatoria(10, 1))
    # Con tope configurable sí corre.
    assert held_karp(matriz_aleatoria(5, 1), tope=5).orden is not None
    # La heurística no tiene tope.
    assert heuristica(d).orden is not None


def test_parametros_invalidos():
    with pytest.raises(ValueError):
        held_karp([[0, 1], [1, 0]], cerrado=True, fin=1)
    with pytest.raises(ValueError):
        held_karp([[0, 1], [1, 0]], cerrado=False, fin=0)
    with pytest.raises(ValueError):
        held_karp([[0, 1, 2], [1, 0]])


@pytest.mark.parametrize("semilla", range(25))
def test_diagnostico_coincide_con_held_karp(semilla):
    """
    En matrices de caminos mínimos de grafos aleatorios poco densos, el diagnóstico
    dice "viable" exactamente cuando Held-Karp encuentra un costo finito, y la
    heurística también encuentra una ruta en todos los casos viables.
    """
    g = grafo_aleatorio(6, 0.25, semilla)
    m = matriz_caminos_minimos(g, g.nodos())
    for cerrado, fin in modos(6):
        viable = not diagnosticar_inviabilidad(m.dist, m.aeropuertos, cerrado, fin)
        hk = held_karp(m.dist, cerrado, fin)
        assert viable == (hk.costo < inf)
        if viable:
            assert heuristica(m.dist, cerrado, fin).costo < inf


def test_vecino_mas_cercano_es_voraz():
    d = [[0, 1, 2, 9], [9, 0, 1, 9], [9, 9, 0, 1], [1, 9, 9, 0]]
    assert vecino_mas_cercano(d).orden == [0, 1, 2, 3]


# ======================================================================================
# Sobre el grafo: planificar_itinerario
# ======================================================================================
@pytest.fixture
def g():
    """
    A <-> B <-> C con pesos, y D solo recibe (A -> D) pero no sale a nadie.
    """
    return grafo_desde_aristas([("A", "B", 1), ("B", "A", 1), ("B", "C", 2),
                                ("C", "B", 2), ("A", "D", 5)])


def test_itinerario_expande_tramos_y_escalas(g):
    r = planificar_itinerario(g, ["A", "C"], cerrado=True)
    assert r.viable and r.exacto
    assert r.costo_km == 6.0
    assert [t["camino"] for t in r.tramos] == [["A", "B", "C"], ["C", "B", "A"]]
    assert r.escalas_totales == 2          # B en la ida y B en la vuelta
    assert r.vuelos_totales == 4


def test_itinerario_inviable_informa_pares(g):
    r = planificar_itinerario(g, ["A", "C", "D"], cerrado=True)
    assert not r.viable and r.orden is None and r.costo_km == inf
    pares = {(p["desde"], p["hasta"]) for p in r.problemas}
    assert ("D", "A") in pares and ("D", "C") in pares
    # Abierto desde A y terminando en D sí es posible.
    r2 = planificar_itinerario(g, ["A", "C"], cerrado=False, destino="D")
    assert r2.viable and r2.orden == ["A", "C", "D"]
    # Abierto pero empezando en D: D no llega a nadie.
    r3 = planificar_itinerario(g, ["D", "A"], cerrado=False)
    assert not r3.viable


def test_itinerario_validaciones(g):
    with pytest.raises(ValueError):
        planificar_itinerario(g, ["A", "ZZZ"])
    with pytest.raises(ValueError):
        planificar_itinerario(g, ["A", "A"])
    with pytest.raises(ValueError):
        planificar_itinerario(g, ["A", "B"], cerrado=True, destino="B")
    assert planificar_itinerario(g, ["A"]).costo_km == 0.0


def test_auto_usa_heuristica_por_encima_del_tope():
    # Cadena circular de 20 nodos: n = 20 > tope, debe usar la heurística.
    nodos = list(range(20))
    g = grafo_desde_aristas([(i, (i + 1) % 20, 1) for i in nodos])
    r = planificar_itinerario(g, nodos)
    assert r.algoritmo == "heuristica" and not r.exacto
    assert "aproximado" in r.mensaje
    assert r.costo_km == 20.0
    with pytest.raises(TamanoExcedido):
        planificar_itinerario(g, nodos, algoritmo="held_karp")


# ======================================================================================
# Ejemplo real: 8 aeropuertos sudamericanos
# ======================================================================================
SUDAMERICA = ["LIM", "CUZ", "BOG", "SCL", "GRU", "EZE", "UIO", "AQP"]


def test_ejemplo_real_sudamerica(grafo_real):
    for iata in SUDAMERICA:
        assert iata in grafo_real
    resultados = {alg: planificar_itinerario(grafo_real, SUDAMERICA, algoritmo=alg)
                  for alg in ["fuerza_bruta", "backtracking", "held_karp", "heuristica"]}
    optimo = resultados["held_karp"].costo_km
    for alg in ["fuerza_bruta", "backtracking"]:
        assert resultados[alg].costo_km == pytest.approx(optimo)
    assert resultados["heuristica"].costo_km >= optimo - 1e-6
    r = resultados["held_karp"]
    # Cada tramo es un camino real del grafo y la suma de tramos = costo total.
    assert sum(t["km"] for t in r.tramos) == pytest.approx(r.costo_km)
    for t in r.tramos:
        assert all(grafo_real.tiene_arista(u, v) for u, v in zip(t["camino"], t["camino"][1:]))
    # Optimizar nunca es peor que el orden en que se eligieron.
    assert r.costo_km <= r.costo_orden_ingresado_km


def test_haversine_directo_subestima_el_costo_real(grafo_real, dataset_limpio):
    """
    Usar Haversine entre cualquier par supone que siempre hay vuelo directo. Con estos aeropuertos hay tramos sin vuelo directo (por ejemplo
    SCL -> AQP pasa por otros aeropuertos), así que ese costo es menor que el real:
    sería una ruta que no se puede volar.
    """
    coords = [(dataset_limpio.aeropuertos[a].latitud, dataset_limpio.aeropuertos[a].longitud)
              for a in SUDAMERICA]
    d_hav = [[haversine(*coords[i], *coords[j]) for j in range(len(coords))]
             for i in range(len(coords))]
    costo_haversine = held_karp(d_hav).costo
    costo_real = planificar_itinerario(grafo_real, SUDAMERICA).costo_km
    assert costo_haversine < costo_real
