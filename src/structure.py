"""
structure.py - Análisis estructural de la red: hubs, SCC, UFDS y MST.

Qué hace (sección 4.2 del informe, "Análisis estructural")
-----------------------------------------------------------
1. Hubs: ranking de aeropuertos por grado de salida (número de destinos directos).
2. SCC (componentes fuertemente conexas): grupos de aeropuertos donde cada uno puede
   llegar a cada otro respetando el sentido de los vuelos. Se calcula con Tarjan
   iterativo; Kosaraju se incluye solo para verificar a Tarjan en las pruebas.
3. UFDS (Union-Find): agrupa aeropuertos conectados ignorando el sentido de los
   vuelos (versión no dirigida del grafo, 17 891 conexiones).
4. MST (árbol de expansión mínima): la red troncal no dirigida de menor distancia
   total que mantiene conectado todo lo que ya estaba conectado. Si la red no es
   conexa se obtiene un BOSQUE de expansión mínima (un árbol por componente).
   Kruskal (con el UFDS) es el principal; Prim (con heapq) verifica el resultado.

Complejidad (V = nodos, E = aristas dirigidas, E' = conexiones no dirigidas)
----------------------------------------------------------------------------
- ranking_hubs ............ O(V log V) (ordenar por grado).
- tarjan_scc .............. O(V + E) tiempo, O(V) espacio.
- kosaraju_scc ............ O(V + E) tiempo, O(V + E) espacio (grafo transpuesto).
- UFDS .................... O(α(V)) amortizado por operación (α = inversa de
                            Ackermann, < 5 en la práctica) con compresión de caminos
                            y unión por rango.
- conexiones_no_dirigidas . O(E).
- kruskal ................. O(E' log E') (dominado por ordenar las conexiones).
- prim .................... O(E' log E') con heapq y borrado perezoso.
"""

import heapq
from typing import NamedTuple


# ======================================================================================
# 1. Hubs por grado
# ======================================================================================
def ranking_hubs(grafo, top=None):
    """
    Lista de aeropuertos ordenada por grado de salida (destinos directos), de mayor
    a menor. Cada elemento: {"iata", "salida", "entrada", "total"}.
    Desempate: mayor grado de entrada y luego IATA alfabético (resultado determinista).
    Tiempo O(V log V), espacio O(V).
    """
    filas = [{"iata": u,
              "salida": grafo.grado_salida(u),
              "entrada": grafo.grado_entrada(u),
              "total": grafo.grado_salida(u) + grafo.grado_entrada(u)}
             for u in grafo.nodos()]
    filas.sort(key=lambda f: (-f["salida"], -f["entrada"], f["iata"]))
    return filas[:top] if top is not None else filas


def mediana(valores):
    """Mediana de una lista de números (ordena una copia). O(n log n)."""
    datos = sorted(valores)
    n = len(datos)
    if n == 0:
        raise ValueError("Lista vacía")
    medio = n // 2
    return datos[medio] if n % 2 else (datos[medio - 1] + datos[medio]) / 2


def mediana_destinos_directos(grafo):
    """
    Mediana de destinos directos entre los aeropuertos CON al menos una salida
    (así la define el informe: "la mitad de los aeropuertos con vuelos de salida
    tiene 3 destinos directos o menos"). O(V log V).
    """
    return mediana([grafo.grado_salida(u) for u in grafo.nodos() if grafo.grado_salida(u) > 0])


# ======================================================================================
# 2. Componentes fuertemente conexas
# ======================================================================================
class ResultadoSCC(NamedTuple):
    componentes: list      # listas de IATA, de la más grande a la más pequeña
    tamanos: list          # tamaño de cada componente (mismo orden)
    componente_de: dict    # IATA -> índice de su componente en "componentes"

    @property
    def gigante(self):
        """La componente más grande (la red troncal mutuamente alcanzable)."""
        return self.componentes[0] if self.componentes else []


