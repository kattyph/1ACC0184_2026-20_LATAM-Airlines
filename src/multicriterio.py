"""
multicriterio.py - Rutas óptimas bajo dos criterios: escalas y kilómetros.

Qué hace (sección 4.2 del informe: "DP multicriterio usa el estado (nodo, escalas,
distancia acumulada)")
--------------------------------------------------------------------------------
BFS minimiza escalas y Dijkstra minimiza kilómetros, pero un viajero puede querer
algo intermedio: "la ruta más corta con como máximo 2 escalas". Este módulo responde
esas preguntas de dos formas independientes:

1. Programación dinámica por capas (frente_pareto)
   Estado:     D[k][v] = menor distancia (km) para ir del origen a v usando A LO SUMO
               k vuelos (k vuelos = k - 1 escalas).
   Base:       D[0][origen] = 0; el resto es infinito.
   Transición: D[k][v] = min( D[k-1][v],  min sobre aristas u->v de D[k-1][u] + w(u,v) ).
               Es decir: o ya se llegaba a v con k-1 vuelos, o se llega con un vuelo más
               desde algún u alcanzado con k-1 vuelos.
   Se calcula capa por capa, k = 1, 2, ..., K (K = máximo de escalas + 1).
   Subestructura óptima: el mejor camino de <= k vuelos a v termina con un vuelo u->v
   y antes de él es un mejor camino de <= k-1 vuelos a u.
   Con pesos no negativos, el mínimo sobre caminos de <= k aristas siempre se alcanza
   con un camino SIMPLE (quitar un ciclo no agrega vuelos ni kilómetros).

   Frente de Pareto: entre todas las rutas origen -> destino, las NO DOMINADAS en
   (escalas, km): no existe otra con menos o iguales escalas y menos kilómetros.
   Son exactamente los k en que D[k][destino] mejora estrictamente a D[k-1][destino].
   - El primer punto del frente es la ruta con menos escalas (la de BFS), con la
     menor distancia posible para ese número de escalas.
   - El último punto es la ruta de menor distancia (la de Dijkstra), si K alcanza.

   Tiempo O(K · (V + E)) (en cada capa solo se relajan las aristas de los nodos que
   mejoraron en la capa anterior; en el peor caso son todas). Espacio O(K · V) para
   poder reconstruir los caminos de cada capa.

2. Backtracking con límite de escalas (backtracking_limite)
   Enumera rutas simples origen -> destino de a lo sumo L escalas, en profundidad,
   y se queda con la de menor distancia. Poda:
   - por costo: si km_acumulados + distancia_en_línea_recta(v, destino) >= mejor
     ruta encontrada, la rama no puede mejorar (la distancia de círculo máximo es
     una cota inferior de cualquier ruta, por la desigualdad triangular en la esfera);
   - por longitud: si los vuelos que quedan no alcanzan para llegar al destino (se
     sabe con un BFS hacia atrás desde el destino), la rama se corta;
   - por ciclos: no se repite un aeropuerto en la misma ruta.
   Peor caso O(Δ^(L+1)) (Δ = grado máximo); en la práctica la poda lo reduce mucho.
   No usa la DP ni Dijkstra: sirve como verificación independiente.
"""

from collections import deque
from math import inf
from typing import NamedTuple

from src.geo import haversine

MAX_ESCALAS_DEFECTO = 6
MAX_ESCALAS_TOPE = 10        # límite de la API (la DP crece lineal con K)


# ======================================================================================
# 1. Programación dinámica por capas
# ======================================================================================
class CapasDP(NamedTuple):
    """Tablas de la DP: distancias de la última capa y padres de cada capa."""
    origen: str
    capas_dist: list      # capas_dist[k] = {v: D[k][v]} solo para nodos alcanzados
    capas_padre: list     # capas_padre[k] = {v: u} para los v que MEJORARON en la capa k
    convergio: bool       # True si alguna capa no mejoró nada (ya no habrá cambios)


