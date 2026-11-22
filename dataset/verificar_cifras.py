"""
Verifica las cifras del informe TB1 (Planificación de vuelos) contra airports.db.
Uso:  python verificar_cifras.py            (airports.db en la misma carpeta)
      python verificar_cifras.py ruta/a/airports.db
Solo usa la librería estándar de Python.
"""
import sqlite3, math, sys, statistics
from collections import Counter, defaultdict

DB = sys.argv[1] if len(sys.argv) > 1 else "airports.db"
con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)   # solo lectura
cur = con.cursor()

# ---------- carga ----------
A = {r[0]: r for r in cur.execute(
    "SELECT IATA, AirportID, Name, City, Country, Latitude, Longitude, Altitude, TZ_database FROM airports")}
R = cur.execute("SELECT source_airport, dest_airport, stops FROM routes").fetchall()

def hav(a, b, radio=6371.0):
    p1, l1 = math.radians(A[a][5]), math.radians(A[a][6])
    p2, l2 = math.radians(A[b][5]), math.radians(A[b][6])
    h = math.sin((p1 - p2) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin((l1 - l2) / 2) ** 2
    return 2 * radio * math.asin(math.sqrt(h))

def linea(nombre, valor, esperado=None):
    marca = ""
    if esperado is not None:
        marca = "  OK" if valor == esperado else f"  <-- NO COINCIDE (informe: {esperado})"
    print(f"{nombre:<58}{valor}{marca}")

# ---------- 1. conteos básicos ----------
print("\n=== CONTEOS ===")
linea("Aeropuertos (nodos) en la tabla airports", len(A), 3147)
linea("Filas en la tabla routes (rutas por aerolínea)", len(R), 63669)

E = set((s, d) for s, d, _ in R)                      # aristas únicas origen->destino
linea("Aristas dirigidas únicas (incluye autolazos)", len(E), 35050)

autolazos = sorted(e for e in E if e[0] == e[1])
linea("Autolazos (origen = destino)", autolazos)

usados = set(x for e in E for x in e)
aislados = sorted(k for k in A if k not in usados)
linea("Aeropuertos sin ninguna ruta", len(aislados), 14)
print("   ->", ", ".join(aislados))

# ---------- 2. grafo final (sin aislados ni autolazos) ----------
E2 = {e for e in E if e[0] != e[1]}
N2 = len(A) - len(aislados)
print("\n=== GRAFO FINAL (sin aislados ni autolazos) ===")
linea("Nodos finales", N2, 3133)
linea("Aristas dirigidas finales", len(E2), 35049)
linea("Pares posibles N*(N-1)", N2 * (N2 - 1), 9812556)
linea("Porcentaje con ruta directa (%)", round(len(E2) / (N2 * (N2 - 1)) * 100, 2), 0.36)
linea("Conexiones no dirigidas (pares sin orden)", len(set(frozenset(e) for e in E2)), 17891)
linea("Aristas SIN inversa (justifican que sea dirigido)",
      sum(1 for e in E2 if (e[1], e[0]) not in E2), 733)
linea("Rutas con stops = 1 (filas del archivo)", sum(1 for _, _, st in R if st == 1), 11)

# ---------- 3. grados ----------
out = Counter(e[0] for e in E2)
print("\n=== DESTINOS DIRECTOS POR AEROPUERTO ===")
linea("Aeropuertos con al menos 1 destino de salida", len(out), 3118)
linea("Mediana de destinos directos", statistics.median(out.values()), 3.0)
for k, v in out.most_common(3):
    print(f"   {k}: {v} destinos")

# ---------- 4. Lima ----------
adj = defaultdict(set)
for s, d in E2:
    adj[s].add(d)
n1 = adj["LIM"]
n2 = set().union(*(adj[x] for x in n1)) - n1 - {"LIM"}
print("\n=== LIMA (BFS dirigido, 2 niveles) ===")
linea("Destinos directos desde LIM (nivel 1)", len(n1), 57)
linea("Aeropuertos a una escala (nivel 2)", len(n2), 802)

# ---------- 5. Sudamérica ----------
lat_min, lat_max, lon_min, lon_max = -56, 13, -82, -34
SA = {k for k in A if lat_min <= A[k][5] <= lat_max and lon_min <= A[k][6] <= lon_max}
ea = [e for e in E2 if e[0] in SA and e[1] in SA]
print(f"\n=== SUBGRAFO SUDAMÉRICA (lat {lat_min}..{lat_max}, lon {lon_min}..{lon_max}) ===")
linea("Nodos", len(SA), 306)
linea("Conexiones no dirigidas", len(set(frozenset(e) for e in ea)), 785)

# ---------- 6. destinos de un aeropuerto concreto (UAK) ----------
print("\n=== DESTINOS DE UAK (Narsarsuaq) ===")
filas = [(s, d) for s, d, _ in R if s == "UAK"]
print("Filas con origen UAK en routes :", len(filas), filas)
print("Destinos DISTINTOS de UAK      :", len(set(d for _, d in filas)), sorted(set(d for _, d in filas)))
print("¿Existe la ruta UAK->JAV?      :", ("UAK", "JAV") in E)

# ---------- 7. tablas de ejemplo ----------
print("\n=== TABLA DE NODOS (AirportID 7, 8, 9) ===")
for k, r in A.items():
    if r[1] in (7, 8, 9):
        print(r[1], r[2], "|", r[3], "|", r[4], "|", k, "|", round(r[5], 4), round(r[6], 4), r[7])

print("\n=== SEIS RUTAS DE GOH (con distancia Haversine, R = 6371 km) ===")
for d in sorted(adj["GOH"])[:6]:
    print(f"GOH -> {d}: {hav('GOH', d):.1f} km")