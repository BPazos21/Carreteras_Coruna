"""Mapa de inversión: actuaciones.geojson, heat.json y resumen.json.

Cada inversión solo se relaciona con sus tramos de 1 km (inversion_tramo), con el importe repartido a partes iguales.
Su carretera y su municipio salen del tramo. La forma de los tramos se lee del GPKG (redes.leer_geometrias).
"""
from ..config import TIPOS_FUENTE_OFICIAL
from ..util import fnum, log


def generar_inversion(cur, geo):
    cur.execute("SELECT * FROM inversiones ORDER BY inversion_id")
    acts = cur.fetchall()
    # cada tramo: carretera, municipio (a través de carretera_municipio) y longitud
    cur.execute("SELECT t.tramo_id, c.codigo, m.nombre AS municipio, m.lat, m.lon, t.longitud_m "
                "FROM tramos_definitiva t JOIN carreteras c USING (carretera_id) "
                "LEFT JOIN v_tramo_municipio tm USING (tramo_id) LEFT JOIN municipios m ON m.municipio_id = tm.municipio_id")
    tramo = {r["tramo_id"]: r for r in cur.fetchall()}
    # trozos del GPKG de cada tramo: todos para dibujarlo; los principales para el mapa de calor (sin contar dos veces)
    cur.execute("SELECT tramo_id, fid_gpkg, principal FROM tramos_definitiva_ign ORDER BY tramo_id, fid_gpkg")
    fids, fids_calor = {}, {}
    for r in cur.fetchall():
        fids.setdefault(r["tramo_id"], []).append(r["fid_gpkg"])
        if r["principal"]:
            fids_calor.setdefault(r["tramo_id"], []).append(r["fid_gpkg"])
    puntos = lambda t: [p for f in (fids_calor.get(t) or fids.get(t, [])) for p in geo.get(f, {"pts": []})["pts"]]
    # tramos de cada inversión con su parte del importe
    cur.execute("SELECT inversion_id, tramo_id, importe_eur FROM inversion_tramo ORDER BY inversion_id, tramo_id")
    tramos_de = {}
    for r in cur.fetchall():
        tramos_de.setdefault(r["inversion_id"], []).append((r["tramo_id"], fnum(r["importe_eur"])))

    features, heat, rank_road, rank_conc, sin_geo = [], {}, {}, {}, []
    for a in acts:
        importe = fnum(a["importe_eur"])
        a["origen"] = "oficial" if a["tipo_fuente"] in TIPOS_FUENTE_OFICIAL else "ampliado"
        ts = tramos_de.get(a["inversion_id"], [])
        # carreteras y municipios de sus tramos (los de más tramos primero)
        cuenta_c, cuenta_m = {}, {}
        for t, _ in ts:
            cuenta_c[tramo[t]["codigo"]] = cuenta_c.get(tramo[t]["codigo"], 0) + 1
            if tramo[t]["municipio"]:
                cuenta_m[tramo[t]["municipio"]] = cuenta_m.get(tramo[t]["municipio"], 0) + 1
        carrs = sorted(cuenta_c, key=lambda c: (-cuenta_c[c], c))
        munis = sorted(cuenta_m, key=lambda m: (-cuenta_m[m], m))
        props = {"origen": a["origen"], "fuente": a["fuente"] or "", "tipo_fuente": a["tipo_fuente"] or "",
                 "fecha": a["fecha"].isoformat() if a["fecha"] else str(a["ejercicio"]),
                 "municipios": ", ".join(munis), "concellos": munis,
                 "importe": importe, "url": a["url"] or "",
                 "id": a["inversion_id"], "reparto": a["reparto"], "n_tramos": len(ts)}

        if not ts:
            props["carretera"] = a["tipo_fuente"] or "—"
            props["ubicacion"] = "sin ubicación"
            sin_geo.append(props)
            continue

        km = sum(float(tramo[t]["longitud_m"]) for t, _ in ts) / 1000
        props["longitud_km"] = round(km, 2)
        props["eur_km"] = round(importe / km, 0) if importe and km else None
        if a["reparto"] in ("pk", "carretera"):
            # sobre el trazado de sus tramos
            props["carretera"] = ", ".join(carrs)
            props["tramo_pk"] = "parte de la carretera" if a["reparto"] == "pk" else "carretera completa"
            props["ubicacion"] = "trazado IGN"
            vistos, coords = set(), []
            for t, _ in ts:
                for f in fids.get(t, []):
                    if f not in vistos and f in geo:
                        vistos.add(f)
                        coords.extend(geo[f]["simpl"])
            geom = {"type": "MultiLineString", "coordinates": coords}
        else:
            # repartida entre los tramos de sus municipios: el punto se pone en el centro de cada municipio
            props["carretera"] = a["tipo_fuente"] or "—"
            props["ubicacion"] = f"repartida entre {len(ts)} tramos de 1 km de " +                 (munis[0] if len(munis) == 1 else f"{len(munis)} concellos")
            centros = {}
            for t, _ in ts:
                if tramo[t]["municipio"]:
                    centros[tramo[t]["municipio"]] = [float(tramo[t]["lon"]), float(tramo[t]["lat"])]
            cs = [centros[m] for m in munis]
            geom = {"type": "Point", "coordinates": cs[0]} if len(cs) == 1 else {"type": "MultiPoint", "coordinates": cs}
        features.append({"type": "Feature", "properties": props, "geometry": geom})

        # mapa de calor y rankings: la parte de cada tramo, a lo largo del tramo, en su carretera y su municipio
        for t, parte in ts:
            if not parte:
                continue
            rank_road[tramo[t]["codigo"]] = rank_road.get(tramo[t]["codigo"], 0) + parte
            if tramo[t]["municipio"]:
                rank_conc[tramo[t]["municipio"]] = rank_conc.get(tramo[t]["municipio"], 0) + parte
            pts = puntos(t)
            for lon, lat in pts:   # mismo punto en varias inversiones: se suman los euros
                k = (round(lat, 5), round(lon, 5))
                heat[k] = heat.get(k, 0) + parte / len(pts)

    top = lambda d: sorted(({"nombre": k, "importe": round(v, 2)} for k, v in d.items()), key=lambda r: -r["importe"])
    localizado = sum(f["properties"]["importe"] or 0 for f in features)
    log(f"actuaciones: {len(features)} | heat: {len(heat)} puntos | {len(rank_road)} carreteras | "
        f"{len(rank_conc)} concellos | sin ubicación: {len(sin_geo)} | total localizado: {localizado / 1e6:.1f} M€")
    return {
        "actuaciones.geojson": {"type": "FeatureCollection", "features": features},
        "heat.json": [[la, lo, round(w, 2)] for (la, lo), w in heat.items()],
        "resumen.json": {"ranking_carreteras": top(rank_road), "ranking_concellos": top(rank_conc), "sin_ubicacion": sin_geo,
                         "total": round(localizado, 2), "n_actuaciones": len(acts), "n_localizadas": len(features),
                         "n_oficiales": sum(a["origen"] == "oficial" for a in acts),
                         "n_ampliadas": sum(a["origen"] == "ampliado" for a in acts)},
    }

