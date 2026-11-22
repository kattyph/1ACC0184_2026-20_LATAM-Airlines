"""
tsp.py - Itinerario multicidad (problema del agente viajero, TSP) sobre la red real.

Idea central
------------
El usuario elige k aeropuertos y quiere visitarlos todos recorriendo la menor
distancia total. El costo entre dos aeropuertos
NO es la distancia Haversine en línea recta: es la distancia del CAMINO MÍNIMO
por la red de rutas (Dijkstra, ver shortest_path.matriz_caminos_minimos). Si no
hay vuelo directo, el tramo pasa por los aeropuertos intermedios reales.

Como el grafo es dirigido, la matriz de costos es ASIMÉTRICA (ir de A a B puede
costar distinto que volver de B a A). Todos los algoritmos de este módulo son
correctos con costos asimétricos: nunca suponen dist[i][j] == dist[j][i].

Modos
-----
- Ciclo cerrado (cerrado=True): sale del primer aeropuerto, visita todos y regresa.
- Ruta abierta (cerrado=False): sale de un origen fijo (el primero) y, si se indica,
  termina en un destino fijo; si no, termina donde convenga.

Algoritmos (n = cantidad de aeropuertos elegidos)
-------------------------------------------------
1. Fuerza bruta ......... prueba las (n-1)! permutaciones.
                          Tiempo O(n · n!), espacio O(n). Solo para n pequeño.
2. Backtracking con poda  construye la ruta paso a paso y corta una rama cuando su
                          costo parcial ya iguala o supera la mejor solución conocida.
                          La cota inicial sale del vecino más cercano.
                          Peor caso O(n · n!), pero en la práctica explora mucho menos.
                          Espacio O(n) (profundidad de la recursión).
3. Held-Karp (PD) ....... dp[S][j] = costo mínimo de salir del origen, visitar
                          exactamente el conjunto S y terminar en j.
                          Tiempo O(n² · 2ⁿ), espacio O(n · 2ⁿ). Exacto.
4. Heurística ........... vecino más cercano (voraz) + mejora local 2-opt.
                          Tiempo O(n²) el voraz y O(n³) por pasada de 2-opt (con
                          matriz asimétrica hay que recalcular el costo completo de
                          cada candidato). Resultado APROXIMADO, no garantiza el óptimo.

Construir la matriz cuesta O(n · (V + E) log V) (un Dijkstra por aeropuerto).
"""

from itertools import permutations
from math import inf
from typing import NamedTuple

from src.shortest_path import matriz_caminos_minimos

# Topes de tamaño (n = número de aeropuertos). Son configurables: cada función
# recibe el parámetro "tope" con este valor por defecto.
MAX_FUERZA_BRUTA = 9      # 8! = 40 320 permutaciones
MAX_BACKTRACKING = 12
MAX_HELD_KARP = 16        # 15² · 2¹⁵ ≈ 7,4 millones de transiciones

# Tolerancia para comparar costos en coma flotante en 2-opt (evita ciclos infinitos
# por mejoras de 1e-13 km debidas al redondeo).
EPSILON = 1e-9


class TamanoExcedido(ValueError):
    """Se lanza cuando n supera el tope de un algoritmo exponencial."""


class SolucionMatriz(NamedTuple):
    """Resultado de un algoritmo sobre la matriz (índices, no IATA)."""
    costo: float          # inf si no hay solución factible
    orden: list           # índices en orden de visita, empieza en 0 (None si no hay)
    evaluados: int        # trabajo realizado: rutas completas, nodos del árbol o estados


# ======================================================================================
# Utilidades comunes
# ======================================================================================
def costo_orden(dist, orden, cerrado):
    """
    Costo de recorrer los índices en ese orden. Si cerrado, suma la vuelta al inicio.
    Usa dist[a][b] en el sentido del viaje (respeta la asimetría). O(n).
    Si algún tramo es inalcanzable el resultado es inf.
    """
    total = 0.0
    for a, b in zip(orden, orden[1:]):
        total += dist[a][b]
    if cerrado and len(orden) > 1:
        total += dist[orden[-1]][orden[0]]
    return total


