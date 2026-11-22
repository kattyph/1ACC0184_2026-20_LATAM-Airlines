"""
data_loader.py - Limpieza reproducible del dataset OpenFlights y carga del grafo limpio.

Qué hace
--------
1. Lee la base filtrada del grupo (data/raw/airports_filtrado.db, copia exacta de
   dataset/airports.db del Hito 1: 3 147 aeropuertos y 63 669 filas de rutas).
2. Aplica los criterios de limpieza del grupo, portados desde scripts/comun.py
   (que usaba pandas) a la librería estándar:
     a) Solo registros Type = "airport" con código IATA de 3 caracteres.
     b) Solo zonas horarias de la lista blanca: America, Asia, Australia, Pacific,
        Europe y Africa. Esto deja fuera Atlantic/, Indian/, Antarctica/, Arctic/
        y los aeropuertos sin zona.
     c) Solo rutas cuyos dos extremos son aeropuertos válidos.
     d) Las filas de routes son "ruta por aerolínea": se unifican por par
        (origen, destino) para tener aristas dirigidas únicas.
     e) Se eliminan los autolazos (origen = destino).
     f) Se eliminan los aeropuertos que quedan sin ninguna ruta (nodos aislados).
3. Calcula el peso de cada arista con Haversine (km, R = 6371).
4. Guarda el resultado en data/clean/ (aeropuertos.csv, rutas.csv y
   reporte_limpieza.json) y permite volver a cargarlo sin repetir la limpieza.

Resultado esperado (informe, sección 2): 3 133 nodos, 35 049 aristas dirigidas
únicas y 733 aristas sin su inversa.

Complejidad (A = filas de airports, R = filas de routes, V = nodos, E = aristas)
------------------------------------------------------------------------------
- Filtrar aeropuertos ........ O(A) tiempo, O(A) espacio (diccionario por IATA).
- Unificar rutas ............. O(R) tiempo: cada fila se procesa una vez y la
                               búsqueda/inserción en el diccionario de pares es O(1)
                               promedio. Espacio O(E).
- Quitar aislados ............ O(V + E).
- Haversine por arista ....... O(E).
- Total ...................... O(A + R) tiempo y O(A + E) espacio.
"""

import csv
import json
import sqlite3
from pathlib import Path
from typing import NamedTuple

from src.geo import haversine

# --------------------------------------------------------------------------------------
# Rutas de archivos. Se calculan a partir de la ubicación de este archivo para que el
# programa funcione sin importar desde qué carpeta se ejecute.
# --------------------------------------------------------------------------------------
RAIZ_PROYECTO = Path(__file__).resolve().parent.parent
RUTA_BD = RAIZ_PROYECTO / "data" / "raw" / "airports_filtrado.db"
DIR_LIMPIO = RAIZ_PROYECTO / "data" / "clean"

# Lista blanca de zonas horarias (primer tramo de TZ_database, antes de la "/").
# Es exactamente la unión de las tres partes del Hito 1 (scripts/extraer_parte_*.py):
#   A = America, B = Asia + Australia + Pacific, C = Europe + Africa.
# Se usa lista blanca (y no lista negra) porque así lo hizo el grupo y es lo que
# produce las cifras del informe; además excluye Arctic/ (Svalbard).
ZONAS_PERMITIDAS = frozenset({"America", "Asia", "Australia", "Pacific", "Europe", "Africa"})


# --------------------------------------------------------------------------------------
# Estructuras de datos. NamedTuple da tuplas inmutables con nombre: ocupan poca memoria,
# se pueden comparar con == (útil en pruebas) y se leen como objetos (a.latitud).
# --------------------------------------------------------------------------------------
class Aeropuerto(NamedTuple):
    """Un nodo del grafo. Se identifica por su código IATA (decisión del informe)."""
    iata: str
    airport_id: int
    icao: str
    nombre: str
    ciudad: str
    pais: str
    latitud: float
    longitud: float
    altitud: int
    zona_horaria: str


class Ruta(NamedTuple):
    """Una arista dirigida única origen -> destino ya unificada."""
    origen: str
    destino: str
    distancia_km: float   # peso Haversine
    num_rutas: int        # cuántas filas de routes (aerolíneas) se unificaron en este par
    escalas_min: int      # menor valor de "stops" entre esas filas (0 = vuelo directo)


class DatasetLimpio(NamedTuple):
    """Resultado de la limpieza: nodos, aristas y el reporte de cada paso."""
    aeropuertos: dict     # iata -> Aeropuerto
    rutas: dict           # (origen, destino) -> Ruta
    reporte: dict         # conteos intermedios para documentar la limpieza


