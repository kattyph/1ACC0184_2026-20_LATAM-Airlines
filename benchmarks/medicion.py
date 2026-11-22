"""
medicion.py - Herramientas de medición del benchmark.

Qué hace
--------
1. medir_tiempo: corre una función varias veces y devuelve la MEDIANA del tiempo
   (time.perf_counter). Antes hace corridas de calentamiento (la primera corrida
   suele ser más lenta por cachés del procesador y del intérprete) y desactiva el
   recolector de basura durante cada corrida, para que una pausa del recolector no
   se sume al tiempo de un algoritmo que no la causó. Se usa la mediana y no el
   promedio porque una sola corrida interrumpida por el sistema operativo movería
   mucho el promedio.
2. medir_memoria: corre la función UNA vez con tracemalloc y devuelve el PICO de
   memoria reservada durante la llamada. Se hace en una corrida separada porque
   tracemalloc registra cada reserva de memoria y vuelve el código varias veces
   más lento: si se midiera el tiempo al mismo tiempo, el tiempo saldría inflado.
   El grafo ya construido no se cuenta (se creó antes de iniciar tracemalloc):
   se mide solo la memoria extra que necesita el algoritmo.
3. subgrafo_bfs: elige de forma reproducible un subgrafo de n aeropuertos.
4. info_maquina: CPU, sistema operativo y versión de Python, para reportar dónde
   se midió.

Cómo se eligen los subgrafos (reproducible)
-------------------------------------------
Elegir n aeropuertos al azar daría subgrafos casi sin aristas (la densidad de la
red es 0,36 %), y medir BFS o Dijkstra sobre nodos sueltos no tendría sentido.
Por eso:
  a) con una semilla fija se elige un aeropuerto de inicio al azar dentro de la
     componente fuertemente conexa gigante (3 063 aeropuertos);
  b) se hace BFS desde ese inicio y se toman los PRIMEROS n aeropuertos en el orden
     en que BFS los descubre;
  c) se usa el subgrafo inducido por esos n aeropuertos.
Así el subgrafo es una "región" conectada de la red real. Además, como el padre BFS
de cada aeropuerto fue descubierto antes que él, también está dentro del subgrafo:
desde el inicio se alcanzan los n aeropuertos, y BFS, DFS y Dijkstra recorren todo.

Complejidad
-----------
- medir_tiempo: (calentamiento + corridas) · costo de la función.
- medir_memoria: una corrida (más lenta por tracemalloc).
- subgrafo_bfs: O(V + E) por el BFS + O(n + aristas del subgrafo).
"""

import gc
import os
import platform
import random
import statistics
import sys
import time
import tracemalloc
from datetime import datetime

from src.traversal import bfs

SEMILLA_SUBGRAFOS = 2026


def medir_tiempo(funcion, corridas=5, calentamiento=1):
    """
    Devuelve (mediana_en_segundos, lista_de_tiempos).
    gc.disable() durante cada corrida; se vuelve a activar siempre (finally).
    """
    for _ in range(calentamiento):
        funcion()
    tiempos = []
    for _ in range(corridas):
        gc.collect()                 # empieza cada corrida con la memoria "limpia"
        gc.disable()
        try:
            inicio = time.perf_counter()
            funcion()
            tiempos.append(time.perf_counter() - inicio)
        finally:
            gc.enable()
    return statistics.median(tiempos), tiempos


def medir_memoria(funcion):
    """Pico de memoria (bytes) reservada durante una llamada a la función."""
    gc.collect()
    tracemalloc.start()
    try:
        tracemalloc.reset_peak()
        funcion()
        _actual, pico = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return pico


def subgrafo_bfs(grafo, n, candidatos_inicio, semilla=SEMILLA_SUBGRAFOS):
    """
    Subgrafo inducido por los primeros n aeropuertos que descubre un BFS desde un
    inicio elegido al azar (con semilla) entre "candidatos_inicio".
    Devuelve (subgrafo, inicio).
    """
    inicio = random.Random(semilla).choice(sorted(candidatos_inicio))
    nivel, _ = bfs(grafo, inicio)
    # Los diccionarios de Python conservan el orden de inserción: el orden de las
    # claves de "nivel" es exactamente el orden en que BFS descubrió cada nodo.
    elegidos = list(nivel)[:n]
    if len(elegidos) < n:
        raise ValueError(f"Desde {inicio} solo se alcanzan {len(elegidos)} aeropuertos")
    return grafo.subgrafo(elegidos), inicio


def info_maquina():
    """Datos del equipo donde se corrió el benchmark."""
    return {
        "fecha": datetime.now().isoformat(timespec="seconds"),
        "sistema": platform.platform(),
        "procesador": platform.processor() or platform.machine(),
        "nucleos_logicos": os.cpu_count(),
        "python": sys.version.split()[0],
        "implementacion": platform.python_implementation(),
    }
