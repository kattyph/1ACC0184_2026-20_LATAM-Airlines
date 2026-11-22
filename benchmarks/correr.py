"""
correr.py - Benchmark de escalabilidad (grafos y TSP) con tiempo y memoria.

Uso (desde la raíz del proyecto):
    python -m benchmarks.correr            completo (~5 minutos) -> benchmarks/
    python -m benchmarks.correr --rapido   versión corta (~1,5 min) -> benchmarks/rapido/
                                           (nunca sobrescribe los resultados completos)

Qué mide
--------
1. Algoritmos de grafos sobre subgrafos de 10, 100 y 1 000 aeropuertos (elegidos con
   medicion.subgrafo_bfs, semilla 2026) y sobre la red completa (3 133) como
   referencia: BFS, DFS, Dijkstra, Tarjan, UFDS, Kruskal, Prim, DP multicriterio
   (K = 7 capas) y consultas de divide y vencerás por regiones (con su preproceso y
   el trabajo comparado con Dijkstra, en divide_venceras.csv).
   Floyd-Warshall solo con 10, 100 y el subgrafo de Sudamérica (306): es O(V³), con
   1 000 nodos serían 10⁹ pasos del bucle interno (varios minutos en Python puro) y
   con la red completa ~3·10¹⁰.
1b. DP multicriterio vs. backtracking con límite de escalas, para L = 0..4 escalas,
   sobre pares de la red completa (multicriterio.csv).
2. TSP (itinerario multicidad): Held-Karp con n = 2..16, fuerza bruta y
   backtracking con n <= 9 y la heurística en todos los n. Cada n se repite con
   varias semillas (aeropuertos distintos de la componente gigante) para medir la
   brecha de la heurística frente al óptimo.
3. Tiempo: mediana de varias corridas tras una de calentamiento.
   Memoria: pico con tracemalloc, en una corrida aparte.
4. Teórico vs. empírico: para cada medición se calcula
       ns_por_operacion = tiempo (ns) / f(tamaño)
   donde f es la complejidad teórica (por ejemplo (V+E)·log₂V para Dijkstra).
   Si la complejidad describe bien al algoritmo, ese cociente es aproximadamente
   constante al crecer el tamaño (solo cambia la constante oculta en la O grande).

Salidas en benchmarks/ (o benchmarks/rapido/ con --rapido)
-----------------------------------------------------------
  escalabilidad_grafos.csv, divide_venceras.csv, multicriterio.csv, tsp_tiempos.csv,
  tsp_brecha_heuristica.csv, memoria.csv, resumen_teorico.csv, maquina.json y los
  gráficos PNG.
"""

import argparse
import csv
import json
import logging
import math
import random
import statistics
import time
from pathlib import Path

from benchmarks.graficos import generar_graficos
from benchmarks.medicion import info_maquina, medir_memoria, medir_tiempo, subgrafo_bfs
from src.data_loader import obtener_dataset
from src.divide_conquer import DivideVenceras, regiones_por_zona
from src.graph import RECTANGULO_SUDAMERICA, construir_grafo, nodos_en_rectangulo
from src.multicriterio import backtracking_limite, dp_por_capas, frente_pareto
from src.shortest_path import dijkstra, floyd_warshall, matriz_caminos_minimos
from src.structure import (componentes_conexas_ufds, conexiones_no_dirigidas, kruskal, prim,
                           tarjan_scc)
from src.traversal import bfs, dfs
from src.tsp import backtracking, fuerza_bruta, held_karp, heuristica

DIR = Path(__file__).resolve().parent
log = logging.getLogger(__name__)

CONFIGURACION = {
    "completo": {"corridas": 7, "corridas_fw": 3, "tsp_n": range(2, 17),
                 "semillas_tsp": (1, 2, 3, 4, 5), "corridas_tsp": 3,
                 "pares_dc": 40, "pares_mc": 15, "limites_mc": range(0, 5)},
    "rapido": {"corridas": 3, "corridas_fw": 1, "tsp_n": range(2, 13),
               "semillas_tsp": (1, 2), "corridas_tsp": 1,
               "pares_dc": 15, "pares_mc": 6, "limites_mc": range(0, 3)},
}
K_DP = 7                          # capas de la DP multicriterio en el benchmark (6 escalas)
TAMANOS = (10, 100, 1000)
TAMANOS_FW = (10, 100)            # + Sudamérica (306)
MAX_N_EXHAUSTIVO = 9              # fuerza bruta y backtracking


