"""python3 -m app.exportar [carpeta] : genera los JSON del mapa desde la BD y los guarda en la carpeta (por defecto /tmp/mapa).

Sirve para revisar los datos sin pasar por el servidor. El servidor no los recoge: para eso, POST /api/recalcular.
"""
import os, sys

from . import generar
from ..util import conectar, log

carpeta = sys.argv[1] if len(sys.argv) > 1 else "/tmp/mapa"
os.makedirs(carpeta, exist_ok=True)
conn = conectar()
try:
    for nombre, datos in generar(conn).items():
        with open(os.path.join(carpeta, nombre), "wb") as fh:
            fh.write(datos)
    log(f"ficheros del mapa guardados en {carpeta}")
finally:
    conn.close()
