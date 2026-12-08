"""Mapa del índice de necesidad de intervención (INIE): indice_tramos.geojson, indice_carreteras.geojson e indice_resumen.json.

El índice lo calcula la BD (vista v_tramo_inie). Aquí solo se le pone la forma, leída del GPKG (redes.leer_geometrias):
  - por tramo de 1 km: el INIE del tramo y sus componentes;
  - por carretera: la media del INIE de sus tramos, ponderada por longitud (solo los tramos que tienen índice).
"""
import json

from ..util import fnum, log

PRIORIDADES = [("Muy alta", 80), ("Alta", 60), ("Media", 40), ("Baja", 20), ("Muy baja", 0)]   # igual que en v_tramo_inie


def prioridad(v):
    return None if v is None else next(n for n, umbral in PRIORIDADES if v >= umbral)


def r4(coords):
    return [[[round(x, 4), round(y, 4)] for x, y in c] for c in coords]


def generar_indice(cur, geo):
    cur.execute("""
        SELECT i.*, m.nombre AS municipio
        FROM v_tramo_inie i
        LEFT JOIN v_tramo_municipio tm USING (tramo_id) LEFT JOIN municipios m ON m.municipio_id = tm.municipio_id
        ORDER BY i.carretera, i.n_tramo""")
    filas = cur.fetchall()
    cur.execute("SELECT tramo_id, fid_gpkg, principal FROM tramos_definitiva_ign ORDER BY tramo_id, fid_gpkg")
    fids, principales = {}, {}
    for r in cur.fetchall():
        fids.setdefault(r["tramo_id"], []).append(r["fid_gpkg"])
        if r["principal"]:
            principales.setdefault(r["tramo_id"], []).append(r["fid_gpkg"])

    # ---- por tramo
    tramos, carreteras = [], {}
    for r in filas:
        coords = [c for f in fids.get(r["tramo_id"], []) if f in geo for c in geo[f]["simpl"]]
        if not coords:
            continue
        inie = fnum(r["inie"])
        props = {"id": r["tramo_id"], "carretera": r["carretera"], "n": r["n_tramo"], "municipio": r["municipio"] or "",
                 "km": round(float(r["longitud_km"]), 3), "inie": inie, "prioridad": r["prioridad"],
                 "s_a": fnum(r["s_accidentalidad"]), "s_t": fnum(r["s_trafico"]), "s_i": fnum(r["s_inversion"]),
                 "mortales": r["accidentes_mortales"], "graves": r["accidentes_graves"], "leves": r["accidentes_leves"],
                 "tasa": fnum(r["tasa_accidentalidad"]), "imd": r["trafico_imd"], "inversion": fnum(r["inversion_eur"]),
                 "calidad": r["calidad_dato"]}
        tramos.append({"type": "Feature", "properties": props, "geometry": {"type": "MultiLineString", "coordinates": r4(coords)}})
        c = carreteras.setdefault(r["carretera"], {"coords": [], "km": 0.0, "km_ind": 0.0, "suma": 0.0, "max": None,
                                                    "n": 0, "n_ind": 0, "munis": {}})
        c["coords"].extend(c2 for f in principales.get(r["tramo_id"], []) if f in geo for c2 in geo[f]["simpl"])
        c["km"] += props["km"]
        c["n"] += 1
        if r["municipio"]:
            c["munis"][r["municipio"]] = c["munis"].get(r["municipio"], 0) + 1
        if inie is not None:
            c["km_ind"] += props["km"]
            c["n_ind"] += 1
            c["suma"] += inie * props["km"]
            c["max"] = inie if c["max"] is None else max(c["max"], inie)

    # ---- por carretera: media ponderada por longitud de los tramos con índice
    carr = []
    for codigo, c in carreteras.items():
        media = round(c["suma"] / c["km_ind"], 2) if c["km_ind"] else None
        carr.append({"type": "Feature", "geometry": {"type": "MultiLineString", "coordinates": r4(c["coords"])}, "properties": {
            "carretera": codigo, "inie": media, "prioridad": prioridad(media), "inie_max": c["max"],
            "n_tramos": c["n"], "n_con_indice": c["n_ind"], "km": round(c["km"], 1), "km_con_indice": round(c["km_ind"], 1),
            "municipios": ", ".join(sorted(c["munis"], key=lambda m: -c["munis"][m])[:4])
                          + (f" y {len(c['munis']) - 4} más" if len(c["munis"]) > 4 else "")}})
    carr.sort(key=lambda f: -1 if f["properties"]["inie"] is None else f["properties"]["inie"])   # las prioritarias, encima
    tramos.sort(key=lambda f: -1 if f["properties"]["inie"] is None else f["properties"]["inie"])

    # ---- resumen del panel lateral
    con = [r for r in filas if r["inie"] is not None]
    por_prio = {n: {"prioridad": n, "desde": u, "tramos": 0, "km": 0.0} for n, u in PRIORIDADES}
    for r in con:
        por_prio[r["prioridad"]]["tramos"] += 1
        por_prio[r["prioridad"]]["km"] += float(r["longitud_km"])
    calidad = {}
    for r in filas:
        calidad[r["calidad_dato"]] = calidad.get(r["calidad_dato"], 0) + 1
    ref = filas[0] if filas else {}
    top_tramos = sorted(con, key=lambda r: -r["inie"])[:25]
    top_carr = sorted((f["properties"] for f in carr if f["properties"]["inie"] is not None and f["properties"]["n_con_indice"] >= 3),
                      key=lambda p: -p["inie"])[:25]
    resumen = {
        "tramos": len(filas), "con_indice": len(con), "completos": calidad.get("completo", 0),
        "inie_medio": round(sum(float(r["inie"]) for r in con) / len(con), 1) if con else None,
        "inie_max": max((float(r["inie"]) for r in con), default=None),
        "alta_o_mas": sum(1 for r in con if r["inie"] >= 60),
        "p95": {"tasa": fnum(ref.get("p95_tasa")), "imd": fnum(ref.get("p95_imd")), "inversion": fnum(ref.get("p95_inversion"))},
        "por_prioridad": [dict(v, km=round(v["km"], 1)) for v in por_prio.values()],
        "calidad": [{"motivo": k, "tramos": v} for k, v in sorted(calidad.items(), key=lambda kv: -kv[1])],
        "ranking_tramos": [{"nombre": f"{r['carretera']} · tramo {r['n_tramo']}", "id": r["tramo_id"], "inie": float(r["inie"]),
                            "municipio": r["municipio"] or ""} for r in top_tramos],
        "ranking_carreteras": [{"nombre": p["carretera"], "inie": p["inie"], "n_con_indice": p["n_con_indice"],
                                "n_tramos": p["n_tramos"]} for p in top_carr],
    }
    log(f"índice: {len(tramos)} tramos ({len(con)} con INIE) | {len(carr)} carreteras "
        f"({sum(f['properties']['inie'] is not None for f in carr)} con INIE)")
    return {
        "indice_tramos.geojson": {"type": "FeatureCollection", "features": tramos},
        "indice_carreteras.geojson": {"type": "FeatureCollection", "features": carr},
        "indice_resumen.json": json.loads(json.dumps(resumen, default=float)),
    }
