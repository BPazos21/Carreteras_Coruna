"""Mapa de la predicción de inversión: prediccion_tramos.geojson, prediccion_heat.json y prediccion_resumen.json.

Compara, en cada tramo, la inversión que estima el modelo (app/prediccion) con la registrada en su carretera:
  diferencia = estimada - histórica   > 0: falta inversión (rojo)   < 0: sobra inversión (azul)
El mapa de calor reparte |diferencia| a lo largo de cada tramo, en dos capas: falta (rojo) y sobra (azul).
"""
import json

from ..analitica import prediccion
from ..util import fnum, log

# intervalos de la diferencia (€ por tramo) para colorear los tramos
CORTES_DIFERENCIA = [-20000, -5000, -500, 500, 5000, 20000]


def generar_prediccion(cur, geo):
    paquete = prediccion.cargar_modelo()
    cur.execute("SELECT count(*) AS n FROM prediccion_inversion")
    if paquete is None or not cur.fetchone()["n"]:
        log("predicción: no hay modelo o predicciones (ver el registro de app)")
        vacio = {"type": "FeatureCollection", "features": []}
        return {"prediccion_tramos.geojson": vacio, "prediccion_heat.json": {"falta": [], "sobra": []},
                "prediccion_resumen.json": {"disponible": False}}

    cur.execute("""
        WITH tot AS (SELECT tramo_id, sum(importe_eur) AS total, bool_or(importe_eur IS NULL) AS incompleta
                     FROM inversion_tramo GROUP BY tramo_id)
        SELECT p.*, v.carretera, v.n_tramo, v.longitud_km, v.accidentes_mortales, v.accidentes_graves, v.accidentes_leves,
               v.accidentalidad_ponderada, v.tasa_accidentalidad, v.trafico_imd, m.nombre AS municipio,
               CASE WHEN tot.incompleta THEN NULL ELSE coalesce(tot.total, 0) END AS inversion_total
        FROM prediccion_inversion p
        JOIN v_tramo_inie v USING (tramo_id)
        LEFT JOIN v_tramo_municipio tm USING (tramo_id) LEFT JOIN municipios m ON m.municipio_id = tm.municipio_id
        LEFT JOIN tot USING (tramo_id)""")
    filas = cur.fetchall()
    cur.execute("SELECT tramo_id, fid_gpkg, principal FROM tramos_definitiva_ign")
    fids, calor = {}, {}
    for r in cur.fetchall():
        fids.setdefault(r["tramo_id"], []).append(r["fid_gpkg"])
        if r["principal"]:
            calor.setdefault(r["tramo_id"], []).append(r["fid_gpkg"])

    feats, falta, sobra = [], {}, {}
    for r in filas:
        t = r["tramo_id"]
        coords = [c for f in fids.get(t, []) if f in geo for c in geo[f]["simpl"]]
        if not coords:
            continue
        dif = fnum(r["diferencia_eur"])
        p = {"id": t, "carretera": r["carretera"], "n": r["n_tramo"], "municipio": r["municipio"] or "",
             "km": round(float(r["longitud_km"]), 3),
             "mortales": r["accidentes_mortales"], "graves": r["accidentes_graves"], "leves": r["accidentes_leves"],
             "imd": r["trafico_imd"], "ponderada": r["accidentalidad_ponderada"], "tasa": fnum(r["tasa_accidentalidad"]),
             "historica": fnum(r["inversion_historica_eur"]), "total": fnum(r["inversion_total"]),
             "estimada": fnum(r["inversion_estimada_eur"]), "estimada_km": fnum(r["inversion_estimada_eur_km"]),
             "inf": fnum(r["intervalo_inf_eur"]), "sup": fnum(r["intervalo_sup_eur"]), "diferencia": dif,
             "fiabilidad": r["fiabilidad"]}
        feats.append({"type": "Feature", "properties": p,
                      "geometry": {"type": "MultiLineString", "coordinates": [[[round(x, 4), round(y, 4)] for x, y in c] for c in coords]}})
        if dif:   # mapa de calor: |diferencia| repartida a lo largo del tramo
            pts = [q for f in (calor.get(t) or fids.get(t, [])) for q in geo.get(f, {"pts": []})["pts"]]
            destino = falta if dif > 0 else sobra
            for lon, lat in pts:
                k = (round(lat, 4), round(lon, 4))
                destino[k] = destino.get(k, 0) + abs(dif) / len(pts)
    feats.sort(key=lambda f: abs(f["properties"]["diferencia"] or 0))   # las mayores diferencias, encima

    # ---- resumen del panel
    cur.execute("""SELECT nombre, variables, seleccionado, n_entrenamiento, n_prueba, cv_rmse_eur, r2, mae_eur, rmse_eur, mape_pct
                   FROM modelos_inversion WHERE entrenamiento = %s ORDER BY seleccionado DESC, cv_rmse_eur""",
                (paquete["entrenado"],))
    candidatos = [dict(r) for r in cur.fetchall()]
    ps = [f["properties"] for f in feats]
    comparables = [q for q in ps if q["diferencia"] is not None]
    est = sorted(q["estimada_km"] for q in ps)
    cuantiles = [est[int(len(est) * k / 5)] for k in range(1, 5)] if est else []
    top = lambda lista, clave, n=25: [{"id": q["id"], "nombre": f"{q['carretera']} · tramo {q['n']}", "municipio": q["municipio"],
                                       "valor": q[clave]} for q in lista[:n]]
    sel = next((c for c in candidatos if c["seleccionado"]), {})
    resumen = {
        "disponible": True, "modelo": paquete["nombre"], "entrenado": paquete["entrenado"], "variables": paquete["variables"],
        "ecuacion": paquete["ecuacion"], "efectos": paquete["efectos"], "avisos": paquete["avisos"],
        "intervalo_residuos": paquete["intervalo_residuos"],
        "n_total": paquete["n_total"], "n_con_inversion": paquete["n_con_inversion"],
        "carreteras_entrenamiento": paquete["carreteras_entrenamiento"], "carreteras_prueba": paquete["carreteras_prueba"],
        "candidatos": candidatos, "r2": sel.get("r2"), "mae": sel.get("mae_eur"), "rmse": sel.get("rmse_eur"),
        "tramos": len(ps), "comparables": len(comparables),
        "falta": sum(1 for q in comparables if q["diferencia"] > 0), "sobra": sum(1 for q in comparables if q["diferencia"] < 0),
        "estimada_total": sum(q["estimada"] for q in ps), "historica_total": sum(q["historica"] for q in comparables),
        "cortes_diferencia": CORTES_DIFERENCIA, "cuantiles_estimada": cuantiles,
        "ranking_falta": top(sorted(comparables, key=lambda q: -q["diferencia"]), "diferencia"),
        "ranking_sobra": top(sorted(comparables, key=lambda q: q["diferencia"]), "diferencia"),
        "ranking_estimada": top(sorted(ps, key=lambda q: -q["estimada_km"]), "estimada_km"),
    }
    log(f"predicción: {len(feats)} tramos | falta en {resumen['falta']}, sobra en {resumen['sobra']} | "
        f"heat: {len(falta)} + {len(sobra)} puntos")
    return {
        "prediccion_tramos.geojson": {"type": "FeatureCollection", "features": feats},
        "prediccion_heat.json": {"falta": [[la, lo, round(w, 2)] for (la, lo), w in falta.items()],
                                 "sobra": [[la, lo, round(w, 2)] for (la, lo), w in sobra.items()]},
        "prediccion_resumen.json": json.loads(json.dumps(resumen, default=float)),
    }