def _ordenar_componentes(componentes):
    """Ordena por tamaño (desc.) y luego alfabéticamente: resultado comparable. O(V log V)."""
    comps = [sorted(c) for c in componentes]
    comps.sort(key=lambda c: (-len(c), c[0]))
    componente_de = {u: i for i, c in enumerate(comps) for u in c}
    return ResultadoSCC(comps, [len(c) for c in comps], componente_de)


def tarjan_scc(grafo):
    """
    Algoritmo de Tarjan (1972), versión ITERATIVA.

    Idea: un DFS numera cada nodo en orden de descubrimiento (indice) y calcula
    low[u] = el menor índice alcanzable desde el subárbol de u usando como máximo
    una arista hacia un nodo que sigue en la pila. Si al terminar u se cumple
    low[u] == indice[u], u es la "raíz" de una SCC: se sacan de la pila todos los
    nodos hasta u y forman esa componente.

    Para no usar recursión (3 133 nodos superarían el límite de Python) se simula la
    pila de llamadas con una lista de pares (nodo, iterador de vecinos): el iterador
    recuerda por qué vecino iba el nodo cuando se "llamó" a un hijo.

    Tiempo O(V + E): cada nodo se descubre una vez y cada arista se mira una vez.
    Espacio O(V).
    """
    indice, low = {}, {}
    pila, en_pila = [], set()          # pila de Tarjan (candidatos a la SCC actual)
    componentes = []
    contador = 0

    for s in grafo.nodos():
        if s in indice:
            continue
        indice[s] = low[s] = contador
        contador += 1
        pila.append(s)
        en_pila.add(s)
        llamadas = [(s, iter(grafo.vecinos(s)))]   # pila de "llamadas recursivas"

        while llamadas:
            u, vecinos = llamadas[-1]
            bajo_a_hijo = False
            for v, _peso in vecinos:
                if v not in indice:
                    # Arista de árbol: se "llama" a v (se descubre y se apila).
                    indice[v] = low[v] = contador
                    contador += 1
                    pila.append(v)
                    en_pila.add(v)
                    llamadas.append((v, iter(grafo.vecinos(v))))
                    bajo_a_hijo = True
                    break
                if v in en_pila:
                    # Arista hacia un nodo de la SCC en construcción: actualiza low.
                    low[u] = min(low[u], indice[v])
            if bajo_a_hijo:
                continue

            # u terminó (se agotaron sus vecinos): "retorno" de la llamada.
            llamadas.pop()
            if llamadas:
                padre = llamadas[-1][0]
                low[padre] = min(low[padre], low[u])
            if low[u] == indice[u]:
                # u es raíz de una SCC: se desapila hasta u.
                comp = []
                while True:
                    w = pila.pop()
                    en_pila.remove(w)
                    comp.append(w)
                    if w == u:
                        break
                componentes.append(comp)

    return _ordenar_componentes(componentes)


def kosaraju_scc(grafo):
    """
    Algoritmo de Kosaraju (verificación cruzada de Tarjan), iterativo.

    1. DFS sobre el grafo guardando el orden de FINALIZACIÓN de cada nodo.
    2. Se construye el grafo transpuesto (todas las aristas invertidas).
    3. Se recorren los nodos en orden de finalización decreciente; cada DFS sobre el
       transpuesto que parte de un nodo no visitado encuentra exactamente una SCC.
    Tiempo O(V + E), espacio O(V + E) por el transpuesto.
    """
    # Paso 1: orden de finalización (DFS iterativo con iteradores, como en Tarjan).
    visitado, orden_fin = set(), []
    for s in grafo.nodos():
        if s in visitado:
            continue
        visitado.add(s)
        llamadas = [(s, iter(grafo.vecinos(s)))]
        while llamadas:
            u, vecinos = llamadas[-1]
            for v, _peso in vecinos:
                if v not in visitado:
                    visitado.add(v)
                    llamadas.append((v, iter(grafo.vecinos(v))))
                    break
            else:
                # El for terminó sin break: u no tiene más vecinos por visitar.
                llamadas.pop()
                orden_fin.append(u)

    # Paso 2: grafo transpuesto como diccionario de listas.
    transpuesto = {u: [] for u in grafo.nodos()}
    for u, v, _peso in grafo.aristas():
        transpuesto[v].append(u)

    # Paso 3: DFS sobre el transpuesto en orden de finalización inverso.
    asignado, componentes = set(), []
    for s in reversed(orden_fin):
        if s in asignado:
            continue
        comp, pila = [], [s]
        asignado.add(s)
        while pila:
            u = pila.pop()
            comp.append(u)
            for v in transpuesto[u]:
                if v not in asignado:
                    asignado.add(v)
                    pila.append(v)
        componentes.append(comp)
    return _ordenar_componentes(componentes)


