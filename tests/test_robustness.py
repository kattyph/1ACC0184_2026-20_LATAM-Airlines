"""
test_robustness.py - Pruebas del análisis de robustez (retiro de hubs).

- Caso pequeño hecho a mano: una estrella donde el centro es el hub.
- Retirar cero nodos deja los resultados idénticos a la red completa.
- Monotonía: retirar nodos nunca reduce las escalas de un par que sigue alcanzable
  (sin el nodo hay menos caminos posibles, nunca más) y nunca vuelve alcanzable un
  par que no lo era. Se verifica en grafos aleatorios con semilla fija.
- El grafo original no se modifica.
- Grafo real: ejemplos concretos y el experimento con la muestra fija.
"""

import pytest

from src.robustness import (aleatorios, analisis_robustez, escalas_adicionales,
                            evaluar_retiro, grafo_sin, hubs_mayor_grado, muestra_pares,
                            vuelos_por_par)
from utilidades import grafo_aleatorio, grafo_desde_aristas


@pytest.fixture
def estrella():
    """
    H es el hub: A, B, C, D van y vuelven por H. Además A -> B -> C es un camino
    alternativo más largo. D solo se conecta por H.
    """
    aristas = []
    for x in "ABCD":
        aristas += [("H", x, 1), (x, "H", 1)]
    aristas += [("A", "B", 1), ("B", "C", 1)]
    return grafo_desde_aristas(aristas)


def test_hubs_y_retiro_sin_modificar_original(estrella):
    assert hubs_mayor_grado(estrella, 1) == ["H"]
    sin_h = grafo_sin(estrella, ["H"])
    assert "H" not in sin_h and "H" in estrella
    assert estrella.num_aristas() == 10 and sin_h.num_aristas() == 2


def test_escalas_adicionales_caso_conocido(estrella):
    r = escalas_adicionales(estrella, "A", "C", "H")
    assert r["camino_antes"] == ["A", "H", "C"] and r["escalas_antes"] == 1
    assert r["camino_despues"] == ["A", "B", "C"] and r["escalas_despues"] == 1
    assert r["adicionales"] == 0
    r = escalas_adicionales(estrella, "A", "D", "H")
    assert r["ruta_perdida"] and r["adicionales"] is None
    with pytest.raises(ValueError):
        escalas_adicionales(estrella, "H", "A", "H")


def test_evaluar_retiro_caso_conocido(estrella):
    pares = [("A", "C"), ("A", "D"), ("C", "A")]
    base = vuelos_por_par(estrella, pares)
    assert base == {("A", "C"): 2, ("A", "D"): 2, ("C", "A"): 2}
    f = evaluar_retiro(estrella, ["H"], pares, base)
    # Sin H: A->C sigue (A,B,C), A->D y C->A se pierden.
    assert f.pct_alcanzable == pytest.approx(100 / 3)
    assert f.pares_perdidos == 2
    assert f.incremento_escalas == 0.0


def test_retirar_cero_es_identico(estrella):
    pares = [(o, d) for o in estrella.nodos() for d in estrella.nodos() if o != d]
    base = vuelos_por_par(estrella, pares)
    f = evaluar_retiro(estrella, [], pares, base)
    assert f.pares_perdidos == 0 and f.incremento_escalas == 0.0
    assert f.pares_con_mas_escalas == 0
    assert vuelos_por_par(grafo_sin(estrella, []), pares) == base


@pytest.mark.parametrize("semilla", range(30))
def test_monotonia_al_retirar(semilla):
    g = grafo_aleatorio(10, 0.25, semilla)
    quitar = aleatorios(g, 3, semilla=semilla)
    quedan = [u for u in g.nodos() if u not in quitar]
    pares = [(o, d) for o in quedan for d in quedan if o != d]
    antes = vuelos_por_par(g, pares)
    despues = vuelos_por_par(grafo_sin(g, quitar), pares)
    for p in pares:
        if despues[p] is not None:
            assert antes[p] is not None          # no aparecen rutas nuevas
            assert despues[p] >= antes[p]        # nunca menos escalas


