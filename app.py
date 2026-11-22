"""
app.py - Aplicativo web (Flask): API JSON + interfaz con pestañas.

Qué hace
--------
- Al iniciar crea UN ServicioRed (src/servicio.py), que carga el dataset limpio y
  construye el grafo una sola vez. Ninguna petición vuelve a leer la base de datos.
- Expone endpoints JSON bajo /api/ y sirve la interfaz (templates/index.html).
- Convierte los errores de la capa de servicio en respuestas {"error": "..."} con el
  código HTTP que corresponde:
      400 parámetro faltante o inválido, tope de tamaño superado
      404 aeropuerto o recurso inexistente
      422 consulta válida pero sin solución (ruta inalcanzable, itinerario inviable)
      500 error inesperado (se registra con logging, sin detalles internos al cliente)

Endpoints
---------
GET  /api/resumen                         cifras de la red calculadas desde los datos
GET  /api/paises                          lista de países
GET  /api/aeropuertos?pais=..&q=..&limite=..   búsqueda
GET  /api/aeropuertos/<IATA>              datos de un aeropuerto
GET  /api/ruta?origen=..&destino=..       BFS (menos escalas) y Dijkstra (menor distancia)
GET  /api/ruta/pareto?origen=..&destino=..&max_escalas=..   frente de Pareto (DP multicriterio)
GET  /api/ruta/regiones?origen=..&destino=..                ruta por divide y vencerás
POST /api/itinerario                      itinerario multicidad (JSON en el cuerpo)
GET  /api/hubs?k=..                       ranking por destinos directos
GET  /api/scc                             resumen de componentes fuertemente conexas
GET  /api/scc/<indice>                    miembros de una componente
GET  /api/mst?region=mundo|sudamerica     bosque de expansión mínima para dibujar
GET  /api/robustez                        tabla del análisis de robustez
GET  /api/robustez/escalas?origen=..&destino=..&hub=..   consulta puntual
GET  /api/benchmark                       resultados de benchmarks/ (si existen)

Ejecución:  python app.py      (APP_DEBUG=1 para modo depuración; por defecto apagado)
"""

import logging
import os

from flask import Flask, jsonify, render_template, request, send_from_directory

from src.multicriterio import MAX_ESCALAS_DEFECTO, MAX_ESCALAS_TOPE
from src.servicio import DIR_BENCHMARKS, ErrorEntrada, Inviable, NoEncontrado, ServicioRed
from src.tsp import TamanoExcedido

log = logging.getLogger(__name__)


def _entero(nombre, defecto, minimo, maximo):
    """Lee un parámetro entero de la URL y valida su rango; si no viene usa el defecto."""
    valor = request.args.get(nombre)
    if valor is None or valor == "":
        return defecto
    try:
        numero = int(valor)
    except ValueError:
        raise ErrorEntrada(f"'{nombre}' debe ser un número entero") from None
    if not minimo <= numero <= maximo:
        raise ErrorEntrada(f"'{nombre}' debe estar entre {minimo} y {maximo}")
    return numero


