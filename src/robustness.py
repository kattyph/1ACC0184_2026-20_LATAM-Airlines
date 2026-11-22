"""
robustness.py - Análisis de robustez: ¿cuánto depende la red de sus hubs?

Es el aporte propio del informe (sección 4.2): retirar los hubs de mayor grado y
recalcular las escalas mínimas con BFS, comparando la red antes y después.

Método
------
1. Se fija una MUESTRA de pares origen-destino con semilla fija (la misma muestra
   para todos los experimentos, así los resultados son comparables).
   - Se eligen NUM_ORIGENES orígenes al azar y, para cada uno, DESTINOS_POR_ORIGEN
     destinos al azar. Agrupar por origen permite resolver todos los destinos de un
     origen con un solo BFS en vez de un BFS por par.
   - La muestra EXCLUYE todos los aeropuertos que se retiran en algún experimento
     (los hubs y los elegidos al azar con cualquiera de las semillas). Si se
     incluyeran, un par "LIM -> FRA" se perdería solo porque FRA ya no existe, y eso
     no mide el efecto sobre los demás viajeros.
2. Para cada k se construye un SUBGRAFO sin los k nodos retirados (el grafo original
   no se modifica) y se corre BFS desde cada origen de la muestra.
3. Se comparan, contra la red completa:
   - % de pares alcanzables,
   - escalas promedio (escalas = vuelos - 1) entre los pares alcanzables,
   - incremento promedio de escalas en los pares que siguen siendo alcanzables,
   - pares que pasan a ser inalcanzables,
   - tamaño de la componente gigante (SCC) después de retirar.
4. Línea base: lo mismo retirando k aeropuertos AL AZAR entre los que no son hubs
   del top 10, de dos formas:
   - una corrida con una sola semilla (SEMILLA), como ejemplo concreto;
   - el PROMEDIO y la DESVIACIÓN ESTÁNDAR sobre 20 semillas fijas (SEMILLAS_AZAR =
     1, 2, ..., 20). Una sola semilla puede tocar por casualidad un aeropuerto
     importante; el promedio da una línea base más estable.
   Si retirar hubs daña mucho más que retirar aeropuertos cualesquiera, la red
   depende de sus hubs.

Los conjuntos retirados son ANIDADOS: los hubs de k = 3 incluyen a los de k = 2, y
los aleatorios de k = 5 (con la misma semilla) incluyen a los de k = 3.

Complejidad por experimento (P = pares de la muestra, O = orígenes distintos)
------------------------------------------------------------------------------
- Subgrafo sin k nodos ..... O(V + E).
- BFS desde cada origen .... O(O · (V + E)) en el peor caso (se corta antes si ya
                             encontró todos los destinos de ese origen).
- SCC (Tarjan) ............. O(V + E).
- Comparar los P pares ..... O(P).
Total por experimento O(O · (V + E) + P): alrededor de 1 segundo con O = 100.
El análisis completo hace 1 + 5 + 5 + 20·5 = 111 experimentos.
"""

import json
import random
import statistics
from collections import deque
from pathlib import Path
from typing import NamedTuple

from src.structure import ranking_hubs, tarjan_scc
from src.traversal import bfs_camino, num_escalas

NUM_ORIGENES = 100
DESTINOS_POR_ORIGEN = 50              # muestra de 100 x 50 = 5 000 pares
SEMILLA = 2026                        # muestra de pares y corrida al azar "única"
SEMILLAS_AZAR = tuple(range(1, 21))   # 20 semillas para el promedio de la línea base
VALORES_K = (1, 2, 3, 5, 10)

RUTA_RESULTADOS = Path(__file__).resolve().parent.parent / "data" / "resultados" / "robustez.json"

# Métricas que se promedian en la línea base al azar.
METRICAS = ("pct_alcanzable", "escalas_promedio", "incremento_escalas",
            "pares_perdidos", "pares_con_mas_escalas", "tamano_scc_gigante")


# ======================================================================================
# Selección de nodos a retirar
# ======================================================================================
def hubs_mayor_grado(grafo, k):
    """Los k aeropuertos con más destinos directos (ranking_hubs). O(V log V)."""
    return [f["iata"] for f in ranking_hubs(grafo, top=k)]


