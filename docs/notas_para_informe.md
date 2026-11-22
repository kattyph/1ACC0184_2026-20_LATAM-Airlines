# Notas para el informe (Hito 3)

Insumos para las secciones **Diseño del aplicativo**, **Validación de resultados y pruebas** y
**Conclusiones** del informe final. Todas las cifras salen del código y de los datos del repositorio;
para regenerarlas:

```powershell
.venv\Scripts\python.exe -m src.data_loader        # dataset limpio y reporte de limpieza
.venv\Scripts\python.exe -m src.robustness         # tabla de robustez (≈2,5 min)
.venv\Scripts\python.exe -m benchmarks.correr      # benchmark completo
.venv\Scripts\python.exe -m pytest tests           # pruebas
```

---

## 1. Diseño del aplicativo

### 1.1 Arquitectura por capas

```mermaid
flowchart TB
    subgraph Datos
        DB[("data/raw/airports_filtrado.db<br/>3 147 aeropuertos · 63 669 rutas")]
        DL["data_loader.py<br/>limpieza reproducible"]
        CL[("data/clean/<br/>aeropuertos.csv · rutas.csv")]
        DB --> DL --> CL
    end
    subgraph Grafo
        G["graph.py<br/>Grafo: lista de adyacencia dirigida<br/>peso = Haversine (geo.py)"]
    end
    subgraph Algoritmos
        T["traversal.py<br/>BFS · DFS iterativo · ciclos"]
        SP["shortest_path.py<br/>Dijkstra · Floyd-Warshall<br/>matriz de caminos mínimos"]
        TSP["tsp.py<br/>fuerza bruta · backtracking<br/>Held-Karp · heurística"]
        MC["multicriterio.py<br/>DP por capas (frente de Pareto)<br/>backtracking con límite de escalas"]
        DV["divide_conquer.py<br/>divide y vencerás por regiones"]
        ST["structure.py<br/>hubs · Tarjan/Kosaraju · UFDS<br/>Kruskal/Prim"]
        RB["robustness.py<br/>retiro de hubs + BFS"]
    end
    subgraph Servicio
        SV["servicio.py<br/>grafo en memoria · caché · validación"]
    end
    subgraph API
        AP["app.py (Flask)<br/>endpoints JSON /api/..."]
    end
    subgraph Interfaz
        UI["index.html + app.js + Leaflet<br/>6 pestañas"]
    end
    CL --> G
    G --> T & SP & ST & MC
    SP --> DV
    SP --> TSP
    T --> RB
    ST --> RB
    T & SP & TSP & ST & RB & MC & DV --> SV --> AP --> UI
    BM["benchmarks/correr.py<br/>tiempo · memoria · CSV · PNG"] --> T & SP & TSP & ST & MC & DV
    BM -. resultados .-> SV
```

Cada capa solo conoce a la de abajo: los algoritmos no saben nada de Flask ni de la base de datos,
y la interfaz no ejecuta ningún algoritmo (solo dibuja lo que devuelve la API). Eso permite probar
cada algoritmo por separado con grafos pequeños hechos a mano.

### 1.2 Módulos

| Módulo | Responsabilidad | Funciones principales |
|---|---|---|
| `src/geo.py` | Distancia de círculo máximo (R = 6371 km). | `haversine` |
| `src/data_loader.py` | Limpieza reproducible del dataset y persistencia en `data/clean/`. | `leer_bd`, `es_aeropuerto_valido`, `unificar_rutas`, `quitar_aislados`, `limpiar`, `obtener_dataset` |
| `src/graph.py` | Clase `Grafo` (lista de adyacencia dirigida y ponderada), subgrafos. | `agregar_arista`, `vecinos`, `grado_salida`, `grado_entrada`, `subgrafo`, `construir_grafo` |
| `src/traversal.py` | BFS (menos escalas, niveles), DFS iterativo, detección de ciclos. | `bfs`, `bfs_camino`, `dfs`, `alcanzables`, `detectar_ciclo`, `num_escalas` |
| `src/shortest_path.py` | Dijkstra (heapq), Floyd-Warshall, matriz de caminos mínimos. | `dijkstra`, `dijkstra_camino`, `floyd_warshall`, `matriz_caminos_minimos` |
| `src/tsp.py` | Itinerario multicidad: 4 algoritmos, modos cerrado/abierto, viabilidad. | `fuerza_bruta`, `backtracking`, `held_karp`, `heuristica`, `diagnosticar_inviabilidad`, `planificar_itinerario` |
| `src/multicriterio.py` | DP por capas (aeropuerto, vuelos) y frente de Pareto escalas vs. km; backtracking con límite de escalas. | `dp_por_capas`, `frente_pareto`, `menor_distancia_con_limite`, `backtracking_limite` |
| `src/divide_conquer.py` | Divide y vencerás por regiones aéreas: enlaces, atajos internos, combinación exacta. | `regiones_por_zona`, `DivideVenceras.ruta` |
| `src/structure.py` | Hubs, SCC (Tarjan y Kosaraju), UFDS, MST (Kruskal y Prim). | `ranking_hubs`, `tarjan_scc`, `kosaraju_scc`, `UFDS`, `kruskal`, `prim` |
| `src/robustness.py` | Retiro de hubs vs. al azar (1 y 20 semillas), consulta puntual. | `analisis_robustez`, `evaluar_retiro`, `escalas_adicionales` |
| `src/servicio.py` | Grafo cargado una vez, caché, validación, conversión a JSON. | `ServicioRed` |
| `app.py` | API Flask y manejo de errores HTTP (400/404/422/500). | `crear_app` |
| `templates/`, `static/` | Interfaz de 6 pestañas con mapa Leaflet. | `app.js` |
| `benchmarks/` | Medición de tiempo y memoria, CSV y gráficos. | `correr.py`, `medicion.py`, `graficos.py` |