def _validar(dist, cerrado, fin):
    """
    Comprueba que la matriz sea cuadrada y que el destino fijo tenga sentido.
    El origen es siempre el índice 0. O(n).
    """
    n = len(dist)
    if n == 0:
        raise ValueError("Se necesita al menos un aeropuerto")
    if any(len(fila) != n for fila in dist):
        raise ValueError("La matriz de costos debe ser cuadrada")
    if fin is not None:
        if cerrado:
            raise ValueError("En ciclo cerrado el destino es el mismo origen; no se indica fin")
        if not 0 <= fin < n:
            raise ValueError("Índice de destino fuera de rango")
        if fin == 0 and n > 1:
            raise ValueError("El destino no puede ser el origen en una ruta abierta")
    return n


def _revisar_tope(n, tope, nombre):
    if n > tope:
        raise TamanoExcedido(
            f"{nombre} admite hasta {tope} aeropuertos y se pidieron {n}. "
            f"Para más aeropuertos usa la heurística (vecino más cercano + 2-opt), "
            f"que es rápida pero da un resultado aproximado."
        )


# ======================================================================================
# 1. Fuerza bruta
# ======================================================================================
def fuerza_bruta(dist, cerrado=True, fin=None, tope=MAX_FUERZA_BRUTA):
    """
    Prueba TODAS las permutaciones de los aeropuertos que no están fijos.

    - El origen (0) va siempre primero: en ciclo cerrado rotar el ciclo no cambia su
      costo, así que fijarlo evita repetir n veces la misma solución.
    - Si hay destino fijo, va siempre al final y se permutan solo los intermedios.

    Tiempo O(n · n!): hay (n-1)! órdenes y cada uno se evalúa en O(n). Espacio O(n).
    """
    n = _validar(dist, cerrado, fin)
    _revisar_tope(n, tope, "La fuerza bruta")
    if n == 1:
        return SolucionMatriz(0.0, [0], 1)

    resto = [i for i in range(1, n) if i != fin]
    cola = [fin] if fin is not None else []
    mejor_costo, mejor_orden, evaluados = inf, None, 0
    for perm in permutations(resto):
        orden = [0, *perm, *cola]
        c = costo_orden(dist, orden, cerrado)
        evaluados += 1
        # "<" estricto: con inf nunca se acepta una ruta inviable como solución.
        if c < mejor_costo:
            mejor_costo, mejor_orden = c, orden
    return SolucionMatriz(mejor_costo, mejor_orden, evaluados)


# ======================================================================================
# 2. Backtracking con poda (ramificación y acotamiento simple)
# ======================================================================================
def backtracking(dist, cerrado=True, fin=None, tope=MAX_BACKTRACKING):
    """
    Construye la ruta aeropuerto por aeropuerto (búsqueda en profundidad sobre el
    árbol de decisiones) y PODA una rama cuando su costo parcial ya es >= que la
    mejor ruta completa encontrada. Como los costos son no negativos, agregar más
    tramos nunca reduce el costo, así que esa rama no puede mejorar la solución.

    La cota inicial es la ruta del vecino más cercano: así se poda desde el primer
    nivel en lugar de esperar a completar una ruta.

    Peor caso O(n · n!) (si nada se poda), espacio O(n). "evaluados" cuenta los nodos
    del árbol que se llegaron a visitar (sirve para medir cuánto poda).
    La recursión tiene profundidad n <= tope, así que no hay riesgo de desbordarla.
    """
    n = _validar(dist, cerrado, fin)
    _revisar_tope(n, tope, "El backtracking")
    if n == 1:
        return SolucionMatriz(0.0, [0], 1)

    inicial = vecino_mas_cercano(dist, cerrado, fin)
    mejor = {"costo": inicial.costo, "orden": inicial.orden}   # dict: mutable desde extender
    orden = [0]
    usado = [False] * n
    usado[0] = True
    if fin is not None:
        usado[fin] = True            # el destino fijo solo se agrega al final
    intermedios = n - 1 - (1 if fin is not None else 0)
    evaluados = 0

    def extender(costo_parcial):
        nonlocal evaluados
        evaluados += 1
        u = orden[-1]
        if len(orden) == 1 + intermedios:
            # Caso base: ya se ubicaron todos los intermedios; se cierra la ruta.
            if fin is not None:
                total, completa = costo_parcial + dist[u][fin], orden + [fin]
            elif cerrado:
                total, completa = costo_parcial + dist[u][0], list(orden)
            else:
                total, completa = costo_parcial, list(orden)
            if total < mejor["costo"]:
                mejor["costo"], mejor["orden"] = total, completa
            return
        for v in range(1, n):
            if usado[v]:
                continue
            nuevo = costo_parcial + dist[u][v]
            # PODA: si ya no puede ser mejor, no se baja por esta rama.
            # También descarta tramos inalcanzables (inf >= cualquier cota).
            if nuevo >= mejor["costo"]:
                continue
            usado[v] = True          # elegir
            orden.append(v)
            extender(nuevo)          # explorar
            orden.pop()              # deshacer (backtrack)
            usado[v] = False

    extender(0.0)
    return SolucionMatriz(mejor["costo"], mejor["orden"], evaluados)


