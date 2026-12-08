"""Carga de la red: municipios, carreteras, tramos_definitiva (+ tramos_definitiva_ign) y carretera_municipio
(desde concellos_centroides.csv y red_viaria.gpkg).

tramos_definitiva es la tabla de la que cuelga todo lo demás: cada carretera cortada en tramos de 1 km.
El municipio de cada tramo se saca del portal (dirección postal) del IGN más cercano, cuyo id_vial empieza por el
código INE del municipio, y se guarda como rachas de tramos de cada carretera en carretera_municipio.
"""
import psycopg2.extras
from osgeo import ogr

from ..config import FILTRO_CODIGO, GPKG
from ..util import line_len, log, municipios, parts, pk_en


def mayoritario(d):
    """Clave con más metros de un dict {valor: metros}."""
    return max(d.items(), key=lambda kv: kv[1])[0] if d else None


KM_DM = 10000   # 1 km en decímetros: se corta en enteros para que no salgan trozos de 0,0000001 m


def cortar_km(filas):
    """Corta cada carretera en tramos de 1 km (el último, con lo que sobre).

    filas: tramos del IGN [fid, codigo, calzada, sentido, longitud_m, pk].
    Los tramos del IGN de cada carretera se ponen en fila por PK (los que no tienen, al final, por fid), se acumula
    su longitud y se corta cada 1.000 m. Cada km toma los atributos del tramo del IGN que más metros le aporta;
    su PK es la media de los PK de sus trozos, ponderada por metros.
    Devuelve {codigo: [km, ...]} con km = {"n", "longitud_m", "pk", "attrs", "trozos": {fid: dm}}.
    """
    por_carretera = {}
    for f in filas:
        por_carretera.setdefault(f[1], []).append(f)
    out = {}
    for codigo, fs in por_carretera.items():
        fs.sort(key=lambda f: (f[5] is None, f[5] or 0, f[0]))
        kms, acc = {}, 0
        for f in fs:
            largo = round(f[4] * 10)
            desde, hasta = acc, acc + largo
            acc = hasta
            for k in range(desde // KM_DM, -(-hasta // KM_DM)):
                dm = min(hasta, (k + 1) * KM_DM) - max(desde, k * KM_DM)
                if dm > 0:
                    kms.setdefault(k, []).append((f, dm))
        lista = []
        for k in sorted(kms):
            trozos = kms[k]
            total = sum(dm for _, dm in trozos)
            con_pk = [(f[5], dm) for f, dm in trozos if f[5] is not None]
            pk = sum(p * dm for p, dm in con_pk) / sum(dm for _, dm in con_pk) if con_pk else None
            principal = min(trozos, key=lambda t: (-t[1], t[0][0]))[0]
            lista.append({"n": k + 1, "longitud_m": total / 10, "pk": round(pk, 3) if pk is not None else None,
                          "attrs": tuple(principal[2:4]),   # calzada, sentido
                          "trozos": {f[0]: dm for f, dm in trozos}})
        out[codigo] = lista
    return out


def cargar_municipios(cur):
    """Rellena municipios. Devuelve {nombre: municipio_id}."""
    ms = municipios()
    psycopg2.extras.execute_values(cur, "INSERT INTO municipios (municipio_id, nombre, lat, lon) VALUES %s",
                                   [(m["id"], m["nombre"], m["lat"], m["lon"]) for m in ms])
    log(f"municipios: {len(ms)}")
    return {m["nombre"]: m["id"] for m in ms}


class Red:
    """Lo que necesitan los demás pasos de la carga para colgar sus datos de los tramos de 1 km."""

    def __init__(self):
        self.ids = {}            # {codigo: carretera_id}
        self.tramos_ign = {}     # {codigo: [{"id": fid, "coords": [...]}, ...]} de las carreteras pedidas (wanted)
        self.pkpts = {}          # hitos kilométricos {codigo: [(pk, (lon, lat)), ...]}
        self.todos = {}          # {fid: [tramo_id, ...]}  tramos de 1 km que contienen cada trozo del GPKG
        self.principal = {}      # {fid: tramo_id}         el km donde ese trozo tiene más metros
        self.por_carretera = {}  # {codigo: [(tramo_id, pk_estimado o None), ...]} en orden de n_tramo
        self.por_municipio = {}  # {municipio_id: [tramo_id, ...]}

    def tramos_entre(self, codigo, pk_a, pk_b, margen=0.5):
        """Tramos de una carretera cuyo PK cae entre pk_a y pk_b (± margen). Si ninguno, el de PK más cercano."""
        con_pk = [(t, pk) for t, pk in self.por_carretera.get(codigo, []) if pk is not None]
        if not con_pk or pk_a is None:
            return []
        lo, hi = sorted((pk_a, pk_b if pk_b is not None else pk_a))
        dentro = [t for t, pk in con_pk if lo - margen <= pk <= hi + margen]
        return dentro or [min(con_pk, key=lambda x: min(abs(x[1] - lo), abs(x[1] - hi)))[0]]

    def tramo_en(self, codigo, pk):
        """Tramo de una carretera con el PK más cercano a pk (None si la carretera no tiene PK)."""
        con_pk = [(t, p) for t, p in self.por_carretera.get(codigo, []) if p is not None]
        return min(con_pk, key=lambda x: abs(x[1] - pk))[0] if con_pk and pk is not None else None


CELDA_PORTAL = 0.005   # grados (~500 m) de la rejilla para buscar el portal más cercano


def leer_portales(ds, validos):
    """Rejilla {(i, j): [(lon, lat, ine), ...]} con los portales del IGN de los municipios válidos."""
    lyr = ds.GetLayerByName("rt_portalpk_p")
    lyr.SetAttributeFilter("tipoporpkd = 'Portal'")
    rejilla = {}
    for f in lyr:
        try:
            ine = int(str(f.GetField("id_vial"))[:5])
        except (TypeError, ValueError):
            continue
        if ine in validos:
            g = f.GetGeometryRef()
            x, y = g.GetX(), g.GetY()
            rejilla.setdefault((int(x // CELDA_PORTAL), int(y // CELDA_PORTAL)), []).append((x, y, ine))
    lyr.SetAttributeFilter(None)
    return rejilla


def municipio_cercano(rejilla, punto, max_anillos=40):
    """Municipio (INE) del portal más cercano al punto (lon, lat)."""
    x, y = punto
    i, j = int(x // CELDA_PORTAL), int(y // CELDA_PORTAL)
    mejor, dmin = None, None
    for r in range(max_anillos + 1):
        for di in range(-r, r + 1):
            for dj in range(-r, r + 1):
                if max(abs(di), abs(dj)) != r:
                    continue
                for px, py, ine in rejilla.get((i + di, j + dj), ()):
                    d = ((px - x) * 0.73) ** 2 + (py - y) ** 2   # 0.73 ~ cos(43º): grados de lon a escala de lat
                    if dmin is None or d < dmin:
                        mejor, dmin = ine, d
        if mejor is not None and r >= 1:   # un anillo más para no quedarse con uno de la celda de al lado
            return mejor
    return mejor


def cargar_mapa(cur, wanted, mun_validos):
    """Rellena carreteras, tramos_definitiva, tramos_definitiva_ign y carretera_municipio. Devuelve un Red."""
    red = Red()
    ds = ogr.Open(GPKG)

    # hitos kilométricos del IGN: {codigo: [(pk, (lon, lat)), ...]}
    pkpts = red.pkpts
    lyr = ds.GetLayerByName("rt_portalpk_p")
    lyr.SetAttributeFilter(f"tipoporpkd = 'PK' AND {FILTRO_CODIGO}")
    for f in lyr:
        g = f.GetGeometryRef()
        try:
            pkpts.setdefault(f.GetField("nombre"), []).append((float(f.GetField("numero")), (g.GetX(), g.GetY())))
        except (TypeError, ValueError):
            pass
    rejilla = leer_portales(ds, mun_validos)

    # tramos del IGN
    lyr = ds.GetLayerByName("rt_tramo_vial")
    lyr.SetAttributeFilter(FILTRO_CODIGO)
    filas, stats, mun_fid = [], {}, {}
    for f in lyr:
        g = f.GetGeometryRef()
        if g is None:
            continue
        cs = parts(g)
        largo = sum(line_len(c) for c in cs)
        codigo = f.GetField("nombre")
        s = stats.setdefault(codigo, {"m": 0.0, "titular": {}, "clase": {}, "orden": {}})
        s["m"] += largo
        for k, campo in (("titular", "titulard"), ("clase", "clased"), ("orden", "ordend")):
            v = f.GetField(campo)
            if v:
                s[k][v] = s[k].get(v, 0) + largo
        medio = cs[0][len(cs[0]) // 2]
        hitos = pkpts.get(codigo, [])
        pk = pk_en(medio, hitos) if len(hitos) > 1 else None
        filas.append([f.GetFID(), codigo, f.GetField("calzadad"), f.GetField("sentidod"),
                      round(largo, 1), round(pk, 3) if pk is not None else None])
        mun_fid[f.GetFID()] = municipio_cercano(rejilla, medio)
        if codigo in wanted:
            red.tramos_ign.setdefault(codigo, []).extend({"id": f.GetFID(), "coords": c} for c in cs)

    kms = cortar_km(filas)

    # carreteras del IGN (n_tramos = nº de tramos de 1 km)
    rows = []
    for codigo, s in sorted(stats.items()):
        pks = [p for p, _ in pkpts.get(codigo, [])]
        rows.append((codigo, mayoritario(s["titular"]), mayoritario(s["clase"]), mayoritario(s["orden"]),
                     round(s["m"] / 1000, 3), len(kms[codigo]), min(pks) if pks else None, max(pks) if pks else None))
    ids = red.ids
    ids.update(psycopg2.extras.execute_values(
        cur, "INSERT INTO carreteras (codigo, titular, clase, orden, longitud_km, n_tramos, pk_inicio, pk_fin) "
             "VALUES %s RETURNING codigo, carretera_id", rows, fetch=True, page_size=1000))
    log(f"carreteras del IGN: {len(ids)}")

    # tramos de 1 km
    tid = {}
    for codigo, lista in kms.items():
        filas_km = [(ids[codigo], k["n"], *k["attrs"], k["longitud_m"], k["pk"]) for k in lista]
        for cid, n, t in psycopg2.extras.execute_values(
                cur, "INSERT INTO tramos_definitiva (carretera_id, n_tramo, "
                     "calzada, sentido, longitud_m, pk_estimado) VALUES %s "
                     "RETURNING carretera_id, n_tramo, tramo_id", filas_km, fetch=True, page_size=1000):
            tid[(cid, n)] = t
    # de qué trozos del GPKG está hecho cada tramo de 1 km (principal: el km donde ese trozo tiene más metros)
    ign = []
    for codigo, lista in kms.items():
        red.por_carretera[codigo] = []
        for k in lista:
            t = tid[(ids[codigo], k["n"])]
            red.por_carretera[codigo].append((t, k["pk"]))
            for fid, dm in k["trozos"].items():
                ign.append([t, fid, dm / 10, False])
                red.todos.setdefault(fid, []).append(t)
    mejor = {}
    for fila in ign:
        if fila[1] not in mejor or (fila[2], -fila[0]) > (mejor[fila[1]][2], -mejor[fila[1]][0]):
            mejor[fila[1]] = fila
    for fila in mejor.values():
        fila[3] = True
        red.principal[fila[1]] = fila[0]
    psycopg2.extras.execute_values(
        cur, "INSERT INTO tramos_definitiva_ign (tramo_id, fid_gpkg, metros, principal) VALUES %s", ign, page_size=5000)
    log(f"tramos_definitiva: {len(tid)} tramos de 1 km | tramos_definitiva_ign: {len(ign)} trozos del GPKG")

    # municipio de cada km (el de más metros entre sus trozos) y rachas de tramos por carretera y municipio
    rachas = []
    for codigo, lista in kms.items():
        muns = []
        for k in lista:
            peso = {}
            for fid, dm in k["trozos"].items():
                m = mun_fid.get(fid)
                if m is not None:
                    peso[m] = peso.get(m, 0) + dm
            muns.append(mayoritario(peso))
        # los km sin municipio (no debería haber) toman el del km anterior o, si es el primero, el siguiente
        for i in range(len(muns)):
            if muns[i] is None:
                muns[i] = next((m for m in muns[i::-1] if m is not None), None) or next((m for m in muns[i:] if m is not None), None)
        for k, m in zip(lista, muns):
            if m is None:
                continue
            red.por_municipio.setdefault(m, []).append(tid[(ids[codigo], k["n"])])
            if rachas and rachas[-1][0] == ids[codigo] and rachas[-1][1] == m and rachas[-1][3] == k["n"] - 1:
                rachas[-1][3] = k["n"]
            else:
                rachas.append([ids[codigo], m, k["n"], k["n"]])
    psycopg2.extras.execute_values(
        cur, "INSERT INTO carretera_municipio (carretera_id, municipio_id, tramo_desde, tramo_hasta) VALUES %s",
        rachas, page_size=5000)
    log(f"carretera_municipio: {len(rachas)} rachas | {len({(r[0], r[1]) for r in rachas})} pares carretera-municipio | "
        f"{len(red.por_municipio)} municipios con tramos")
    return red
