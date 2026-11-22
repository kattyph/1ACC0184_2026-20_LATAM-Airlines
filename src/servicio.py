"""
servicio.py - Capa de servicio entre los algoritmos y la API web.

Qué hace
--------
- Carga el dataset limpio y construye el grafo UNA sola vez (al crear el servicio).
  Las peticiones web nunca vuelven a abrir la base de datos.
- Guarda en caché los resultados costosos que no cambian mientras el servidor está
  encendido: SCC, UFDS, MST y la tabla de robustez.
- Traduce los resultados de los algoritmos a diccionarios simples (listos para JSON):
  agrega coordenadas para el mapa, redondea km y cambia "inf" por None (JSON no
  admite Infinity).
- Valida las entradas y lanza errores con significado (ErrorEntrada, NoEncontrado,
  Inviable) que app.py convierte en el código HTTP correcto.

No contiene lógica algorítmica propia: solo llama a los módulos de src/.

Complejidad
-----------
- Inicio: O(V + E) para construir el grafo + O(V + E) para SCC y UFDS del resumen.
- Cada consulta tiene la complejidad del algoritmo que llama (BFS O(V + E),
  Dijkstra O((V + E) log V), Held-Karp O(n²·2ⁿ), etc.).
- Las consultas cacheadas (SCC, MST, robustez) cuestan O(1) a partir de la segunda vez.
"""

import csv
import json
import logging
import threading
import unicodedata
from math import inf
from pathlib import Path

from src.data_loader import RAIZ_PROYECTO, obtener_dataset
from src.graph import RECTANGULO_SUDAMERICA, construir_grafo, nodos_en_rectangulo
from src.robustness import (analisis_robustez, cargar_resultado, escalas_adicionales,
                            guardar_resultado, resultado_a_dict)
from src.divide_conquer import DivideVenceras, regiones_por_zona
from src.multicriterio import MAX_ESCALAS_DEFECTO, MAX_ESCALAS_TOPE, frente_pareto
from src.shortest_path import dijkstra, dijkstra_camino
from src.structure import (bosque_expansion_minima, componentes_conexas_ufds,
                           conexiones_no_dirigidas, mediana_destinos_directos,
                           ranking_hubs, tarjan_scc)
from src.traversal import bfs_camino, num_escalas
from src.tsp import (ALGORITMOS, MAX_BACKTRACKING, MAX_FUERZA_BRUTA, MAX_HELD_KARP,
                     planificar_itinerario)

log = logging.getLogger(__name__)

DIR_BENCHMARKS = RAIZ_PROYECTO / "benchmarks"
# Tope de aeropuertos por itinerario: la heurística es polinomial, pero construir la
# matriz cuesta un Dijkstra por aeropuerto; se limita para que la web responda rápido.
MAX_AEROPUERTOS_ITINERARIO = 40


# ======================================================================================
# Errores con significado (app.py los convierte en códigos HTTP)
# ======================================================================================
class ErrorEntrada(ValueError):
    """Parámetro faltante o con formato inválido -> HTTP 400."""


class NoEncontrado(LookupError):
    """IATA o recurso inexistente -> HTTP 404."""


class Inviable(Exception):
    """La consulta es válida pero no tiene solución (ruta inalcanzable) -> HTTP 422."""

    def __init__(self, mensaje, detalle=None):
        super().__init__(mensaje)
        self.detalle = detalle or {}


# ======================================================================================
# Utilidades de formato
# ======================================================================================
def km(valor):
    """Redondea a 1 decimal; inf -> None (JSON no tiene infinito)."""
    return None if valor is None or valor == inf else round(valor, 1)


def _sin_tildes(texto):
    """'Bogotá' -> 'bogota': búsquedas que no dependan de tildes ni mayúsculas."""
    normal = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in normal if not unicodedata.combining(c)).lower()


