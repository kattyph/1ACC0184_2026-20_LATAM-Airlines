"""
test_divide_conquer.py - Pruebas de la ruta por divide y vencerás (regiones aéreas).

La propiedad central: la distancia por regiones es SIEMPRE igual a la de Dijkstra
sobre toda la red. Se verifica en grafos aleatorios con varias regiones asignadas al
azar (incluida una región intermedia que hay que cruzar) y en cientos de pares de la
red real. Además: caminos reales y bien sumados, misma región, origen = destino,
inalcanzable, otra partición (rectángulo de Sudamérica) y ahorro de trabajo.
"""

import random
from math import inf

import pytest

from src.divide_conquer import DivideVenceras, regiones_por_zona
from src.graph import RECTANGULO_SUDAMERICA, nodos_en_rectangulo
from src.shortest_path import dijkstra, dijkstra_camino, distancia_camino
from utilidades import grafo_aleatorio, grafo_desde_aristas


def verificar_todos_los_pares(g, region_de):
    dv = DivideVenceras(g, region_de)
    for o in g.nodos():
        dist, _ = dijkstra(g, o)
        for d in g.nodos():
            r = dv.ruta(o, d)
            esperado = dist.get(d, inf)
            assert r.km == pytest.approx(esperado) if esperado < inf else r.km == inf
            if r.camino is not None:
                assert r.camino[0] == o and r.camino[-1] == d
                assert distancia_camino(g, r.camino) == pytest.approx(r.km)
            else:
                assert esperado == inf


def test_cruza_region_intermedia():
    """
    Región X: A -> B.  Región Y (intermedia): C -> E -> F, con atajo interno C..F.
    Región Z: G. Vuelos entre regiones: B -> C y F -> G. La ruta A -> G atraviesa Y.
    """
    g = grafo_desde_aristas([("A", "B", 1), ("B", "C", 1), ("C", "E", 2), ("E", "F", 2),
                             ("F", "G", 1), ("C", "F", 10)])
    regiones = {"A": "X", "B": "X", "C": "Y", "E": "Y", "F": "Y", "G": "Z"}
    dv = DivideVenceras(g, regiones)
    r = dv.ruta("A", "G")
    assert r.km == 7.0 and r.camino == ["A", "B", "C", "E", "F", "G"]
    assert r.regiones == ["X", "Y", "Z"] and r.atajos_usados == 1
    verificar_todos_los_pares(g, regiones)


@pytest.mark.parametrize("semilla", range(40))
@pytest.mark.parametrize("num_regiones", [2, 3, 5])
def test_igual_a_dijkstra_en_grafos_aleatorios(semilla, num_regiones):
    g = grafo_aleatorio(12, 0.18, semilla)
    rnd = random.Random(semilla)
    regiones = {u: f"R{rnd.randrange(num_regiones)}" for u in g.nodos()}
    verificar_todos_los_pares(g, regiones)


def test_casos_limite():
    g = grafo_desde_aristas([("A", "B", 1), ("C", "D", 1)])
    dv = DivideVenceras(g, {"A": "X", "B": "X", "C": "Y", "D": "Y"})
    assert dv.ruta("A", "A").camino == ["A"] and dv.ruta("A", "A").km == 0.0
    assert dv.ruta("A", "B").camino == ["A", "B"]                 # misma región
    r = dv.ruta("A", "D")
    assert r.km == inf and r.camino is None                       # inalcanzable
    with pytest.raises(KeyError):
        dv.ruta("A", "ZZZ")
    with pytest.raises(ValueError):
        DivideVenceras(g, {"A": "X"})                             # nodos sin región


# ------------------------------- red real -----------------------------------------
@pytest.fixture(scope="module")
def dv_real(grafo_real, dataset_limpio):
    return DivideVenceras(grafo_real, regiones_por_zona(dataset_limpio.aeropuertos))


def test_regiones_de_la_red(dv_real):
    res = dv_real.resumen()
    assert set(res["regiones"]) == {"Africa", "America", "Asia", "Australia", "Europe", "Pacific"}
    assert sum(r["aeropuertos"] for r in res["regiones"].values()) == 3133


def test_lim_nrt(dv_real):
    r = dv_real.ruta("LIM", "NRT")
    assert round(r.km, 1) == 15474.4 and r.camino == ["LIM", "LAX", "NRT"]
    assert r.regiones == ["America", "Asia"]


def test_igual_a_dijkstra_en_red_real(grafo_real, dv_real):
    nodos = sorted(grafo_real.nodos())
    rnd = random.Random(2026)
    trabajo_dv = trabajo_dij = 0
    for _ in range(200):
        o, d = rnd.sample(nodos, 2)
        r = dv_real.ruta(o, d)
        contador = {}
        dist, _ = dijkstra(grafo_real, o, d, contador=contador)
        esperado = dist.get(d, inf)
        if esperado == inf:
            assert r.km == inf
        else:
            assert r.km == pytest.approx(esperado)
            assert distancia_camino(grafo_real, r.camino) == pytest.approx(r.km)
        trabajo_dv += r.trabajo.get("nodos", 0)
        trabajo_dij += contador.get("nodos", 0)
    # Las regiones que no son ni de origen ni de destino se cruzan por sus enlaces:
    # en promedio se vuelven definitivos menos nodos que con Dijkstra completo.
    assert trabajo_dv < trabajo_dij


def test_otra_particion_sudamerica(grafo_real, dataset_limpio):
    sa = nodos_en_rectangulo(dataset_limpio.aeropuertos, RECTANGULO_SUDAMERICA)
    regiones = {u: ("Sudamérica" if u in sa else "Resto") for u in grafo_real.nodos()}
    dv = DivideVenceras(grafo_real, regiones)
    for o, d in [("CUZ", "SYD"), ("LIM", "SCL"), ("MAD", "AQP"), ("CUZ", "NRT")]:
        assert dv.ruta(o, d).km == pytest.approx(dijkstra_camino(grafo_real, o, d)[0])