def aleatorios(grafo, k, excluir=(), semilla=SEMILLA):
    """
    k aeropuertos al azar (semilla fija) que no estén en "excluir".
    Se baraja SIEMPRE la misma lista ordenada y se toman los k primeros, así el
    conjunto de k = 5 contiene al de k = 3 (conjuntos anidados). O(V log V).
    """
    excluir = set(excluir)
    candidatos = sorted(u for u in grafo.nodos() if u not in excluir)
    random.Random(semilla).shuffle(candidatos)
    return candidatos[:k]


def grafo_sin(grafo, quitar):
    """Subgrafo con todos los nodos menos los de "quitar". No modifica el original. O(V + E)."""
    quitar = set(quitar)
    return grafo.subgrafo(u for u in grafo.nodos() if u not in quitar)


# ======================================================================================
# Muestra y evaluación de pares
# ======================================================================================
def muestra_pares(grafo, excluir=(), num_origenes=NUM_ORIGENES,
                  destinos_por_origen=DESTINOS_POR_ORIGEN, semilla=SEMILLA):
    """
    Lista fija de pares (origen, destino), origen != destino, sin usar nodos de
    "excluir". Ordenar los candidatos antes de muestrear hace que la muestra solo
    dependa de la semilla y no del orden interno del diccionario. O(V log V + P).
    """
    excluir = set(excluir)
    candidatos = sorted(u for u in grafo.nodos() if u not in excluir)
    rnd = random.Random(semilla)
    origenes = rnd.sample(candidatos, min(num_origenes, len(candidatos)))
    pares = []
    for o in origenes:
        otros = [d for d in candidatos if d != o]
        for d in rnd.sample(otros, min(destinos_por_origen, len(otros))):
            pares.append((o, d))
    return pares


def _bfs_hasta_destinos(grafo, origen, destinos):
    """
    BFS desde origen que se detiene apenas encontró TODOS los destinos pedidos.
    Es el mismo BFS de traversal.py (cola FIFO, nivel = número de vuelos), con un
    corte anticipado: no hace falta seguir explorando la red si los 50 destinos de
    la muestra ya tienen su nivel. Peor caso O(V + E) (si alguno es inalcanzable).
    """
    pendientes = set(destinos)
    pendientes.discard(origen)
    nivel = {origen: 0}
    cola = deque([origen])
    while cola and pendientes:
        u = cola.popleft()
        for v, _peso in grafo.vecinos(u):
            if v not in nivel:
                nivel[v] = nivel[u] + 1
                pendientes.discard(v)
                cola.append(v)
    return nivel


def vuelos_por_par(grafo, pares):
    """
    Para cada par devuelve el mínimo número de vuelos (nivel BFS) o None si el
    destino es inalcanzable (o si algún extremo no está en el grafo).
    Un BFS por origen distinto: O(O · (V + E) + P).
    """
    por_origen = {}
    for o, d in pares:
        por_origen.setdefault(o, []).append(d)
    resultado = {}
    for o, destinos in por_origen.items():
        nivel = _bfs_hasta_destinos(grafo, o, destinos) if o in grafo else {}
        for d in destinos:
            resultado[(o, d)] = nivel.get(d)
    return resultado


# ======================================================================================
# Experimento
# ======================================================================================
class FilaRobustez(NamedTuple):
    estrategia: str               # "ninguno", "hubs" o "azar"
    k: int
    retirados: list
    pct_alcanzable: float         # % de pares con ruta después de retirar
    escalas_promedio: float       # promedio de escalas entre los pares alcanzables
    incremento_escalas: float     # promedio (después - antes) en pares que siguen alcanzables
    pares_perdidos: int           # alcanzables antes, inalcanzables después
    pares_con_mas_escalas: int    # pares que siguen alcanzables pero con más escalas
    tamano_scc_gigante: int


