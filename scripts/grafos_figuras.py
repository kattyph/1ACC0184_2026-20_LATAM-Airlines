"""
Construye el grafo (nodos = aeropuertos, aristas = rutas con peso Haversine en km)
y genera las figuras del informe en ../figuras/.
Requiere: pandas, matplotlib. Ejecutar desde la carpeta scripts/.
"""
import os, sqlite3
from collections import deque
from math import radians, sin, cos, asin, sqrt
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

os.makedirs("../figuras", exist_ok=True)
con = sqlite3.connect("../dataset/airports.db")
air = pd.read_sql("SELECT * FROM airports", con)
rut = pd.read_sql("SELECT * FROM routes", con)

# ---------- Haversine (km) ----------
def haversine(lat1, lon1, lat2, lon2):
    R = 6371.0
    p1, p2 = radians(lat1), radians(lat2)
    dp, dl = p2 - p1, radians(lon2 - lon1)
    h = sin(dp / 2) ** 2 + cos(p1) * cos(p2) * sin(dl / 2) ** 2
    return 2 * R * asin(sqrt(h))

coord = {r.IATA: (r.Latitude, r.Longitude) for r in air.itertuples()}

# ---------- Grafo dirigido: lista de adyacencia {origen: {destino: km}} ----------
pares = rut[["source_airport", "dest_airport"]].drop_duplicates()
G = {iata: {} for iata in air["IATA"]}
for o, d in pares.itertuples(index=False):
    G[o][d] = round(haversine(*coord[o], *coord[d]), 1)

n_aristas = sum(len(v) for v in G.values())
print("Nodos:", len(G), "| Aristas (pares origen-destino unicos):", n_aristas)

# ---------- Region por integrante ----------
def integrante(tz):
    p = str(tz).split("/")[0]
    if p == "America": return "A"
    if p in ("Asia", "Australia", "Pacific"): return "B"
    return "C"
air["Integrante"] = air["TZ_database"].map(integrante)
color = {"A": "#d62728", "B": "#1f77b4", "C": "#2ca02c"}
nombre = {"A": "A: América", "B": "B: Asia y Oceanía", "C": "C: Europa y África"}
reg = dict(zip(air["IATA"], air["Integrante"]))

# ---------- Figura 1: grafo completo, nodos coloreados por integrante ----------
fig, ax = plt.subplots(figsize=(14, 7))
und = {tuple(sorted((o, d))) for o in G for d in G[o]}
for o, d in und:
    (la1, lo1), (la2, lo2) = coord[o], coord[d]
    if abs(lo1 - lo2) < 180:   # evita lineas que cruzan el mapa por el borde
        ax.plot([lo1, lo2], [la1, la2], color="#888888", lw=0.15, alpha=0.25, zorder=1)
for k in "ABC":
    s = air[air["Integrante"] == k]
    ax.scatter(s["Longitude"], s["Latitude"], s=5, c=color[k], label=f"{nombre[k]} ({len(s)} nodos)", zorder=2)
ax.set_xlim(-180, 180); ax.set_ylim(-60, 85)
ax.set_xlabel("Longitud (°)"); ax.set_ylabel("Latitud (°)")
ax.set_title(f"Grafo completo: {len(G):,} aeropuertos y {len(und):,} conexiones (sin dirección)")
ax.legend(loc="lower left", markerscale=3)
plt.tight_layout(); plt.savefig("../figuras/fig1_grafo_completo.png", dpi=170); plt.close()

# ---------- Figura 2: subgrafo de Sudamérica con pesos (km) ----------
sa = air[(air.Latitude.between(-56, 13)) & (air.Longitude.between(-82, -34))]
SA = set(sa["IATA"])
fig, ax = plt.subplots(figsize=(8, 9))
aristas_sa = [(o, d) for o in SA for d in G[o] if d in SA and o < d or (d in SA and o in SA and o not in G[d] and o != d)]
aristas_sa = {tuple(sorted((o, d))) for o in SA for d in G[o] if d in SA}
for o, d in aristas_sa:
    (la1, lo1), (la2, lo2) = coord[o], coord[d]
    ax.plot([lo1, lo2], [la1, la2], color="#999999", lw=0.5, alpha=0.5, zorder=1)
