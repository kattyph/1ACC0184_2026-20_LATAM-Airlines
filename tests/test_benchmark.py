"""
test_benchmark.py - Pruebas de las herramientas de medición del benchmark.

No mide tiempos (eso sería frágil): verifica que la selección de subgrafos sea
reproducible y cumpla lo que promete (n nodos, todos alcanzables desde el inicio),
que la medición de memoria detecte reservas grandes y que el resumen teórico
calcule bien el cociente. Complejidad: O(V + E) por cada subgrafo elegido.
"""

import pytest

from benchmarks.correr import resumen_teorico
from benchmarks.medicion import info_maquina, medir_memoria, medir_tiempo, subgrafo_bfs
from src.structure import tarjan_scc
from src.traversal import alcanzables


@pytest.fixture(scope="module")
def gigante(grafo_real):
    return tarjan_scc(grafo_real).gigante


@pytest.mark.parametrize("n", [10, 100, 1000])
def test_subgrafo_bfs(grafo_real, gigante, n):
    sub, inicio = subgrafo_bfs(grafo_real, n, gigante)
    assert sub.num_nodos() == n and inicio in sub
    assert sub.num_aristas() >= n - 1                    # al menos el árbol BFS
    assert alcanzables(sub, inicio) == set(sub.nodos())  # todos alcanzables
    sub2, inicio2 = subgrafo_bfs(grafo_real, n, gigante)
    assert inicio2 == inicio and set(sub2.nodos()) == set(sub.nodos())   # reproducible


def test_medir_tiempo_y_memoria():
    mediana, tiempos = medir_tiempo(lambda: sum(range(1000)), corridas=3)
    assert len(tiempos) == 3 and min(tiempos) <= mediana <= max(tiempos)
    assert medir_memoria(lambda: [0] * 100_000) >= 100_000 * 8 * 0.9   # ~800 KB de lista


def test_info_maquina():
    assert {"sistema", "procesador", "python", "fecha"} <= set(info_maquina())


def test_resumen_teorico_cociente():
    filas = [{"algoritmo": "BFS", "complejidad": "V + E", "V": v, "ns_por_operacion": r}
             for v, r in [(10, 99.0), (100, 10.0), (1000, 20.0)]]
    (fila,) = resumen_teorico(filas, [])
    assert fila["tamanos"] == "100 1000"          # V = 10 se ignora
    assert fila["cociente_max_min"] == 2.0 and fila["lectura"] == "aprox. constante"
