"""MAPA: genera desde la base de datos los JSON que pintan las tres pestañas de la web.

  inversion.py    pestaña Inversión:   actuaciones.geojson, heat.json, resumen.json
  trafico.py      pestaña Tráfico:     trafico_resumen.json (y el formato de la red y el mapa de calor de tráfico)
  incidencias.py  pestaña Incidencias: incidencias.geojson, incidencias_resumen.json
  indice.py       pestaña Índice:      indice_tramos.geojson, indice_carreteras.geojson, indice_resumen.json (INIE)
  prediccion.py   pestaña Predicción:  prediccion_tramos.geojson, prediccion_heat.json, prediccion_resumen.json
  redes.py        pasada por el GPKG (forma de los tramos):  red_base.geojson, trafico_red.geojson, trafico_heat.json

La BD no guarda geometrías: cada tramo de 1 km (tramos_definitiva) dice en tramos_definitiva_ign de qué trozos
del GPKG está hecho, y su forma se lee del GPKG por ese fid.
"""
import json

import psycopg2.extras
from osgeo import ogr

from ..config import GPKG
from . import incidencias, indice, inversion, prediccion, redes, trafico


def generar(conn):
    """Devuelve {nombre de fichero: bytes JSON} con todos los datos del mapa."""
    out = {}
    ds = ogr.Open(GPKG)  # hay que mantener viva la referencia al fichero mientras se usa la capa
    tramo_lyr = ds.GetLayerByName("rt_tramo_vial")
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("SET TIME ZONE 'Europe/Madrid'")  # fechas de la DGT en hora peninsular
        geo = redes.leer_geometrias(tramo_lyr)
        out.update(inversion.generar_inversion(cur, geo))
        out.update(incidencias.generar_incidencias(cur))
        out.update(indice.generar_indice(cur, geo))
        out.update(prediccion.generar_prediccion(cur, geo))
        tramos = redes.leer_tramos(cur)
        out.update(trafico.resumen_trafico(cur))
    conn.rollback()  # solo lectura

    out.update(redes.generar_redes(geo, tramos))
    return {k: json.dumps(v, ensure_ascii=False, separators=(",", ":")).encode("utf-8") for k, v in out.items()}
