"""
test_graph.py - Pruebas de la clase Grafo (lista de adyacencia dirigida).

Verifica con un grafo pequeño hecho a mano que los grados, conteos, pesos y
subgrafos son correctos, y con el grafo real que coincide con el dataset limpio.
Complejidad: casos pequeños O(1); grafo real O(V + E).
"""

import pytest

from src.graph import RECTANGULO_SUDAMERICA, Grafo, nodos_en_rectangulo
from utilidades import grafo_desde_aristas


@pytest.fixture
def g():
    # A -> B (5), A -> C (2), C -> B (1), B -> A (4) y D aislado.
    return grafo_desde_aristas([("A", "B", 5), ("A", "C", 2), ("C", "B", 1), ("B", "A", 4)],
                               nodos=["D"])


def test_conteos(g):
    assert g.num_nodos() == 4
    assert g.num_aristas() == 4


def test_es_dirigido(g):
    assert g.tiene_arista("A", "C")
    assert not g.tiene_arista("C", "A")
    assert g.peso("C", "A") is None


def test_grados(g):
    assert g.grado_salida("A") == 2 and g.grado_entrada("A") == 1
    assert g.grado_salida("B") == 1 and g.grado_entrada("B") == 2
    assert g.grado_salida("D") == 0 and g.grado_entrada("D") == 0


def test_vecinos_y_pesos(g):
    assert dict(g.vecinos("A")) == {"B": 5.0, "C": 2.0}
    with pytest.raises(KeyError):
        g.vecinos("ZZZ")


def test_arista_repetida_no_se_cuenta_dos_veces(g):
    g.agregar_arista("A", "B", 7)
    assert g.num_aristas() == 4
    assert g.grado_entrada("B") == 2
    assert g.peso("A", "B") == 7.0


def test_peso_negativo_rechazado():
    with pytest.raises(ValueError):
        Grafo().agregar_arista("A", "B", -1)


def test_subgrafo_inducido(g):
    sub = g.subgrafo({"A", "B", "D", "NOEXISTE"})
    assert set(sub.nodos()) == {"A", "B", "D"}
    # Solo quedan aristas con ambos extremos dentro: A->B y B->A.
    assert {(u, v) for u, v, _ in sub.aristas()} == {("A", "B"), ("B", "A")}
    assert sub.grado_entrada("B") == 1
    # El grafo original no cambia.
    assert g.num_aristas() == 4


# ---------------------------- grafo real ------------------------------------------
def test_grafo_real_coincide_con_dataset(grafo_real, dataset_limpio):
    assert grafo_real.num_nodos() == 3133
    assert grafo_real.num_aristas() == 35049
    assert sum(grafo_real.grado_entrada(u) for u in grafo_real.nodos()) == 35049
    assert grafo_real.peso("UAK", "GOH") == dataset_limpio.rutas[("UAK", "GOH")].distancia_km


def test_grados_de_hubs(grafo_real):
    assert grafo_real.grado_salida("FRA") == 226
    assert grafo_real.grado_salida("LIM") == 57


def test_subgrafo_sudamerica(grafo_real, dataset_limpio):
    sa = grafo_real.subgrafo(nodos_en_rectangulo(dataset_limpio.aeropuertos,
                                                 RECTANGULO_SUDAMERICA))
    assert sa.num_nodos() == 306
    no_dirigidas = {frozenset((u, v)) for u, v, _ in sa.aristas()}
    assert len(no_dirigidas) == 785
