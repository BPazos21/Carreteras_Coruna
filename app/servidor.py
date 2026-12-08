"""Servidor HTTP del contenedor app. El trabajo está repartido en el paquete app/:

  config.py   rutas de entrada, conexión y constantes
  util.py     utilidades comunes (registro, conexión, geometría, textos, municipios)
  etl/                   1. CARGA: CSV + GPKG -> tablas de PostgreSQL     (python3 -m app.etl)
  analitica/prediccion/  2. PREDICCIÓN: modelo de ML de inversión por tramo -> prediccion_inversion
                                                                        (python3 -m app.analitica.prediccion [entrenar|predecir])
  exportar/              3. MAPA: tablas de PostgreSQL -> JSON de la web  (python3 -m app.exportar [carpeta])
  tests/                 pruebas (python3 -m unittest discover -v -s app/tests -t .)
  servidor.py 4. SERVIDOR: sirve esos JSON en el puerto 8000 (nginx los reenvía a /data/...)

Se arranca con `python3 -m app` (ver __main__.py). Al arrancar: carga la BD si está vacía (o si RECARGAR=1), predice la
inversión de cada tramo (entrena el modelo solo si no hay uno guardado), genera el mapa y se queda sirviéndolo.

Endpoints:
  GET  /data/{resumen,heat}.json, /data/{actuaciones,red_base}.geojson                mapa de inversión
  GET  /data/{trafico_resumen,trafico_heat}.json, /data/trafico_red.geojson         mapa de tráfico
  GET  /data/incidencias_resumen.json, /data/incidencias.geojson                     mapa de incidencias
  GET  /data/indice_*.json / .geojson                                               índice INIE
  GET  /data/prediccion_*.json / .geojson                                           predicción de inversión
  GET  /api/estado        filas de cada tabla
  POST /api/recalcular    vuelve a generar los JSON desde la base de datos (tras editarla en DBeaver)
  POST /api/recargar      borra las tablas, las vuelve a cargar desde los CSV/GPKG, predice con el modelo guardado y regenera
  POST /api/reentrenar    vuelve a entrenar el modelo de predicción con los datos actuales, predice y regenera
"""
import json, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .analitica import prediccion
from .config import RECARGAR, TABLAS
from .etl import cargar
from .exportar import generar
from .util import conectar, log


class Estado:
    lock = threading.Lock()   # una sola carga o regeneración a la vez
    ficheros = {}             # {nombre: bytes JSON} que se sirven en /data/


class Handler(BaseHTTPRequestHandler):
    def _json(self, code, body):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path.startswith("/data/") and path[6:] in Estado.ficheros:
            return self._json(200, Estado.ficheros[path[6:]])
        if path == "/api/estado":
            conn = conectar()
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT " + ", ".join(f"(SELECT count(*) FROM {t})" for t in TABLAS))
                    return self._json(200, dict(zip(TABLAS, cur.fetchone())))
            finally:
                conn.close()
        self._json(404, {"error": "no encontrado"})

    def do_POST(self):
        path = self.path.split("?")[0]
        if path not in ("/api/recalcular", "/api/recargar", "/api/reentrenar"):
            return self._json(404, {"error": "no encontrado"})
        with Estado.lock:
            conn = conectar()
            try:
                if path == "/api/recargar":
                    cargar(conn, forzar=True)
                if path in ("/api/recargar", "/api/reentrenar"):
                    predecir(conn, reentrenar=path == "/api/reentrenar")
                Estado.ficheros = generar(conn)
            finally:
                conn.close()
        self._json(200, {"ok": True, "ficheros": sorted(Estado.ficheros)})

    def log_message(self, fmt, *args):
        log("http", fmt % args)


def predecir(conn, reentrenar=False):
    """Predicción de inversión. Si falla, el resto del mapa sigue funcionando (la pestaña Predicción avisa)."""
    try:
        prediccion.actualizar(conn, reentrenar=reentrenar)
    except Exception as e:   # noqa: BLE001 - un fallo del modelo no debe tumbar el servidor
        conn.rollback()
        log(f"predicción de inversión NO disponible: {type(e).__name__}: {e}")


def main():
    conn = conectar()
    try:
        cargar(conn, forzar=RECARGAR)
        predecir(conn)
        Estado.ficheros = generar(conn)
    finally:
        conn.close()
    log("sirviendo en :8000")
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()

