"""Utilidades comunes a la carga y al mapa: registro, conexión a la BD, geometría, textos y municipios."""
import csv, functools, heapq, math, re, sys, time

import psycopg2
from osgeo import ogr  # GDAL: instalado en la imagen del contenedor (ghcr.io/osgeo/gdal)

from .config import CENTROIDES, DSN, ESQUEMA

ogr.UseExceptions()


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def conectar():
    """Conexión a PostgreSQL (con search_path = ESQUEMA); espera hasta 2 minutos a que la base de datos acepte conexiones."""
    if not DSN:
        sys.exit("falta la variable de entorno DATABASE_URL (la define docker-compose.yml)")
    for _ in range(60):
        try:
            return psycopg2.connect(DSN, options=f'-c search_path="{ESQUEMA}"')   # las tablas están en ESQUEMA
        except psycopg2.OperationalError as e:
            log("esperando a la base de datos...", str(e).strip().splitlines()[0])
            time.sleep(2)
    sys.exit("no se pudo conectar a la base de datos")


# ---------------------------------------------------------------- geometría
def hav(a, b):
    """Distancia en metros entre (lon,lat) a y b."""
    R = 6371000.0
    la1, la2 = math.radians(a[1]), math.radians(b[1])
    dla, dlo = la2 - la1, math.radians(b[0] - a[0])
    h = math.sin(dla / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin(dlo / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))


def line_len(c):
    return sum(hav(c[i], c[i + 1]) for i in range(len(c) - 1))


def sample(c, step=80.0):
    """Puntos cada `step` metros a lo largo de la polilínea."""
    pts, acc = [c[0]], 0.0
    for i in range(len(c) - 1):
        a, b = c[i], c[i + 1]
        d = hav(a, b)
        while acc + d >= step and d > 0:
            t = (step - acc) / d
            a = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            pts.append(a)
            d = hav(a, b)
            acc = 0.0
        acc += d
    return pts


def parts(geom):
    """Lista de polilíneas [(lon, lat), ...] de una geometría OGR (sin Z)."""
    g = geom.Clone()
    g.FlattenTo2D()
    if g.GetGeometryType() == ogr.wkbLineString:
        return [[(p[0], p[1]) for p in g.GetPoints()]]
    return [[(p[0], p[1]) for p in g.GetGeometryRef(i).GetPoints()] for i in range(g.GetGeometryCount())]


def pk_en(punto, hitos):
    """PK estimado de un punto (lon, lat): interpolación entre los dos hitos kilométricos más cercanos."""
    if not hitos:
        return None
    (pa, ca), (pb, cb) = heapq.nsmallest(2, hitos, key=lambda p: hav(p[1], punto)) if len(hitos) > 1 else (hitos[0], hitos[0])
    da, db = hav(ca, punto), hav(cb, punto)
    return pa + (pb - pa) * da / (da + db) if da + db > 0 else pa


# ---------------------------------------------------------------- textos y números
ROAD_RE = re.compile(r"\b(DP|AC|AG|AP|CP|FE|N|A)[- ]?(\d{1,4}[A-Z]?)\b")


def num(s):
    """Número desde texto ('1.234,56 €' o '1234.56'); None si está vacío o no es un número."""
    s = (s or "").strip().replace("€", "").replace(" ", "")
    if not s:
        return None
    if "," in s:  # formato español 1.234,56
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def fnum(v):
    """Decimal de la BD -> float (None se queda como None)."""
    return float(v) if v is not None else None


def road_codes(text):
    """Códigos de carretera que aparecen en un texto, sin repetir y en orden: 'DP 7402 e AC-552' -> ['DP-7402', 'AC-552']."""
    out = []
    for m in ROAD_RE.findall(text or ""):
        c = "%s-%s" % m
        if c not in out:
            out.append(c)
    return out


def codigos_de(carretera_txt, objeto):
    # el campo carretera (revisado a mano) manda; el texto del objeto solo se usa si está vacío (PLACSP)
    return road_codes(carretera_txt) if carretera_txt else road_codes(objeto)


# ---------------------------------------------------------------- municipios
@functools.cache
def municipios():
    """Los 93 concellos de concellos_centroides.csv (se lee la primera vez que se pide)."""
    with open(CENTROIDES, encoding="utf-8-sig") as fh:
        return [{"id": int(r["ine"]), "nombre": r["concello"], "lat": float(r["lat"]), "lon": float(r["lon"])}
                for r in csv.DictReader(fh, delimiter=";")]


@functools.cache
def _patrones_concellos():
    # nombres más largos primero, para que "Santa Comba" no se lea como otro concello
    return [(m["nombre"], re.compile(r"(?<![\w-])" + re.escape(m["nombre"]) + r"(?![\w-])", re.I))
            for m in sorted(municipios(), key=lambda m: len(m["nombre"]), reverse=True)]


def concellos_en(texto):
    """Concellos que se nombran en un texto ('Cedeira, Cerdido, Valdoviño' -> los tres)."""
    t, found = texto or "", []
    for n, rx in _patrones_concellos():
        if rx.search(t):
            found.append(n)
            t = rx.sub(" ", t)
    return found