# ======================================================================================
# Complejidades teóricas: f(tamaño) que se usa en el cociente ns / f
# ======================================================================================
def _log2(x):
    return math.log2(max(x, 2))   # evita log(0) y log(1) = 0 en subgrafos diminutos


# nombre -> (expresión legible, función de (V, E, E') -> número de "operaciones")
TEORIA_GRAFOS = {
    "BFS": ("V + E", lambda v, e, ep: v + e),
    "DFS": ("V + E", lambda v, e, ep: v + e),
    "Dijkstra": ("(V + E)·log₂V", lambda v, e, ep: (v + e) * _log2(v)),
    "Tarjan (SCC)": ("V + E", lambda v, e, ep: v + e),
    "UFDS": ("V + E (α ≈ constante)", lambda v, e, ep: v + e),
    "Kruskal": ("E'·log₂E'", lambda v, e, ep: max(ep, 1) * _log2(ep)),
    "Prim": ("E'·log₂E'", lambda v, e, ep: max(ep, 1) * _log2(ep)),
    "Floyd-Warshall": ("V³", lambda v, e, ep: v ** 3),
    "DP multicriterio (K=7)": ("K·(V + E)", lambda v, e, ep: K_DP * (v + e)),
    "Divide y vencerás (consulta)": ("(V + E)·log₂V peor caso", lambda v, e, ep: (v + e) * _log2(v)),
}

# nombre -> (expresión, f(n))
TEORIA_TSP = {
    "Fuerza bruta": ("n!", math.factorial),
    "Backtracking": ("n! (peor caso)", math.factorial),
    "Held-Karp": ("n²·2ⁿ", lambda n: n * n * 2 ** n),
    "Heurística": ("n³ (por pasada de 2-opt)", lambda n: n ** 3),
}


# ======================================================================================
# 1. Algoritmos de grafos
# ======================================================================================
def _tareas_grafo(g, inicio, conexiones):
    """Funciones sin argumentos (lambdas) listas para medir sobre un subgrafo."""
    nodos = g.nodos()
    return {
        "BFS": lambda: bfs(g, inicio),
        "DFS": lambda: dfs(g, inicio),
        "Dijkstra": lambda: dijkstra(g, inicio),
        "Tarjan (SCC)": lambda: tarjan_scc(g),
        "UFDS": lambda: componentes_conexas_ufds(g),
        # Las conexiones no dirigidas se calculan antes: se mide solo el algoritmo.
        "Kruskal": lambda: kruskal(nodos, conexiones),
        "Prim": lambda: prim(nodos, conexiones),
        "DP multicriterio (K=7)": lambda: dp_por_capas(g, inicio, K_DP),
    }


def _fila_grafo(nombre_alg, nombre_sub, g, conexiones, mediana, tiempos):
    v, e, ep = g.num_nodos(), g.num_aristas(), len(conexiones)
    expresion, f = TEORIA_GRAFOS[nombre_alg]
    operaciones = f(v, e, ep)
    return {
        "algoritmo": nombre_alg, "subgrafo": nombre_sub, "V": v, "E": e, "E_no_dirigidas": ep,
        "tiempo_ms": round(mediana * 1e3, 4),
        "tiempo_min_ms": round(min(tiempos) * 1e3, 4),
        "tiempo_max_ms": round(max(tiempos) * 1e3, 4),
        "corridas": len(tiempos),
        "complejidad": expresion,
        "operaciones_teoricas": round(operaciones, 1),
        "ns_por_operacion": round(mediana * 1e9 / operaciones, 3),
    }