def test_muestra_fija_y_sin_excluidos(grafo_real):
    excluir = {"FRA", "CDG"}
    m1 = muestra_pares(grafo_real, excluir, num_origenes=5, destinos_por_origen=4)
    m2 = muestra_pares(grafo_real, excluir, num_origenes=5, destinos_por_origen=4)
    assert m1 == m2 and len(m1) == 20
    assert all(o != d and o not in excluir and d not in excluir for o, d in m1)


def test_aleatorios_anidados(grafo_real):
    a5 = aleatorios(grafo_real, 5, excluir={"FRA"})
    a10 = aleatorios(grafo_real, 10, excluir={"FRA"})
    assert a10[:5] == a5 and "FRA" not in a10


# ---------------------------- grafo real ------------------------------------------
def test_ejemplo_real_sin_lima(grafo_real):
    # MAD -> CUZ: con LIM es MAD, LIM, CUZ (1 escala); sin LIM necesita 2 escalas.
    r = escalas_adicionales(grafo_real, "MAD", "CUZ", "LIM")
    assert r["camino_antes"] == ["MAD", "LIM", "CUZ"]
    assert r["escalas_antes"] == 1 and r["escalas_despues"] == 2 and r["adicionales"] == 1


def test_ejemplo_real_sin_atlanta(grafo_real):
    # ABY (Albany, Georgia) solo tiene vuelos con ATL: sin ATL la ruta se pierde.
    r = escalas_adicionales(grafo_real, "LIM", "ABY", "ATL")
    assert r["ruta_perdida"]


def test_experimento_reducido(grafo_real):
    """Versión corta del experimento (20 orígenes, 3 semillas) para que sea rápida."""
    res = analisis_robustez(grafo_real, valores_k=(1, 3), num_origenes=20,
                            destinos_por_origen=20, semillas_azar=(1, 2, 3))
    filas, info = res.filas, res.info
    assert info["num_pares"] == 400
    # La muestra no contiene ningún nodo retirado en ningún experimento.
    retirados = set(info["hubs"]) | set(info["azar"])
    assert info["excluidos_de_la_muestra"] >= len(retirados)
    # Promedio de la línea base: una fila por k, con 3 semillas.
    assert [p.k for p in res.promedio_azar] == [1, 3]
    assert all(p.num_semillas == 3 for p in res.promedio_azar)
    base = filas[0]
    assert base.k == 0 and base.pares_perdidos == 0 and base.tamano_scc_gigante == 3063
    hubs = [f for f in filas if f.estrategia == "hubs"]
    # Más hubs retirados -> nunca mejor: escalas promedio de incremento no decrece.
    assert hubs[0].incremento_escalas <= hubs[1].incremento_escalas
    assert hubs[1].tamano_scc_gigante < base.tamano_scc_gigante


def test_promediar_filas():
    from src.robustness import FilaRobustez, promediar_filas
    f1 = FilaRobustez("azar", 1, ["A"], 90.0, 2.0, 0.0, 10, 0, 100)
    f2 = FilaRobustez("azar", 1, ["B"], 100.0, 4.0, 1.0, 0, 2, 98)
    p = promediar_filas([f1, f2], 1)
    assert p.media["pct_alcanzable"] == 95.0 and p.media["pares_perdidos"] == 5
    assert p.desviacion["escalas_promedio"] == pytest.approx(2 ** 0.5)   # stdev(2, 4)
    assert promediar_filas([f1], 1).desviacion["pct_alcanzable"] == 0.0


def test_bfs_con_corte_igual_bfs_completo():
    """El BFS que se detiene al encontrar los destinos da los mismos niveles."""
    from src.traversal import bfs
    for semilla in range(10):
        g = grafo_aleatorio(12, 0.2, semilla)
        pares = [(o, d) for o in g.nodos() for d in g.nodos() if o != d]
        r = vuelos_por_par(g, pares)
        for o in g.nodos():
            nivel, _ = bfs(g, o)
            for d in g.nodos():
                if d != o:
                    assert r[(o, d)] == nivel.get(d)
