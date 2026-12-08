"""Pasada única por todos los tramos del GPKG (unos 30 s), compartida por los mapas:

  - leer_geometrias    forma simplificada, puntos cada 200 m y longitud de cada trozo del GPKG (fid)
  - red_base.geojson   red de fondo del mapa de inversión (Estado / Xunta / Deputación)
  - trafico_*          red por nivel de tráfico y celdas del mapa de calor (exportar/trafico.py)
"""
from ..config import FILTRO_CODIGO, TITULARES_RED_BASE
from . import trafico
from ..util import line_len, log, parts, sample


def leer_geometrias(tramo_lyr):
    """{fid: {"simpl": [polilíneas simplificadas], "pts": [(lon, lat) cada 200 m], "m": metros}}."""
    tramo_lyr.SetAttributeFilter(FILTRO_CODIGO)
    geo = {}
    for f in tramo_lyr:
        g = f.GetGeometryRef()
        if g is None:
            continue
        cs = parts(g)
        geo[f.GetFID()] = {
            "simpl": [[[round(x, 5), round(y, 5)] for x, y in c] for c in parts(g.SimplifyPreserveTopology(0.0002))],
            "pts": [p for c in cs for p in sample(c, 200.0)],
            "m": sum(line_len(c) for c in cs)}
    tramo_lyr.SetAttributeFilter(None)
    log(f"geometrías del GPKG: {len(geo)} trozos")
    return geo


def leer_tramos(cur):
    """Datos de la BD de cada trozo del GPKG: los de su tramo de 1 km principal (carretera y su titular, tráfico).

    {fid del GPKG: fila}."""
    cur.execute("SELECT ti.fid_gpkg, c.codigo, c.titular, t.calzada, t.sentido, t.imd, t.nivel, t.metodo, "
                "t.aforo_id, a.fuente, a.anio, a.pct_pesados "
                "FROM tramos_definitiva_ign ti JOIN tramos_definitiva t USING (tramo_id) JOIN carreteras c USING (carretera_id) "
                "LEFT JOIN aforos a ON a.aforo_id = t.aforo_id WHERE ti.principal")
    return {r["fid_gpkg"]: r for r in cur.fetchall()}


def generar_redes(geo, tramos):
    red, red_traf, celdas = {}, {}, {}
    for fid, gi in geo.items():
        t = tramos.get(fid)
        if t is None:
            continue
        simpl = [[[round(x, 4), round(y, 4)] for x, y in c] for c in gi["simpl"]]
        if t["titular"] in TITULARES_RED_BASE:
            red.setdefault((t["codigo"], t["titular"]), []).extend(simpl)
        trafico.acumular(t, gi, simpl, red_traf, celdas)

    log(f"red_base: {len(red)} carreteras")
    out = {"red_base.geojson": {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"nombre": k[0], "titular": k[1]}, "geometry": {"type": "MultiLineString", "coordinates": v}}
        for k, v in red.items()]}}
    out.update(trafico.formatear(red_traf, celdas))
    return out