### 1.3 Estructuras de datos y por qué

| Estructura | Dónde | Motivo |
|---|---|---|
| Lista de adyacencia `{origen: {destino: km}}` | `Grafo` | Espacio O(V + E) en una red muy dispersa (0,36 %); recorrer vecinos en O(grado); el diccionario interno da el peso de una arista en O(1). Una matriz de adyacencia ocuparía 3 133² ≈ 9,8 millones de celdas para 35 049 aristas. |
| Contador de grado de entrada | `Grafo` | `grado_entrada` en O(1) sin recorrer todo el grafo. |
| `deque` (cola FIFO) | BFS | `popleft` en O(1) (una lista sería O(n)). |
| Pila explícita (lista) | DFS, Tarjan, Kosaraju | Evita el límite de recursión de Python (~1 000) con 3 133 nodos. |
| Montículo binario `heapq` | Dijkstra, Prim | Extraer el mínimo en O(log n); borrado perezoso en lugar de "disminuir clave". |
| Matriz V×V | Floyd-Warshall | La programación dinámica necesita todos los pares: O(V²) de memoria, por eso solo en subgrafos. |
| Matriz k×k asimétrica | TSP | Costos por la red entre los k aeropuertos elegidos (Dijkstra desde cada uno). |
| Tabla `dp[máscara][j]` con máscaras de bits | Held-Karp | Un subconjunto de aeropuertos se representa como un entero; unir/consultar en O(1). |
| Capas `D[k] = {aeropuerto: km}` + padres por capa | DP multicriterio | El estado (aeropuerto, vuelos) guarda la menor distancia con ≤ k vuelos; los padres de cada capa permiten reconstruir la ruta de cada punto del frente. |
| Grafo de enlaces (atajos entrada → salida) | Divide y vencerás | Resume cada región por sus aeropuertos de enlace; una "vista" mezcla vuelos reales y atajos sin copiar el grafo. |
| UFDS (padre + rango) | Kruskal, grupos conectados | Compresión de caminos y unión por rango: O(α(n)) por operación. |
| `NamedTuple` | Aeropuerto, Ruta, resultados | Inmutables, livianas y comparables en las pruebas. |

### 1.4 Decisiones de diseño

