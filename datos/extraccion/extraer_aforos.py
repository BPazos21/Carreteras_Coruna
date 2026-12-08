"""Convierte las fuentes públicas de aforos de tráfico en los CSV de datos/fuentes/trafico/.

Uso (desde la raíz del proyecto):
    python datos/extraccion/extraer_aforos.py <tramos.js del Ministerio> <memoria de aforos de la Xunta .pdf> datos/fuentes/trafico

Descarga de las fuentes (ver docs/fuentes.md):
    curl --compressed -o tramos.js  https://mapatrafico.transportes.gob.es/2022/Visor/datos/GIS/tramos.js
    curl -o memoria.pdf "https://vivendaeinfraestruturas.xunta.gal/documents/36303/59801/memoria-trafico-2025.pdf?version=1.0"

Necesita `pdftotext` (xpdf 4, con la opción -table) en el PATH.
"""
import csv, json, os, re, subprocess, sys, tempfile


def numero(s):
    """'34.372' -> 34372 ; '3,3' -> 3.3 ; '' -> None"""
    s = (s or "").strip()
    if not s:
        return None
    if "," in s:
        return float(s.replace(".", "").replace(",", "."))
    return int(s.replace(".", ""))


def arreglar_texto(s):
    """El visor del Ministerio trae los textos con doble codificación ('C├íceres' -> 'Cáceres')."""
    try:
        return s.encode("cp437").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return s


# ---------------------------------------------------------------- Ministerio de Transportes (Red de Carreteras del Estado)
def estado(tramos_js, salida):
    txt = open(tramos_js, encoding="utf-8").read()
    data = json.loads(txt[txt.index("{"):txt.rindex("}") + 1])
    filas = []
    for f in data["features"]:
        p = f["properties"]
        if arreglar_texto(p.get("provincia") or "") != "A Coruña":
            continue
        filas.append({
            "carretera": p["via"], "pk_inicio": p["pkinicio_t"], "pk_fin": p["pkfin_t"], "longitud_km": p["longitud"],
            "clase": arreglar_texto(p.get("clase") or ""), "imd_total": int(p["imdtot"]),
            "imd_ligeros": int(p["imdlig"]) if p.get("imdlig") else "", "imd_pesados": int(p["imdpes"]) if p.get("imdpes") else "",
        })
    # el visor trae una fila por cada trozo de geometría: mismo tramo repetido -> se deja una
    filas = list({tuple(r.values()): r for r in filas}.values())
    filas.sort(key=lambda r: (r["carretera"], r["pk_inicio"]))
    escribir(salida, filas)
    print(f"{salida}: {len(filas)} tramos de {len({r['carretera'] for r in filas})} carreteras")


# ---------------------------------------------------------------- Xunta de Galicia (Rede Autonómica de Estradas)
CODE = r"((?:AC|AG|CG|VG)-[\w.]+?)\((\d+)\)(\w*)"
FIJAS = re.compile(r"(?m)^\s*" + CODE + r"\s+(Per|Com)\s+\d+\s+\w\s+(.+?)\s{2,}(.+?)\s{2,}(EST|COM|LOC|OTR|BAS)\s+([\d.]+)\s+([\d,]+)%")
MOVILES = re.compile(r"(?m)^\s*" + CODE + r"\s+([\d,]+)\s+([A-Z]{2,4})\s+(.+?)\s{2,}(.+?)\s{2,}(EST|COM|LOC|OTR|BAS)\s+([\d.]+)\s+([\d,]+)%")
RED = {"EST": "Estructurante", "COM": "Complementaria", "LOC": "Local", "OTR": "Otra", "BAS": "Básica"}


def xunta(pdf, salida):
    with tempfile.TemporaryDirectory() as tmp:
        txt_path = os.path.join(tmp, "memoria.txt")
        subprocess.run(["pdftotext", "-q", "-enc", "UTF-8", "-table", pdf, txt_path], check=True)
        t = open(txt_path, encoding="utf-8").read()
    filas, vistos = [], set()
    for carretera, pk, suf, tipo, nombre, tramo, red, imd, pes in FIJAS.findall(t):
        est = f"{carretera}({pk}){suf}"
        if est in vistos:
            continue
        vistos.add(est)
        filas.append({"estacion": est, "carretera": carretera, "pk": int(pk), "tipo": "Permanente" if tipo == "Per" else "Complementaria",
                      "nombre": nombre.strip(), "tramo": tramo.strip(), "red": RED[red], "imd_total": numero(imd), "pct_pesados": numero(pes)})
    for carretera, pk_ent, suf, pk, _grupo, nombre, tramo, red, imd, pes in MOVILES.findall(t):
        est = f"{carretera}({pk_ent}){suf}"
        if est in vistos:
            continue
        vistos.add(est)
        filas.append({"estacion": est, "carretera": carretera, "pk": numero(pk), "tipo": "Móvil (neumática)",
                      "nombre": nombre.strip(), "tramo": tramo.strip(), "red": RED[red], "imd_total": numero(imd), "pct_pesados": numero(pes)})
    filas.sort(key=lambda r: (r["carretera"], float(r["pk"])))
    escribir(salida, filas)
    print(f"{salida}: {len(filas)} estaciones de {len({r['carretera'] for r in filas})} carreteras")


def escribir(ruta, filas):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8-sig", newline="") as fh:  # mismo formato que el resto de CSV del proyecto
        w = csv.DictWriter(fh, fieldnames=list(filas[0]), delimiter=";", lineterminator="\r\n")
        w.writeheader()
        w.writerows(filas)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    tramos_js, pdf, out = sys.argv[1:]
    estado(tramos_js, os.path.join(out, "aforos_estado_mitma_2022_acoruna.csv"))
    xunta(pdf, os.path.join(out, "aforos_xunta_2025.csv"))
