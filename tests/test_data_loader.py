"""
test_data_loader.py - Pruebas de la limpieza del dataset.

Dos tipos de pruebas:

1. Casos pequeños inventados (pocas filas) donde el resultado correcto se conoce de
   antemano a mano. Verifican cada criterio de limpieza por separado: zona horaria,
   tipo, IATA, unificación de pares, autolazos y nodos aislados.

2. Pruebas de aceptación sobre el dataset real: verifican que el grafo limpio tenga
   exactamente las cifras del informe (3 133 nodos, 35 049 aristas, 733 sin inversa)
   y las mismas comprobaciones de dataset/verificar_cifras.py (Hito 1), calculadas
   aquí de forma independiente con conjuntos y diccionarios.

Complejidad: los casos pequeños son O(1); las pruebas de aceptación recorren el
dataset completo, O(A + R) para construirlo y O(V + E) para cada comprobación.
"""

import statistics
from collections import Counter, defaultdict

import pytest

from src.data_loader import (
    RUTA_BD,
    DIR_LIMPIO,
    cargar_dataset,
    construir_dataset,
    es_aeropuerto_valido,
    guardar_dataset,
    limpiar,
    zona_principal,
)
from src.geo import haversine


# ======================================================================================
# Utilidades para armar casos pequeños
# ======================================================================================
def fila_aeropuerto(iata, tz="America/Lima", tipo="airport", lat=0.0, lon=0.0, aid=None):
    """Crea una fila de airports con valores mínimos (como la devuelve leer_bd)."""
    return {
        "AirportID": aid if aid is not None else abs(hash(iata)) % 100000,
        "Name": f"Aeropuerto {iata}", "City": "Ciudad", "Country": "País",
        "IATA": iata, "ICAO": "XXXX", "Latitude": lat, "Longitude": lon,
        "Altitude": 0, "TZ_database": tz, "Type": tipo,
    }