# ======================================================================================
# 3. Held-Karp (programación dinámica con máscaras de bits)
# ======================================================================================
def held_karp(dist, cerrado=True, fin=None, tope=MAX_HELD_KARP):
    """
    Programación dinámica sobre subconjuntos.

    Numeración: el origen 0 queda fuera de la máscara; los aeropuertos 1..n-1 se
    representan con los bits 0..n-2 (m = n-1 bits). Una máscara es un conjunto: el
    bit b encendido significa "el aeropuerto b+1 ya fue visitado".

    Estado:      dp[mask][j] = costo mínimo de salir de 0, visitar exactamente los
                 aeropuertos de mask y terminar en el aeropuerto j+1 (j en mask).
    Base:        dp[{j}][j] = dist[0][j+1]  (un solo tramo desde el origen).
    Transición:  desde (mask, i) se pasa a (mask ∪ {j}, j) sumando dist[i+1][j+1],
                 para cada j que no esté en mask. Se guarda el mínimo y quién lo dio
                 (padre) para reconstruir el orden.
    Respuesta:   ciclo cerrado -> min_j dp[todos][j] + dist[j+1][0]
                 abierta sin fin -> min_j dp[todos][j]
                 abierta con fin -> dp[todos][fin]

    Por qué funciona: el costo de completar la ruta desde (mask, j) solo depende de
    qué falta visitar y de dónde se está, no del orden previo (subestructura óptima),
    y muchos órdenes distintos comparten el mismo (mask, j) (subproblemas superpuestos).

    Tiempo O(n² · 2ⁿ): 2^(n-1) máscaras · (n-1) finales · (n-1) siguientes.
    Espacio O(n · 2ⁿ): tablas dp y padre de 2^(n-1) x (n-1).
    """
    n = _validar(dist, cerrado, fin)
    _revisar_tope(n, tope, "Held-Karp")
    if n == 1:
        return SolucionMatriz(0.0, [0], 1)

    m = n - 1
    total = 1 << m
    todos = total - 1
    dp = [[inf] * m for _ in range(total)]
    padre = [[-1] * m for _ in range(total)]
    for j in range(m):
        dp[1 << j][j] = dist[0][j + 1]

    bit_fin = fin - 1 if fin is not None else -1
    for mask in range(1, total):         # en orden creciente: los subconjuntos se
        fila = dp[mask]                  # calculan antes que sus superconjuntos
        for i in range(m):
            c = fila[i]
            if c == inf:
                continue                 # estado inalcanzable (o i no está en mask)
            if i == bit_fin:
                continue                 # el destino fijo debe ser el último: no se sale de él
            costos_i = dist[i + 1]
            for j in range(m):
                if mask & (1 << j):
                    continue             # j ya visitado
                nm = mask | (1 << j)
                nc = c + costos_i[j + 1]
                if nc < dp[nm][j]:
                    dp[nm][j] = nc
                    padre[nm][j] = i

    # Elegir el mejor estado final según el modo.
    if fin is not None:
        mejor_costo, ultimo = dp[todos][bit_fin], bit_fin
    else:
        mejor_costo, ultimo = inf, -1
        for j in range(m):
            c = dp[todos][j] + (dist[j + 1][0] if cerrado else 0.0)
            if c < mejor_costo:
                mejor_costo, ultimo = c, j
    if mejor_costo == inf:
        return SolucionMatriz(inf, None, m * total)

    # Reconstrucción: se sigue padre hacia atrás quitando cada aeropuerto de la máscara.
    secuencia = []
    mask, j = todos, ultimo
    while j != -1:
        secuencia.append(j + 1)
        anterior = padre[mask][j]
        mask ^= 1 << j
        j = anterior
    secuencia.reverse()
    return SolucionMatriz(mejor_costo, [0] + secuencia, m * total)