# ======================================================================================
# 3. UFDS (Union-Find Disjoint Sets)
# ======================================================================================
class UFDS:
    """
    Conjuntos disjuntos con:
    - Compresión de caminos: al buscar el representante, todos los nodos del camino
      quedan apuntando directo a la raíz (las búsquedas siguientes son casi O(1)).
    - Unión por rango: el árbol más bajo se cuelga del más alto, así los árboles no
      crecen en altura innecesariamente.
    Juntas dan O(α(n)) amortizado por operación. Espacio O(n).
    """

    def __init__(self, elementos=()):
        self.padre = {}
        self.rango = {}
        self.num_conjuntos = 0
        for x in elementos:
            self.agregar(x)

    def agregar(self, x):
        """Crea el conjunto {x} si x no existía. O(1)."""
        if x not in self.padre:
            self.padre[x] = x
            self.rango[x] = 0
            self.num_conjuntos += 1

    def encontrar(self, x):
        """
        Representante (raíz) del conjunto de x, con compresión de caminos.
        Se hace en dos pasadas iterativas (sin recursión): 1) subir hasta la raíz;
        2) volver a recorrer el camino haciendo que cada nodo apunte a la raíz.
        """
        raiz = x
        while self.padre[raiz] != raiz:
            raiz = self.padre[raiz]
        while self.padre[x] != raiz:
            siguiente = self.padre[x]
            self.padre[x] = raiz
            x = siguiente
        return raiz

    def unir(self, a, b):
        """
        Une los conjuntos de a y b (unión por rango). Devuelve True si estaban
        separados (hubo unión) y False si ya eran el mismo conjunto: Kruskal usa
        ese valor para saber si una arista formaría un ciclo.
        """
        ra, rb = self.encontrar(a), self.encontrar(b)
        if ra == rb:
            return False
        if self.rango[ra] < self.rango[rb]:
            ra, rb = rb, ra                  # ra queda como el de mayor rango
        self.padre[rb] = ra
        if self.rango[ra] == self.rango[rb]:
            self.rango[ra] += 1              # solo crece si tenían la misma altura
        self.num_conjuntos -= 1
        return True

    def mismo_conjunto(self, a, b):
        return self.encontrar(a) == self.encontrar(b)

    def grupos(self):
        """Lista de grupos (listas ordenadas), del más grande al más pequeño. O(n log n)."""
        por_raiz = {}
        for x in self.padre:
            por_raiz.setdefault(self.encontrar(x), []).append(x)
        grupos = [sorted(g) for g in por_raiz.values()]
        grupos.sort(key=lambda g: (-len(g), g[0]))
        return grupos