def dp_por_capas(grafo, origen, max_vuelos):
    """
    Calcula D[k][v] para k = 0..max_vuelos (o hasta que ninguna distancia mejore).

    Detalle: en la capa k solo pueden mejorar los vecinos de nodos que mejoraron en la
    capa k-1 ("frontera"); los demás nodos tienen el mismo valor que antes. Por eso se
    relajan solo las aristas de la frontera: en el peor caso son todas -> O(V + E)
    por capa. Importante: la relajación usa D[k-1][u] (la capa anterior), no la capa
    que se está construyendo; así un camino de la capa k nunca tiene más de k vuelos.
    """
    if origen not in grafo:
        raise KeyError(f"El aeropuerto {origen} no está en el grafo")
    if max_vuelos < 0:
        raise ValueError("El máximo de vuelos no puede ser negativo")

    capas_dist = [{origen: 0.0}]
    capas_padre = [{}]
    frontera = {origen}
    convergio = False
    for _k in range(1, max_vuelos + 1):
        anterior = capas_dist[-1]
        actual = dict(anterior)          # por defecto: mismo valor que con k-1 vuelos
        padres = {}
        nueva_frontera = set()
        for u in frontera:
            du = anterior[u]
            for v, peso in grafo.vecinos(u):
                nd = du + peso
                if nd < actual.get(v, inf):
                    actual[v] = nd
                    padres[v] = u
                    nueva_frontera.add(v)
        capas_dist.append(actual)
        capas_padre.append(padres)
        frontera = nueva_frontera
        if not frontera:
            convergio = True             # ninguna mejora: las capas siguientes serían iguales
            break
    return CapasDP(origen, capas_dist, capas_padre, convergio)


def camino_capa(capas, destino, k):
    """
    Reconstruye el camino de la capa k hasta destino. O(k).
    Se baja de capa en capa: si destino mejoró en la capa k, su padre está en la k-1;
    si no mejoró, el valor viene de la capa k-1 y se baja sin moverse.
    """
    if destino not in capas.capas_dist[k]:
        return None
    camino = [destino]
    v = destino
    while k > 0:
        if v in capas.capas_padre[k]:
            v = capas.capas_padre[k][v]
            camino.append(v)
        k -= 1
    camino.reverse()
    return camino


class ResultadoPareto(NamedTuple):
    origen: str
    destino: str
    max_escalas: int
    frente: list          # [{"escalas", "vuelos", "km", "camino"}] de menos a más escalas
    convergio: bool       # True: el último punto es la ruta de menor distancia global
    capas_calculadas: int


def frente_pareto(grafo, origen, destino, max_escalas=MAX_ESCALAS_DEFECTO):
    """
    Frente de Pareto (escalas, km) de origen a destino considerando rutas de hasta
    max_escalas escalas. O(K · (V + E)) con K = max_escalas + 1.
    Si el destino necesita más escalas que max_escalas, el frente sale vacío.
    """
    if destino not in grafo:
        raise KeyError(f"El aeropuerto {destino} no está en el grafo")
    if max_escalas < 0:
        raise ValueError("max_escalas debe ser >= 0")
    if origen == destino:
        return ResultadoPareto(origen, destino, max_escalas,
                               [{"escalas": 0, "vuelos": 0, "km": 0.0, "camino": [origen]}], True, 0)

    capas = dp_por_capas(grafo, origen, max_escalas + 1)
    frente = []
    mejor = inf
    for k in range(1, len(capas.capas_dist)):
        d = capas.capas_dist[k].get(destino, inf)
        if d < mejor:                    # mejora estricta -> punto no dominado
            mejor = d
            frente.append({"escalas": k - 1, "vuelos": k, "km": d,
                           "camino": camino_capa(capas, destino, k)})
    # Si convergió, ninguna ruta más larga puede mejorar: el último punto es el global.
    return ResultadoPareto(origen, destino, max_escalas, frente, capas.convergio,
                           len(capas.capas_dist) - 1)


