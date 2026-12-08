"""Datos del modelo: una fila por tramo de 1 km con sus variables, leída de PostgreSQL.

Correspondencia con las variables pedidas:
  accidentes_mortales / graves / leves  accidentes situados en el tramo (2022-2024), de v_tramo_inie.
                                        Nulos si la carretera no tiene hitos kilométricos (no se pueden situar).
  trafico_imd                           tramos_definitiva.imd (veh/día). Nulo si no está medida (metodo 'sin aforo':
                                        500 veh/día nominales), aunque v_tramo_inie use la estimada.
  inversion (objetivo)                  inversión registrada en el tramo (2025-2026), en euros, SOLO de las inversiones
                                        que la fuente sitúa en su carretera (reparto 'pk' o 'carretera').
                                        Las repartidas por municipio no cuentan: ese reparto es un supuesto, no una
                                        correspondencia fiable tramo-inversión.
                                        0 = no consta ninguna inversión en su carretera; nulo = alguna sin importe publicado.
Las variables (2022-2024) son anteriores al objetivo (2025-2026): el modelo no usa información del futuro.
"""
SQL = """
WITH inv AS (
    SELECT it.tramo_id,
           sum(it.importe_eur) FILTER (WHERE i.reparto IN ('pk', 'carretera'))                     AS en_su_carretera,
           coalesce(bool_or(it.importe_eur IS NULL) FILTER (WHERE i.reparto IN ('pk', 'carretera')), false) AS desconocida,
           sum(it.importe_eur)                                                                       AS total
    FROM inversion_tramo it JOIN inversiones i USING (inversion_id)
    GROUP BY it.tramo_id
)
SELECT v.tramo_id, t.carretera_id, v.carretera, v.n_tramo, v.longitud_km::float AS km, t.longitud_m = 1000 AS km_completo,
       v.accidentes_mortales, v.accidentes_graves, v.accidentes_leves,
       CASE WHEN t.metodo <> 'sin aforo' THEN t.imd END                                AS trafico_imd,
       CASE WHEN inv.desconocida THEN NULL ELSE coalesce(inv.en_su_carretera, 0) END::float AS inversion_historica,
       inv.total::float                                                                  AS inversion_total
FROM v_tramo_inie v
JOIN tramos_definitiva t USING (tramo_id)
LEFT JOIN inv USING (tramo_id)
ORDER BY v.tramo_id
"""

PESOS = {"accidentes_mortales": 10, "accidentes_graves": 5, "accidentes_leves": 2}


def caracteristicas(f):
    """Añade accidentalidad_ponderada y tasa_accidentalidad (por 10^8 veh·km) a la fila f. Nulas si falta algún dato."""
    acc = [f.get(k) for k in PESOS]
    imd, km = f.get("trafico_imd"), f.get("km") or 1.0
    f["accidentalidad_ponderada"] = None if None in acc else sum(PESOS[k] * f[k] for k in PESOS)
    f["tasa_accidentalidad"] = (f["accidentalidad_ponderada"] / (imd * 365 * km) * 1e8
                                if f["accidentalidad_ponderada"] is not None and imd and km > 0 else None)
    return f


def predecible(f):
    """Tiene todo lo que el modelo necesita: accidentes situables e IMD medida mayor que cero."""
    return f["accidentalidad_ponderada"] is not None and f["tasa_accidentalidad"] is not None


def de_entrenamiento(f):
    """Sirve para entrenar: predecible, tramo de 1 km completo y objetivo conocido."""
    return predecible(f) and f["km_completo"] and f["inversion_historica"] is not None


def leer(conn):
    import psycopg2.extras
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(SQL)
        return [caracteristicas(dict(r)) for r in cur.fetchall()]
