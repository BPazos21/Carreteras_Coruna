"""python3 -m app.etl : vacía las tablas y las vuelve a cargar desde los CSV/GPKG.

El servidor sigue sirviendo el mapa anterior hasta que se regenere (POST /api/recalcular).
"""
from . import cargar
from ..util import conectar

conn = conectar()
try:
    cargar(conn, forzar=True)
finally:
    conn.close()