def menor_distancia_con_limite(grafo, origen, destino, max_escalas):
    """
    Respuesta de la DP a "ruta más corta con como máximo max_escalas escalas":
    (km, camino) o (inf, None). Es el último punto del frente con escalas <= límite.
    """
    r = frente_pareto(grafo, origen, destino, max_escalas)
    if not r.frente:
        return inf, None
    p = r.frente[-1]
    return p["km"], p["camino"]


# ======================================================================================
# 2. Backtracking con límite de escalas
# ======================================================================================
class ResultadoBacktracking(NamedTuple):
    km: float
    camino: list          # None si no hay ruta dentro del límite
    nodos_explorados: int


def _vuelos_hasta_destino(grafo, destino):
    """
    BFS hacia atrás desde el destino: cuántos vuelos faltan como mínimo desde cada
    aeropuerto para llegar al destino. Se arma el grafo transpuesto (aristas
    invertidas) una vez. O(V + E).
    """
    entrantes = {}
    for u, v, _p in grafo.aristas():
        entrantes.setdefault(v, []).append(u)
    faltan = {destino: 0}
    cola = deque([destino])
    while cola:
        v = cola.popleft()
        for u in entrantes.get(v, ()):
            if u not in faltan:
                faltan[u] = faltan[v] + 1
                cola.append(u)
    return faltan


def backtracking_limite(grafo, origen, destino, max_escalas, coordenadas=None):
    """
    Ruta simple de menor distancia con a lo sumo max_escalas escalas.

    coordenadas: {iata: (lat, lon)} para la cota de línea recta. Si no se pasa, la
    poda por costo usa solo el costo acumulado (cota 0), que también es correcta.

    Los vecinos se prueban del más cercano al destino al más lejano: así se encuentra
    pronto una buena ruta y la poda por costo corta más ramas después.
    La recursión tiene profundidad <= max_escalas + 1 (pequeña), por eso se escribe
    recursiva, que es más fácil de seguir.
    """
    for x in (origen, destino):
        if x not in grafo:
            raise KeyError(f"El aeropuerto {x} no está en el grafo")
    if max_escalas < 0:
        raise ValueError("max_escalas debe ser >= 0")
    if origen == destino:
        return ResultadoBacktracking(0.0, [origen], 1)

    max_vuelos = max_escalas + 1
    faltan = _vuelos_hasta_destino(grafo, destino)

    def cota(v):
        """Cota inferior de lo que falta recorrer desde v (km en línea recta)."""
        if coordenadas is None:
            return 0.0
        (la1, lo1), (la2, lo2) = coordenadas[v], coordenadas[destino]
        return haversine(la1, lo1, la2, lo2)

    mejor = {"km": inf, "camino": None}
    camino = [origen]
    en_camino = {origen}
    explorados = 0

    def extender(km):
        nonlocal explorados
        explorados += 1
        u = camino[-1]
        if u == destino:
            if km < mejor["km"]:
                mejor["km"], mejor["camino"] = km, list(camino)
            return
        vuelos_usados = len(camino) - 1
        restantes = max_vuelos - vuelos_usados
        candidatos = []
        for v, peso in grafo.vecinos(u):
            if v in en_camino:
                continue                                  # poda por ciclo
            if faltan.get(v, inf) > restantes - 1:
                continue                                  # poda por longitud
            total = km + peso
            if total + cota(v) >= mejor["km"]:
                continue                                  # poda por costo
            candidatos.append((cota(v), total, v))
        candidatos.sort()                                 # primero los más prometedores
        for _c, total, v in candidatos:
            if total + _c >= mejor["km"]:                 # la cota pudo bajar mientras tanto
                continue
            camino.append(v)                              # elegir
            en_camino.add(v)
            extender(total)                               # explorar
            camino.pop()                                  # deshacer
            en_camino.discard(v)

    if faltan.get(origen, inf) <= max_vuelos:
        extender(0.0)
    return ResultadoBacktracking(mejor["km"], mejor["camino"], explorados)
