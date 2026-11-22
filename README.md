# 1ACC0184_2026-20_LATAM-Airlines

Planificación de vuelos con grafos: trabajo final del curso **1ACC0184 Complejidad Algorítmica**
(UPC, ciclo 2026-20), caso de estudio **LATAM Airlines** con datos de **OpenFlights**.

La red aérea se modela como un **grafo dirigido y ponderado** (lista de adyacencia), donde los nodos
son aeropuertos identificados por su código IATA, las aristas son rutas directas y el peso es la
distancia de círculo máximo (Haversine, R = 6371 km). Sobre ese grafo, el aplicativo web permite:

- comparar la ruta con **menos escalas** (BFS) y la de **menor distancia** (Dijkstra);
- ver el **frente de Pareto** escalas vs. kilómetros (programación dinámica multicriterio);
- calcular la ruta por **regiones aéreas** (divide y vencerás);
- planificar **itinerarios multicidad** (TSP: fuerza bruta, backtracking, Held-Karp y heurística);
- analizar la **estructura** de la red (hubs, componentes fuertemente conexas, UFDS, árbol de
  expansión mínima) y su **robustez** al retirar los hubs;
- consultar el **benchmark** de tiempo y memoria de cada algoritmo.

Todos los algoritmos están implementados a mano con la librería estándar de Python.

**Integrantes:** Gallardo Morales, Carla Alejandra (U202414970) · Ortiz Laura, Leyla Alisson
(U202415088) · Philco Mota, Katty Yolanda (U202416107).

## Fuentes

- **Datos: OpenFlights** (2017), *Airport, airline and route data*, https://openflights.org/data
  (archivos `airports.dat` y `routes.dat`, obtenidos el 30/09/2026 del repositorio público).
- Mapa: Leaflet y teselas de OpenStreetMap.

## Dataset

| Etapa | Archivo | Contenido |
|---|---|---|
| Extracción del grupo (Hito 1) | `dataset/` (`parte_A_america.csv`, `parte_B_asia_oceania.csv`, `parte_C_europa_africa.csv`, `airports.db`) | Aeropuertos tipo *airport*, IATA de 3 letras y zona horaria America, Asia, Australia, Pacific, Europe o Africa: **3 147 aeropuertos y 63 669 filas de rutas**. Scripts en `scripts/`. |
| Copia de trabajo | `data/raw/airports_filtrado.db` | Copia exacta de `dataset/airports.db` (no se modifica el original). |
| Limpieza reproducible | `data/clean/` (`aeropuertos.csv`, `rutas.csv`, `reporte_limpieza.json`) | Rutas unificadas por par origen-destino, sin autolazos (PKN) ni aeropuertos sin rutas (14): **3 133 nodos, 35 049 aristas dirigidas, 733 sin ruta de vuelta**. |
| Resultados precalculados | `data/resultados/robustez.json` | Análisis de robustez (≈2,5 min de cálculo). |

## Instalación (Windows, PowerShell)

Requiere Python 3.12 o superior (probado con 3.14).

```powershell
cd 1ACC0184_2026-20_LATAM-Airlines
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Uso

```powershell
# Levantar el aplicativo y abrir http://127.0.0.1:5000
.venv\Scripts\python.exe app.py

# Pruebas automatizadas
.venv\Scripts\python.exe -m pytest tests

# Benchmark completo (~5 min, escribe en benchmarks/) o rápido (~1,5 min, escribe en benchmarks/rapido/)
.venv\Scripts\python.exe -m benchmarks.correr
.venv\Scripts\python.exe -m benchmarks.correr --rapido

