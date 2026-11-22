"""
test_app.py - Pruebas de la API con el cliente de pruebas de Flask.

Cada endpoint se prueba en su caso normal y en sus errores: IATA inexistente (404),
parámetros faltantes o inválidos (400), ruta inalcanzable e itinerario inviable (422)
y tope de tamaño superado (400). El servicio se construye una sola vez por sesión
reutilizando el dataset del conftest. Complejidad: dominada por las consultas que
llaman a BFS/Dijkstra/Held-Karp sobre el grafo real.
"""

import pytest

from app import crear_app
from src.servicio import ServicioRed


@pytest.fixture(scope="session")
def cliente(dataset_limpio):
    app = crear_app(ServicioRed(dataset_limpio))
    app.config["TESTING"] = True
    return app.test_client()


@pytest.fixture
def cliente_pequeno():
    """App sobre un grafo de juguete: A <-> B -> C, D aislado de todos."""
    from src.data_loader import Aeropuerto, DatasetLimpio, Ruta

    def aero(i, lat, lon):
        return Aeropuerto(i, 0, "", f"Aeropuerto {i}", "Ciudad", "País", lat, lon, 0, "America/Lima")
    aeropuertos = {i: aero(i, n, n) for n, i in enumerate(["AAA", "BBB", "CCC", "DDD", "EEE"])}
    rutas = {(u, v): Ruta(u, v, 100.0, 1, 0) for u, v in
             [("AAA", "BBB"), ("BBB", "AAA"), ("BBB", "CCC"), ("DDD", "EEE")]}
    app = crear_app(ServicioRed(DatasetLimpio(aeropuertos, rutas, {})))
    return app.test_client()


# ---------------------------- interfaz y resumen ------------------------------------
def test_pagina_principal_sin_cifras_escritas(cliente):
    r = cliente.get("/")
    html = r.get_data(as_text=True)
    assert r.status_code == 200
    for cifra in ("3,090", "31,090", "3 133", "3133", "35 049", "35049"):
        assert cifra not in html


def test_resumen_cifras_del_informe(cliente):
    r = cliente.get("/api/resumen").get_json()
    assert (r["nodos"], r["aristas"], r["aristas_sin_inversa"]) == (3133, 35049, 733)
    assert r["densidad_pct"] == 0.36
    assert r["conexiones_no_dirigidas"] == 17891
    assert r["scc_gigante"] == 3063 and r["num_scc"] == 51
    assert r["grupos_ufds"] == 7
    assert [h["iata"] for h in r["top_hubs"]] == ["FRA", "CDG", "AMS"]
    assert r["topes"]["held_karp"] == 16


def test_ruta_inexistente_devuelve_json(cliente):
    r = cliente.get("/api/no-existe")
    assert r.status_code == 404 and "error" in r.get_json()


# ---------------------------- aeropuertos ------------------------------------------
def test_buscar_aeropuertos(cliente):
    r = cliente.get("/api/aeropuertos?q=lima").get_json()
    assert r[0]["iata"] == "LIM"
    r = cliente.get("/api/aeropuertos?q=bogota").get_json()     # sin tilde
    assert any(a["iata"] == "BOG" for a in r)
    r = cliente.get("/api/aeropuertos?pais=Peru&limite=200").get_json()
    assert r and all(a["pais"] == "Peru" for a in r)
    assert "Peru" in cliente.get("/api/paises").get_json()


def test_buscar_sin_parametros_y_limite_invalido(cliente):
    assert cliente.get("/api/aeropuertos").status_code == 400
    assert cliente.get("/api/aeropuertos?q=lima&limite=abc").status_code == 400
    assert cliente.get("/api/aeropuertos?q=lima&limite=0").status_code == 400


def test_datos_de_un_aeropuerto(cliente):
    r = cliente.get("/api/aeropuertos/lim")
    d = r.get_json()
    assert r.status_code == 200 and d["iata"] == "LIM" and d["destinos_directos"] == 57
    assert cliente.get("/api/aeropuertos/ZZZ").status_code == 404


# ---------------------------- rutas -----------------------------------------------
def test_ruta_bfs_y_dijkstra(cliente):
    r = cliente.get("/api/ruta?origen=LIM&destino=NRT").get_json()
    bfs, dij = r["menos_escalas"], r["menor_distancia"]
    assert bfs["escalas"] <= dij["escalas"]
    assert dij["km"] <= bfs["km"]
    assert bfs["camino"][0] == "LIM" and bfs["camino"][-1] == "NRT"
    assert len(dij["aeropuertos"]) == len(dij["camino"])
    assert "lat" in dij["aeropuertos"][0]