def conexiones_no_dirigidas(grafo):
    """
    Versión no dirigida del grafo: {(a, b): peso} con a < b (cada par una sola vez).
    Peso de la conexión {u, v}: si existen u->v y v->u, el menor de los dos; si solo
    existe uno, ese. (Con Haversine ambos sentidos pesan igual, pero la regla deja
    el código correcto para cualquier peso.) Tiempo O(E), espacio O(E').
    """
    conexiones = {}
    for u, v, p in grafo.aristas():
        clave = (u, v) if u < v else (v, u)
        if clave not in conexiones or p < conexiones[clave]:
            conexiones[clave] = p
    return conexiones


def componentes_conexas_ufds(grafo):
    """
    Agrupa aeropuertos conectados sin importar el sentido de los vuelos: une los
    dos extremos de cada conexión. O(V + E · α(V)).
    """
    uf = UFDS(grafo.nodos())
    for u, v, _peso in grafo.aristas():
        uf.unir(u, v)
    return uf.grupos()


# ======================================================================================
# 4. Árbol (bosque) de expansión mínima
# ======================================================================================
class ResultadoMST(NamedTuple):
    aristas: list          # [(u, v, peso)] del bosque
    costo_total: float     # suma de pesos en km
    num_nodos: int
    num_componentes: int   # árboles del bosque (1 si la red es conexa)

    @property
    def num_aristas(self):
        return len(self.aristas)


def kruskal(nodos, conexiones):
    """
    Kruskal (1956), algoritmo voraz:
      1. Ordena las conexiones de menor a mayor peso.
      2. Recorre en ese orden y acepta una conexión si une dos grupos distintos (no
         forma ciclo). El UFDS responde eso en casi O(1).
    Si la red no es conexa, al final queda un bosque: aristas = nodos - componentes.
    Tiempo O(E' log E'), espacio O(V + E').
    """
    nodos = list(nodos)
    uf = UFDS(nodos)
    # Orden por (peso, u, v): el desempate hace el resultado determinista.
    ordenadas = sorted(((p, u, v) for (u, v), p in conexiones.items()))
    elegidas, costo = [], 0.0
    for p, u, v in ordenadas:
        if uf.unir(u, v):
            elegidas.append((u, v, p))
            costo += p
            if len(elegidas) == len(nodos) - 1:
                break                         # ya es un árbol: no hace falta seguir
    return ResultadoMST(elegidas, costo, len(nodos), uf.num_conjuntos)


def prim(nodos, conexiones):
    """
    Prim (1957) con heapq, usado como verificación de Kruskal:
    desde un nodo inicial agrega siempre la conexión más barata que sale del árbol
    hacia un nodo nuevo. Si quedan nodos sin visitar (red no conexa), arranca un árbol
    nuevo desde uno de ellos: así también produce el bosque.
    Tiempo O(E' log E') (borrado perezoso en el montículo), espacio O(V + E').
    """
    ady = {u: [] for u in nodos}
    for (u, v), p in conexiones.items():
        ady[u].append((p, v))
        ady[v].append((p, u))

    en_arbol, elegidas, costo, arboles = set(), [], 0.0, 0
    for inicio in ady:
        if inicio in en_arbol:
            continue
        arboles += 1                         # nuevo árbol del bosque
        en_arbol.add(inicio)
        heap = [(p, inicio, v) for p, v in ady[inicio]]
        heapq.heapify(heap)
        while heap:
            p, u, v = heapq.heappop(heap)
            if v in en_arbol:
                continue                     # entrada vieja: v ya se agregó por otra
            en_arbol.add(v)
            elegidas.append((u, v, p))
            costo += p
            for p2, w in ady[v]:
                if w not in en_arbol:
                    heapq.heappush(heap, (p2, v, w))
    return ResultadoMST(elegidas, costo, len(ady), arboles)


def bosque_expansion_minima(grafo, metodo="kruskal"):
    """Bosque de expansión mínima de la versión no dirigida del grafo."""
    conexiones = conexiones_no_dirigidas(grafo)
    algoritmo = {"kruskal": kruskal, "prim": prim}[metodo]
    return algoritmo(grafo.nodos(), conexiones)
