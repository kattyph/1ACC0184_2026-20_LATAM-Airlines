"""
geo.py - Distancia geográfica entre aeropuertos (fórmula de Haversine).

Qué hace
--------
Calcula la distancia de círculo máximo (la más corta sobre la superficie de una
esfera) entre dos puntos dados por latitud y longitud en grados decimales.
Es el peso w(u, v) de cada arista del grafo, tal como se define en la sección 2.3
del informe.

Fórmula (R = radio medio de la Tierra = 6371 km, φ = latitud, λ = longitud):

    a = sin²(Δφ / 2) + cos(φ1) · cos(φ2) · sin²(Δλ / 2)
    d = 2 · R · asin(√a)

Está en su propio módulo para que la usen tanto la limpieza de datos como el grafo.

Complejidad
-----------
Tiempo O(1) y espacio O(1) por llamada: son unas pocas operaciones trigonométricas
que no dependen del tamaño del dataset.
"""

from math import asin, cos, radians, sin, sqrt

# Radio medio de la Tierra en kilómetros. Es el valor que usa el informe (R = 6371),
# por eso se deja como constante con nombre y no como un número suelto en la fórmula.
RADIO_TIERRA_KM = 6371.0


def haversine(lat1, lon1, lat2, lon2):
    """
    Devuelve la distancia en km entre (lat1, lon1) y (lat2, lon2).

    Las coordenadas llegan en grados decimales. Latitud negativa = sur y longitud
    negativa = oeste; la fórmula las acepta sin tratamiento especial.
    """
    # Las funciones trigonométricas de Python trabajan en radianes, así que primero
    # se convierten los cuatro valores de grados a radianes.
    phi1, lam1, phi2, lam2 = map(radians, (lat1, lon1, lat2, lon2))

    # Término "a" de Haversine: combina la diferencia de latitudes y la diferencia
    # de longitudes. El factor cos(phi1)·cos(phi2) corrige que los meridianos se
    # juntan hacia los polos (un grado de longitud mide menos lejos del ecuador).
    a = sin((phi2 - phi1) / 2) ** 2 + cos(phi1) * cos(phi2) * sin((lam2 - lam1) / 2) ** 2

    # Por errores de redondeo en coma flotante "a" puede salir 1.0000000000000002
    # en puntos antipodales, y asin(sqrt(a)) fallaría. Se acota a 1 por seguridad.
    a = min(1.0, a)

    # Ángulo central entre los dos puntos multiplicado por el radio = longitud del arco.
    return 2 * RADIO_TIERRA_KM * asin(sqrt(a))