# ======================================================================================
# 4. Heurística: vecino más cercano + 2-opt
# ======================================================================================
def vecino_mas_cercano(dist, cerrado=True, fin=None):
    """
    Algoritmo voraz: desde el aeropuerto actual va siempre al no visitado más
    cercano (por la red). El destino fijo se deja para el final. O(n²).
    Puede quedarse sin salida (todos los pendientes inalcanzables) aunque exista una
    ruta factible: en ese caso devuelve costo inf y orden None.
    """
    n = _validar(dist, cerrado, fin)
    if n == 1:
        return SolucionMatriz(0.0, [0], 1)
    pendientes = set(range(1, n)) - {fin}
    orden = [0]
    while pendientes:
        u = orden[-1]
        # min con desempate por índice para que el resultado sea determinista.
        v = min(pendientes, key=lambda x: (dist[u][x], x))
        if dist[u][v] == inf:
            return SolucionMatriz(inf, None, len(orden))
        orden.append(v)
        pendientes.remove(v)
    if fin is not None:
        orden.append(fin)
    c = costo_orden(dist, orden, cerrado)
    return SolucionMatriz(c, orden if c < inf else None, n)


def _orden_factible(dist, fin):
    """
    Ruta abierta factible garantizada cuando la instancia es viable (ver
    diagnosticar_inviabilidad): ordena los aeropuertos de "el que alcanza a más" a
    "el que alcanza a menos". En una matriz de caminos mínimos, si cada par está
    conectado al menos en un sentido, ese orden respeta la alcanzabilidad. O(n²).
    Se usa como respaldo si el voraz se queda sin salida.
    """
    n = len(dist)
    alcance = [sum(1 for x in fila if x < inf) for fila in dist]
    medio = sorted((i for i in range(1, n) if i != fin), key=lambda i: (-alcance[i], i))
    return [0] + medio + ([fin] if fin is not None else [])


def mejorar_2opt(dist, orden, cerrado=True, fin=None):
    """
    Mejora local 2-opt: invierte un tramo orden[i..j] y se queda con el cambio si
    baja el costo; repite hasta que ninguna inversión mejore (óptimo local).

    Con costos asimétricos, invertir el tramo cambia el sentido de todos sus vuelos
    internos, así que NO basta con comparar 2 aristas como en el TSP simétrico: se
    recalcula el costo completo del candidato con costo_orden. O(n) por candidato,
    O(n²) candidatos -> O(n³) por pasada.

    El origen (posición 0) y el destino fijo (última posición) no se mueven.
    """
    mejor = list(orden)
    mejor_costo = costo_orden(dist, mejor, cerrado)
    n = len(mejor)
    limite = n - 1 if fin is not None else n     # posiciones movibles: [1, limite)
    evaluados = 0
    mejora = True
    while mejora:
        mejora = False
        for i in range(1, limite - 1):
            for j in range(i + 1, limite):
                candidato = mejor[:i] + mejor[i:j + 1][::-1] + mejor[j + 1:]
                c = costo_orden(dist, candidato, cerrado)
                evaluados += 1
                if c < mejor_costo - EPSILON:
                    mejor, mejor_costo, mejora = candidato, c, True
    return SolucionMatriz(mejor_costo, mejor, evaluados)


def heuristica(dist, cerrado=True, fin=None):
    """
    Vecino más cercano + 2-opt. RESULTADO APROXIMADO: no garantiza el óptimo, pero
    es polinomial, así que sirve para n por encima del tope de Held-Karp.
    Si el voraz se queda sin salida se parte de un orden factible por alcanzabilidad.
    """
    n = _validar(dist, cerrado, fin)
    if n == 1:
        return SolucionMatriz(0.0, [0], 1)
    inicial = vecino_mas_cercano(dist, cerrado, fin)
    orden = inicial.orden if inicial.orden is not None else _orden_factible(dist, fin)
    if costo_orden(dist, orden, cerrado) == inf:
        return SolucionMatriz(inf, None, inicial.evaluados)
    mejorada = mejorar_2opt(dist, orden, cerrado, fin)
    return SolucionMatriz(mejorada.costo, mejorada.orden, inicial.evaluados + mejorada.evaluados)


