"""
Paquete con la lógica del aplicativo de planificación de vuelos.

Cada módulo implementa a mano, con la librería estándar de Python, una parte del
trabajo descrito en el informe:

- geo.py            : fórmula de Haversine (peso de las aristas en km).
- data_loader.py    : limpieza reproducible del dataset y carga del grafo limpio.
- graph.py          : clase Grafo (lista de adyacencia dirigida y ponderada).
- traversal.py      : BFS (menos escalas), DFS iterativo y detección de ciclos.
- shortest_path.py  : Dijkstra, Floyd-Warshall y matriz de caminos mínimos.
- multicriterio.py  : DP multicriterio (frente de Pareto) y backtracking con límite de escalas.
- divide_conquer.py : divide y vencerás por regiones aéreas.
- tsp.py            : itinerario multicidad (fuerza bruta, backtracking, Held-Karp, heurística).
- structure.py      : hubs, SCC (Tarjan y Kosaraju), UFDS y MST (Kruskal y Prim).
- robustness.py     : análisis de robustez al retirar hubs.
- servicio.py       : capa entre los algoritmos y la API web (caché y validación).
"""