# --------------------------------------------------------------------------------------
# 1. Lectura de la base de datos
# --------------------------------------------------------------------------------------
def leer_bd(ruta_bd=RUTA_BD):
    """
    Lee las tablas airports y routes tal como están en la base SQLite.

    Devuelve (filas_aeropuertos, filas_rutas):
      - filas_aeropuertos: lista de diccionarios con las columnas de airports.
      - filas_rutas: lista de tuplas (origen, destino, aerolinea, stops).

    Se abre en modo solo lectura (mode=ro) para garantizar que la base original
    nunca se modifique por accidente. Tiempo O(A + R).
    """
    ruta_bd = Path(ruta_bd)
    if not ruta_bd.exists():
        raise FileNotFoundError(f"No se encontró la base de datos: {ruta_bd}")

    con = sqlite3.connect(f"file:{ruta_bd.as_posix()}?mode=ro", uri=True)
    try:
        # row_factory = sqlite3.Row permite leer cada fila por nombre de columna,
        # así el código no depende del orden de las columnas en la tabla.
        con.row_factory = sqlite3.Row
        filas_aeropuertos = [dict(f) for f in con.execute(
            "SELECT AirportID, Name, City, Country, IATA, ICAO, Latitude, Longitude, "
            "Altitude, TZ_database, Type FROM airports"
        )]
        filas_rutas = [tuple(f) for f in con.execute(
            "SELECT source_airport, dest_airport, airline, stops FROM routes"
        )]
    finally:
        con.close()
    return filas_aeropuertos, filas_rutas


# --------------------------------------------------------------------------------------
# 2. Criterios de limpieza (funciones puras: reciben datos y devuelven datos, sin leer
#    archivos). Así se pueden probar con casos pequeños inventados en los tests.
# --------------------------------------------------------------------------------------
def zona_principal(tz_database):
    """
    Devuelve el primer tramo de la zona horaria: "America/Lima" -> "America".
    Si no hay zona (None, cadena vacía o el marcador "\\N" de OpenFlights) devuelve "".
    Equivale a TZ_database.fillna("").str.split("/").str[0] de scripts/comun.py.
    """
    if not tz_database or tz_database == "\\N":
        return ""
    return str(tz_database).split("/")[0]


def es_aeropuerto_valido(fila):
    """
    Aplica los criterios a), b) a una fila de airports. O(1).

    - IATA debe ser texto de exactamente 3 caracteres (comun.py: IATA.str.len() == 3).
      Esto descarta códigos vacíos y el marcador "\\N" (que tiene 2 caracteres).
    - Type debe ser "airport" (se descartan estaciones de tren, puertos, etc.).
    - La zona horaria debe estar en la lista blanca.
    """
    iata = fila.get("IATA")
    if not isinstance(iata, str) or len(iata) != 3:
        return False
    if fila.get("Type") != "airport":
        return False
    return zona_principal(fila.get("TZ_database")) in ZONAS_PERMITIDAS


def filtrar_aeropuertos(filas_aeropuertos):
    """
    Construye el diccionario iata -> Aeropuerto solo con las filas válidas. O(A).

    Si dos filas válidas tuvieran el mismo IATA se lanza un error en vez de quedarse
    con una al azar: el nodo se identifica por IATA, así que un duplicado sería un
    problema de datos que hay que revisar (comun.py lo verificaba con un assert).
    """
    aeropuertos = {}
    for fila in filas_aeropuertos:
        if not es_aeropuerto_valido(fila):
            continue
        iata = fila["IATA"]
        if iata in aeropuertos:
            raise ValueError(f"Código IATA repetido en el dataset: {iata}")
        aeropuertos[iata] = Aeropuerto(
            iata=iata,
            airport_id=int(fila["AirportID"]),
            icao=fila.get("ICAO") or "",
            nombre=fila.get("Name") or "",
            ciudad=fila.get("City") or "",
            pais=fila.get("Country") or "",
            latitud=float(fila["Latitude"]),
            longitud=float(fila["Longitude"]),
            altitud=int(fila["Altitude"]) if fila.get("Altitude") is not None else 0,
            zona_horaria=fila.get("TZ_database") or "",
        )
    return aeropuertos


