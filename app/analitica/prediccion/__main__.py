"""python3 -m app.analitica.prediccion [entrenar|predecir]

  entrenar   vuelve a entrenar el modelo con los datos actuales de la BD, lo guarda y predice todos los tramos
  predecir   predice todos los tramos con el modelo guardado (lo entrena si no hay ninguno)

Después, POST /api/recalcular para que el mapa muestre las nuevas predicciones.
"""
import sys

from . import actualizar
from ...util import conectar

accion = sys.argv[1] if len(sys.argv) > 1 else "predecir"
if accion not in ("entrenar", "predecir"):
    sys.exit(__doc__)
conn = conectar()
try:
    actualizar(conn, reentrenar=accion == "entrenar")
finally:
    conn.close()