def benchmark_grafos(grafo, aeropuertos, cfg, registrar):
    """Mide todos los algoritmos de grafos. Devuelve (filas_tiempo, filas_memoria)."""
    gigante = tarjan_scc(grafo).gigante
    subgrafos = []
    for n in TAMANOS:
        sub, inicio = subgrafo_bfs(grafo, n, gigante)
        subgrafos.append((f"BFS-{n}", sub, inicio))
    # Red completa como referencia (inicio: el mismo criterio con semilla fija).
    _, inicio_red = subgrafo_bfs(grafo, 1, gigante)
    subgrafos.append(("Red completa", grafo, inicio_red))

    filas, memoria = [], []
    for nombre_sub, g, inicio in subgrafos:
        conexiones = conexiones_no_dirigidas(g)
        registrar(f"  {nombre_sub}: V={g.num_nodos()}, E={g.num_aristas()}")
        for alg, tarea in _tareas_grafo(g, inicio, conexiones).items():
            mediana, tiempos = medir_tiempo(tarea, corridas=cfg["corridas"])
            filas.append(_fila_grafo(alg, nombre_sub, g, conexiones, mediana, tiempos))
            memoria.append({"area": "Grafos", "algoritmo": alg, "instancia": nombre_sub,
                            "tamano": g.num_nodos(), "pico_kib": round(medir_memoria(tarea) / 1024, 1)})

    # Floyd-Warshall: 10, 100 y Sudamérica (306). No se corre con 1 000 (O(V³)).
    sudamerica = grafo.subgrafo(nodos_en_rectangulo(aeropuertos, RECTANGULO_SUDAMERICA))
    casos_fw = [(nombre, g) for nombre, g, _ in subgrafos if g.num_nodos() in TAMANOS_FW]
    casos_fw.append(("Sudamérica", sudamerica))
    for nombre_sub, g in casos_fw:
        registrar(f"  Floyd-Warshall {nombre_sub}: V={g.num_nodos()}")
        tarea = lambda g=g: floyd_warshall(g)   # noqa: E731 (g fijo en cada vuelta)
        mediana, tiempos = medir_tiempo(tarea, corridas=cfg["corridas_fw"],
                                        calentamiento=1 if g.num_nodos() <= 100 else 0)
        filas.append(_fila_grafo("Floyd-Warshall", nombre_sub, g, conexiones_no_dirigidas(g),
                                 mediana, tiempos))
        memoria.append({"area": "Grafos", "algoritmo": "Floyd-Warshall", "instancia": nombre_sub,
                        "tamano": g.num_nodos(), "pico_kib": round(medir_memoria(tarea) / 1024, 1)})

    # Divide y vencerás por regiones: preproceso una vez + consultas vs. Dijkstra.
    filas_dc = []
    region_de = regiones_por_zona(aeropuertos)
    for nombre_sub, g, _inicio in subgrafos:
        registrar(f"  Divide y vencerás {nombre_sub}")
        fila_dc, fila_t, fila_m = _benchmark_divide(g, nombre_sub, region_de, cfg)
        filas_dc.append(fila_dc)
        filas.append(fila_t)
        memoria.append(fila_m)
    return filas, memoria, filas_dc


def _benchmark_divide(g, nombre_sub, region_de, cfg):
    """
    Mide divide y vencerás sobre un subgrafo:
    - preproceso (una corrida: se hace una sola vez por servidor);
    - consultas: tiempo por consulta (mediana de varias corridas del lote de pares)
      frente a Dijkstra con corte en el destino sobre el mismo subgrafo;
    - trabajo (nodos definitivos y aristas revisadas) y verificación de exactitud.
    """
    inicio = time.perf_counter()
    dv = DivideVenceras(g, {u: region_de[u] for u in g.nodos()})
    t_pre = time.perf_counter() - inicio
    nodos = sorted(g.nodos())
    rnd = random.Random(2026)
    pares = [tuple(rnd.sample(nodos, 2)) for _ in range(cfg["pares_dc"])]

    consulta = lambda: [dv.ruta(o, d) for o, d in pares]            # noqa: E731
    completo = lambda: [dijkstra(g, o, d) for o, d in pares]        # noqa: E731
    med_dc, tiempos_dc = medir_tiempo(consulta, corridas=cfg["corridas"])
    med_dj, _ = medir_tiempo(completo, corridas=cfg["corridas"])

    trabajo_dc, trabajo_dj, exactos = {}, {}, 0
    for o, d in pares:
        r = dv.ruta(o, d)
        for k, v in r.trabajo.items():
            trabajo_dc[k] = trabajo_dc.get(k, 0) + v
        c = {}
        dist, _ = dijkstra(g, o, d, contador=c)
        for k, v in c.items():
            trabajo_dj[k] = trabajo_dj.get(k, 0) + v
        esperado = dist.get(d, math.inf)
        exactos += (r.km == esperado) or abs(r.km - esperado) <= 1e-6 * max(1.0, esperado)
    p = len(pares)
    res = dv.resumen()
    fila_dc = {
        "subgrafo": nombre_sub, "V": g.num_nodos(), "E": g.num_aristas(),
        "regiones": len(res["regiones"]), "nodos_enlace": res["nodos_enlace"],
        "aristas_enlace": res["aristas_enlace"], "atajos_podados": res["atajos_podados"],
        "preproceso_ms": round(t_pre * 1e3, 2), "pares": p,
        "consulta_ms": round(med_dc * 1e3 / p, 4), "dijkstra_ms": round(med_dj * 1e3 / p, 4),
        "nodos_dc": round(trabajo_dc.get("nodos", 0) / p, 1),
        "nodos_dijkstra": round(trabajo_dj.get("nodos", 0) / p, 1),
        "relajaciones_dc": round(trabajo_dc.get("relajaciones", 0) / p, 1),
        "relajaciones_dijkstra": round(trabajo_dj.get("relajaciones", 0) / p, 1),
        "exactos": f"{exactos}/{p}",
    }
    fila_t = _fila_grafo("Divide y vencerás (consulta)", nombre_sub, g, conexiones_no_dirigidas(g),
                         med_dc / p, [x / p for x in tiempos_dc])
    fila_m = {"area": "Grafos", "algoritmo": "Divide y vencerás (consulta)", "instancia": nombre_sub,
              "tamano": g.num_nodos(),
              "pico_kib": round(medir_memoria(lambda: dv.ruta(*pares[0])) / 1024, 1)}
    return fila_dc, fila_t, fila_m


