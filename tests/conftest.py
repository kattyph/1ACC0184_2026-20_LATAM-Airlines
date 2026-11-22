"""
conftest.py - Configuración compartida de pytest.

- Agrega la raíz del proyecto al sys.path para que los tests puedan hacer
  "from src.data_loader import ..." sin instalar el paquete.
- Define fixtures de sesión con el dataset limpio y el grafo real, para que se
  construyan UNA sola vez en toda la corrida (O(V + E)) y no en cada prueba.
"""

import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from src.data_loader import obtener_dataset  # noqa: E402  (después de ajustar sys.path)
from src.graph import construir_grafo          # noqa: E402


@pytest.fixture(scope="session")
def dataset_limpio():
    """DatasetLimpio leído de data/clean/ (o generado si no existe)."""
    return obtener_dataset()


@pytest.fixture(scope="session")
def grafo_real(dataset_limpio):
    """Grafo completo: 3 133 nodos y 35 049 aristas."""
    return construir_grafo(dataset_limpio)