ax.scatter(sa["Longitude"], sa["Latitude"], s=14, c=color["A"], zorder=2)
grado = {i: len(G[i]) for i in SA}
top = sorted(grado, key=grado.get, reverse=True)[:8]
for i in top:
    ax.annotate(i, coord[i][::-1], fontsize=8, fontweight="bold", xytext=(3, 3), textcoords="offset points")
# 6 aristas desde LIM con su peso en km
for d in ["SCL", "BOG", "GRU", "EZE", "CUZ", "PTY"]:
    if d in G["LIM"]:
        (la1, lo1), (la2, lo2) = coord["LIM"], coord[d]
        ax.plot([lo1, lo2], [la1, la2], color="#1f77b4", lw=1.6, zorder=3)
        ax.annotate(f"{G['LIM'][d]:,.0f} km", ((lo1 + lo2) / 2, (la1 + la2) / 2), fontsize=7.5,
                    color="#1f77b4", bbox=dict(fc="white", ec="none", alpha=0.8, pad=0.5), zorder=4)
ax.set_xlabel("Longitud (°)"); ax.set_ylabel("Latitud (°)")
ax.set_title(f"Subgrafo de Sudamérica: {len(SA)} nodos, {len(aristas_sa):,} conexiones\n(en azul, pesos Haversine de algunas rutas desde LIM)")
plt.tight_layout(); plt.savefig("../figuras/fig2_subgrafo_sudamerica.png", dpi=170); plt.close()

# ---------- Figura 3: subgrafo por BFS desde LIM (hasta 1 y 2 escalas) ----------
def bfs_niveles(origen, max_nivel):
    nivel = {origen: 0}; q = deque([origen])
    while q:
        u = q.popleft()
        if nivel[u] == max_nivel: continue
        for v in G[u]:
            if v not in nivel:
                nivel[v] = nivel[u] + 1; q.append(v)
    return nivel
niv = bfs_niveles("LIM", 2)
n1 = [k for k, v in niv.items() if v == 1]; n2 = [k for k, v in niv.items() if v == 2]
print("BFS desde LIM -> nivel 1:", len(n1), "| nivel 2:", len(n2))
fig, ax = plt.subplots(figsize=(14, 7))
for d in n1:
    (la1, lo1), (la2, lo2) = coord["LIM"], coord[d]
    ax.plot([lo1, lo2], [la1, la2], color="#1f77b4", lw=0.9, alpha=0.7, zorder=2)
ax.scatter([coord[k][1] for k in n2], [coord[k][0] for k in n2], s=6, c="#bbbbbb", label=f"2.º nivel: {len(n2)} aeropuertos", zorder=1)
ax.scatter([coord[k][1] for k in n1], [coord[k][0] for k in n1], s=22, c="#1f77b4", label=f"1.er nivel (vuelo directo): {len(n1)}", zorder=3)
ax.scatter(*coord["LIM"][::-1], s=90, c="#d62728", marker="*", label="LIM (origen)", zorder=4)
for d in n1:
    if G["LIM"][d] > 1500:   # solo se rotulan los destinos lejanos para no saturar
        ax.annotate(d, coord[d][::-1], fontsize=7, xytext=(2, 2), textcoords="offset points")
ax.set_xlim(-180, 180); ax.set_ylim(-60, 85)
ax.set_xlabel("Longitud (°)"); ax.set_ylabel("Latitud (°)")
ax.set_title("Subgrafo obtenido con BFS desde Lima (LIM), hasta 2 niveles")
ax.legend(loc="lower left")
plt.tight_layout(); plt.savefig("../figuras/fig3_bfs_desde_lim.png", dpi=170); plt.close()

# ---------- Tablas para el informe ----------
cols_a = ["AirportID", "Name", "City", "Country", "IATA", "ICAO", "Latitude", "Longitude", "Altitude"]
print("\nPrimeros 3 nodos:\n", air[cols_a].head(3).to_string(index=False))
t = []
for o in list(G)[:200]:
    for d, km in G[o].items():
        t.append((o, d, km))
print("\nPrimeras aristas con peso:\n", pd.DataFrame(t[:6], columns=["origen", "destino", "km"]).to_string(index=False))
hub = sorted(((len(G[i]), i) for i in G), reverse=True)[:5]
print("\nTop 5 por grado de salida:", hub)