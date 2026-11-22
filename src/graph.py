"""
graph.py - Grafo dirigido y ponderado de la red aérea (lista de adyacencia).

Qué hace
--------
Define la clase Grafo, que guarda la red como lista de adyacencia dirigida:
para cada aeropuerto (IATA) se guardan sus destinos directos y el peso de cada
arista (distancia Haversine en km, ya calculada en data_loader.py).

    _ady = {
        "LIM": {"CUZ": 586.4, "BOG": 1880.2, ...},   # salidas de LIM
        "CUZ": {"LIM": 586.4, ...},
        ...
    }

Cada "lista" de vecinos se implementa con un diccionario {destino: peso} en vez de
una lista de tuplas. Sigue siendo una lista de adyacencia (solo se guardan las
aristas que existen, espacio O(V + E)), pero permite consultar el peso de una
arista concreta en O(1) promedio en vez de recorrer todos los vecinos.

El grafo es DIRIGIDO: agregar u -> v no agrega v -> u (733 aristas del dataset no
tienen inversa).

Complejidad (V = nodos, E = aristas)
------------------------------------
- Espacio total ................ O(V + E).
- agregar_nodo / agregar_arista  O(1) promedio.
- vecinos(u) ................... O(1) para obtenerlos, O(grado_salida(u)) para recorrerlos.
- peso / tiene_arista .......... O(1) promedio.
- grado_salida / grado_entrada . O(1) (el grado de entrada se mantiene en un contador).
- subgrafo(S) .................. O(|S| + suma de grados de salida de S).
- construir_grafo(dataset) ..... O(V + E).
"""

from src.data_loader import obtener_dataset

# Rectángulo de latitud/longitud con el que el informe obtuvo el subgrafo de
# Sudamérica (306 nodos y 785 conexiones): (lat_min, lat_max, lon_min, lon_max).
RECTANGULO_SUDAMERICA = (-56, 13, -82, -34)


class Grafo:
    """Grafo dirigido y ponderado con lista de adyacencia."""

    def __init__(self):
        # nodo -> {vecino: peso}. Las claves de este diccionario son TODOS los nodos,
        # incluso los que no tienen salidas (tendrán un diccionario vacío).
        self._ady = {}
        # nodo -> cantidad de aristas que llegan a él. Se actualiza al agregar aristas
        # para que grado_entrada sea O(1) y no haya que recorrer todo el grafo.
        self._grado_entrada = {}
        # Contador de aristas, para que num_aristas sea O(1).
        self._num_aristas = 0

    # ----------------------------------------------------------------------------------
    # Construcción
    # ----------------------------------------------------------------------------------
    def agregar_nodo(self, u):
        """Agrega el nodo u si no existe. O(1) promedio."""
        if u not in self._ady:
            self._ady[u] = {}
            self._grado_entrada[u] = 0

    def agregar_arista(self, u, v, peso):
        """
        Agrega la arista dirigida u -> v con su peso. O(1) promedio.

        - Si los nodos no existen se crean.
        - Si la arista ya existía solo se actualiza el peso (no se cuenta dos veces):
          el informe trabaja con aristas únicas por par origen-destino.
        - Se rechazan pesos negativos porque Dijkstra solo es correcto con pesos
          no negativos (y una distancia en km nunca es negativa).
        """
        if peso < 0:
            raise ValueError(f"Peso negativo en {u}->{v}: {peso}")
        self.agregar_nodo(u)
        self.agregar_nodo(v)
        if v not in self._ady[u]:
            self._num_aristas += 1
            self._grado_entrada[v] += 1
        self._ady[u][v] = float(peso)

    # ----------------------------------------------------------------------------------
    # Consultas
    # ----------------------------------------------------------------------------------
    def __contains__(self, u):
        """Permite escribir  "LIM" in grafo. O(1)."""
        return u in self._ady

    def nodos(self):
        """Lista de nodos (en orden de inserción). O(V)."""
        return list(self._ady)

    def num_nodos(self):
        return len(self._ady)

    def num_aristas(self):
        return self._num_aristas

    def vecinos(self, u):
        """
        Pares (destino, peso) de las aristas que salen de u. O(1) para obtener la
        vista; recorrerla cuesta O(grado_salida(u)). Lanza KeyError si u no existe,
        para que un IATA mal escrito no pase desapercibido.
        """
        return self._ady[u].items()

    def peso(self, u, v):
        """Peso de u -> v, o None si esa arista no existe. O(1) promedio."""
        return self._ady.get(u, {}).get(v)

    def tiene_arista(self, u, v):
        return v in self._ady.get(u, {})

    def aristas(self):
        """Generador de todas las aristas (u, v, peso). O(V + E) al recorrerlo."""
        for u, salidas in self._ady.items():
            for v, p in salidas.items():
                yield u, v, p

    def grado_salida(self, u):
        """Número de destinos directos desde u (lo que el informe usa para los hubs)."""
        return len(self._ady[u])

    def grado_entrada(self, u):
        """Número de aeropuertos que tienen vuelo directo hacia u."""
        return self._grado_entrada[u]

    # ----------------------------------------------------------------------------------
    # Subgrafos
    # ----------------------------------------------------------------------------------
    def subgrafo(self, nodos):
        """
        Subgrafo inducido por el conjunto de nodos dado: conserva esos nodos y solo
        las aristas cuyos DOS extremos están en el conjunto.
        O(|S| + suma de grados de salida de S).

        Se usa para trabajar con regiones (Sudamérica) o con muestras de 10, 100 y
        1000 aeropuertos en el benchmark. Los nodos que no existen se ignoran.
        """
        conjunto = {u for u in nodos if u in self._ady}
        sub = Grafo()
        # Primero se agregan todos los nodos, para que también aparezcan los que
        # quedan sin aristas dentro del subgrafo.
        for u in self._ady:          # se recorre self._ady para conservar el orden
            if u in conjunto:
                sub.agregar_nodo(u)
        for u in sub._ady:
            for v, p in self._ady[u].items():
                if v in conjunto:
                    sub.agregar_arista(u, v, p)
        return sub


# --------------------------------------------------------------------------------------
# Funciones de construcción a partir del dataset limpio
# --------------------------------------------------------------------------------------
def construir_grafo(dataset=None):
    """
    Crea el Grafo a partir del DatasetLimpio de data_loader. O(V + E).
    Si no se pasa dataset, se usa obtener_dataset() (lee data/clean/).
    """
    if dataset is None:
        dataset = obtener_dataset()
    g = Grafo()
    for iata in dataset.aeropuertos:
        g.agregar_nodo(iata)
    for ruta in dataset.rutas.values():
        g.agregar_arista(ruta.origen, ruta.destino, ruta.distancia_km)
    return g


def nodos_en_rectangulo(aeropuertos, rectangulo):
    """
    IATA de los aeropuertos cuya latitud y longitud caen dentro del rectángulo
    (lat_min, lat_max, lon_min, lon_max), con bordes incluidos. O(V).
    Es el mismo filtro con el que el informe obtuvo el subgrafo de Sudamérica.
    """
    lat_min, lat_max, lon_min, lon_max = rectangulo
    return {
        iata for iata, a in aeropuertos.items()
        if lat_min <= a.latitud <= lat_max and lon_min <= a.longitud <= lon_max
    }
