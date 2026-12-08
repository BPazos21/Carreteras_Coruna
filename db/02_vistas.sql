-- Vistas de consulta de la base de datos "carreteras".
-- PostgreSQL 16, SQL estándar, sin PostGIS. Se ejecuta solo la primera vez que arranca el contenedor db (volumen
-- db-data vacío), en orden: 01_tablas, 02_vistas, 03_inie, 04_prediccion. Documentación: ../docs/base_de_datos.md

SET search_path TO "Carreteras_Coruña";   -- esquema creado en 01_tablas.sql

-- ------------------------------------------------------------------ vistas de consulta
-- Municipio de cada tramo (a través de su carretera: carretera_municipio).
CREATE VIEW v_tramo_municipio AS
SELECT t.tramo_id, t.carretera_id, cm.municipio_id
FROM tramos_definitiva t
JOIN carretera_municipio cm ON cm.carretera_id = t.carretera_id AND t.n_tramo BETWEEN cm.tramo_desde AND cm.tramo_hasta;

-- Indicadores de cada tramo de 1 km: inversión, accidentes, obras y tráfico.
CREATE VIEW v_tramo_indicadores AS
SELECT t.tramo_id, c.codigo AS carretera, t.n_tramo, m.nombre AS municipio, t.longitud_m, t.pk_estimado,
       t.imd, t.nivel AS nivel_trafico,
       coalesce(i.importe_eur, 0) AS inversion_eur, coalesce(i.n_inversiones, 0) AS n_inversiones,
       coalesce(a.accidentes, 0) AS accidentes, coalesce(a.fallecidos, 0) AS fallecidos,
       coalesce(a.heridos_graves, 0) AS heridos_graves, coalesce(a.heridos_leves, 0) AS heridos_leves,
       coalesce(o.obras, 0) AS obras_activas
FROM tramos_definitiva t
JOIN carreteras c USING (carretera_id)
LEFT JOIN v_tramo_municipio tm USING (tramo_id)
LEFT JOIN municipios m ON m.municipio_id = tm.municipio_id
LEFT JOIN (SELECT tramo_id, sum(importe_eur) AS importe_eur, count(*) AS n_inversiones
           FROM inversion_tramo GROUP BY 1) i USING (tramo_id)
LEFT JOIN (SELECT tramo_id, count(*) AS accidentes, sum(fallecidos) AS fallecidos,
                  sum(heridos_graves) AS heridos_graves, sum(heridos_leves) AS heridos_leves
           FROM accidentes WHERE tramo_id IS NOT NULL GROUP BY 1) a USING (tramo_id)
LEFT JOIN (SELECT tramo_id, count(*) AS obras FROM obra_tramo GROUP BY 1) o USING (tramo_id);

-- Tráfico por carretera: IMD media (veh/día, ponderada por longitud), máxima y % de km con aforo real.
CREATE VIEW v_trafico_por_carretera AS
SELECT c.carretera_id, c.codigo, c.longitud_km,
       round(sum(t.imd * t.longitud_m) / nullif(sum(t.longitud_m), 0))                AS imd_media,
       max(t.imd)                                                                      AS imd_max,
       coalesce(round(100.0 * sum(t.longitud_m) FILTER (WHERE t.metodo <> 'sin aforo') / nullif(sum(t.longitud_m), 0), 1), 0) AS pct_km_con_aforo
FROM carreteras c
JOIN tramos_definitiva t USING (carretera_id)
GROUP BY c.carretera_id
ORDER BY imd_media DESC;

-- Importe por carretera: suma de lo repartido en sus tramos.
CREATE VIEW v_inversion_por_carretera AS
SELECT c.carretera_id, c.codigo, c.longitud_km,
       count(DISTINCT it.inversion_id)                         AS n_inversiones,
       round(sum(it.importe_eur), 2)                           AS importe_eur,
       round(sum(it.importe_eur) / nullif(c.longitud_km, 0))   AS eur_por_km
FROM inversion_tramo it
JOIN tramos_definitiva t USING (tramo_id)
JOIN carreteras c        USING (carretera_id)
GROUP BY c.carretera_id
ORDER BY importe_eur DESC NULLS LAST;

-- Importe por municipio: suma de lo repartido en los tramos que caen en él.
CREATE VIEW v_inversion_por_municipio AS
SELECT m.municipio_id, m.nombre,
       count(DISTINCT it.inversion_id)   AS n_inversiones,
       round(sum(it.importe_eur), 2)     AS importe_eur
FROM inversion_tramo it
JOIN v_tramo_municipio tm USING (tramo_id)
JOIN municipios m         USING (municipio_id)
GROUP BY m.municipio_id
ORDER BY importe_eur DESC NULLS LAST;

-- Accidentes por carretera (los situados en un tramo), con su tráfico (IMD media) para comparar.
-- gravedad de un accidente: Mortal si hay fallecidos, Grave si hay heridos graves, Leve en otro caso.
CREATE VIEW v_accidentes_por_carretera AS
SELECT c.carretera_id, c.codigo, c.longitud_km,
       count(*)                                        AS accidentes,
       count(*) FILTER (WHERE a.fallecidos > 0)        AS mortales,
       sum(a.fallecidos)                               AS fallecidos,
       sum(a.heridos_graves)                           AS heridos_graves,
       sum(a.heridos_leves)                            AS heridos_leves,
       round(count(*) / nullif(c.longitud_km, 0), 2)   AS accidentes_por_km,
       tr.imd_media
FROM accidentes a
JOIN tramos_definitiva t USING (tramo_id)
JOIN carreteras c        USING (carretera_id)
LEFT JOIN v_trafico_por_carretera tr USING (carretera_id)
GROUP BY c.carretera_id, tr.imd_media
ORDER BY accidentes DESC;