def test_ruta_errores(cliente, cliente_pequeno):
    assert cliente.get("/api/ruta?origen=LIM").status_code == 400
    assert cliente.get("/api/ruta?origen=LIM&destino=ZZZ").status_code == 404
    r = cliente_pequeno.get("/api/ruta?origen=AAA&destino=DDD")
    assert r.status_code == 422 and "No existe" in r.get_json()["error"]


def test_ruta_origen_igual_destino(cliente):
    r = cliente.get("/api/ruta?origen=LIM&destino=LIM").get_json()
    assert r["menos_escalas"]["camino"] == ["LIM"] and r["menos_escalas"]["km"] == 0


# ---------------------------- itinerario ------------------------------------------
SUDAMERICA = ["LIM", "CUZ", "BOG", "SCL", "GRU", "EZE", "UIO", "AQP"]


def test_itinerario_cerrado(cliente):
    r = cliente.post("/api/itinerario", json={"aeropuertos": SUDAMERICA})
    d = r.get_json()
    assert r.status_code == 200
    assert d["algoritmo"] == "held_karp" and d["exacto"] and not d["aproximado"]
    assert d["orden"][0] == "LIM" and sorted(d["orden"]) == sorted(SUDAMERICA)
    assert d["costo_km"] <= d["costo_orden_ingresado_km"]
    assert d["mejora_pct"] > 0
    assert len(d["tramos"]) == len(SUDAMERICA)            # ciclo: n tramos
    assert len(d["tramos_ingresado"]) == len(SUDAMERICA)
    assert d["escalas_totales"] == sum(t["escalas"] for t in d["tramos"])


def test_itinerario_abierto_con_destino(cliente):
    r = cliente.post("/api/itinerario", json={"aeropuertos": ["LIM", "CUZ", "BOG"],
                                              "modo": "abierto", "destino": "SCL"}).get_json()
    assert r["orden"][0] == "LIM" and r["orden"][-1] == "SCL"
    assert len(r["tramos"]) == 3


def test_itinerario_heuristica_marcada_aproximada(cliente):
    r = cliente.post("/api/itinerario", json={"aeropuertos": SUDAMERICA,
                                              "algoritmo": "heuristica"}).get_json()
    assert r["aproximado"] and "aproximado" in r["mensaje"]


def test_itinerario_tope_superado(cliente):
    r = cliente.post("/api/itinerario", json={"aeropuertos": SUDAMERICA + ["MAD", "MIA"],
                                              "algoritmo": "fuerza_bruta"})
    assert r.status_code == 400 and r.get_json()["tope_superado"]
    assert "heurística" in r.get_json()["error"]


def test_itinerario_inviable(cliente_pequeno):
    r = cliente_pequeno.post("/api/itinerario", json={"aeropuertos": ["AAA", "CCC"]})
    d = r.get_json()
    assert r.status_code == 422
    assert {"desde": "CCC", "hasta": "AAA", "motivo": "no hay ruta en este sentido"} in d["problemas"]


@pytest.mark.parametrize("cuerpo", [
    None,
    {"aeropuertos": ["LIM"]},
    {"aeropuertos": "LIM,CUZ"},
    {"aeropuertos": ["LIM", "LIM"]},
    {"aeropuertos": ["LIM", "CUZ"], "modo": "otro"},
    {"aeropuertos": ["LIM", "CUZ"], "algoritmo": "magia"},
    {"aeropuertos": ["LIM", "CUZ"], "modo": "cerrado", "destino": "CUZ"},
    {"aeropuertos": ["LIM", "CUZ"], "modo": "abierto", "destino": "LIM"},
])
def test_itinerario_entradas_invalidas(cliente, cuerpo):
    r = cliente.post("/api/itinerario", json=cuerpo) if cuerpo else \
        cliente.post("/api/itinerario", data="no es json")
    assert r.status_code == 400 and "error" in r.get_json()


def test_itinerario_iata_inexistente(cliente):
    r = cliente.post("/api/itinerario", json={"aeropuertos": ["LIM", "ZZZ"]})
    assert r.status_code == 404