ALGORITMOS = {
    "fuerza_bruta": fuerza_bruta,
    "backtracking": backtracking,
    "held_karp": held_karp,
    "heuristica": heuristica,
}
ALGORITMOS_EXACTOS = {"fuerza_bruta", "backtracking", "held_karp"}


# ======================================================================================
# Viabilidad de la instancia
# ======================================================================================
def diagnosticar_inviabilidad(dist, aeropuertos, cerrado=True, fin=None):
    """
    Decide si existe alguna ruta factible (costo finito) y, si no, dice qué pares de
    aeropuertos lo impiden. O(n²). Se apoya en que la matriz viene de caminos
    mínimos: dist[a][b] < inf  <=>  b es alcanzable desde a.

    - Ciclo cerrado: viable si y solo si todos los pares son alcanzables en ambos
      sentidos (en un ciclo que pasa por todos, cada uno llega a cada otro).
    - Ruta abierta: viable si y solo si (1) el origen llega a todos, (2) todos llegan
      al destino fijo (si hay) y (3) cada par está conectado al menos en un sentido.
      Con (3) la alcanzabilidad ordena a todos los aeropuertos en fila, y ese orden
      es una ruta factible; si un par no se conecta en ningún sentido, ninguna ruta
      puede incluir a los dos.

    Devuelve una lista de problemas [{"desde", "hasta", "motivo"}]; vacía si es viable.
    """
    n = len(dist)
    problemas = []
    if cerrado:
        for i in range(n):
            for j in range(n):
                if i != j and dist[i][j] == inf:
                    problemas.append({"desde": aeropuertos[i], "hasta": aeropuertos[j],
                                      "motivo": "no hay ruta en este sentido"})
        return problemas

    for j in range(1, n):
        if dist[0][j] == inf:
            problemas.append({"desde": aeropuertos[0], "hasta": aeropuertos[j],
                              "motivo": "el origen no llega a este aeropuerto"})
    if fin is not None:
        for i in range(n):
            if i != fin and dist[i][fin] == inf:
                problemas.append({"desde": aeropuertos[i], "hasta": aeropuertos[fin],
                                  "motivo": "no se puede llegar al destino final"})
    for i in range(1, n):
        for j in range(i + 1, n):
            if dist[i][j] == inf and dist[j][i] == inf:
                problemas.append({"desde": aeropuertos[i], "hasta": aeropuertos[j],
                                  "motivo": "no están conectados en ningún sentido"})
    return problemas


# ======================================================================================
# Punto de entrada: itinerario sobre el grafo real
# ======================================================================================
class ResultadoItinerario(NamedTuple):
    algoritmo: str
    exacto: bool              # False cuando se usó la heurística
    viable: bool
    cerrado: bool
    orden: list               # IATA en orden de visita (sin repetir el origen al final)
    costo_km: float           # inf si no es viable
    costo_orden_ingresado_km: float   # costo de visitar en el orden en que se eligieron
    tramos: list              # [{"origen","destino","camino","km","escalas"}]
    escalas_totales: int      # aeropuertos intermedios NO elegidos por el usuario
    vuelos_totales: int       # aristas recorridas en total
    problemas: list           # pares que hacen inviable la instancia
    evaluados: int
    mensaje: str
    # Tramos del orden ingresado (para dibujar la "ruta original" con sus caminos
    # reales); lista vacía si ese orden no se puede volar.
    tramos_ingresado: list = []


def _expandir_tramos(matriz, orden_idx, cerrado):
    """
    Convierte el orden de índices en tramos reales usando los caminos de la matriz.
    Cada tramo i -> j lleva su camino mínimo con los aeropuertos intermedios.
    Escalas del tramo = vuelos - 1 (definición del proyecto). O(total de vuelos).
    """
    pares = list(zip(orden_idx, orden_idx[1:]))
    if cerrado and len(orden_idx) > 1:
        pares.append((orden_idx[-1], orden_idx[0]))
    tramos = []
    for i, j in pares:
        camino = matriz.caminos[(i, j)]
        tramos.append({
            "origen": matriz.aeropuertos[i],
            "destino": matriz.aeropuertos[j],
            "camino": camino,
            "km": matriz.dist[i][j],
            "escalas": len(camino) - 2,
        })
    return tramos


