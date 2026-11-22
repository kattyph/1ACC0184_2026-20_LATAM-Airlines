"""
graficos.py - Gráficos PNG del benchmark (matplotlib).

Genera, con etiquetas en español y unidades:
  grafos_tiempo.png       tiempo vs. número de nodos, escala log-log.
                          En log-log, un algoritmo O(V^k) se ve como una recta de
                          pendiente k: BFS/DFS (~1) y Floyd-Warshall (~3) se distinguen
                          a simple vista.
  tsp_tiempo.png          tiempo vs. n, eje y logarítmico (semilogarítmico): un
                          crecimiento exponencial (2ⁿ) se ve como una recta y el
                          factorial (n!) como una curva que se empina cada vez más.
  razon_teorica.png       ns por operación teórica vs. tamaño (teórico vs. empírico):
                          una línea casi horizontal significa que la complejidad
                          describe bien al algoritmo.
  memoria.png             pico de memoria (tracemalloc) en grafos y en TSP.
  brecha_heuristica.png   cuánto se aleja la heurística del óptimo de Held-Karp.

matplotlib se usa solo para dibujar; ningún algoritmo depende de él.
Complejidad: proporcional al número de puntos dibujados (despreciable).
"""

import matplotlib

matplotlib.use("Agg")   # dibuja en archivos, sin abrir ventanas (sirve en servidores)
import matplotlib.pyplot as plt  # noqa: E402

MARCADORES = "osD^v<>Px*"


def _series(filas, clave_x, filtro=None):
    """Agrupa filas por algoritmo: {algoritmo: ([x...], [fila...])} ordenadas por x."""
    series = {}
    for f in filas:
        if filtro and not filtro(f):
            continue
        series.setdefault(f["algoritmo"], []).append(f)
    return {alg: sorted(fs, key=lambda f: f[clave_x]) for alg, fs in series.items()}


def _guardar(fig, ruta):
    fig.tight_layout()
    fig.savefig(ruta, dpi=130)
    plt.close(fig)


def grafico_grafos(directorio, filas):
    fig, ax = plt.subplots(figsize=(8, 5))
    for i, (alg, fs) in enumerate(_series(filas, "V").items()):
        ax.plot([f["V"] for f in fs], [f["tiempo_ms"] for f in fs],
                marker=MARCADORES[i % len(MARCADORES)], label=alg)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("Número de aeropuertos V (escala log)")
    ax.set_ylabel("Tiempo (ms, escala log, mediana)")
    ax.set_title("Algoritmos de grafos: tiempo vs. tamaño del subgrafo")
    ax.grid(True, which="both", alpha=0.3)
    ax.legend(fontsize=8)
    _guardar(fig, directorio / "grafos_tiempo.png")


def grafico_tsp(directorio, filas):
    fig, ax = plt.subplots(figsize=(8, 5))
    orden = ["Fuerza bruta", "Backtracking", "Held-Karp", "Heurística"]
    series = _series(filas, "n")
    for i, alg in enumerate(orden):
        if alg in series:
            fs = series[alg]
            ax.plot([f["n"] for f in fs], [f["tiempo_ms"] for f in fs],
                    marker=MARCADORES[i], label=alg)
    ax.set_yscale("log")
    ax.set_xlabel("Número de aeropuertos del itinerario n")
    ax.set_ylabel("Tiempo (ms, escala log, mediana entre semillas)")
    ax.set_title("Itinerario multicidad (TSP): tiempo vs. n")
    ax.grid(True, which="both", alpha=0.3)
    ax.legend()
    _guardar(fig, directorio / "tsp_tiempo.png")


def grafico_razon(directorio, filas_grafos, filas_tsp):
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 4.8))
    for i, (alg, fs) in enumerate(_series(filas_grafos, "V").items()):
        a1.plot([f["V"] for f in fs], [f["ns_por_operacion"] for f in fs],
                marker=MARCADORES[i % len(MARCADORES)], label=alg)
    a1.set_xscale("log")
    a1.set_yscale("log")
    a1.set_xlabel("Número de aeropuertos V (escala log)")
    a1.set_ylabel("ns por operación teórica (escala log)")
    a1.set_title("Grafos: tiempo / complejidad teórica")
    a1.grid(True, which="both", alpha=0.3)
    a1.legend(fontsize=7)

    series = _series(filas_tsp, "n", lambda f: f["ns_por_operacion"] != "")
    for i, (alg, fs) in enumerate(series.items()):
        a2.plot([f["n"] for f in fs], [f["ns_por_operacion"] for f in fs],
                marker=MARCADORES[i % len(MARCADORES)], label=alg)
    a2.set_yscale("log")
    a2.set_xlabel("n")
    a2.set_ylabel("ns por operación teórica (escala log)")
    a2.set_title("TSP: tiempo / complejidad teórica")
    a2.grid(True, which="both", alpha=0.3)
    a2.legend(fontsize=8)
    _guardar(fig, directorio / "razon_teorica.png")


def grafico_memoria(directorio, memoria):
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 4.8))
    grafos = [m for m in memoria if m["area"] == "Grafos"]
    for i, (alg, fs) in enumerate(_series(grafos, "tamano").items()):
        a1.plot([f["tamano"] for f in fs], [f["pico_kib"] for f in fs],
                marker=MARCADORES[i % len(MARCADORES)], label=alg)
    a1.set_xscale("log")
    a1.set_yscale("log")
    a1.set_xlabel("Número de aeropuertos V (escala log)")
    a1.set_ylabel("Pico de memoria (KiB, escala log)")
    a1.set_title("Grafos: memoria adicional (tracemalloc)")
    a1.grid(True, which="both", alpha=0.3)
    a1.legend(fontsize=7)

    tsp = [m for m in memoria if m["area"] == "TSP"]
    for i, (alg, fs) in enumerate(_series(tsp, "tamano").items()):
        a2.plot([f["tamano"] for f in fs], [f["pico_kib"] for f in fs],
                marker=MARCADORES[i % len(MARCADORES)], label=alg)
    a2.set_yscale("log")
    a2.set_xlabel("n")
    a2.set_ylabel("Pico de memoria (KiB, escala log)")
    a2.set_title("TSP: memoria adicional (tracemalloc)")
    a2.grid(True, which="both", alpha=0.3)
    a2.legend(fontsize=8)
    _guardar(fig, directorio / "memoria.png")


def grafico_brecha(directorio, filas):
    fig, ax = plt.subplots(figsize=(8, 4.5))
    ns = [f["n"] for f in filas]
    ax.bar(ns, [f["brecha_media_pct"] for f in filas], color="#fd7e14", alpha=0.8,
           label="Brecha media")
    ax.plot(ns, [f["brecha_max_pct"] for f in filas], "kv", label="Brecha máxima")
    ax.set_xlabel("Número de aeropuertos del itinerario n")
    ax.set_ylabel("Exceso sobre el óptimo (%)")
    semillas = filas[0]["semillas"] if filas else 0
    ax.set_title(f"Heurística (vecino más cercano + 2-opt) vs. Held-Karp ({semillas} semillas por n)")
    ax.grid(True, axis="y", alpha=0.3)
    ax.legend()
    _guardar(fig, directorio / "brecha_heuristica.png")


def generar_graficos(directorio, filas_grafos, filas_tsp, filas_brecha, memoria, _resumen):
    grafico_grafos(directorio, filas_grafos)
    grafico_tsp(directorio, filas_tsp)
    grafico_razon(directorio, filas_grafos, filas_tsp)
    grafico_memoria(directorio, memoria)
    grafico_brecha(directorio, filas_brecha)