def crear_app(servicio=None):
    """
    Fábrica de la aplicación. Recibe un servicio ya creado (las pruebas lo reutilizan
    para no reconstruir el grafo) o crea uno nuevo.
    """
    app = Flask(__name__)
    app.json.sort_keys = False          # respeta el orden de las claves al responder
    app.json.ensure_ascii = False       # tildes legibles en el JSON
    servicio = servicio if servicio is not None else ServicioRed()

    # ------------------------------------------------------------------------------
    # Manejo de errores: cada tipo de error se traduce a su código HTTP
    # ------------------------------------------------------------------------------
    @app.errorhandler(ErrorEntrada)
    def _error_entrada(e):
        return jsonify({"error": str(e)}), 400

    @app.errorhandler(TamanoExcedido)
    def _error_tope(e):
        return jsonify({"error": str(e), "tope_superado": True}), 400

    @app.errorhandler(NoEncontrado)
    def _error_no_encontrado(e):
        return jsonify({"error": str(e)}), 404

    @app.errorhandler(Inviable)
    def _error_inviable(e):
        return jsonify({"error": str(e), **e.detalle}), 422

    @app.errorhandler(404)
    def _ruta_inexistente(_e):
        return jsonify({"error": f"Ruta no encontrada: {request.path}"}), 404

    @app.errorhandler(Exception)
    def _error_inesperado(e):
        # Errores HTTP de Flask (405, etc.) conservan su código.
        codigo = getattr(e, "code", None)
        if isinstance(codigo, int) and codigo < 500:
            return jsonify({"error": str(e)}), codigo
        log.exception("Error inesperado en %s", request.path)
        return jsonify({"error": "Error interno del servidor"}), 500

    # ------------------------------------------------------------------------------
    # Interfaz
    # ------------------------------------------------------------------------------
    @app.get("/")
    def inicio():
        return render_template("index.html")

    @app.get("/benchmarks/<path:nombre>")
    def archivo_benchmark(nombre):
        # Solo se sirven imágenes y CSV de la carpeta benchmarks/ (nada más del disco).
        if not nombre.lower().endswith((".png", ".csv")):
            raise NoEncontrado("Archivo no disponible")
        return send_from_directory(DIR_BENCHMARKS, nombre)

    # ------------------------------------------------------------------------------
    # API: aeropuertos y resumen
    # ------------------------------------------------------------------------------
    @app.get("/api/resumen")
    def api_resumen():
        return jsonify(servicio.resumen())

    @app.get("/api/paises")
    def api_paises():
        return jsonify(servicio.paises())

    @app.get("/api/aeropuertos")
    def api_aeropuertos():
        limite = _entero("limite", 50, 1, 500)
        return jsonify(servicio.buscar(request.args.get("pais"), request.args.get("q"), limite))

    @app.get("/api/aeropuertos/<iata>")
    def api_aeropuerto(iata):
        return jsonify(servicio.info(servicio.validar_iata(iata)))

    # ------------------------------------------------------------------------------
    # API: rutas e itinerario
    # ------------------------------------------------------------------------------
    @app.get("/api/ruta")
    def api_ruta():
        return jsonify(servicio.rutas(request.args.get("origen"), request.args.get("destino")))

    @app.get("/api/ruta/pareto")
    def api_ruta_pareto():
        max_escalas = _entero("max_escalas", MAX_ESCALAS_DEFECTO, 0, MAX_ESCALAS_TOPE)
        return jsonify(servicio.frente_pareto(request.args.get("origen"),
                                              request.args.get("destino"), max_escalas))

    @app.get("/api/ruta/regiones")
    def api_ruta_regiones():
        return jsonify(servicio.ruta_regiones(request.args.get("origen"),
                                              request.args.get("destino")))

    @app.post("/api/itinerario")
    def api_itinerario():
        datos = request.get_json(silent=True)
        if not isinstance(datos, dict):
            raise ErrorEntrada("El cuerpo debe ser un JSON con la lista 'aeropuertos'")
        return jsonify(servicio.itinerario(
            datos.get("aeropuertos"),
            modo=datos.get("modo", "cerrado"),
            destino=datos.get("destino") or None,
            algoritmo=datos.get("algoritmo", "auto"),
        ))

    # ------------------------------------------------------------------------------
    # API: estructura de la red
    # ------------------------------------------------------------------------------
    @app.get("/api/hubs")
    def api_hubs():
        return jsonify(servicio.hubs(_entero("k", 10, 1, 100)))

    @app.get("/api/scc")
    def api_scc():
        return jsonify(servicio.scc_resumen())

    @app.get("/api/scc/<int:indice>")
    def api_scc_miembros(indice):
        return jsonify(servicio.scc_miembros(indice))

    @app.get("/api/mst")
    def api_mst():
        return jsonify(servicio.mst(request.args.get("region", "mundo")))

    # ------------------------------------------------------------------------------
    # API: robustez y benchmark
    # ------------------------------------------------------------------------------
    @app.get("/api/robustez")
    def api_robustez():
        return jsonify(servicio.robustez())

    @app.get("/api/robustez/escalas")
    def api_robustez_escalas():
        a = request.args
        return jsonify(servicio.escalas_sin_hub(a.get("origen"), a.get("destino"), a.get("hub")))

    @app.get("/api/benchmark")
    def api_benchmark():
        return jsonify(servicio.benchmark())

    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    depurar = os.environ.get("APP_DEBUG") == "1"
    crear_app().run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)), debug=depurar)