def planificar_itinerario(grafo, aeropuertos, cerrado=True, destino=None, algoritmo="auto"):
    """
    Calcula el mejor orden para visitar los aeropuertos elegidos.

    Parámetros
      aeropuertos : lista de IATA; el primero es el origen.
      cerrado     : True = ciclo que vuelve al origen; False = ruta abierta.
      destino     : (solo abierta) IATA donde debe terminar; se agrega si no estaba.
      algoritmo   : "fuerza_bruta", "backtracking", "held_karp", "heuristica" o
                    "auto" (Held-Karp hasta MAX_HELD_KARP; heurística por encima).

    Pasos: validar -> matriz de caminos mínimos (Dijkstra) -> diagnosticar
    viabilidad -> resolver sobre la matriz -> expandir los tramos reales.
    Nunca devuelve una ruta falsa: si la instancia es inviable, viable=False y
    "problemas" dice qué aeropuertos no se pueden conectar.
    """
    aeropuertos = list(aeropuertos)
    if not aeropuertos:
        raise ValueError("Elige al menos un aeropuerto")
    if len(set(aeropuertos)) != len(aeropuertos):
        raise ValueError("Hay aeropuertos repetidos")
    faltan = [a for a in aeropuertos + ([destino] if destino else []) if a not in grafo]
    if faltan:
        raise ValueError(f"No están en el grafo: {', '.join(faltan)}")
    if destino is not None:
        if cerrado:
            raise ValueError("El destino fijo solo aplica a rutas abiertas")
        if destino == aeropuertos[0] and len(aeropuertos) > 1:
            raise ValueError("En una ruta abierta el destino debe ser distinto del origen")
        if destino not in aeropuertos:
            aeropuertos.append(destino)
    fin = aeropuertos.index(destino) if destino is not None else None
    if fin == 0:
        fin = None                               # caso n = 1: origen = destino

    n = len(aeropuertos)
    if algoritmo == "auto":
        algoritmo = "held_karp" if n <= MAX_HELD_KARP else "heuristica"
    if algoritmo not in ALGORITMOS:
        raise ValueError(f"Algoritmo desconocido: {algoritmo}")
    exacto = algoritmo in ALGORITMOS_EXACTOS

    matriz = matriz_caminos_minimos(grafo, aeropuertos)
    dist = matriz.dist

    # Orden tal como lo eligió el usuario (con el destino fijo al final), para
    # comparar la ruta original con la optimizada.
    ingresado = [i for i in range(n) if i != fin] + ([fin] if fin is not None else [])
    costo_ingresado = costo_orden(dist, ingresado, cerrado)

    problemas = diagnosticar_inviabilidad(dist, aeropuertos, cerrado, fin)
    if problemas:
        return ResultadoItinerario(
            algoritmo, exacto, False, cerrado, None, inf, costo_ingresado, [], 0, 0,
            problemas, 0,
            "Instancia inviable: hay aeropuertos que no se pueden conectar por la red.")

    sol = ALGORITMOS[algoritmo](dist, cerrado, fin)   # puede lanzar TamanoExcedido
    tramos = _expandir_tramos(matriz, sol.orden, cerrado)
    mensaje = ("Óptimo exacto." if exacto else
               "Resultado aproximado (heurística vecino más cercano + 2-opt): "
               "no garantiza el óptimo.")
    return ResultadoItinerario(
        algoritmo=algoritmo,
        exacto=exacto,
        viable=True,
        cerrado=cerrado,
        orden=[aeropuertos[i] for i in sol.orden],
        costo_km=sol.costo,
        costo_orden_ingresado_km=costo_ingresado,
        tramos=tramos,
        escalas_totales=sum(t["escalas"] for t in tramos),
        vuelos_totales=sum(len(t["camino"]) - 1 for t in tramos),
        problemas=[],
        evaluados=sol.evaluados,
        mensaje=mensaje,
        tramos_ingresado=(_expandir_tramos(matriz, ingresado, cerrado)
                          if costo_ingresado < inf else []),
    )
