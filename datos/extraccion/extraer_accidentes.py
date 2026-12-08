"""Extrae de los microdatos de la DGT los accidentes con víctimas de la provincia de A Coruña.

Uso (desde la raíz del proyecto):
    python datos/extraccion/extraer_accidentes.py <Diccionario_Tabla_Accidentes.xlsx> <TABLA_ACCIDENTES_AA.xlsx>... datos/fuentes/dgt

Descarga (ver docs/fuentes.md): https://www.dgt.es/menusecundario/dgt-en-cifras/  ->  "Ficheros de microdatos de accidentes con víctimas"
Solo usa la librería estándar (lee el .xlsx como ZIP + XML).
"""
import csv, os, re, sys, zipfile
import xml.etree.ElementTree as ET

PROVINCIA = "15"   # A Coruña
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RNS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


# ---------------------------------------------------------------- lector de .xlsx
def _col(ref):
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group():
        n = n * 26 + ord(ch) - 64
    return n - 1


def hojas(path):
    """{nombre de hoja: ruta dentro del ZIP}"""
    z = zipfile.ZipFile(path)
    rels = {r.get("Id"): r.get("Target") for r in ET.parse(z.open("xl/_rels/workbook.xml.rels")).getroot()}
    out = {}
    for s in ET.parse(z.open("xl/workbook.xml")).getroot().iter(NS + "sheet"):
        t = rels[s.get(RNS + "id")].lstrip("/")
        out[s.get("name")] = t if t.startswith("xl/") else "xl/" + t
    return out


def filas(path, hoja=None):
    """Filas de una hoja (la primera si no se indica) como listas de texto."""
    z = zipfile.ZipFile(path)
    compartidas = []
    if "xl/sharedStrings.xml" in z.namelist():
        for _, e in ET.iterparse(z.open("xl/sharedStrings.xml")):
            if e.tag == NS + "si":
                compartidas.append("".join(t.text or "" for t in e.iter(NS + "t")))
                e.clear()
    hs = hojas(path)
    for _, e in ET.iterparse(z.open(hs[hoja] if hoja else list(hs.values())[0])):
        if e.tag == NS + "row":
            out = {}
            for c in e.findall(NS + "c"):
                v, t = c.find(NS + "v"), c.get("t")
                if t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter(NS + "t"))
                elif v is None:
                    continue
                else:
                    val = compartidas[int(v.text)] if t == "s" else v.text
                out[_col(c.get("r"))] = val
            e.clear()
            if out:
                yield [out.get(i, "") for i in range(max(out) + 1)]


# ---------------------------------------------------------------- extracción
CAMPOS_CODIFICADOS = ["DIA_SEMANA", "ZONA", "ZONA_AGRUPADA", "SENTIDO_1F", "TITULARIDAD_VIA", "TIPO_VIA", "TIPO_ACCIDENTE",
                      "CONDICION_METEO", "CONDICION_ILUMINACION", "CONDICION_FIRME"]
ROMANOS = {"N-VI": "N-6", "N-VIA": "N-6A"}


def etiquetas(diccionario):
    """{campo: {código: etiqueta}} desde el diccionario de la DGT (una hoja por campo)."""
    out = {}
    for campo in CAMPOS_CODIFICADOS:
        out[campo] = {r[0].strip(): r[1].strip() for r in filas(diccionario, campo) if len(r) > 1 and r[0].strip()}
    return out


def carretera(texto):
    """Código de la DGT -> código del IGN: 'N-550a' -> 'N-550A', 'N-VI' -> 'N-6'. Vacío si no es una carretera."""
    t = (texto or "").strip().upper()
    if not re.fullmatch(r"[A-Z]{1,3}-[0-9IVX]+[A-Z]?", t):
        return ""   # 'No inventariada', 'S/D', nombres de calles...
    return ROMANOS.get(t, t)


def numero(s, decimales=None):
    try:
        v = float(s)
    except (TypeError, ValueError):
        return ""
    return round(v, decimales) if decimales is not None else int(v)


def extraer(diccionario, tablas, salida):
    et = etiquetas(diccionario)
    lab = lambda campo, v: et[campo].get((v or "").strip(), "")
    filas_out = []
    for tabla in tablas:
        it = filas(tabla)
        cab = next(it)
        i = {c: k for k, c in enumerate(cab)}
        g = lambda r, c: r[i[c]].strip() if i[c] < len(r) else ""
        n = 0
        for r in it:
            if g(r, "COD_PROVINCIA") != PROVINCIA:
                continue
            n += 1
            mun = g(r, "COD_MUNICIPIO")
            filas_out.append({
                "id_dgt": g(r, "ID_ACCIDENTE"), "anio": g(r, "ANYO"), "mes": g(r, "MES"),
                "dia_semana": lab("DIA_SEMANA", g(r, "DIA_SEMANA")).capitalize(), "hora": numero(g(r, "HORA")),
                "municipio_ine": mun if re.fullmatch(r"15\d{3}", mun) else "",   # la DGT solo lo da si tiene ≥ 5.000 hab.
                "zona": lab("ZONA", g(r, "ZONA")), "vias": lab("ZONA_AGRUPADA", g(r, "ZONA_AGRUPADA")).capitalize(),
                "carretera_dgt": g(r, "CARRETERA"), "carretera": carretera(g(r, "CARRETERA")), "km": numero(g(r, "KM"), 3),
                "sentido": lab("SENTIDO_1F", g(r, "SENTIDO_1F")), "titularidad_via": lab("TITULARIDAD_VIA", g(r, "TITULARIDAD_VIA")),
                "tipo_via": lab("TIPO_VIA", g(r, "TIPO_VIA")), "tipo_accidente": lab("TIPO_ACCIDENTE", g(r, "TIPO_ACCIDENTE")),
                "fallecidos_30d": numero(g(r, "TOTAL_MU30DF")), "heridos_graves_30d": numero(g(r, "TOTAL_HG30DF")),
                "heridos_leves_30d": numero(g(r, "TOTAL_HL30DF")), "vehiculos": numero(g(r, "TOTAL_VEHICULOS")),
                "meteo": lab("CONDICION_METEO", g(r, "CONDICION_METEO")), "iluminacion": lab("CONDICION_ILUMINACION", g(r, "CONDICION_ILUMINACION")),
                "firme": lab("CONDICION_FIRME", g(r, "CONDICION_FIRME")),
            })
        print(f"{os.path.basename(tabla)}: {n} accidentes en A Coruña")
    os.makedirs(os.path.dirname(salida), exist_ok=True)
    with open(salida, "w", encoding="utf-8-sig", newline="") as fh:   # mismo formato que el resto de CSV del proyecto
        w = csv.DictWriter(fh, fieldnames=list(filas_out[0]), delimiter=";", lineterminator="\r\n")
        w.writeheader()
        w.writerows(filas_out)
    print(f"{salida}: {len(filas_out)} accidentes")


if __name__ == "__main__":
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    dic, *tablas, out = sys.argv[1:]
    anios = sorted(re.search(r"_(\d{2})\.", os.path.basename(t), re.I).group(1) for t in tablas)
    extraer(dic, tablas, os.path.join(out, f"accidentes_dgt_acoruna_20{anios[0]}_20{anios[-1]}.csv"))