def unificar_rutas(filas_rutas, iatas_validos):
    """
    Aplica los criterios c), d) y e). O(R) tiempo, O(E) espacio.

    Recorre cada fila (origen, destino, aerolinea, stops) una sola vez:
      - Si algún extremo no es un aeropuerto válido, la fila se descarta.
      - Si origen == destino es un autolazo: se anota y se descarta, porque no
        representa un viaje entre dos aeropuertos distintos.
      - Si no, se acumula en el diccionario del par (origen, destino). Usar el par
        como clave es lo que "unifica": varias aerolíneas en el mismo par terminan
        en una sola entrada (una sola arista).

    Devuelve (pares, estadisticas), donde pares[(o, d)] = [num_filas, escalas_min].
    """
    pares = {}
    autolazos = set()
    filas_validas = 0      # filas con ambos extremos válidos (antes de unificar)
    filas_con_escala = 0   # filas con stops >= 1 (el informe menciona 11)

    for origen, destino, _aerolinea, stops in filas_rutas:
        if origen not in iatas_validos or destino not in iatas_validos:
            continue
        filas_validas += 1
        escalas = int(stops) if stops is not None else 0
        if escalas >= 1:
            filas_con_escala += 1
        if origen == destino:
            autolazos.add(origen)
            continue
        clave = (origen, destino)
        if clave in pares:
            # Ya existía el par: se suma una fila más y se guarda la menor escala vista.
            pares[clave][0] += 1
            pares[clave][1] = min(pares[clave][1], escalas)
        else:
            pares[clave] = [1, escalas]

    estadisticas = {
        "filas_rutas_validas": filas_validas,
        "filas_con_escala": filas_con_escala,
        "autolazos": sorted(autolazos),
    }
    return pares, estadisticas


def quitar_aislados(aeropuertos, pares):
    """
    Aplica el criterio f): deja solo los aeropuertos que aparecen en al menos una
    arista (como origen o como destino). O(V + E).

    Un nodo aislado no aporta a la búsqueda de caminos (no se puede llegar ni salir),
    por eso el informe lo excluye. Devuelve (aeropuertos_con_ruta, lista_aislados).
    """
    usados = set()
    for origen, destino in pares:
        usados.add(origen)
        usados.add(destino)
    con_ruta = {iata: a for iata, a in aeropuertos.items() if iata in usados}
    aislados = sorted(iata for iata in aeropuertos if iata not in usados)
    return con_ruta, aislados


def contar_sin_inversa(rutas):
    """
    Cuenta las aristas (u, v) para las que NO existe (v, u). O(E).
    El informe usa este número (733) para justificar que el grafo sea dirigido.
    """
    return sum(1 for (u, v) in rutas if (v, u) not in rutas)


# --------------------------------------------------------------------------------------
# 3. Proceso completo
# --------------------------------------------------------------------------------------
def limpiar(filas_aeropuertos, filas_rutas):
    """
    Ejecuta todos los criterios en orden y calcula los pesos Haversine.
    Recibe las filas en memoria (no la ruta del archivo) para poder probarlo con
    datos pequeños. Tiempo O(A + R), espacio O(A + E).
    """
    aeropuertos = filtrar_aeropuertos(filas_aeropuertos)
    pares, est = unificar_rutas(filas_rutas, aeropuertos.keys())
    aeropuertos, aislados = quitar_aislados(aeropuertos, pares)

    # Se crea la arista final con su peso. Las coordenadas salen del diccionario de
    # aeropuertos (acceso O(1) por IATA).
    rutas = {}
    for (origen, destino), (num_filas, escalas_min) in pares.items():
        a, b = aeropuertos[origen], aeropuertos[destino]
        rutas[(origen, destino)] = Ruta(
            origen=origen,
            destino=destino,
            distancia_km=haversine(a.latitud, a.longitud, b.latitud, b.longitud),
            num_rutas=num_filas,
            escalas_min=escalas_min,
        )

    # Reporte con cada conteo intermedio: es el insumo para la sección Dataset del
    # informe y lo que validan las pruebas de aceptación.
    reporte = {
        "aeropuertos_leidos": len(filas_aeropuertos),
        "aeropuertos_validos": len(aeropuertos) + len(aislados),
        "filas_rutas_leidas": len(filas_rutas),
        "filas_rutas_validas": est["filas_rutas_validas"],
        "filas_con_escala": est["filas_con_escala"],
        "pares_unicos_con_autolazos": len(pares) + len(est["autolazos"]),
        "autolazos": est["autolazos"],
        "aeropuertos_aislados": aislados,
        "nodos": len(aeropuertos),
        "aristas": len(rutas),
        "aristas_sin_inversa": contar_sin_inversa(rutas),
        "zonas_permitidas": sorted(ZONAS_PERMITIDAS),
    }
    return DatasetLimpio(aeropuertos, rutas, reporte)


def construir_dataset(ruta_bd=RUTA_BD):
    """Lee la base y la limpia. Es el punto de entrada para regenerar el dataset."""
    filas_aeropuertos, filas_rutas = leer_bd(ruta_bd)
    return limpiar(filas_aeropuertos, filas_rutas)


# --------------------------------------------------------------------------------------
# 4. Persistencia en data/clean/ (CSV legibles + reporte JSON)
# --------------------------------------------------------------------------------------
COLUMNAS_AEROPUERTOS = list(Aeropuerto._fields)
COLUMNAS_RUTAS = list(Ruta._fields)


