"""
divide_conquer.py - Ruta de menor distancia por divide y vencerás sobre regiones aéreas.

Idea (sección 4.2 del informe: "divide la red en regiones aéreas, resuelve cada una
por separado y las une mediante aeropuertos de enlace")
-------------------------------------------------------------------------------------
DIVIDIR
  Cada aeropuerto pertenece a una región. Se usa la ZONA PRINCIPAL de su zona horaria
  (America, Europe, Asia, Africa, Australia, Pacific), porque:
  - es un dato que ya trae el dataset y no hay que inventar fronteras;
  - es la misma lista blanca de la limpieza, así que TODO aeropuerto tiene región;
  - coincide con la partición del Hito 1 (parte A América, B Asia + Oceanía,
    C Europa + África).
  Se puede pasar cualquier otra partición (por ejemplo, rectángulos de lat/lon).

  Aeropuertos de ENLACE de una región R:
  - entradas: reciben al menos un vuelo desde otra región;
  - salidas:  tienen al menos un vuelo hacia otra región.

RESOLVER CADA REGIÓN (preproceso, una sola vez)
  Para cada entrada e de R se corre Dijkstra SOLO dentro de R y se guarda un "atajo"
  e -> s con la distancia mínima interna a cada salida s de R. Cada región se resuelve
  sin mirar a las demás.
  Poda exacta de atajos: si el camino mínimo e -> s pasa por otro aeropuerto x que es
  entrada y salida a la vez, el atajo e -> s sobra (e -> x y x -> s suman lo mismo,
  porque todo subcamino de un camino mínimo también es mínimo). Sin la poda, cada
  región aportaría |entradas| x |salidas| atajos.

COMBINAR (cada consulta origen -> destino)
  Un solo Dijkstra con corte en el destino sobre un grafo "mixto":
  - dentro de la región del origen y la del destino se usan los vuelos reales
    (ahí están el principio y el final de la ruta, que pueden ser cualquier aeropuerto);
  - en las demás regiones (las intermedias) solo existen los aeropuertos de enlace,
    unidos por los atajos del preproceso y por los vuelos entre regiones.
  Así la búsqueda cruza una región intermedia de un salto, sin explorar sus aeropuertos
  interiores. Después cada atajo usado se expande a su camino real.

Por qué es EXACTO
  Cualquier ruta se parte en tramos dentro de una sola región, separados por vuelos
  entre regiones. Los tramos en la región de origen o de destino usan vuelos reales.
  Un tramo en una región intermedia entra por una entrada y sale por una salida, y su
  distancia es al menos la del atajo (o la cadena de atajos tras la poda). Y cada atajo
  es una ruta real. Por eso el mínimo del grafo mixto es el mínimo de la red completa
  (las pruebas lo comparan con Dijkstra en miles de pares).

Complejidad (V_R, E_R = nodos y aristas de la región R; S = aeropuertos de enlace;
A = atajos + vuelos entre regiones)
  Preproceso: Σ_R |entradas_R| · O((V_R + E_R) log V_R), una sola vez.
  Consulta:   O((V_Ro + E_Ro + V_Rd + E_Rd + S + A) log V) en el peor caso, más la
              expansión de los atajos usados. Ahorra trabajo frente a Dijkstra completo
              cuando la ruta cruza regiones intermedias grandes; se mide con contadores
              de nodos y relajaciones (ResultadoRegiones.trabajo).
"""

from math import inf
from typing import NamedTuple

from src.data_loader import zona_principal
from src.graph import Grafo
from src.shortest_path import dijkstra, dijkstra_camino
from src.traversal import reconstruir_camino

EPSILON = 1e-9


def regiones_por_zona(aeropuertos):
    """{IATA: región} usando la zona principal de la zona horaria. O(V)."""
    return {iata: zona_principal(a.zona_horaria) for iata, a in aeropuertos.items()}


class _GrafoMixto:
    """
    Vista del grafo para UNA consulta (no copia nada, no modifica nada):
    - aeropuertos de las regiones del origen y del destino: sus vuelos reales;
    - aeropuertos de regiones intermedias: solo sus atajos y vuelos entre regiones.
    Tiene la misma interfaz que Grafo para Dijkstra ("in" y vecinos).
    """

    def __init__(self, dv, regiones_reales):
        self.dv = dv
        self.reales = regiones_reales

    def __contains__(self, u):
        return u in self.dv.grafo

    def vecinos(self, u):
        if self.dv.region_de[u] in self.reales:
            return self.dv.grafo.vecinos(u)          # vuelos reales
        if u in self.dv.enlaces:
            return self.dv.enlaces.vecinos(u)        # atajos + vuelos entre regiones
        return ()                                    # interior de región intermedia