class FilaPromedio(NamedTuple):
    """Línea base al azar promediada sobre varias semillas, para un k."""
    k: int
    num_semillas: int
    media: dict                   # métrica -> promedio
    desviacion: dict              # métrica -> desviación estándar muestral


class ResultadoRobustez(NamedTuple):
    filas: list                   # red completa, hubs y azar (una semilla)
    promedio_azar: list           # FilaPromedio por cada k
    info: dict                    # tamaño de la muestra, semillas, nodos retirados


def _promedio(valores):
    return sum(valores) / len(valores) if valores else 0.0


def evaluar_retiro(grafo, retirados, pares, base, estrategia="hubs"):
    """
    Retira los nodos indicados y compara contra la medición base (red completa).
    "base" es el diccionario de vuelos_por_par sobre el grafo original. O(O·(V+E) + P).
    """
    g2 = grafo_sin(grafo, retirados)
    despues = vuelos_por_par(g2, pares)

    alcanzables = [v for v in despues.values() if v is not None]
    perdidos = sum(1 for p in pares if base[p] is not None and despues[p] is None)
    # Diferencia de escalas solo donde el par es alcanzable antes y después.
    # (vuelos - 1) - (vuelos_antes - 1) = vuelos - vuelos_antes.
    diferencias = [despues[p] - base[p] for p in pares
                   if base[p] is not None and despues[p] is not None]

    return FilaRobustez(
        estrategia=estrategia,
        k=len(retirados),
        retirados=list(retirados),
        pct_alcanzable=100.0 * len(alcanzables) / len(pares) if pares else 0.0,
        escalas_promedio=_promedio([v - 1 for v in alcanzables]),
        incremento_escalas=_promedio(diferencias),
        pares_perdidos=perdidos,
        pares_con_mas_escalas=sum(1 for x in diferencias if x > 0),
        tamano_scc_gigante=len(tarjan_scc(g2).gigante),
    )


def promediar_filas(filas, k):
    """
    Media y desviación estándar muestral (n - 1) de cada métrica sobre las corridas
    de distintas semillas. Con una sola corrida la desviación es 0. O(semillas).
    """
    media, desviacion = {}, {}
    for m in METRICAS:
        valores = [getattr(f, m) for f in filas]
        media[m] = statistics.mean(valores)
        desviacion[m] = statistics.stdev(valores) if len(valores) > 1 else 0.0
    return FilaPromedio(k, len(filas), media, desviacion)


def analisis_robustez(grafo, valores_k=VALORES_K, num_origenes=NUM_ORIGENES,
                      destinos_por_origen=DESTINOS_POR_ORIGEN, semilla=SEMILLA,
                      semillas_azar=SEMILLAS_AZAR):
    """
    Corre el experimento completo y devuelve un ResultadoRobustez:
      - filas: red completa (k = 0), k hubs y k al azar con "semilla".
      - promedio_azar: para cada k, media y desviación de la línea base al azar
        sobre "semillas_azar" (vacío si no se pasan semillas).
    """
    k_max = max(valores_k) if valores_k else 0
    hubs = hubs_mayor_grado(grafo, k_max)
    azar_unico = aleatorios(grafo, k_max, excluir=hubs, semilla=semilla)
    azar_por_semilla = {s: aleatorios(grafo, k_max, excluir=hubs, semilla=s)
                        for s in semillas_azar}

    # La muestra excluye TODO lo que se retira en algún experimento (ver docstring).
    excluir = set(hubs) | set(azar_unico)
    for nodos in azar_por_semilla.values():
        excluir |= set(nodos)
    pares = muestra_pares(grafo, excluir=excluir, num_origenes=num_origenes,
                          destinos_por_origen=destinos_por_origen, semilla=semilla)
    base = vuelos_por_par(grafo, pares)

    filas = [evaluar_retiro(grafo, [], pares, base, "ninguno")]
    for k in valores_k:
        filas.append(evaluar_retiro(grafo, hubs[:k], pares, base, "hubs"))
        filas.append(evaluar_retiro(grafo, azar_unico[:k], pares, base, "azar"))

    promedio_azar = []
    if semillas_azar:
        for k in valores_k:
            corridas = [evaluar_retiro(grafo, azar_por_semilla[s][:k], pares, base, "azar")
                        for s in semillas_azar]
            promedio_azar.append(promediar_filas(corridas, k))

    info = {"num_pares": len(pares), "num_origenes": len({o for o, _ in pares}),
            "destinos_por_origen": destinos_por_origen, "semilla": semilla,
            "semillas_azar": list(semillas_azar), "hubs": hubs, "azar": azar_unico,
            "excluidos_de_la_muestra": len(excluir)}
    return ResultadoRobustez(filas, promedio_azar, info)