def guardar_dataset(dataset, directorio=DIR_LIMPIO):
    """
    Escribe aeropuertos.csv, rutas.csv y reporte_limpieza.json. O(V + E).

    Las filas se ordenan (aeropuertos por IATA, rutas por par) para que dos
    ejecuciones produzcan archivos idénticos byte a byte: así el dataset limpio es
    reproducible y git solo muestra diferencias si los datos cambian de verdad.
    """
    directorio = Path(directorio)
    directorio.mkdir(parents=True, exist_ok=True)

    with open(directorio / "aeropuertos.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(COLUMNAS_AEROPUERTOS)
        for iata in sorted(dataset.aeropuertos):
            w.writerow(dataset.aeropuertos[iata])

    with open(directorio / "rutas.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(COLUMNAS_RUTAS)
        for clave in sorted(dataset.rutas):
            r = dataset.rutas[clave]
            # La distancia se guarda con repr() (todas las cifras del float) para que
            # al volver a leerla se obtenga exactamente el mismo número.
            w.writerow([r.origen, r.destino, repr(r.distancia_km), r.num_rutas, r.escalas_min])

    with open(directorio / "reporte_limpieza.json", "w", encoding="utf-8") as f:
        json.dump(dataset.reporte, f, ensure_ascii=False, indent=2)


def cargar_dataset(directorio=DIR_LIMPIO):
    """
    Lee el dataset limpio desde data/clean/ sin repetir la limpieza. O(V + E).
    Convierte cada columna a su tipo (los CSV guardan todo como texto).
    """
    directorio = Path(directorio)
    aeropuertos = {}
    with open(directorio / "aeropuertos.csv", newline="", encoding="utf-8") as f:
        for fila in csv.DictReader(f):
            a = Aeropuerto(
                iata=fila["iata"],
                airport_id=int(fila["airport_id"]),
                icao=fila["icao"],
                nombre=fila["nombre"],
                ciudad=fila["ciudad"],
                pais=fila["pais"],
                latitud=float(fila["latitud"]),
                longitud=float(fila["longitud"]),
                altitud=int(fila["altitud"]),
                zona_horaria=fila["zona_horaria"],
            )
            aeropuertos[a.iata] = a

    rutas = {}
    with open(directorio / "rutas.csv", newline="", encoding="utf-8") as f:
        for fila in csv.DictReader(f):
            r = Ruta(
                origen=fila["origen"],
                destino=fila["destino"],
                distancia_km=float(fila["distancia_km"]),
                num_rutas=int(fila["num_rutas"]),
                escalas_min=int(fila["escalas_min"]),
            )
            rutas[(r.origen, r.destino)] = r

    with open(directorio / "reporte_limpieza.json", encoding="utf-8") as f:
        reporte = json.load(f)

    return DatasetLimpio(aeropuertos, rutas, reporte)


def obtener_dataset(directorio=DIR_LIMPIO, ruta_bd=RUTA_BD):
    """
    Punto de entrada para el resto del aplicativo: si ya existe el dataset limpio lo
    carga; si no, lo construye desde la base y lo guarda.
    """
    directorio = Path(directorio)
    if (directorio / "rutas.csv").exists() and (directorio / "aeropuertos.csv").exists():
        return cargar_dataset(directorio)
    dataset = construir_dataset(ruta_bd)
    guardar_dataset(dataset, directorio)
    return dataset


# --------------------------------------------------------------------------------------
# Ejecución directa:  python -m src.data_loader
# Regenera data/clean/ y muestra el reporte de limpieza.
# --------------------------------------------------------------------------------------
if __name__ == "__main__":
    ds = construir_dataset()
    guardar_dataset(ds)
    rep = ds.reporte
    print("Limpieza del dataset (fuente:", RUTA_BD.relative_to(RAIZ_PROYECTO).as_posix() + ")")
    print(f"  Aeropuertos leídos ............ {rep['aeropuertos_leidos']}")
    print(f"  Aeropuertos válidos ........... {rep['aeropuertos_validos']}")
    print(f"  Filas de rutas leídas ......... {rep['filas_rutas_leidas']}")
    print(f"  Filas de rutas válidas ........ {rep['filas_rutas_validas']}")
    print(f"  Pares únicos (con autolazos) .. {rep['pares_unicos_con_autolazos']}")
    print(f"  Autolazos eliminados .......... {rep['autolazos']}")
    print(f"  Aeropuertos sin rutas ......... {len(rep['aeropuertos_aislados'])}: "
          + ", ".join(rep['aeropuertos_aislados']))
    print(f"  NODOS ......................... {rep['nodos']}")
    print(f"  ARISTAS DIRIGIDAS ÚNICAS ...... {rep['aristas']}")
    print(f"  ARISTAS SIN INVERSA ........... {rep['aristas_sin_inversa']}")
    print("Archivos generados en", DIR_LIMPIO.relative_to(RAIZ_PROYECTO).as_posix() + "/")
