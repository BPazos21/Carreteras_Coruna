-- Índice de Necesidad de Intervención Estatal (INIE): vista v_tramo_inie. Explicación en ../docs/indice_inie.md.
-- PostgreSQL 16, SQL estándar, sin PostGIS. Se ejecuta solo la primera vez que arranca el contenedor db (volumen
-- db-data vacío), en orden: 01_tablas, 02_vistas, 03_inie, 04_prediccion. Documentación: ../docs/base_de_datos.md

SET search_path TO "Carreteras_Coruña";   -- esquema creado en 01_tablas.sql

-- ------------------------------------------------------------------ INIE
-- Índice de Necesidad de Intervención Estatal de cada tramo de 1 km (0-100; más alto = más prioridad).
--   A   = 10 * mortales + 5 * graves + 2 * leves                       (accidentes situados en el tramo)
--   R   = A / (IMD * 365 * longitud_km) * 1e8                         (por 100 millones de veh·km)
--   S_A = 100 * min(1, R / P95_R)    S_T = 100 * min(1, IMD / P95_T)    S_I = 100 * (1 - min(1, inversión / P95_I))
--   INIE = 0.50 * S_A + 0.30 * S_T + 0.20 * S_I
-- Datos que faltan (no se convierten en cero):
--   - IMD no medida (metodo 'sin aforo': 500 veh/día nominales) -> S_T y S_A nulos (salvo usar_imd_estimada)
--   - carretera sin hitos kilométricos (pk_estimado nulo): sus accidentes no se pueden situar -> S_A nulo
--   - alguna inversión del tramo sin importe publicado -> S_I nulo
--   INIE nulo si falta S_A o S_T; si solo falta S_I, se reparte su peso entre los otros dos (0,50/0,80 y 0,30/0,80).
-- Percentil 95 nulo o cero: se usa el máximo; si también es cero, nadie destaca (S_A = S_T = 0) y S_I = 100.
-- Los parámetros están en el CTE p.
CREATE VIEW v_tramo_inie AS
WITH p AS (
    SELECT 10 AS peso_mortal, 5 AS peso_grave, 2 AS peso_leve,
           0.50 AS peso_a, 0.30 AS peso_t, 0.20 AS peso_i,
           0.95 AS percentil,
           false AS usar_imd_estimada        -- true = usar también los 500 veh/día nominales de las carreteras sin aforo
),
acc AS (   -- gravedad de cada accidente: mortal si hay fallecidos, grave si hay heridos graves, leve en otro caso
    SELECT tramo_id,
           count(*) FILTER (WHERE fallecidos > 0)                          AS mortales,
           count(*) FILTER (WHERE fallecidos = 0 AND heridos_graves > 0)   AS graves,
           count(*) FILTER (WHERE fallecidos = 0 AND heridos_graves = 0)   AS leves
    FROM accidentes WHERE tramo_id IS NOT NULL GROUP BY tramo_id
),
inv AS (
    SELECT tramo_id, sum(importe_eur) AS importe_eur, bool_or(importe_eur IS NULL) AS incompleta
    FROM inversion_tramo GROUP BY tramo_id
),
base AS (
    SELECT t.tramo_id, t.carretera_id, t.n_tramo, t.longitud_m / 1000.0 AS longitud_km, t.metodo AS metodo_trafico,
           t.pk_estimado IS NOT NULL                                               AS accidentes_situables,
           CASE WHEN t.pk_estimado IS NOT NULL THEN coalesce(acc.mortales, 0) END   AS accidentes_mortales,
           CASE WHEN t.pk_estimado IS NOT NULL THEN coalesce(acc.graves, 0) END     AS accidentes_graves,
           CASE WHEN t.pk_estimado IS NOT NULL THEN coalesce(acc.leves, 0) END      AS accidentes_leves,
           CASE WHEN t.metodo <> 'sin aforo' OR p.usar_imd_estimada THEN t.imd END  AS trafico_imd,
           CASE WHEN inv.incompleta THEN NULL ELSE coalesce(inv.importe_eur, 0) END AS inversion_eur
    FROM tramos_definitiva t
    CROSS JOIN p
    LEFT JOIN acc USING (tramo_id)
    LEFT JOIN inv USING (tramo_id)
),
calc AS (
    SELECT b.*,
           p.peso_mortal * b.accidentes_mortales + p.peso_grave * b.accidentes_graves + p.peso_leve * b.accidentes_leves
                                                                                     AS accidentalidad_ponderada,
           (p.peso_mortal * b.accidentes_mortales + p.peso_grave * b.accidentes_graves + p.peso_leve * b.accidentes_leves)
             / nullif(b.trafico_imd * 365.0 * b.longitud_km, 0) * 1e8               AS tasa_accidentalidad
    FROM base b CROSS JOIN p
),
ref AS (   -- percentil 95 (o el máximo si el percentil es cero) de cada variable, entre los tramos que la tienen
    SELECT coalesce(nullif(percentile_cont(p.percentil) WITHIN GROUP (ORDER BY tasa_accidentalidad), 0), max(tasa_accidentalidad)) AS ref_r,
           coalesce(nullif(percentile_cont(p.percentil) WITHIN GROUP (ORDER BY trafico_imd), 0), max(trafico_imd))                 AS ref_t,
           coalesce(nullif(percentile_cont(p.percentil) WITHIN GROUP (ORDER BY inversion_eur), 0), max(inversion_eur))             AS ref_i
    FROM calc CROSS JOIN p GROUP BY p.percentil
),
puntos AS (
    SELECT c.*, ref.ref_r AS p95_tasa, ref.ref_t AS p95_imd, ref.ref_i AS p95_inversion,
           CASE WHEN c.tasa_accidentalidad IS NULL THEN NULL
                WHEN ref.ref_r > 0 THEN 100 * least(1, c.tasa_accidentalidad / ref.ref_r) ELSE 0 END      AS s_accidentalidad,
           CASE WHEN c.trafico_imd IS NULL THEN NULL
                WHEN ref.ref_t > 0 THEN 100 * least(1, c.trafico_imd / ref.ref_t) ELSE 0 END              AS s_trafico,
           CASE WHEN c.inversion_eur IS NULL THEN NULL
                WHEN ref.ref_i > 0 THEN 100 * (1 - least(1, c.inversion_eur / ref.ref_i)) ELSE 100 END    AS s_inversion
    FROM calc c CROSS JOIN ref
)
SELECT x.tramo_id, ca.codigo AS carretera, x.n_tramo, round(x.longitud_km, 4) AS longitud_km,
       x.accidentes_mortales, x.accidentes_graves, x.accidentes_leves, x.accidentalidad_ponderada,
       round(x.tasa_accidentalidad::numeric, 2) AS tasa_accidentalidad,
       x.trafico_imd, x.metodo_trafico, round(x.inversion_eur, 2) AS inversion_eur,
       round(x.p95_tasa::numeric, 2) AS p95_tasa, round(x.p95_imd::numeric) AS p95_imd, round(x.p95_inversion::numeric, 2) AS p95_inversion,
       round(x.s_accidentalidad::numeric, 2) AS s_accidentalidad,
       round(x.s_trafico::numeric, 2)        AS s_trafico,
       round(x.s_inversion::numeric, 2)      AS s_inversion,
       round(i.inie::numeric, 2)             AS inie,
       CASE WHEN i.inie IS NULL   THEN NULL
            WHEN i.inie >= 80     THEN 'Muy alta'
            WHEN i.inie >= 60     THEN 'Alta'
            WHEN i.inie >= 40     THEN 'Media'
            WHEN i.inie >= 20     THEN 'Baja'
            ELSE 'Muy baja' END              AS prioridad,
       CASE WHEN x.trafico_imd IS NULL AND NOT x.accidentes_situables THEN 'sin INIE: IMD no medida y accidentes no situables'
            WHEN x.trafico_imd IS NULL           THEN 'sin INIE: IMD no medida (carretera sin aforos)'
            WHEN NOT x.accidentes_situables      THEN 'sin INIE: accidentes no situables (carretera sin hitos kilométricos)'
            WHEN x.s_inversion IS NULL           THEN 'parcial: inversión sin importe publicado (pesos reescalados)'
            ELSE 'completo' END              AS calidad_dato
FROM puntos x
CROSS JOIN p
JOIN carreteras ca USING (carretera_id)
CROSS JOIN LATERAL (
    SELECT CASE WHEN x.s_accidentalidad IS NULL OR x.s_trafico IS NULL THEN NULL
                WHEN x.s_inversion IS NULL THEN (p.peso_a * x.s_accidentalidad + p.peso_t * x.s_trafico) / (p.peso_a + p.peso_t)
                ELSE p.peso_a * x.s_accidentalidad + p.peso_t * x.s_trafico + p.peso_i * x.s_inversion END AS inie
) i;