# ======================================================================================
# Guardar / leer el resultado (el análisis completo tarda ~2 minutos: se precalcula)
# ======================================================================================
def resultado_a_dict(resultado):
    """Convierte el ResultadoRobustez en diccionarios simples (serializables a JSON)."""
    return {
        "filas": [f._asdict() for f in resultado.filas],
        "promedio_azar": [p._asdict() for p in resultado.promedio_azar],
        "info": resultado.info,
    }


def guardar_resultado(resultado, ruta=RUTA_RESULTADOS):
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(resultado_a_dict(resultado), f, ensure_ascii=False, indent=2)


def cargar_resultado(ruta=RUTA_RESULTADOS):
    """Devuelve el diccionario guardado, o None si todavía no se generó."""
    ruta = Path(ruta)
    if not ruta.exists():
        return None
    with open(ruta, encoding="utf-8") as f:
        return json.load(f)


# ======================================================================================
# Caso puntual: una ruta sin un hub
# ======================================================================================
def escalas_adicionales(grafo, origen, destino, hub):
    """
    ¿Cuántas escalas más necesita la ruta origen -> destino si el hub no está
    disponible? Usa BFS (menos escalas) antes y después de retirar el hub.
    Devuelve un diccionario con ambos caminos, sus escalas y la diferencia
    ("adicionales" es None si la ruta deja de existir). O(V + E).
    """
    for x in (origen, destino, hub):
        if x not in grafo:
            raise KeyError(f"{x} no está en el grafo")
    if hub in (origen, destino):
        raise ValueError("El hub retirado no puede ser el origen ni el destino")

    antes = bfs_camino(grafo, origen, destino)
    despues = bfs_camino(grafo_sin(grafo, [hub]), origen, destino)
    esc_antes, esc_despues = num_escalas(antes), num_escalas(despues)
    if antes is None or despues is None:
        adicionales = None                    # ya era inalcanzable o se pierde la ruta
    else:
        adicionales = esc_despues - esc_antes
    return {
        "origen": origen, "destino": destino, "hub": hub,
        "camino_antes": antes, "escalas_antes": esc_antes,
        "camino_despues": despues, "escalas_despues": esc_despues,
        "adicionales": adicionales,
        "ruta_perdida": antes is not None and despues is None,
    }


# --------------------------------------------------------------------------------------
# Ejecución directa:  python -m src.robustness
# Corre el análisis completo y lo guarda en data/resultados/robustez.json.
# --------------------------------------------------------------------------------------
if __name__ == "__main__":
    import time
    from src.graph import construir_grafo

    inicio = time.perf_counter()
    res = analisis_robustez(construir_grafo())
    guardar_resultado(res)
    print(f"Análisis de robustez: {res.info['num_pares']} pares, "
          f"{time.perf_counter() - inicio:.1f} s")
    for f in res.filas:
        print(f"{f.estrategia:8} k={f.k:2}  {f.pct_alcanzable:6.2f} %  "
              f"esc={f.escalas_promedio:.3f}  inc={f.incremento_escalas:+.3f}  "
              f"perdidos={f.pares_perdidos:4}  mas_esc={f.pares_con_mas_escalas:4}  "
              f"scc={f.tamano_scc_gigante}")
    for p in res.promedio_azar:
        print(f"azar x{p.num_semillas} k={p.k:2}  " + "  ".join(
            f"{m}={p.media[m]:.3f}±{p.desviacion[m]:.3f}" for m in METRICAS))
    print("Guardado en", RUTA_RESULTADOS)
