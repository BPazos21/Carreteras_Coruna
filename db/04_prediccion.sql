-- Modelo de predicción de inversión: tablas donde app/analitica/prediccion guarda la evaluación y las predicciones.
-- Explicación en ../docs/modelo_prediccion.md.
-- PostgreSQL 16, SQL estándar, sin PostGIS. Se ejecuta solo la primera vez que arranca el contenedor db (volumen
-- db-data vacío), en orden: 01_tablas, 02_vistas, 03_inie, 04_prediccion. Documentación: ../docs/base_de_datos.md

SET search_path TO "Carreteras_Coruña";   -- esquema creado en 01_tablas.sql

-- ------------------------------------------------------------------ predicción de inversión (modelo de ML)
-- Cada entrenamiento del modelo (app/prediccion): una fila por modelo candidato, con su evaluación en datos no vistos.
-- No se vacía al recargar los datos: es el historial de entrenamientos.
CREATE TABLE modelos_inversion (
    modelo_id       serial PRIMARY KEY,
    entrenamiento   timestamptz NOT NULL,       -- fecha del entrenamiento (agrupa los candidatos de una misma vez)
    nombre          text NOT NULL,              -- A_lineal, A_poisson, B_lineal, B_poisson, referencia_media
    variables       text[] NOT NULL,
    seleccionado    boolean NOT NULL,           -- el elegido para predecir en ese entrenamiento
    n_entrenamiento integer NOT NULL,           -- tramos de entrenamiento / prueba
    n_prueba        integer NOT NULL,
    cv_rmse_eur     numeric(14, 2),             -- RMSE medio en validación cruzada sobre el entrenamiento (con él se elige)
    r2              numeric(8, 4),              -- métricas en la prueba (20 % de carreteras no vistas)
    mae_eur         numeric(14, 2),
    rmse_eur        numeric(14, 2),
    mape_pct        numeric(8, 2),              -- null: no es válido (casi todos los objetivos son 0)
    coeficientes    jsonb,                      -- ecuación del modelo
    nota            text
);

-- Predicción del modelo seleccionado para cada tramo con datos suficientes (accidentes situables e IMD medida).
-- La inversión histórica se guarda solo para compararla: NO es una entrada del modelo.
CREATE TABLE prediccion_inversion (
    tramo_id                  integer PRIMARY KEY REFERENCES tramos_definitiva (tramo_id) ON DELETE CASCADE,
    modelo                    text NOT NULL,           -- nombre del modelo usado
    modelo_entrenado          timestamptz NOT NULL,    -- cuándo se entrenó ese modelo
    fecha_calculo             timestamptz NOT NULL,
    inversion_estimada_eur_km numeric(14, 2) NOT NULL, -- predicción en euros por km
    inversion_estimada_eur    numeric(14, 2) NOT NULL, -- por el tramo (= €/km · longitud; igual en los tramos de 1 km)
    intervalo_inf_eur         numeric(14, 2),          -- intervalo del 80 % según los errores de validación
    intervalo_sup_eur         numeric(14, 2),
    fiabilidad                text NOT NULL,           -- ver app/prediccion/modelo.py
    inversion_historica_eur   numeric(14, 2),          -- inversión registrada en su carretera (reparto pk/carretera); null si alguna sin importe
    diferencia_eur            numeric(14, 2)           -- estimada - histórica: > 0 falta inversión, < 0 sobra
);
