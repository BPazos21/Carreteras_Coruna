"""Mapa de incidencias: incidencias.geojson (un punto por incidencia) e incidencias_resumen.json.

Incidencias = accidentes con víctimas de la DGT (situados por PK) + obras activas de la DGT (punto medio de la obra).
"""
import json

from ..util import fnum, log


def gravedad(fallecidos, heridos_graves):
    return "Mortal" if fallecidos else "Grave" if heridos_graves else "Leve"


def generar_incidencias(cur):
    feats = []

    # ---- accidentes situados en el mapa (los más graves al final, para que se dibujen encima)
    cur.execute("""
        SELECT a.accidente_id, a.id_dgt, a.anio, a.mes, a.dia_semana, a.hora, c.codigo AS carretera, a.km, m.nombre AS municipio,
               a.tipo_accidente, a.fallecidos, a.heridos_graves, a.heridos_leves, a.vehiculos, a.lat, a.lon
        FROM accidentes a
        JOIN tramos_definitiva t USING (tramo_id) JOIN carreteras c USING (carretera_id)   -- carretera y municipio: los del tramo
        LEFT JOIN v_tramo_municipio tm USING (tramo_id) LEFT JOIN municipios m ON m.municipio_id = tm.municipio_id
        WHERE a.lat IS NOT NULL
        ORDER BY (a.fallecidos > 0), (a.heridos_graves > 0), a.anio, a.mes, a.accidente_id""")
    for r in cur.fetchall():
        p = {k: r[k] for k in ("id_dgt", "anio", "mes", "dia_semana", "hora", "carretera", "municipio",
                               "tipo_accidente", "fallecidos", "heridos_graves", "heridos_leves", "vehiculos")}
        p.update(tipo="Accidente", gravedad=gravedad(r["fallecidos"], r["heridos_graves"]), km=fnum(r["km"]),
                 id=f"A{r['accidente_id']}")
        feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [float(r["lon"]), float(r["lat"])]},
                      "properties": p})
    n_acc = len(feats)

    # ---- obras activas: punto medio entre el inicio y el final que da la DGT
    # carretera y municipios: los de sus tramos (obra_tramo), ordenados por PK en el sentido de la obra
    cur.execute("""
        SELECT o.obra_id, min(c.codigo) AS carretera, o.pk_desde, o.pk_hasta,
               (array_agg(m.nombre ORDER BY t.pk_estimado * sign(coalesce(o.pk_hasta - o.pk_desde, 0) + 0.5)))[1] AS municipio_desde,
               (array_agg(m.nombre ORDER BY t.pk_estimado * sign(coalesce(o.pk_hasta - o.pk_desde, 0) + 0.5) DESC))[1] AS municipio_hasta,
               to_char(o.inicio, 'YYYY-MM-DD HH24:MI') AS inicio, to_char(o.fin, 'YYYY-MM-DD HH24:MI') AS fin,
               (o.lat_desde + o.lat_hasta) / 2 AS lat, (o.lon_desde + o.lon_hasta) / 2 AS lon
        FROM obras_activas o
        LEFT JOIN obra_tramo ot USING (obra_id)
        LEFT JOIN tramos_definitiva t ON t.tramo_id = ot.tramo_id
        LEFT JOIN carreteras c ON c.carretera_id = t.carretera_id
        LEFT JOIN v_tramo_municipio tm ON tm.tramo_id = t.tramo_id
        LEFT JOIN municipios m ON m.municipio_id = tm.municipio_id
        WHERE o.lat_desde IS NOT NULL AND o.lat_hasta IS NOT NULL
        GROUP BY o.obra_id ORDER BY o.obra_id""")
    for r in cur.fetchall():
        p = {k: r[k] for k in ("carretera", "municipio_desde", "municipio_hasta", "inicio", "fin")}
        p.update(tipo="Obras", pk_desde=fnum(r["pk_desde"]), pk_hasta=fnum(r["pk_hasta"]), id=f"O{r['obra_id']}")
        feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(float(r["lon"]), 6), round(float(r["lat"]), 6)]},
                      "properties": p})
    log(f"incidencias: {n_acc} accidentes situados + {len(feats) - n_acc} obras activas")
    return {"incidencias.geojson": {"type": "FeatureCollection", "features": feats},
            "incidencias_resumen.json": resumen_incidencias(cur)}


def resumen_incidencias(cur):
    """Cifras del panel lateral, calculadas en la BD."""
    cur.execute("""
        SELECT count(*) AS accidentes, count(*) FILTER (WHERE lat IS NOT NULL) AS situados,
               sum(fallecidos) AS fallecidos, sum(heridos_graves) AS heridos_graves, sum(heridos_leves) AS heridos_leves,
               min(make_date(anio, mes, 1)) AS desde, max(make_date(anio, mes, 1)) AS hasta,
               (SELECT count(*) FROM obras_activas) AS obras
        FROM accidentes""")
    r = dict(cur.fetchone())
    r["desde"], r["hasta"] = r["desde"].strftime("%m/%Y"), r["hasta"].strftime("%m/%Y")
    cur.execute("""
        SELECT anio, count(*) AS accidentes, count(*) FILTER (WHERE lat IS NOT NULL) AS situados,
               sum(fallecidos) AS fallecidos, sum(heridos_graves) AS heridos_graves
        FROM accidentes GROUP BY 1 ORDER BY 1""")
    r["por_anio"] = [dict(x) for x in cur.fetchall()]
    cur.execute("SELECT tipo_accidente AS tipo, count(*) AS n FROM accidentes WHERE lat IS NOT NULL "
                "GROUP BY 1 ORDER BY 2 DESC LIMIT 8")
    r["por_tipo"] = [dict(x) for x in cur.fetchall()]
    # el ranking de carreteras lo calcula la web con los puntos del mapa, para poder filtrarlo por año
    cur.execute("""
        SELECT CASE WHEN via_dgt IS NULL OR via_dgt !~ '^[A-Z]+-[0-9]' THEN 'sin carretera (calles, vías no inventariadas)'
                    WHEN km IS NULL THEN 'sin punto kilométrico'
                    ELSE 'carretera sin hitos kilométricos en el IGN' END AS motivo, count(*) AS n
        FROM accidentes WHERE lat IS NULL GROUP BY 1 ORDER BY 2 DESC""")
    r["sin_situar"] = [dict(x) for x in cur.fetchall()]
    return json.loads(json.dumps(r, default=float))  # Decimal -> número