class ResultadoRegiones(NamedTuple):
    km: float
    camino: list               # camino real completo (None si es inalcanzable)
    regiones: list             # regiones atravesadas, en orden
    atajos_usados: int         # tramos intermedios resueltos con el preproceso
    trabajo: dict              # contadores de la consulta: nodos y relajaciones


class DivideVenceras:
    """Preprocesa las regiones una vez y responde consultas origen -> destino."""

    def __init__(self, grafo, region_de):
        faltan = [u for u in grafo.nodos() if u not in region_de]
        if faltan:
            raise ValueError(f"Hay aeropuertos sin región: {faltan[:5]}")
        self.grafo = grafo
        self.region_de = region_de
        self.trabajo_preproceso = {}
        self.atajos_podados = 0

        # ---------------- DIVIDIR ----------------
        miembros = {}
        for u in grafo.nodos():
            miembros.setdefault(region_de[u], []).append(u)
        self.regiones = {r: grafo.subgrafo(nodos) for r, nodos in miembros.items()}
        self.entradas = {r: set() for r in self.regiones}
        self.salidas = {r: set() for r in self.regiones}
        # Grafo de enlaces: vuelos entre regiones + atajos internos (se agregan abajo).
        self.enlaces = Grafo()
        for u, v, p in grafo.aristas():
            if region_de[u] != region_de[v]:
                self.salidas[region_de[u]].add(u)
                self.entradas[region_de[v]].add(v)
                self.enlaces.agregar_arista(u, v, p)

        # ------------- RESOLVER CADA REGIÓN -------------
        for r, g in self.regiones.items():
            puente = self.entradas[r] & self.salidas[r]      # entrada y salida a la vez
            for e in sorted(self.entradas[r]):
                dist, padre = dijkstra(g, e, contador=self.trabajo_preproceso)
                for s in self.salidas[r]:
                    if s == e or s not in dist:
                        continue
                    # ¿El camino mínimo e -> s pasa por un aeropuerto "puente"?
                    x = padre.get(s)
                    while x is not None and x != e and x not in puente:
                        x = padre.get(x)
                    if x is not None and x != e:
                        self.atajos_podados += 1             # cubierto por e -> x -> s
                        continue
                    self.enlaces.agregar_arista(e, s, dist[s])

    # ----------------------------------------------------------------------------------
    def resumen(self):
        """Tamaño de cada región y del grafo de enlaces (para el informe y la interfaz)."""
        return {
            "criterio": "zona principal de la zona horaria",
            "regiones": {r: {"aeropuertos": g.num_nodos(), "rutas_internas": g.num_aristas(),
                             "entradas": len(self.entradas[r]), "salidas": len(self.salidas[r])}
                         for r, g in sorted(self.regiones.items())},
            "nodos_enlace": self.enlaces.num_nodos(),
            "aristas_enlace": self.enlaces.num_aristas(),
            "atajos_podados": self.atajos_podados,
            "trabajo_preproceso": dict(self.trabajo_preproceso),
        }

    def ruta(self, origen, destino):
        """
        Ruta de menor distancia combinando regiones. Devuelve ResultadoRegiones;
        km = inf y camino = None si el destino es inalcanzable.
        """
        for x in (origen, destino):
            if x not in self.grafo:
                raise KeyError(f"El aeropuerto {x} no está en el grafo")
        trabajo = {}
        if origen == destino:
            return ResultadoRegiones(0.0, [origen], [self.region_de[origen]], 0, trabajo)

        reales = {self.region_de[origen], self.region_de[destino]}
        mixto = _GrafoMixto(self, reales)
        dist, padre = dijkstra(mixto, origen, destino, contador=trabajo)
        if destino not in dist:
            return ResultadoRegiones(inf, None, [], 0, trabajo)
        secuencia = reconstruir_camino(padre, origen, destino)

        # Expandir: un paso a -> b es un vuelo real si la arista existe y su peso
        # explica la diferencia de distancias; si no, es un atajo de una región
        # intermedia y se reconstruye con Dijkstra dentro de esa región.
        camino, atajos = [origen], 0
        for a, b in zip(secuencia, secuencia[1:]):
            peso = self.grafo.peso(a, b)
            if peso is not None and abs(dist[a] + peso - dist[b]) <= EPSILON * max(1.0, dist[b]):
                camino.append(b)
            else:
                _km, tramo = dijkstra_camino(self.regiones[self.region_de[a]], a, b)
                camino.extend(tramo[1:])
                atajos += 1
        regiones = []
        for u in camino:
            if not regiones or regiones[-1] != self.region_de[u]:
                regiones.append(self.region_de[u])
        return ResultadoRegiones(dist[destino], camino, regiones, atajos, trabajo)