# ======================================================================================
# 1. Casos pequeños: cada criterio por separado
# ======================================================================================
class TestCriterios:
    def test_zona_principal(self):
        assert zona_principal("America/Lima") == "America"
        assert zona_principal("Arctic/Longyearbyen") == "Arctic"
        assert zona_principal(None) == ""
        assert zona_principal("\\N") == ""

    @pytest.mark.parametrize("tz", ["America/Lima", "Asia/Tokyo", "Australia/Sydney",
                                    "Pacific/Auckland", "Europe/Madrid", "Africa/Cairo"])
    def test_zonas_de_la_lista_blanca_se_aceptan(self, tz):
        assert es_aeropuerto_valido(fila_aeropuerto("AAA", tz=tz))

    @pytest.mark.parametrize("tz", ["Atlantic/Azores", "Indian/Maldives",
                                    "Antarctica/McMurdo", "Arctic/Longyearbyen",
                                    None, "", "\\N"])
    def test_zonas_fuera_de_la_lista_blanca_se_excluyen(self, tz):
        # Arctic se excluye a propósito: es el criterio de scripts/comun.py.
        assert not es_aeropuerto_valido(fila_aeropuerto("AAA", tz=tz))

    @pytest.mark.parametrize("iata", [None, "", "\\N", "AB", "ABCD"])
    def test_iata_invalido_se_excluye(self, iata):
        assert not es_aeropuerto_valido(fila_aeropuerto(iata))

    def test_tipo_distinto_de_airport_se_excluye(self):
        assert not es_aeropuerto_valido(fila_aeropuerto("AAA", tipo="station"))

    def test_iata_repetido_lanza_error(self):
        filas = [fila_aeropuerto("AAA", aid=1), fila_aeropuerto("AAA", aid=2)]
        with pytest.raises(ValueError):
            limpiar(filas, [])

    def test_limpieza_completa_caso_pequeno(self):
        """
        Grafo de juguete con todos los casos a la vez. Resultado esperado a mano:
          - ZZZ (Atlantic) se excluye, así que la ruta AAA->ZZZ se descarta.
          - AAA->BBB aparece 3 veces (3 aerolíneas): una sola arista con num_rutas = 3
            y escalas_min = 0 (la menor entre 1, 0 y 0).
          - CCC->CCC es un autolazo: se elimina.
          - DDD no tiene rutas válidas: es aislado y se elimina.
          - BBB->AAA existe, AAA->CCC no tiene inversa.
        Nodos finales {AAA, BBB, CCC} y aristas {AAA->BBB, BBB->AAA, AAA->CCC}.
        """
        filas_a = [fila_aeropuerto("AAA", lat=0, lon=0), fila_aeropuerto("BBB", lat=0, lon=1),
                   fila_aeropuerto("CCC", lat=1, lon=0), fila_aeropuerto("DDD"),
                   fila_aeropuerto("ZZZ", tz="Atlantic/Azores")]
        filas_r = [("AAA", "BBB", "L1", 1), ("AAA", "BBB", "L2", 0), ("AAA", "BBB", "L3", 0),
                   ("BBB", "AAA", "L1", 0), ("AAA", "CCC", "L1", 0),
                   ("CCC", "CCC", "L1", 0), ("AAA", "ZZZ", "L1", 0)]
        ds = limpiar(filas_a, filas_r)

        assert set(ds.aeropuertos) == {"AAA", "BBB", "CCC"}
        assert set(ds.rutas) == {("AAA", "BBB"), ("BBB", "AAA"), ("AAA", "CCC")}
        assert ds.rutas[("AAA", "BBB")].num_rutas == 3
        assert ds.rutas[("AAA", "BBB")].escalas_min == 0
        assert ds.reporte["autolazos"] == ["CCC"]
        assert ds.reporte["aeropuertos_aislados"] == ["DDD"]
        assert ds.reporte["filas_rutas_validas"] == 6      # se descarta solo AAA->ZZZ
        assert ds.reporte["filas_con_escala"] == 1
        assert ds.reporte["aristas_sin_inversa"] == 1      # AAA->CCC
        # 1 grado de longitud en el ecuador ≈ 111.19 km con R = 6371.
        assert ds.rutas[("AAA", "BBB")].distancia_km == pytest.approx(111.19, abs=0.01)

    def test_sin_rutas_queda_vacio(self):
        ds = limpiar([fila_aeropuerto("AAA")], [])
        assert ds.aeropuertos == {} and ds.rutas == {}
        assert ds.reporte["aeropuertos_aislados"] == ["AAA"]


class TestHaversine:
    def test_mismo_punto_es_cero(self):
        assert haversine(-12.02, -77.11, -12.02, -77.11) == 0.0

    def test_es_simetrica(self):
        assert haversine(10, 20, -30, 40) == pytest.approx(haversine(-30, 40, 10, 20))

    def test_puntos_antipodales_media_circunferencia(self):
        assert haversine(0, 0, 0, 180) == pytest.approx(3.141592653589793 * 6371.0)


# ======================================================================================
# 2. Pruebas de aceptación sobre el dataset real (cifras del informe)
# ======================================================================================
@pytest.fixture(scope="module")
def ds():
    """Dataset construido desde la base (una sola vez para todo el módulo)."""
    if not RUTA_BD.exists():
        pytest.skip("No está data/raw/airports_filtrado.db")
    return construir_dataset()


@pytest.fixture(scope="module")
def adyacencia(ds):
    """Lista de adyacencia mínima (conjuntos) para las comprobaciones de grado/BFS."""
    ady = defaultdict(set)
    for u, v in ds.rutas:
        ady[u].add(v)
    return ady