1. **Criterios de limpieza (lista blanca de zonas).** Se conservan los aeropuertos con `Type = airport`,
   IATA de 3 letras y zona horaria de la lista blanca *America, Asia, Australia, Pacific, Europe,
   Africa* (la de `scripts/comun.py` del Hito 1). Esto excluye Atlantic/, Indian/, Antarctica/,
   **Arctic/** y los aeropuertos sin zona. Con la lista negra literal del texto del informe (sin Arctic)
   saldrían 3 134 nodos y 35 053 aristas (por Svalbard, LYR). Luego: rutas unificadas por par,
   sin autolazos (PKN) y sin los 14 aeropuertos aislados. Resultado: **3 133 nodos, 35 049 aristas,
   733 sin inversa**.
2. **Escalas = vuelos − 1.** Un vuelo directo tiene 0 escalas; nivel BFS 1 = directo, nivel 2 = una
   escala. La columna `stops` de OpenFlights no se usa. En un itinerario multicidad, las escalas
   totales son la suma de las escalas de cada tramo; los aeropuertos elegidos por el usuario no
   cuentan como escalas.
3. **Matriz asimétrica de caminos mínimos para el TSP.** Usar Haversine directo entre cualquier
   par supondría que siempre existe vuelo directo. Aquí el costo entre dos aeropuertos
   es su camino mínimo por la red (Dijkstra). Como el grafo es dirigido, `dist[A][B]` puede ser
   distinto de `dist[B][A]`, y todos los algoritmos del TSP lo respetan (2-opt recalcula el costo
   completo porque invertir un tramo cambia el sentido de sus vuelos).
4. **Viabilidad del itinerario.** Antes de resolver se diagnostica si existe alguna ruta factible
   (ciclo: todos los pares alcanzables en ambos sentidos; ruta abierta: el origen llega a todos, todos
   llegan al destino fijo y cada par está conectado al menos en un sentido). Si no, se devuelven los
   pares que lo impiden en vez de una ruta falsa.
5. **Topes del TSP.** Fuerza bruta ≤ 9, backtracking ≤ 12, Held-Karp ≤ 16 aeropuertos (con 16 tarda
   ≈1,6 s). Por encima, el modo automático usa la heurística y la interfaz la marca como
   **aproximada**.
6. **Bosque de expansión mínima.** El MST se calcula sobre la versión no dirigida (17 891 conexiones;
   peso de {u, v} = el menor de los dos sentidos). La red no dirigida tiene 7 componentes, así que el
   resultado es un bosque: aristas = nodos − componentes.
7. **Robustez con muestra fija.** 5 000 pares (100 orígenes × 50 destinos, semilla 2026) que excluyen
   los aeropuertos retirados en cualquier experimento; un BFS por origen. Línea base al azar con una
   semilla y con el promedio de 20 semillas (1 a 20).
8. **Iterativo en lugar de recursivo** en DFS, Tarjan y Kosaraju (límite de recursión de Python).
   El backtracking del TSP sí es recursivo: su profundidad es n ≤ 12.
9. **Rendimiento del servidor.** El grafo se construye una vez al iniciar; SCC, UFDS, MST y robustez
   se calculan una vez y quedan en caché. La robustez completa (≈2,5 min) se precalcula en
   `data/resultados/robustez.json`. El preproceso de divide y vencerás (≈4 s) se hace en la
   primera consulta por regiones y queda en caché.
10. **DP multicriterio por capas.** Estado (aeropuerto, número de vuelos) con la menor distancia
    acumulada usando *a lo sumo* k vuelos. Con pesos no negativos el óptimo de cada capa se alcanza
    con una ruta simple, por eso coincide con la enumeración de rutas simples (fuerza bruta y
    backtracking). El frente de Pareto son los k en que la distancia mejora estrictamente; máximo de
    escalas configurable (6 por defecto, tope 10 en la API).
11. **Regiones de divide y vencerás = zona principal de la zona horaria** (America, Europe, Asia,
    Africa, Australia, Pacific): ya está en el dataset, cubre a todos los aeropuertos (es la lista
    blanca de la limpieza) y coincide con la partición del Hito 1. El algoritmo acepta cualquier otra
    partición (las pruebas usan también el rectángulo de Sudamérica). Para que el grafo de enlaces
    no sea casi completo, se podan los atajos internos e → s cuyo camino mínimo pasa por otro
    aeropuerto que es entrada y salida a la vez (poda exacta: 51 726 de 67 807 atajos).

### 1.5 Complejidad teórica de cada algoritmo

V = aeropuertos, E = rutas dirigidas, E' = conexiones no dirigidas, n = aeropuertos del itinerario,
O = orígenes de la muestra de robustez, P = pares de la muestra.

| Algoritmo | Técnica | Tiempo | Memoria |
|---|---|---|---|
| Limpieza del dataset | Recorrido + diccionarios | O(A + R) | O(A + E) |
| Haversine | Fórmula | O(1) | O(1) |
| BFS / camino con menos escalas | Recorrido en anchura | O(V + E) | O(V) |
| DFS iterativo / alcanzables | Recorrido en profundidad | O(V + E) | O(V + E) |
| Detección de ciclos | DFS de 3 colores | O(V + E) | O(V) |
| Dijkstra | Voraz + montículo | O((V + E) log V) | O(V + E) |
| Floyd-Warshall | Programación dinámica | O(V³) | O(V²) |
| Matriz de caminos mínimos | n × Dijkstra | O(n (V + E) log V) | O(n² + V) |
| TSP fuerza bruta | Fuerza bruta | O(n · n!) | O(n) |
| TSP backtracking | Backtracking con poda | O(n · n!) peor caso | O(n) |
| TSP Held-Karp | Programación dinámica (bitmask) | O(n² · 2ⁿ) | O(n · 2ⁿ) |
| Vecino más cercano | Voraz | O(n²) | O(n) |
| 2-opt asimétrico | Búsqueda local | O(n³) por pasada | O(n) |
| Ranking de hubs | Ordenamiento | O(V log V) | O(V) |
| Tarjan (SCC) | DFS | O(V + E) | O(V) |
| Kosaraju (verificación) | 2 DFS + transpuesto | O(V + E) | O(V + E) |
| UFDS | Conjuntos disjuntos | O(α(V)) amortizado por operación | O(V) |
| Kruskal | Voraz + UFDS | O(E' log E') | O(V + E') |
| Prim (verificación) | Voraz + montículo | O(E' log E') | O(V + E') |
| Robustez (un experimento) | BFS por origen | O(O (V + E) + P) | O(V + P) |
| DP multicriterio (frente de Pareto) | Programación dinámica por capas | O(K (V + E)), K = escalas + 1 | O(K · V) |
| Backtracking con límite de L escalas | Backtracking con poda (costo, longitud, ciclos) | O(Δ^(L+1)) peor caso | O(L + V) |
| Divide y vencerás: preproceso | Dijkstra por región desde cada entrada | Σ_R \|entradas_R\| · O((V_R + E_R) log V_R) | O(S + A) |
| Divide y vencerás: consulta | Dijkstra sobre vuelos reales (regiones de origen y destino) + atajos | O((V + E) log V) peor caso | O(V) |

### 1.6 Lo que el informe promete y NO está implementado

**Nada.** Todo lo de la sección 4.2 del informe está implementado y probado:

| Promesa de la sección 4.2 | Dónde está |
|---|---|
| Fuerza bruta y backtracking para validar | `tsp.py` (itinerario) y `multicriterio.backtracking_limite` (rutas con límite de escalas, poda por costo, longitud y ciclos) |
| BFS, DFS | `traversal.py` |
| Dijkstra | `shortest_path.py` |
| Held-Karp, Floyd-Warshall | `tsp.py`, `shortest_path.py` |
| DP multicriterio con estado (nodo, escalas, distancia) | `multicriterio.py` (frente de Pareto) |
| Divide y vencerás por regiones con aeropuertos de enlace | `divide_conquer.py` |
| SCC (Tarjan), hubs por grado, UFDS, MST (Kruskal y Prim) | `structure.py` |
| Robustez: retirar hubs y recalcular escalas con BFS | `robustness.py` |

**Trabajo futuro** (aparecen en el documento de casos de estudio, no en la sección 4.2):
1. **Ordenamiento topológico.** Solo existe en grafos acíclicos y la red aérea tiene ciclos
   (por ejemplo AAE → ALG → AAE; casi todas las rutas tienen vuelta). Tendría sentido sobre el grafo
   condensado de SCC (51 componentes), que sí es acíclico, por ejemplo para ordenar subredes por
   dependencia.
2. **Flujo máximo (Ford-Fulkerson) / capacidad de pasajeros.** OpenFlights no trae capacidades
   (asientos, frecuencias) por ruta, así que no hay con qué ponderar un flujo sin inventar datos.
   Se podría hacer incorporando una fuente de capacidad real (por ejemplo, asientos por ruta).

---

## 2. Validación de resultados y pruebas

### 2.1 Entradas y salidas con ejemplos reales

**Ruta con menos escalas vs. menor distancia** (`GET /api/ruta?origen=LIM&destino=NRT`)
- Entrada: origen `LIM`, destino `NRT`.
- BFS: `LIM → AMS → NRT`, 1 escala, 19 838,7 km.
- Dijkstra: `LIM → LAX → NRT`, 1 escala, 15 474,4 km (ahorra 4 364,3 km, 22 %, con las mismas escalas).
- Destino inalcanzable (`LIM → BMY`, aeropuerto de una SCC de Nueva Caledonia): HTTP 422 "No existe
  ninguna ruta de LIM a BMY en la red".

**Frente de Pareto, DP multicriterio** (`GET /api/ruta/pareto?origen=LIM&destino=NRT&max_escalas=6`)
- LIM → NRT: un solo punto, **1 escala, 15 474,4 km, `LIM → LAX → NRT`**. Con la mínima cantidad de
  escalas (1, igual que BFS) ya se obtiene la menor distancia de la red (igual que Dijkstra), así
  que ninguna ruta con más escalas es mejor. Nótese que BFS devolvió `LIM → AMS → NRT` (también 1
  escala pero 19 838,7 km): BFS no distingue entre rutas con el mismo número de escalas; la DP
  elige la más corta entre ellas.
- LIM → CPT (Ciudad del Cabo): dos puntos no dominados. **1 escala: `LIM → AMS → CPT`, 20 207,0 km;
  2 escalas: `LIM → GRU → JNB → CPT`, 12 184,9 km** (40 % menos distancia a cambio de una escala más).
- Con `max_escalas=0` LIM → CPT no tiene ruta directa: HTTP 422 "se necesitan al menos 1".
- El backtracking con límite de escalas da la misma distancia que la DP para cada límite
  (LIM → NRT con L = 1: `LIM → LAX → NRT`).

**Ruta por regiones, divide y vencerás** (`GET /api/ruta/regiones?origen=LIM&destino=NRT`)
- LIM → NRT: `LIM → LAX → NRT`, **15 474,4 km** (igual que Dijkstra), regiones America → Asia.
  Solo usa vuelos reales de las regiones de origen y destino; Europe, Africa, Australia y Pacific
  intervienen únicamente por sus aeropuertos de enlace.
- Ejemplo que cruza una región intermedia: UUD (Ulan-Ude) → IRZ (Santa Isabel do Rio Negro),
  16 410,7 km, Asia → Europe → America, con 1 atajo precalculado para cruzar Europa
  (`LED → TLL → MAN`). Trabajo: 2 143 nodos definitivos y 28 416 aristas revisadas, frente a
  2 947 y 34 379 de Dijkstra sobre toda la red.
- Regiones (zona principal): America 1 225 aeropuertos, Asia 799, Europe 562, Africa 261,
  Pacific 175, Australia 111. Grafo de enlaces: 552 aeropuertos y 16 081 aristas.

**Itinerario multicidad** (`POST /api/itinerario`, ciclo cerrado, algoritmo automático = Held-Karp)
- Entrada: `LIM, CUZ, BOG, SCL, GRU, EZE, UIO, AQP`.
- Salida: orden `LIM → UIO → BOG → GRU → EZE → SCL → AQP → CUZ → LIM`, **12 425,3 km**, 2 escalas,
  10 vuelos. El orden ingresado cuesta 18 990,1 km: **34,57 % de mejora**.
- El tramo `SCL → AQP` no tiene vuelo directo: pasa por `IQQ` y `LPB` (2 287 km, 2 escalas).
- Fuerza bruta (5 040 órdenes), backtracking (2 792 nodos del árbol) y Held-Karp (896 estados)
  dan el mismo óptimo; la heurística también lo encontró en este caso.
- Con Haversine directo entre los aeropuertos elegidos el costo sale menor que el real: supone
  vuelos directos que no existen.

**Robustez puntual** (`GET /api/robustez/escalas?origen=MAD&destino=CUZ&hub=LIM`)
- Con LIM: `MAD → LIM → CUZ`, 1 escala. Sin LIM: `MAD → BOG → LPB → CUZ`, 2 escalas → **+1 escala**.
- `LIM → ABY` sin ATL: la ruta se pierde (ABY solo tiene vuelos con ATL).

**Estructura de la red** (`/api/resumen`, `/api/hubs`, `/api/scc`, `/api/mst`)
- Hubs: FRA 226, CDG 224, AMS 222 destinos directos; mediana de 3 destinos (3 118 aeropuertos con salida).
- SCC (Tarjan = Kosaraju): 51 componentes; gigante de **3 063** aeropuertos; luego 10, 4, 4, 4, 2, 2 y 44 de tamaño 1.
- UFDS (no dirigido): 7 grupos; el mayor con 3 107 aeropuertos.
- Bosque de expansión mínima: red completa 3 126 aristas, 7 componentes, 1 156 468,7 km;
  Sudamérica 303 aristas, 3 componentes, 113 224,8 km (Kruskal = Prim).

**Análisis de robustez** (5 000 pares, semilla 2026)

| Estrategia | k | % alcanzable | Escalas prom. | Incremento | Pares perdidos | Pares con más escalas | SCC gigante |
|---|---|---|---|---|---|---|---|
| Red completa | 0 | 97,32 % | 3,037 | – | 0 | 0 | 3 063 |
| Hubs | 1 | 97,32 % | 3,043 | +0,006 | 0 | 31 | 3 062 |
| Hubs | 2 | 97,32 % | 3,054 | +0,017 | 0 | 84 | 3 061 |
| Hubs | 3 | 97,32 % | 3,067 | +0,030 | 0 | 145 | 3 060 |
| Hubs | 5 | 94,78 % | 3,090 | +0,043 | 127 | 202 | 3 039 |
| Hubs | 10 | 93,86 % | 3,173 | +0,124 | 173 | 549 | 3 006 |
| Azar (media ± d.e., 20 semillas) | 10 | 97,08 ± 0,52 % | 3,040 ± 0,009 | +0,003 ± 0,008 | 12,2 ± 26,2 | 10,4 ± 29,6 | 3 050,3 ± 5,2 |

Hubs retirados en orden: FRA, CDG, AMS, ATL, ORD, PEK, DFW, DME, MUC, DXB. La tabla completa (k = 1,
2, 3, 5, 10 al azar con una semilla y con 20) está en la pestaña Robustez y en
`data/resultados/robustez.json`.

Interpretación: retirar los 3 hubs más grandes no desconecta ningún par de la muestra (la red tiene
rutas alternativas), pero obliga a 145 pares a hacer más escalas. Con 10 hubs se pierden 173 pares
(3,5 %) y 549 necesitan más escalas, mientras que retirar 10 aeropuertos al azar casi no cambia nada
(+0,003 escalas en promedio). La red es **robusta ante fallas al azar pero dependiente de sus hubs**,
como describen Barrat et al. (2004) y Guimerà et al. (2005) para redes aéreas.

### 2.2 Pruebas automatizadas (pytest)

**716 pruebas**, todas pasan (≈50 s). Cada algoritmo se valida contra una referencia independiente
(fuerza bruta o un segundo algoritmo) en grafos pequeños aleatorios con semilla fija.

| Archivo | Pruebas | Qué cubre |
|---|---|---|
| `test_data_loader.py` | 39 | Cada criterio de limpieza con casos hechos a mano (Arctic, Atlantic, IATA inválido, duplicados, autolazos, aislados); cifras del informe (3 133 / 35 049 / 733, 17 891, 0,36 %, FRA 226, LIM 57/802, Sudamérica 306/785, tabla de UAK); CSV reproducible. |
| `test_graph.py` | 10 | Grados, sentido de las aristas, subgrafos inducidos, grafo real. |
| `test_traversal.py` | 45 | BFS y alcanzabilidad contra fuerza bruta (30 grafos aleatorios); origen = destino, inalcanzable, desconectado, ciclos; DFS sin recursión (cadena de 5 000 nodos); LIM 57/802. |
| `test_shortest_path.py` | 30 | Dijkstra y Floyd-Warshall contra fuerza bruta (20 grafos); Dijkstra = Floyd en los 306 × 306 pares de Sudamérica; camino mínimo ≤ arista directa. |
| `test_tsp.py` | 123 | Los 3 exactos coinciden en 84 combinaciones (n = 2..8, 6 semillas, simétricas y asimétricas) y en todos los modos; heurística ≥ óptimo; n = 1, n = 2, inviable, topes; diagnóstico = Held-Karp en 25 grafos; ejemplo real de 8 aeropuertos; Haversine subestima el costo real. |
| `test_structure.py` | 109 | Tarjan = Kosaraju = fuerza bruta (40 grafos); UFDS = BFS no dirigido (30); Kruskal = Prim = fuerza bruta por subconjuntos (25); bosque: aristas = nodos − componentes; cifras reales (51 SCC, 3 063, 7 grupos). |
| `test_multicriterio.py` | 153 | Frente de Pareto contra fuerza bruta de rutas simples (25 grafos × 4 límites); primer punto = escalas de BFS y último = distancia de Dijkstra cuando K alcanza (20 grafos); backtracking con límite = DP para cada L de 0 a 5 (25 grafos); origen = destino, inalcanzable, K insuficiente; LIM → NRT, LIM → CPT y 15 pares reales. |
| `test_divide_conquer.py` | 126 | Igual a Dijkstra en todos los pares de 120 grafos aleatorios con 2, 3 y 5 regiones; caso hecho a mano que cruza una región intermedia; 200 pares de la red real (y explora menos nodos en total); otra partición (Sudamérica vs. resto); misma región, inalcanzable, origen = destino. |
| `test_robustness.py` | 41 | Caso hecho a mano (estrella), retirar 0 = idéntico, monotonía en 30 grafos (retirar nunca reduce escalas ni crea rutas), muestra reproducible, BFS con corte = BFS completo, promedio y desviación. |
| `test_app.py` | 34 | Cada endpoint (incluidos frente de Pareto y ruta por regiones) y sus errores: IATA inexistente (404), parámetros faltantes (400), ruta inalcanzable e itinerario inviable (422), tope superado (400); resumen 3 133 / 35 049 / 733; el HTML no tiene cifras escritas a mano. |
| `test_benchmark.py` | 6 | Subgrafos de 10/100/1000 reproducibles y alcanzables desde el inicio; medición de memoria; cociente teórico. |

### 2.3 Resultados del benchmark

**Método.** `python -m benchmarks.correr` escribe en `benchmarks/` (corrida completa: 261 s);
`--rapido` (≈75 s) escribe en `benchmarks/rapido/` y nunca sobrescribe la corrida completa.
- Equipo: Windows 11, procesador AMD64 Family 23 Model 104 (16 núcleos lógicos), CPython 3.14.5.
  El código corre en un solo núcleo.
- Tiempo: `time.perf_counter`, mediana de 7 corridas (3 en Floyd-Warshall) tras una de
  calentamiento, con el recolector de basura desactivado durante cada corrida.
- Memoria: pico con `tracemalloc` en una corrida aparte (tracemalloc vuelve lento el código). Se
  mide solo la memoria extra del algoritmo, no la del grafo ya construido.
- Subgrafos reproducibles (semilla 2026): inicio al azar dentro de la SCC gigante; se toman los
  primeros n aeropuertos que descubre un BFS y su subgrafo inducido. Así son regiones conectadas de
  la red real (elegir n nodos al azar daría subgrafos casi sin aristas, por la densidad de 0,36 %).
  - BFS-10: V = 10, E = 35 · BFS-100: V = 100, E = 970 · BFS-1000: V = 1 000, E = 20 222 ·
    red completa: V = 3 133, E = 35 049 · Sudamérica (solo Floyd-Warshall): V = 306, E = 1 516.
- TSP: n = 2..16, 5 semillas por n (aeropuertos distintos de la SCC gigante), mediana entre semillas.
- Archivos: `escalabilidad_grafos.csv`, `divide_venceras.csv`, `multicriterio.csv`, `tsp_tiempos.csv`,
  `tsp_brecha_heuristica.csv`, `memoria.csv`, `resumen_teorico.csv`, `maquina.json` y 5 gráficos PNG
  (también en la pestaña Benchmark).

**Algoritmos de grafos (mediana, ms)**

| Algoritmo | V = 10 | V = 100 | V = 1 000 | V = 3 133 (red) | Pico de memoria en la red |
|---|---|---|---|---|---|
| BFS | 0,06 | 0,43 | 5,0 | 12,1 | 268 KiB |
| DFS iterativo | 0,09 | 0,65 | 10,6 | 21,7 | 1 276 KiB |
| Dijkstra (todo el grafo) | 0,08 | 0,72 | 11,2 | 26,3 | 503 KiB |
| Tarjan (SCC) | 0,13 | 1,00 | 15,1 | 39,2 | 735 KiB |
| UFDS (grupos) | 0,19 | 1,88 | 34,1 | 67,1 | 279 KiB |
| Kruskal | 0,11 | 1,50 | 30,8 | 78,1 | 1 882 KiB |
| Prim | 0,10 | 1,36 | 36,2 | 77,5 | 3 810 KiB |
| DP multicriterio (K = 7 capas, todo el grafo) | 0,10 | 0,81 | 20,7 | 46,2 | 931 KiB |
| Divide y vencerás (una consulta) | 0,05 | 0,50 | 7,2 | 17,8 | 70 KiB |
| Floyd-Warshall | 0,22 | 91,4 | — (306: 2 272) | — | 3 526 KiB (306) |

Floyd-Warshall no se corre con 1 000 ni con la red completa: es O(V³). Con el costo medido
(~80 ns por paso del bucle interno), 1 000 nodos tardarían ≈80 s y 3 133 nodos ≈40 min, y la matriz
de la red completa tendría 9,8 millones de celdas. Para la red completa se usa Dijkstra desde los
orígenes que se necesitan.

**Teórico vs. empírico** (`resumen_teorico.csv`). Cociente = tiempo / complejidad teórica, comparado
entre tamaños ≥ 100 (en tamaños menores dominan los costos fijos de Python):

| Algoritmo | Complejidad | ns por operación (mín – máx) | Máx / mín | Lectura |
|---|---|---|---|---|
| BFS | V + E | 234 – 401 | 1,71 | aprox. constante |
| DFS | V + E | 501 – 608 | 1,21 | aprox. constante |
| Dijkstra | (V + E) log₂V | 53 – 101 | 1,90 | aprox. constante (baja un poco: el montículo casi nunca llega a tener V elementos, así que log V sobreestima) |
| Tarjan | V + E | 713 – 1 028 | 1,44 | aprox. constante |
| UFDS | V + E | 1 606 – 1 756 | 1,09 | aprox. constante |
| Kruskal | E' log₂E' | 226 – 337 | 1,49 | aprox. constante |
| Prim | E' log₂E' | 265 – 307 | 1,16 | aprox. constante |
| DP multicriterio | K (V + E) | 108 – 173 | 1,59 | aprox. constante |
| Floyd-Warshall | V³ | 79 – 91 | 1,15 | aprox. constante |
| Divide y vencerás (consulta) | (V + E) log₂V (peor caso) | 34 – 71 | 2,08 | baja con V: con más regiones se salta más interior |
| Held-Karp | n² 2ⁿ | 92 – 118 (n = 8..16) | 1,29 | aprox. constante |
| Fuerza bruta | n! | 414 – 439 (n = 8, 9) | 1,06 | muy constante |
| Heurística | n³ | 351 – 731 (n = 8..16) | 2,08 | aprox. constante (el número de pasadas de 2-opt varía) |
| Backtracking | n! (peor caso) | 156 – 235 (n = 8, 9) | — | **decrece** con n: la poda evita gran parte del árbol |

Ningún cociente varía más de unas 2 veces entre tamaños, mientras que los tamaños crecen 30 veces
(grafos) o el trabajo teórico crece cientos de veces (TSP): **las complejidades teóricas describen
bien el crecimiento observado**. Lo que cambia entre algoritmos es la constante. Por ejemplo, DFS
tarda unas 2 veces más que BFS porque arma una lista invertida de vecinos en cada nodo para imitar el
orden recursivo.

**Divide y vencerás frente a Dijkstra** (`divide_venceras.csv`, 40 pares al azar por subgrafo)

| Subgrafo | Regiones | Enlaces (nodos / aristas) | Preproceso | Consulta | Dijkstra | Nodos definitivos (DyV / Dijkstra) | Aristas revisadas (DyV / Dijkstra) | Exactos |
|---|---|---|---|---|---|---|---|---|
| BFS-100 | 4 | 36 / 642 | 26 ms | 0,50 ms | 0,33 ms | 50,8 / 52,4 | 449 / 457 | 40/40 |
| BFS-1000 | 6 | 339 / 11 927 | 1,35 s | 7,16 ms | 5,14 ms | 410 / 463 (−11 %) | 8 241 / 9 107 (−10 %) | 40/40 |
| Red completa | 6 | 552 / 16 081 | 3,98 s | 17,8 ms | 15,6 ms | 1 179 / 1 675 (−30 %) | 16 654 / 20 758 (−20 %) | 40/40 |

- Siempre da la **misma distancia** que Dijkstra (40/40 en cada subgrafo; además 200 pares y grafos
  aleatorios en las pruebas).
- **Reduce el espacio de búsqueda**: en la red completa explora 30 % menos nodos y revisa 20 % menos
  aristas, porque las regiones que no son de origen ni de destino se cruzan por sus 552 aeropuertos
  de enlace en vez de por sus miles de aeropuertos interiores.
- **Pero no es más rápido en tiempo** en este tamaño: cada paso por la "vista" mixta (vuelos reales +
  atajos) cuesta más en Python que recorrer un diccionario directo, y el preproceso tarda ≈4 s. La
  ventaja crece con la cantidad de regiones intermedias que cruza la ruta; con continentes, la
  mayoría de las rutas va directo de la región de origen a la de destino. Es un resultado honesto
  para la discusión: la técnica funciona y es exacta, y su beneficio depende de cómo se divida la red.

**DP multicriterio vs. backtracking con límite de escalas** (`multicriterio.csv`, 15 pares al azar
de la componente gigante, red completa)

| Máx. escalas L | DP (ms por par) | Backtracking (ms por par) | Nodos que explora el backtracking | Pares con ruta | Coinciden |
|---|---|---|---|---|---|
| 0 | 0,04 | 31,1 | 0,0 | 0 | 15/15 |
| 1 | 0,51 | 30,0 | 0,2 | 1 | 15/15 |
| 2 | 3,30 | 29,3 | 1,0 | 2 | 15/15 |
| 3 | 11,8 | 30,5 | 14,5 | 9 | 15/15 |
| 4 | 19,9 | 34,3 | 68,2 | 13 | 15/15 |

- Ambos métodos dan **siempre la misma distancia** (75/75).
- La DP crece con K como O(K·(V + E)): cada capa agrega como mucho un recorrido de las aristas.
- El backtracking explora muy pocos nodos (68 en promedio con L = 4) gracias a la poda por costo
  (distancia en línea recta al destino) y por longitud. Su tiempo casi constante (~30 ms) es el BFS
  hacia atrás desde el destino que usa para la poda por longitud, O(V + E). Sin esas podas, el
  número de rutas simples crece como Δ^(L+1) y sería inviable desde L = 3.

**TSP (mediana de 5 semillas, ms)**

| n | Fuerza bruta | Backtracking | Held-Karp | Heurística | Construir la matriz (n·Dijkstra) |
|---|---|---|---|---|---|
| 6 | 0,41 | 0,60 | 0,30 | 0,28 | 201 |
| 8 | 17,7 | 9,5 | 1,59 | 0,37 | 220 |
| 9 | 150,3 | 56,7 | 4,02 | 0,47 | 289 |
| 10 | — | — | 10,8 | 0,61 | 290 |
| 12 | — | — | 59,1 | 0,71 | 327 |
| 14 | — | — | 294,9 | 0,96 | 350 |
| 16 | — | — | 1 543,9 | 1,87 | 416 |

- Fuerza bruta se multiplica por ~8,5 de n = 8 a n = 9 (≈ n), backtracking por ~6 (poda) y
  Held-Karp por ~2,3 por cada aeropuerto adicional (≈ 2·(n+1)²/n²). En escala semilogarítmica
  Held-Karp es casi una recta (exponencial) y la fuerza bruta una curva cada vez más empinada (factorial).
- Hasta n ≈ 14 lo que más tarda es construir la matriz de caminos mínimos, no el TSP. Held-Karp la
  supera desde n = 15 (689 ms frente a 382 ms).
- Memoria de Held-Karp: 41 KiB (n = 8), 877 KiB (n = 12), **17,2 MiB (n = 16)**: se duplica con cada
  n, como O(n·2ⁿ). Fuerza bruta, backtracking y heurística usan menos de 8 KiB (solo guardan el orden
  actual). Esa memoria es otra razón del tope de 16.

**Brecha de la heurística** (vecino más cercano + 2-opt vs. Held-Karp, 5 semillas por n,
`tsp_brecha_heuristica.csv`): encontró el óptimo en 64 de 75 instancias. La brecha media no supera
1,13 % en ningún n y la máxima fue **4,18 %** (n = 13). Es más de 800 veces más rápida que Held-Karp
con n = 16 (1,9 ms frente a 1 544 ms), pero no garantiza el óptimo: por eso la interfaz la marca como
aproximada.

---

## 3. Borrador de conclusiones (un párrafo)

> La red aérea de OpenFlights, limpiada de forma reproducible a 3 133 aeropuertos y 35 049 rutas
> dirigidas (733 sin ruta de vuelta), se modeló como un grafo dirigido y ponderado con distancias
> Haversine y lista de adyacencia, lo que permitió aplicar las técnicas del curso con resultados
> verificados contra fuerza bruta y entre algoritmos en 716 pruebas automatizadas. BFS y Dijkstra
> muestran que la ruta con menos escalas no siempre es la más corta, y la programación dinámica
> multicriterio hace explícito ese compromiso con el frente de Pareto: de Lima a Ciudad del Cabo,
> aceptar una escala más reduce la distancia de 20 207 a 12 185 km. Para itinerarios multicidad,
> Held-Karp sobre la matriz de caminos mínimos de la red redujo de O(n!) a O(n²·2ⁿ) el costo exacto y
> resolvió 16 aeropuertos en 1,5 s, mientras que la fuerza bruta ya tarda 150 ms con 9; por encima de
> ese tope, la heurística de vecino más cercano con 2-opt quedó en promedio a menos de 1,2 % del
> óptimo. Divide y vencerás por regiones aéreas obtuvo siempre la misma distancia que Dijkstra
> explorando 30 % menos aeropuertos, aunque en este tamaño de red no fue más rápido por el costo de
> combinar regiones. El análisis estructural encontró una componente fuertemente conexa de 3 063
> aeropuertos y una red robusta ante fallas al azar pero dependiente de sus hubs: retirar los 10 de
> mayor grado dejó sin ruta al 3,5 % de los pares de la muestra y obligó a 549 de 5 000 a hacer más
> escalas, frente a un efecto casi nulo al retirar 10 aeropuertos al azar (promedio de 20 semillas).
> Las mediciones confirmaron las complejidades teóricas (el cociente tiempo / complejidad varió unas
> 2 veces como máximo entre tamaños). Como trabajo futuro se propone el ordenamiento topológico del
> grafo condensado de componentes fuertemente conexas, modelar la capacidad de pasajeros con
> Ford-Fulkerson incorporando datos reales de asientos por ruta (OpenFlights no los trae), regiones
> más finas para que divide y vencerás también ahorre tiempo, y heurísticas con garantía de calidad
> para itinerarios de más de 16 aeropuertos.

---

## 4. Discrepancias entre el informe actual (TB1) y el código final

| Dónde | Dice el informe | Lo que hace el código / conviene escribir |
|---|---|---|
| 2.1, criterios de limpieza | "Se excluyeron los aeropuertos con zonas horarias Atlantic, Indian y Antarctica o sin zona definida." | Se usa una **lista blanca** (America, Asia, Australia, Pacific, Europe, Africa), que además excluye **Arctic** (Svalbard). Propuesta: "Se conservaron solo los aeropuertos con zona horaria de America, Asia, Australia, Pacific, Europe o Africa; así se excluyen Atlantic, Indian, Antarctica, Arctic y los aeropuertos sin zona." Sin Arctic saldrían 3 134 nodos y 35 053 aristas. |
| 2.1, origen de las cifras | "El archivo airports.db contiene 3 147 aeropuertos y 63 669 rutas." | Esas cifras son de la base **ya filtrada** por el grupo (tipo airport, IATA de 3 letras, lista blanca de zonas). OpenFlights original: 7 698 aeropuertos y 67 663 rutas. Conviene decirlo así. |
| 2.1 | "El grafo dirigido se construye a partir de los datos obtenidos el 30 de septiembre del 2026" | Correcto; agregar que la limpieza es reproducible con `python -m src.data_loader`. |
| 1.3 / 2.3, escalas | La columna `stops` se describe como "número de escalas". | En el aplicativo, escalas = vuelos del camino − 1 (calculado por BFS); `stops` no se usa. Aclararlo en la sección de diseño. |
| 4.2, backtracking | "Backtracking la mejora podando rutas por límite de escalas o ciclos." | Correcto: `backtracking_limite` poda por ciclos, por longitud (vuelos que faltan) y por costo (distancia acumulada + línea recta al destino). Además hay un backtracking para el itinerario multicidad (poda por costo). |
| 4.2, divide y vencerás | "Divide la red en regiones aéreas… y las une mediante aeropuertos de enlace, reduciendo el espacio de búsqueda." | Implementado con regiones = zona principal de la zona horaria. Precisar con lo medido: es exacto (igual que Dijkstra en todos los pares probados) y reduce los nodos explorados por consulta, pero necesita un preproceso de ≈4 s. Ver 2.3. |
| 4.2, DP multicriterio | "usa el estado (nodo, escalas, distancia acumulada)" | Implementado como DP por capas (aeropuerto, número de vuelos) → frente de Pareto escalas vs. km. |
| 4.2, DFS | "sirve de base para backtracking, SCC y orden topológico" | DFS se usa para alcanzabilidad, ciclos y SCC (Tarjan/Kosaraju). El orden topológico queda como trabajo futuro sobre el grafo condensado de SCC (la red tiene ciclos). Conviene decirlo así. |
| 4.2, Held-Karp | "viable en instancias medianas" | Precisar: hasta 16 aeropuertos (≈1,6 s); más allá, heurística aproximada. |
| 4.2, MST | "red troncal de menor costo total" | La red no dirigida tiene 7 componentes: el resultado es un **bosque** de expansión mínima (3 126 aristas). |
| 5, conclusiones | "Como trabajo futuro, se implementarán los algoritmos…" | Ya están implementados; reemplazar por el párrafo de la sección 3 de estas notas. |
| Portada | "Informe del Trabajo Parcial (TB1)" | Cambiar a Trabajo Final (TB2) y agregar las secciones Diseño del aplicativo y Validación de resultados y pruebas. |