# ---------------------------- red ---------------------------------------------------
def test_hubs(cliente):
    r = cliente.get("/api/hubs?k=3").get_json()
    assert [(h["iata"], h["salida"]) for h in r] == [("FRA", 226), ("CDG", 224), ("AMS", 222)]
    assert cliente.get("/api/hubs?k=0").status_code == 400


def test_scc(cliente):
    r = cliente.get("/api/scc").get_json()
    assert r["num_componentes"] == 51 and r["gigante"] == 3063
    m = cliente.get("/api/scc/0").get_json()
    assert m["tamano"] == 3063 and len(m["aeropuertos"]) == 3063
    assert cliente.get("/api/scc/999").status_code == 404


def test_mst(cliente):
    r = cliente.get("/api/mst?region=sudamerica").get_json()
    assert r["num_nodos"] == 306 and r["num_aristas"] == 306 - r["num_componentes"]
    assert len(r["aristas"]) == r["num_aristas"]
    assert cliente.get("/api/mst?region=marte").status_code == 400


# ---------------------------- robustez y benchmark ----------------------------------
def test_robustez_tabla(cliente):
    r = cliente.get("/api/robustez").get_json()
    assert r["filas"][0]["estrategia"] == "ninguno"
    assert {f["estrategia"] for f in r["filas"]} == {"ninguno", "hubs", "azar"}
    assert len(r["promedio_azar"]) == 5


def test_robustez_consulta(cliente):
    r = cliente.get("/api/robustez/escalas?origen=MAD&destino=CUZ&hub=LIM").get_json()
    assert r["adicionales"] == 1 and r["aeropuertos_despues"][0]["iata"] == "MAD"
    assert cliente.get("/api/robustez/escalas?origen=MAD&destino=CUZ").status_code == 400
    assert cliente.get("/api/robustez/escalas?origen=MAD&destino=CUZ&hub=MAD").status_code == 400
    assert cliente.get("/api/robustez/escalas?origen=MAD&destino=CUZ&hub=ZZZ").status_code == 404


def test_benchmark_responde(cliente):
    r = cliente.get("/api/benchmark")
    d = r.get_json()
    assert r.status_code == 200 and "disponible" in d
    if not d["disponible"]:
        assert "benchmarks.correr" in d["mensaje"]


def test_archivos_benchmark_solo_png_csv(cliente):
    assert cliente.get("/benchmarks/../app.py").status_code == 404
    assert cliente.get("/benchmarks/algo.txt").status_code == 404


# ---------------------------- DP multicriterio y divide y vencerás -------------------
def test_pareto(cliente):
    r = cliente.get("/api/ruta/pareto?origen=LIM&destino=CPT&max_escalas=6").get_json()
    assert [(p["escalas"], p["km"]) for p in r["frente"]] == [(1, 20207.0), (2, 12184.9)]
    assert r["incluye_menor_distancia"] and r["menor_distancia_global_km"] == 12184.9
    assert r["frente"][0]["aeropuertos"][0]["iata"] == "LIM"


def test_pareto_errores(cliente, cliente_pequeno):
    assert cliente.get("/api/ruta/pareto?origen=LIM").status_code == 400
    assert cliente.get("/api/ruta/pareto?origen=LIM&destino=CPT&max_escalas=99").status_code == 400
    assert cliente.get("/api/ruta/pareto?origen=LIM&destino=ZZZ").status_code == 404
    r = cliente.get("/api/ruta/pareto?origen=LIM&destino=CPT&max_escalas=0")   # K insuficiente
    assert r.status_code == 422 and r.get_json()["escalas_minimas"] == 1
    assert cliente_pequeno.get("/api/ruta/pareto?origen=AAA&destino=DDD").status_code == 422


def test_ruta_regiones(cliente):
    r = cliente.get("/api/ruta/regiones?origen=LIM&destino=NRT").get_json()
    assert r["km"] == 15474.4 and r["camino"] == ["LIM", "LAX", "NRT"]
    assert r["regiones"] == ["America", "Asia"]
    assert r["trabajo"]["regiones"]["nodos"] > 0 and r["trabajo"]["dijkstra_completo"]["nodos"] > 0
    assert len(r["resumen_regiones"]["regiones"]) == 6


def test_ruta_regiones_errores(cliente, cliente_pequeno):
    assert cliente.get("/api/ruta/regiones?destino=NRT").status_code == 400
    assert cliente.get("/api/ruta/regiones?origen=LIM&destino=ZZZ").status_code == 404
    assert cliente_pequeno.get("/api/ruta/regiones?origen=AAA&destino=DDD").status_code == 422
