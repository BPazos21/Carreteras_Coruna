"""Mapa de tráfico: trafico_red.geojson, trafico_heat.json y trafico_resumen.json.

La forma de los tramos se lee en la pasada por el GPKG de exportar/redes.py, que llama a `acumular` por cada tramo.
"""
import json

from ..config import CELDA
from ..util import fnum, log


def acumular(t, gi, simpl, red_traf, celdas):
    """Añade un trozo del GPKG a la red por nivel de tráfico y a las celdas del mapa de calor.

    t: datos de su tramo de 1 km (BD), gi: su geometría (redes.leer_geometrias), simpl: sus coordenadas simplificadas.
    """
    if t["imd"] is None:
        return
    red_traf.setdefault((t["codigo"], t["aforo_id"], t["metodo"], t["imd"]), {"t": t, "c": []})["c"].extend(simpl)
    # mapa de calor: vehículos·km del tramo repartidos en puntos cada 200 m y sumados en celdas de ~200 m.
    # En autovías cada calzada es un tramo con la IMD de los dos sentidos: se cuenta la mitad en cada una.
    imd = t["imd"] * (0.5 if t["calzada"] == "Duplicada o superior" and t["sentido"] == "Único" else 1)
    pts = gi["pts"]
    w = imd * gi["m"] / 1000 / max(len(pts), 1)
    for lon, lat in pts:
        k = (round(lat / CELDA), round(lon / CELDA))
        celdas[k] = celdas.get(k, 0) + w


def formatear(red_traf, celdas):
    feats = []
    for (codigo, _, metodo, imd), v in sorted(red_traf.items(), key=lambda kv: kv[0][3]):  # las más concurridas encima
        t = v["t"]
        feats.append({"type": "Feature", "geometry": {"type": "MultiLineString", "coordinates": v["c"]}, "properties": {
            "carretera": codigo, "imd": imd, "nivel": t["nivel"], "metodo": metodo,
            "fuente": f"{t['fuente']} {t['anio']}" if t["fuente"] else "",
            "pct_pesados": fnum(t["pct_pesados"])}})
    log(f"tráfico: {len(feats)} trozos de red | heat: {len(celdas)} celdas")
    return {
        "trafico_red.geojson": {"type": "FeatureCollection", "features": feats},
        "trafico_heat.json": [[round(la * CELDA, 4), round(lo * CELDA, 4), round(w)] for (la, lo), w in celdas.items()],
    }


def resumen_trafico(cur):
    """Cifras del panel lateral del mapa de tráfico, calculadas en la BD."""
    cur.execute("""
        SELECT round(sum(t.longitud_m) / 1000) AS km,
               round(sum(t.longitud_m) FILTER (WHERE t.metodo <> 'sin aforo') / 1000) AS km_aforo,
               count(DISTINCT t.carretera_id) AS carreteras,
               count(DISTINCT t.carretera_id) FILTER (WHERE t.metodo <> 'sin aforo') AS carreteras_aforo,
               max(t.imd) AS imd_max
        FROM tramos_definitiva t""")
    r = dict(cur.fetchone())
    cur.execute("SELECT fuente, anio, count(*) AS n FROM aforos GROUP BY 1, 2 ORDER BY 1")
    r["aforos"] = [dict(x) for x in cur.fetchall()]
    cur.execute("""
        SELECT c.titular, round(sum(t.longitud_m) / 1000) AS km,
               round(sum(t.longitud_m) FILTER (WHERE t.metodo <> 'sin aforo') / 1000) AS km_aforo
        FROM tramos_definitiva t JOIN carreteras c USING (carretera_id)
        WHERE c.titular IS NOT NULL GROUP BY 1 ORDER BY 2 DESC""")
    r["por_titular"] = [dict(x) for x in cur.fetchall()]
    cur.execute("""
        SELECT t.nivel, round(sum(t.longitud_m) / 1000) AS km, bool_and(t.metodo = 'sin aforo') AS solo_sin_aforo
        FROM tramos_definitiva t GROUP BY 1 ORDER BY 1""")
    r["por_nivel"] = [dict(x) for x in cur.fetchall()]
    cur.execute("""
        SELECT codigo AS nombre, imd_media, imd_max
        FROM v_trafico_por_carretera WHERE pct_km_con_aforo > 0 ORDER BY imd_media DESC LIMIT 25""")
    r["ranking"] = [dict(x) for x in cur.fetchall()]
    return {"trafico_resumen.json": json.loads(json.dumps(r, default=float))}  # Decimal -> número