# ======================================================================================
# 1b. DP multicriterio vs. backtracking con límite de escalas (red completa)
# ======================================================================================
def benchmark_multicriterio(grafo, aeropuertos, cfg, registrar):
    """
    Para cada límite L de escalas: tiempo por par de la DP (frente de Pareto con
    K = L + 1 capas) y del backtracking con límite, nodos que explora el backtracking
    y si ambos dan la misma distancia. Pares al azar de la componente gigante.
    """
    gigante = sorted(tarjan_scc(grafo).gigante)
    rnd = random.Random(11)
    pares = [tuple(rnd.sample(gigante, 2)) for _ in range(cfg["pares_mc"])]
    coords = {i: (a.latitud, a.longitud) for i, a in aeropuertos.items()}
    v, e = grafo.num_nodos(), grafo.num_aristas()
    filas = []
    for limite in cfg["limites_mc"]:
        registrar(f"  Multicriterio L={limite}")
        dp = lambda L=limite: [frente_pareto(grafo, o, d, L) for o, d in pares]                   # noqa: E731
        bt = lambda L=limite: [backtracking_limite(grafo, o, d, L, coords) for o, d in pares]     # noqa: E731
        med_dp, _ = medir_tiempo(dp, corridas=max(1, cfg["corridas"] // 2))
        med_bt, _ = medir_tiempo(bt, corridas=max(1, cfg["corridas"] // 2))
        res_dp, res_bt = dp(), bt()
        coinciden = 0
        for a, b in zip(res_dp, res_bt):
            km_dp = a.frente[-1]["km"] if a.frente else math.inf
            coinciden += (km_dp == b.km) or abs(km_dp - b.km) <= 1e-6
        k = limite + 1
        filas.append({
            "max_escalas": limite, "K": k, "pares": len(pares),
            "dp_ms_por_par": round(med_dp * 1e3 / len(pares), 4),
            "backtracking_ms_por_par": round(med_bt * 1e3 / len(pares), 4),
            "backtracking_nodos_promedio": round(sum(b.nodos_explorados for b in res_bt) / len(pares), 1),
            "pares_con_ruta": sum(1 for b in res_bt if b.camino is not None),
            "coinciden": f"{coinciden}/{len(pares)}",
            "complejidad_dp": "K·(V + E)",
            "ns_por_operacion_dp": round(med_dp * 1e9 / len(pares) / (k * (v + e)), 3),
            "complejidad_backtracking": "O(Δ^(L+1)) peor caso",
        })
    return filas


# ======================================================================================
# 2. TSP
# ======================================================================================
def _instancia_tsp(grafo, gigante, n, semilla):
    """n aeropuertos al azar de la componente gigante (todos mutuamente alcanzables)."""
    elegidos = random.Random(semilla * 1000 + n).sample(sorted(gigante), n)
    inicio = time.perf_counter()
    matriz = matriz_caminos_minimos(grafo, elegidos)
    return matriz.dist, time.perf_counter() - inicio


def benchmark_tsp(grafo, cfg, registrar):
    """Devuelve (filas_tiempo, filas_brecha, filas_memoria)."""
    gigante = tarjan_scc(grafo).gigante
    algoritmos = {"Fuerza bruta": fuerza_bruta, "Backtracking": backtracking,
                  "Held-Karp": held_karp, "Heurística": heuristica}
    tiempos = {}       # (algoritmo, n) -> lista de medianas por semilla
    trabajo = {}       # (algoritmo, n) -> lista de "evaluados" por semilla
    brechas = {}       # n -> lista de brechas (%) por semilla
    memoria = []

    for n in cfg["tsp_n"]:
        registrar(f"  TSP n={n}")
        for i, semilla in enumerate(cfg["semillas_tsp"]):
            dist, t_matriz = _instancia_tsp(grafo, gigante, n, semilla)
            tiempos.setdefault(("Matriz (n·Dijkstra)", n), []).append(t_matriz)
            costos = {}
            for nombre, alg in algoritmos.items():
                if nombre in ("Fuerza bruta", "Backtracking") and n > MAX_N_EXHAUSTIVO:
                    continue
                tarea = lambda alg=alg, dist=dist: alg(dist)   # noqa: E731
                mediana, _ = medir_tiempo(tarea, corridas=cfg["corridas_tsp"])
                sol = tarea()
                costos[nombre] = sol.costo
                tiempos.setdefault((nombre, n), []).append(mediana)
                trabajo.setdefault((nombre, n), []).append(sol.evaluados)
                if i == 0:   # memoria: una semilla por n basta (no depende de los datos)
                    memoria.append({"area": "TSP", "algoritmo": nombre, "instancia": f"n={n}",
                                    "tamano": n, "pico_kib": round(medir_memoria(tarea) / 1024, 1)})
            optimo = costos["Held-Karp"]
            brechas.setdefault(n, []).append(100 * (costos["Heurística"] / optimo - 1) if optimo else 0.0)

    filas = []
    for (nombre, n), lista in tiempos.items():
        med = statistics.median(lista)
        fila = {"algoritmo": nombre, "n": n, "semillas": len(lista),
                "tiempo_ms": round(med * 1e3, 4),
                "tiempo_min_ms": round(min(lista) * 1e3, 4),
                "tiempo_max_ms": round(max(lista) * 1e3, 4)}
        if nombre in TEORIA_TSP:
            expresion, f = TEORIA_TSP[nombre]
            evaluados = statistics.median(trabajo[(nombre, n)])
            fila.update({"trabajo_mediana": evaluados, "complejidad": expresion,
                         "operaciones_teoricas": f(n),
                         "ns_por_operacion": round(med * 1e9 / f(n), 3),
                         "ns_por_unidad_trabajo": round(med * 1e9 / max(evaluados, 1), 3)})
        else:
            fila.update({"trabajo_mediana": "", "complejidad": "n·(V+E)·log V",
                         "operaciones_teoricas": "", "ns_por_operacion": "",
                         "ns_por_unidad_trabajo": ""})
        filas.append(fila)
    filas.sort(key=lambda f: (f["algoritmo"], f["n"]))

    filas_brecha = [{"n": n, "semillas": len(b),
                     "brecha_media_pct": round(statistics.mean(b), 3),
                     "brecha_max_pct": round(max(b), 3),
                     "veces_optima": sum(1 for x in b if x < 1e-9)}
                    for n, b in sorted(brechas.items())]
    return filas, filas_brecha, memoria


# ======================================================================================
# 3. Teórico vs. empírico
# ======================================================================================
def resumen_teorico(filas_grafos, filas_tsp):
    """
    Para cada algoritmo, cuánto varía ns_por_operacion entre tamaños. Se ignoran
    los tamaños muy pequeños (V < 100 en grafos, n < 8 en TSP), donde dominan los
    costos fijos de Python (llamar funciones, crear diccionarios) y no la parte que
    crece. Cociente = máximo / mínimo: cerca de 1 = la complejidad describe bien el
    crecimiento observado.
    """
    grupos = {}
    for f in filas_grafos:
        if f["V"] >= 100:
            grupos.setdefault(("Grafos", f["algoritmo"], f["complejidad"]), []).append(
                (f["V"], f["ns_por_operacion"]))
    for f in filas_tsp:
        if f["n"] >= 8 and f["ns_por_operacion"] != "":
            grupos.setdefault(("TSP", f["algoritmo"], f["complejidad"]), []).append(
                (f["n"], f["ns_por_operacion"]))
    filas = []
    for (area, alg, expr), valores in grupos.items():
        razones = [r for _, r in valores if r > 0]
        if len(razones) < 2:
            continue
        cociente = max(razones) / min(razones)
        if alg == "Backtracking":
            # n! es su PEOR caso: con poda el cociente tiempo / n! va bajando con n.
            lectura = "decrece con n: la poda evita gran parte del árbol (n! es el peor caso)"
        elif cociente <= 3:
            lectura = "aprox. constante"
        else:
            lectura = "varía: ver notas"
        filas.append({
            "area": area, "algoritmo": alg, "complejidad": expr,
            "tamanos": " ".join(str(t) for t, _ in sorted(valores)),
            "ns_por_op_min": round(min(razones), 3), "ns_por_op_max": round(max(razones), 3),
            "cociente_max_min": round(cociente, 2),
            "lectura": lectura,
        })
    return filas


# ======================================================================================
# Salida
# ======================================================================================
def escribir_csv(directorio, nombre, filas):
    if not filas:
        return
    with open(directorio / nombre, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0].keys()))
        w.writeheader()
        w.writerows(filas)


def main(argumentos=None):
    p = argparse.ArgumentParser(description="Benchmark de escalabilidad")
    p.add_argument("--rapido", action="store_true", help="versión corta (~1 minuto)")
    args = p.parse_args(argumentos)
    modo = "rapido" if args.rapido else "completo"
    cfg = CONFIGURACION[modo]
    # La versión rápida escribe en benchmarks/rapido/ para no pisar nunca los resultados
    # de la corrida completa (que son los que muestra la app y cita el informe).
    salida = DIR / "rapido" if args.rapido else DIR
    salida.mkdir(exist_ok=True)
    inicio = time.perf_counter()

    def registrar(texto):
        """Mensaje de avance con el tiempo transcurrido (se muestra con logging)."""
        log.info("[%6.1f s] %s", time.perf_counter() - inicio, texto)

    dataset = obtener_dataset()
    grafo = construir_grafo(dataset)
    registrar(f"Benchmark {modo}: grafos")
    filas_grafos, mem_grafos, filas_dc = benchmark_grafos(grafo, dataset.aeropuertos, cfg, registrar)
    registrar("DP multicriterio y backtracking con límite")
    filas_mc = benchmark_multicriterio(grafo, dataset.aeropuertos, cfg, registrar)
    registrar("TSP")
    filas_tsp, filas_brecha, mem_tsp = benchmark_tsp(grafo, cfg, registrar)
    resumen = resumen_teorico(filas_grafos, filas_tsp)

    escribir_csv(salida, "escalabilidad_grafos.csv", filas_grafos)
    escribir_csv(salida, "divide_venceras.csv", filas_dc)
    escribir_csv(salida, "multicriterio.csv", filas_mc)
    escribir_csv(salida, "tsp_tiempos.csv", filas_tsp)
    escribir_csv(salida, "tsp_brecha_heuristica.csv", filas_brecha)
    escribir_csv(salida, "memoria.csv", mem_grafos + mem_tsp)
    escribir_csv(salida, "resumen_teorico.csv", resumen)
    registrar("Gráficos")
    generar_graficos(salida, filas_grafos, filas_tsp, filas_brecha, mem_grafos + mem_tsp, resumen)

    maquina = info_maquina()
    maquina.update({"modo": modo, "duracion_s": round(time.perf_counter() - inicio, 1),
                    "configuracion": {k: (list(v) if isinstance(v, (range, tuple)) else v)
                                      for k, v in cfg.items()},
                    "semilla_subgrafos": 2026})
    with open(salida / "maquina.json", "w", encoding="utf-8") as f:
        json.dump(maquina, f, ensure_ascii=False, indent=2)
    registrar(f"Listo. Resultados en {salida}")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