# Regenerar el dataset limpio y el análisis de robustez
.venv\Scripts\python.exe -m src.data_loader
.venv\Scripts\python.exe -m src.robustness
```

Variables opcionales: `PORT` (puerto, por defecto 5000) y `APP_DEBUG=1` (modo depuración de Flask).

## Estructura

```
1ACC0184_2026-20_LATAM-Airlines/
├── app.py                  API Flask (endpoints /api/...) y servidor de la interfaz
├── requirements.txt        Flask, pytest y matplotlib (versiones fijadas)
├── src/                    Algoritmos y capa de servicio (librería estándar)
│   ├── geo.py              Haversine
│   ├── data_loader.py      Limpieza reproducible del dataset
│   ├── graph.py            Grafo dirigido y ponderado (lista de adyacencia)
│   ├── traversal.py        BFS, DFS iterativo, ciclos
│   ├── shortest_path.py    Dijkstra, Floyd-Warshall, matriz de caminos mínimos
│   ├── multicriterio.py    DP multicriterio (frente de Pareto), backtracking con límite de escalas
│   ├── divide_conquer.py   Divide y vencerás por regiones aéreas
│   ├── tsp.py              Itinerario multicidad
│   ├── structure.py        Hubs, SCC, UFDS, MST
│   ├── robustness.py       Robustez al retirar hubs
│   └── servicio.py         Grafo en memoria, caché y validación para la API
├── templates/index.html    Interfaz (6 pestañas)
├── static/                 CSS y JavaScript (mapa Leaflet)
├── tests/                  Pruebas pytest (casos pequeños contra fuerza bruta, red real, API)
├── benchmarks/             Scripts de medición, CSV, gráficos PNG y datos de la máquina
├── data/                   raw/ (copia de la base), clean/ (dataset limpio), resultados/
├── dataset/                Dataset del Hito 1 (extracción por partes)
├── scripts/                Scripts del Hito 1 (usan pandas; no los necesita el aplicativo)
└── docs/                   Notas técnicas para el informe
```

## Técnicas implementadas

V = aeropuertos, E = rutas, E' = conexiones no dirigidas, n = aeropuertos del itinerario,
K = escalas + 1, L = máximo de escalas, Δ = grado máximo.

| Técnica | Uso | Módulo | Complejidad |
|---|---|---|---|
| BFS | Ruta con menos escalas, niveles desde un aeropuerto | `traversal.py` | O(V + E) |
| DFS iterativo | Alcanzabilidad, detección de ciclos | `traversal.py` | O(V + E) |
| Dijkstra (voraz) | Ruta de menor distancia, matriz de caminos mínimos | `shortest_path.py` | O((V + E) log V) |
| Floyd-Warshall (PD) | Todos los pares del subgrafo de Sudamérica | `shortest_path.py` | O(V³) |
| DP multicriterio (PD) | Frente de Pareto escalas vs. km | `multicriterio.py` | O(K (V + E)) |
| Backtracking con límite de escalas | Ruta más corta con ≤ L escalas (verificación de la DP) | `multicriterio.py` | O(Δ^(L+1)) peor caso |
| Divide y vencerás | Ruta por regiones aéreas con aeropuertos de enlace | `divide_conquer.py` | Preproceso Σ_R entradas_R·(V_R + E_R) log V_R; consulta O((V + E) log V) peor caso |
| Fuerza bruta | Itinerario multicidad (validación) | `tsp.py` | O(n · n!) |
| Backtracking con poda | Itinerario multicidad (validación) | `tsp.py` | O(n · n!) peor caso |
| Held-Karp (PD) | Itinerario multicidad exacto (hasta 16 aeropuertos) | `tsp.py` | O(n² · 2ⁿ) tiempo, O(n · 2ⁿ) memoria |
| Vecino más cercano + 2-opt | Itinerario aproximado para n grande | `tsp.py` | O(n²) + O(n³) por pasada |
| Hubs por grado | Ranking de destinos directos | `structure.py` | O(V log V) |
| Tarjan / Kosaraju | Componentes fuertemente conexas | `structure.py` | O(V + E) |
| UFDS | Grupos conectados, ciclos en Kruskal | `structure.py` | O(α(V)) por operación |
| Kruskal / Prim | Bosque de expansión mínima | `structure.py` | O(E' log E') |
| Robustez (BFS) | Escalas adicionales al retirar hubs | `robustness.py` | O(O · (V + E)) por experimento |

## Cifras principales

- Red: 3 133 aeropuertos, 35 049 rutas dirigidas, 733 sin vuelta, densidad 0,36 %.
- Hubs: FRA (226 destinos), CDG (224), AMS (222); mediana de 3 destinos directos.
- Componente fuertemente conexa gigante: 3 063 aeropuertos (51 componentes).
- Las cifras se recalculan desde los datos en la pestaña Información; ninguna está escrita a mano en
  la interfaz.