class ServicioRed:
    """Mantiene el grafo en memoria y responde las consultas de la API."""

    def __init__(self, dataset=None):
        self.dataset = dataset if dataset is not None else obtener_dataset()
        self.aeropuertos = self.dataset.aeropuertos
        self.grafo = construir_grafo(self.dataset)
        self._cache = {}
        # El servidor de desarrollo de Flask atiende peticiones en hilos: el candado
        # evita calcular dos veces el mismo resultado si llegan dos a la vez. Es RLock
        # (reentrante) porque un cálculo cacheado puede pedir otro (el resumen usa SCC).
        self._candado = threading.RLock()
        log.info("Grafo cargado: %d nodos, %d aristas",
                 self.grafo.num_nodos(), self.grafo.num_aristas())

    def _cacheado(self, clave, calcular):
        """Devuelve el valor guardado o lo calcula una sola vez."""
        with self._candado:
            if clave not in self._cache:
                self._cache[clave] = calcular()
            return self._cache[clave]

    # ----------------------------------------------------------------------------------
    # Aeropuertos
    # ----------------------------------------------------------------------------------
    def validar_iata(self, iata, nombre="aeropuerto"):
        """Normaliza el código y comprueba que exista en el grafo."""
        if iata is None or not str(iata).strip():
            raise ErrorEntrada(f"Falta el parámetro '{nombre}'")
        codigo = str(iata).strip().upper()
        if codigo not in self.grafo:
            raise NoEncontrado(f"El aeropuerto '{codigo}' no existe en el grafo")
        return codigo

    def info(self, iata):
        """Datos de un aeropuerto para la interfaz y el mapa. O(1)."""
        a = self.aeropuertos[iata]
        return {"iata": a.iata, "nombre": a.nombre, "ciudad": a.ciudad, "pais": a.pais,
                "lat": a.latitud, "lon": a.longitud,
                "destinos_directos": self.grafo.grado_salida(iata),
                "origenes_directos": self.grafo.grado_entrada(iata)}

    def paises(self):
        return sorted({a.pais for a in self.aeropuertos.values()})

    def buscar(self, pais=None, texto=None, limite=50):
        """
        Lista aeropuertos filtrando por país y/o texto (IATA, nombre, ciudad o país,
        sin importar tildes). Primero el IATA exacto, luego los de más destinos.
        O(V log V).
        """
        if not pais and not texto:
            raise ErrorEntrada("Indica 'pais' o 'q' para buscar aeropuertos")
        pais_n = _sin_tildes(pais) if pais else None
        texto_n = _sin_tildes(texto).strip() if texto else None
        encontrados = []
        for a in self.aeropuertos.values():
            if pais_n and _sin_tildes(a.pais) != pais_n:
                continue
            if texto_n:
                campos = _sin_tildes(f"{a.iata} {a.nombre} {a.ciudad} {a.pais}")
                if texto_n not in campos:
                    continue
            encontrados.append(a.iata)
        encontrados.sort(key=lambda i: (i.lower() != texto_n, -self.grafo.grado_salida(i), i))
        return [self.info(i) for i in encontrados[:limite]]

    def camino_detallado(self, camino):
        """Camino de IATA -> lista de aeropuertos con coordenadas (para el mapa)."""
        return [self.info(i) for i in camino] if camino else []

    # ----------------------------------------------------------------------------------
    # Resumen de la red (todo calculado desde los datos; nada escrito a mano)
    # ----------------------------------------------------------------------------------
    def resumen(self):
        def calcular():
            g = self.grafo
            n, e = g.num_nodos(), g.num_aristas()
            scc = self.scc()
            grupos = self.grupos_ufds()
            sin_inversa = sum(1 for u, v, _ in g.aristas() if not g.tiene_arista(v, u))
            return {
                "nodos": n,
                "aristas": e,
                "aristas_sin_inversa": sin_inversa,
                "conexiones_no_dirigidas": len(conexiones_no_dirigidas(g)),
                "pares_posibles": n * (n - 1),
                "densidad_pct": round(100 * e / (n * (n - 1)), 2),
                "aeropuertos_con_salida": sum(1 for u in g.nodos() if g.grado_salida(u) > 0),
                "mediana_destinos_directos": mediana_destinos_directos(g),
                "num_scc": len(scc.componentes),
                "scc_gigante": len(scc.gigante),
                "grupos_ufds": len(grupos),
                "grupo_ufds_mayor": len(grupos[0]) if grupos else 0,
                "top_hubs": self.hubs(3),
                "reporte_limpieza": self.dataset.reporte,
                "topes": {"fuerza_bruta": MAX_FUERZA_BRUTA, "backtracking": MAX_BACKTRACKING,
                          "held_karp": MAX_HELD_KARP,
                          "itinerario": MAX_AEROPUERTOS_ITINERARIO,
                          "max_escalas": MAX_ESCALAS_TOPE,
                          "max_escalas_defecto": MAX_ESCALAS_DEFECTO},
            }
        return self._cacheado("resumen", calcular)

    # ----------------------------------------------------------------------------------
    # Rutas: menos escalas (BFS) vs menor distancia (Dijkstra)
    # ----------------------------------------------------------------------------------
    def _describir_camino(self, camino, algoritmo):
        distancia = sum(self.grafo.peso(u, v) for u, v in zip(camino, camino[1:]))
        return {"algoritmo": algoritmo, "camino": camino,
                "aeropuertos": self.camino_detallado(camino),
                "km": km(distancia), "escalas": num_escalas(camino),
                "vuelos": len(camino) - 1}

    def rutas(self, origen, destino):
        origen = self.validar_iata(origen, "origen")
        destino = self.validar_iata(destino, "destino")
        camino_bfs = bfs_camino(self.grafo, origen, destino)
        if camino_bfs is None:
            raise Inviable(f"No existe ninguna ruta de {origen} a {destino} en la red",
                           {"origen": origen, "destino": destino})
        _, camino_dij = dijkstra_camino(self.grafo, origen, destino)
        return {"origen": origen, "destino": destino,
                "menos_escalas": self._describir_camino(camino_bfs, "BFS"),
                "menor_distancia": self._describir_camino(camino_dij, "Dijkstra")}

    # ----------------------------------------------------------------------------------
    # DP multicriterio (frente de Pareto) y divide y vencerás por regiones
    # ----------------------------------------------------------------------------------
    def frente_pareto(self, origen, destino, max_escalas=MAX_ESCALAS_DEFECTO):
        """
        Rutas no dominadas (escalas, km) con hasta max_escalas escalas, más la
        distancia mínima global (Dijkstra) para indicar si el frente ya la alcanza.
        """
        origen = self.validar_iata(origen, "origen")
        destino = self.validar_iata(destino, "destino")
        r = frente_pareto(self.grafo, origen, destino, max_escalas)
        km_global, _ = dijkstra_camino(self.grafo, origen, destino)
        if not r.frente:
            minimo = bfs_camino(self.grafo, origen, destino)
            if minimo is None:
                raise Inviable(f"No existe ninguna ruta de {origen} a {destino} en la red",
                               {"origen": origen, "destino": destino})
            raise Inviable(f"No hay ruta de {origen} a {destino} con {max_escalas} escalas o menos: "
                           f"se necesitan al menos {num_escalas(minimo)}",
                           {"escalas_minimas": num_escalas(minimo)})
        frente = [{"escalas": p["escalas"], "vuelos": p["vuelos"], "km": km(p["km"]),
                   "camino": p["camino"], "aeropuertos": self.camino_detallado(p["camino"])}
                  for p in r.frente]
        return {"origen": origen, "destino": destino, "max_escalas": max_escalas,
                "algoritmo": "Programación dinámica por capas (aeropuerto, vuelos)",
                "frente": frente, "menor_distancia_global_km": km(km_global),
                "incluye_menor_distancia": abs(r.frente[-1]["km"] - km_global) < 1e-6,
                "capas_calculadas": r.capas_calculadas}

    def divide_venceras(self):
        """Preproceso de regiones (≈4 s), una sola vez por servidor."""
        def calcular():
            log.info("Preprocesando regiones para divide y vencerás")
            return DivideVenceras(self.grafo, regiones_por_zona(self.aeropuertos))
        return self._cacheado("divide_venceras", calcular)

    def ruta_regiones(self, origen, destino):
        origen = self.validar_iata(origen, "origen")
        destino = self.validar_iata(destino, "destino")
        dv = self.divide_venceras()
        r = dv.ruta(origen, destino)
        if r.camino is None:
            raise Inviable(f"No existe ninguna ruta de {origen} a {destino} en la red",
                           {"origen": origen, "destino": destino})
        # Trabajo de Dijkstra sobre toda la red, para comparar.
        contador = {}
        dijkstra(self.grafo, origen, destino, contador=contador)
        return {"origen": origen, "destino": destino,
                "algoritmo": "Divide y vencerás por regiones (zona horaria)",
                "km": km(r.km), "camino": r.camino,
                "aeropuertos": self.camino_detallado(r.camino),
                "escalas": num_escalas(r.camino), "regiones": r.regiones,
                "atajos_usados": r.atajos_usados,
                "trabajo": {"regiones": r.trabajo, "dijkstra_completo": contador},
                "resumen_regiones": dv.resumen()}

    # ----------------------------------------------------------------------------------
    # Itinerario multicidad
    # ----------------------------------------------------------------------------------
    def _tramos_json(self, tramos):
        return [{"origen": t["origen"], "destino": t["destino"], "camino": t["camino"],
                 "aeropuertos": self.camino_detallado(t["camino"]),
                 "km": km(t["km"]), "escalas": t["escalas"]} for t in tramos]

    def itinerario(self, aeropuertos, modo="cerrado", destino=None, algoritmo="auto"):
        if not isinstance(aeropuertos, list) or len(aeropuertos) < 2:
            raise ErrorEntrada("Envía una lista 'aeropuertos' con al menos 2 códigos IATA")
        if len(aeropuertos) > MAX_AEROPUERTOS_ITINERARIO:
            raise ErrorEntrada(f"Máximo {MAX_AEROPUERTOS_ITINERARIO} aeropuertos por itinerario")
        if modo not in ("cerrado", "abierto"):
            raise ErrorEntrada("'modo' debe ser 'cerrado' o 'abierto'")
        if algoritmo != "auto" and algoritmo not in ALGORITMOS:
            raise ErrorEntrada(f"Algoritmo desconocido: {algoritmo}")
        codigos = [self.validar_iata(a) for a in aeropuertos]
        if len(set(codigos)) != len(codigos):
            raise ErrorEntrada("Hay aeropuertos repetidos en la lista")
        cerrado = modo == "cerrado"
        if destino:
            if cerrado:
                raise ErrorEntrada("El destino fijo solo se usa en modo 'abierto'")
            destino = self.validar_iata(destino, "destino")
            if destino == codigos[0]:
                raise ErrorEntrada("El destino debe ser distinto del origen")
        else:
            destino = None

        # TamanoExcedido (subclase de ValueError) sube hasta app.py -> HTTP 400.
        r = planificar_itinerario(self.grafo, codigos, cerrado=cerrado, destino=destino,
                                  algoritmo=algoritmo)
        if not r.viable:
            raise Inviable(r.mensaje, {"problemas": r.problemas})

        ingresado = r.costo_orden_ingresado_km
        mejora = None
        if ingresado < inf and ingresado > 0:
            mejora = round(100 * (ingresado - r.costo_km) / ingresado, 2)
        return {
            "algoritmo": r.algoritmo,
            "exacto": r.exacto,
            "aproximado": not r.exacto,
            "mensaje": r.mensaje,
            "modo": modo,
            "orden": r.orden,
            "aeropuertos_orden": self.camino_detallado(r.orden),
            "costo_km": km(r.costo_km),
            "costo_orden_ingresado_km": km(ingresado),
            "mejora_pct": mejora,
            "escalas_totales": r.escalas_totales,
            "vuelos_totales": r.vuelos_totales,
            "evaluados": r.evaluados,
            "tramos": self._tramos_json(r.tramos),
            "tramos_ingresado": self._tramos_json(r.tramos_ingresado),
        }

    # ----------------------------------------------------------------------------------
    # Estructura: hubs, SCC, UFDS, MST
    # ----------------------------------------------------------------------------------
    def hubs(self, k=10):
        return [{**f, **self.info(f["iata"])} for f in ranking_hubs(self.grafo, top=k)]

    def scc(self):
        return self._cacheado("scc", lambda: tarjan_scc(self.grafo))

    def grupos_ufds(self):
        return self._cacheado("ufds", lambda: componentes_conexas_ufds(self.grafo))

    def scc_resumen(self, maximo=25):
        scc = self.scc()
        tamanos = {}
        for t in scc.tamanos:
            tamanos[t] = tamanos.get(t, 0) + 1
        return {
            "num_componentes": len(scc.componentes),
            "gigante": len(scc.gigante),
            "distribucion": [{"tamano": t, "cantidad": c}
                             for t, c in sorted(tamanos.items(), reverse=True)],
            "componentes": [{"indice": i, "tamano": len(c), "ejemplo": c[:6]}
                            for i, c in enumerate(scc.componentes[:maximo])],
        }

    def scc_miembros(self, indice):
        scc = self.scc()
        if not 0 <= indice < len(scc.componentes):
            raise NoEncontrado(f"No existe la componente {indice}")
        return {"indice": indice, "tamano": len(scc.componentes[indice]),
                "aeropuertos": self.camino_detallado(scc.componentes[indice])}

    def mst(self, region="mundo"):
        if region not in ("mundo", "sudamerica"):
            raise ErrorEntrada("'region' debe ser 'mundo' o 'sudamerica'")

        def calcular():
            g = self.grafo
            if region == "sudamerica":
                g = g.subgrafo(nodos_en_rectangulo(self.aeropuertos, RECTANGULO_SUDAMERICA))
            r = bosque_expansion_minima(g, "kruskal")
            a = self.aeropuertos
            return {
                "region": region, "algoritmo": "Kruskal (UFDS)",
                "num_nodos": r.num_nodos, "num_aristas": r.num_aristas,
                "num_componentes": r.num_componentes, "costo_total_km": km(r.costo_total),
                "aristas": [{"u": u, "v": v, "km": km(p),
                             "coords": [[a[u].latitud, a[u].longitud],
                                        [a[v].latitud, a[v].longitud]]}
                            for u, v, p in r.aristas],
            }
        return self._cacheado(("mst", region), calcular)

    # ----------------------------------------------------------------------------------
    # Robustez
    # ----------------------------------------------------------------------------------
    def robustez(self):
        """
        Lee data/resultados/robustez.json (generado con python -m src.robustness).
        Si no existe, corre el análisis completo una vez (~2 min), lo guarda y lo cachea.
        """
        def calcular():
            guardado = cargar_resultado()
            if guardado is not None:
                return guardado
            log.warning("No hay robustez.json: se calcula el análisis completo (tarda)")
            res = analisis_robustez(self.grafo)
            guardar_resultado(res)
            return resultado_a_dict(res)
        return self._cacheado("robustez", calcular)

    def escalas_sin_hub(self, origen, destino, hub):
        origen = self.validar_iata(origen, "origen")
        destino = self.validar_iata(destino, "destino")
        hub = self.validar_iata(hub, "hub")
        try:
            r = escalas_adicionales(self.grafo, origen, destino, hub)
        except ValueError as e:
            raise ErrorEntrada(str(e)) from e
        r["aeropuertos_antes"] = self.camino_detallado(r["camino_antes"])
        r["aeropuertos_despues"] = self.camino_detallado(r["camino_despues"])
        return r

    # ----------------------------------------------------------------------------------
    # Benchmark (resultados de python -m benchmarks.correr)
    # ----------------------------------------------------------------------------------
    def benchmark(self):
        """
        Lee los CSV, lista los PNG y carga maquina.json de benchmarks/ si existen.
        Se lee del disco en cada petición (son archivos pequeños): así, si se vuelve
        a correr el benchmark, la pestaña muestra los resultados nuevos sin reiniciar.
        """
        csvs = sorted(DIR_BENCHMARKS.glob("*.csv")) if DIR_BENCHMARKS.exists() else []
        pngs = sorted(DIR_BENCHMARKS.glob("*.png")) if DIR_BENCHMARKS.exists() else []
        if not csvs and not pngs:
            return {"disponible": False,
                    "mensaje": "Todavía no hay resultados de benchmark en benchmarks/. "
                               "Genéralos con: python -m benchmarks.correr"}
        tablas = []
        for ruta in csvs:
            with open(ruta, newline="", encoding="utf-8") as f:
                filas = list(csv.reader(f))
            tablas.append({"archivo": ruta.name, "columnas": filas[0] if filas else [],
                           "filas": filas[1:]})
        maquina = None
        if (DIR_BENCHMARKS / "maquina.json").exists():
            with open(DIR_BENCHMARKS / "maquina.json", encoding="utf-8") as f:
                maquina = json.load(f)
        # Orden de lectura: grafos, teórico vs. empírico, TSP, brecha, memoria.
        orden = ["grafos_tiempo.png", "razon_teorica.png", "tsp_tiempo.png",
                 "brecha_heuristica.png", "memoria.png"]
        nombres = sorted((Path(p).name for p in pngs),
                         key=lambda n: (orden.index(n) if n in orden else len(orden), n))
        return {"disponible": True, "maquina": maquina, "tablas": tablas, "graficos": nombres}
