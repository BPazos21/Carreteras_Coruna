"""Paquete del contenedor app:

  etl/                   CSV + GPKG -> tablas de PostgreSQL
  analitica/prediccion/  modelo de Machine Learning de inversión por tramo -> prediccion_inversion
  exportar/              tablas de PostgreSQL -> JSON de las cinco pestañas de la web
  tests/                 pruebas
  servidor.py  servidor HTTP (/data/ y /api/)

Las importaciones entre módulos son relativas (from .config import ..., from ..util import ...), así que se
resuelven igual en el contenedor que en el editor, abras la carpeta que abras.
"""