class TestCifrasDelInforme:
    # --- Cifras obligatorias ---
    def test_nodos(self, ds):
        assert len(ds.aeropuertos) == 3133

    def test_aristas_dirigidas_unicas(self, ds):
        assert len(ds.rutas) == 35049

    def test_aristas_sin_inversa(self, ds):
        assert sum(1 for (u, v) in ds.rutas if (v, u) not in ds.rutas) == 733

    # --- Pasos intermedios de la limpieza (sección 2.1) ---
    def test_pasos_de_limpieza(self, ds):
        r = ds.reporte
        assert r["aeropuertos_leidos"] == 3147
        assert r["filas_rutas_leidas"] == 63669
        assert r["pares_unicos_con_autolazos"] == 35050
        assert r["autolazos"] == ["PKN"]
        assert r["aeropuertos_aislados"] == sorted(
            ["LPS", "AKI", "TKJ", "SPB", "GIL", "RJA", "TIR",
             "KDU", "FMI", "CND", "ISE", "NOP", "KZR", "KFS"])
        assert r["filas_con_escala"] == 11

    # --- Invariantes del grafo (decisiones del informe) ---
    def test_sin_autolazos_ni_aislados(self, ds):
        assert all(u != v for u, v in ds.rutas)
        usados = {x for par in ds.rutas for x in par}
        assert usados == set(ds.aeropuertos)

    def test_iata_y_zonas(self, ds):
        assert all(len(i) == 3 for i in ds.aeropuertos)
        assert all(zona_principal(a.zona_horaria) != "Arctic" for a in ds.aeropuertos.values())

    # --- Comprobaciones de dataset/verificar_cifras.py ---
    def test_densidad_y_conexiones_no_dirigidas(self, ds):
        n = len(ds.aeropuertos)
        assert n * (n - 1) == 9812556
        assert round(len(ds.rutas) / (n * (n - 1)) * 100, 2) == 0.36
        assert len({frozenset(p) for p in ds.rutas}) == 17891

    def test_hubs_por_destinos_directos(self, ds, adyacencia):
        grados = Counter({u: len(vs) for u, vs in adyacencia.items()})
        assert len(grados) == 3118                       # aeropuertos con al menos 1 salida
        assert statistics.median(grados.values()) == 3.0
        assert grados.most_common(3) == [("FRA", 226), ("CDG", 224), ("AMS", 222)]

    def test_lima_bfs_dos_niveles(self, adyacencia):
        nivel1 = adyacencia["LIM"]
        nivel2 = set().union(*(adyacencia[x] for x in nivel1)) - nivel1 - {"LIM"}
        assert len(nivel1) == 57
        assert len(nivel2) == 802

    def test_subgrafo_sudamerica(self, ds):
        sa = {i for i, a in ds.aeropuertos.items()
              if -56 <= a.latitud <= 13 and -82 <= a.longitud <= -34}
        conexiones = {frozenset(p) for p in ds.rutas if p[0] in sa and p[1] in sa}
        assert len(sa) == 306
        assert len(conexiones) == 785

    def test_pesos_de_la_tabla_del_informe(self, ds):
        # Tabla de la sección 2.3: rutas desde UAK con su distancia (1 decimal).
        esperadas = {"GOH": 463.7, "JFR": 242.5, "JJU": 59.2, "JNS": 43.5, "SFJ": 699.0}
        for destino, km in esperadas.items():
            assert round(ds.rutas[("UAK", destino)].distancia_km, 1) == km


# ======================================================================================
# 3. Persistencia: el CSV guardado se vuelve a leer idéntico
# ======================================================================================
def test_guardar_y_cargar_es_identico(ds, tmp_path):
    guardar_dataset(ds, tmp_path)
    copia = cargar_dataset(tmp_path)
    assert copia.aeropuertos == ds.aeropuertos
    assert copia.rutas == ds.rutas
    assert copia.reporte == ds.reporte


def test_data_clean_esta_al_dia(ds):
    """El dataset versionado en data/clean/ debe coincidir con una limpieza nueva."""
    if not (DIR_LIMPIO / "rutas.csv").exists():
        pytest.skip("Aún no se generó data/clean/")
    guardado = cargar_dataset(DIR_LIMPIO)
    assert guardado.aeropuertos == ds.aeropuertos
    assert guardado.rutas == ds.rutas
