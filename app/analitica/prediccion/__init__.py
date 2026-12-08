"""PREDICCIÓN: modelo de Machine Learning que estima la inversión (€/km) de cada tramo con sus accidentes y su IMD.

IMPORTANTE: el modelo aprende de la inversión REGISTRADA (2025-2026). Lo que predice es la "inversión histórica
esperada" para un tramo con esos accidentes y ese tráfico, NO la inversión técnicamente necesaria: no hay datos de
necesidades técnicas ni de presupuestos de rehabilitación de los que aprenderla. Es independiente del INIE.

  datos.py    lee las variables de PostgreSQL (una fila por tramo)
  modelo.py   entrena, evalúa y elige el modelo (scikit-learn)
  pruebas: app/tests/test_prediccion.py (datos ficticios)

El modelo entrenado se guarda en /modelos/modelo_inversion.joblib (volumen Docker "modelos"): no se reentrena en cada
arranque. Se reentrena con `python3 -m app.analitica.prediccion entrenar` o POST /api/reentrenar.
Las predicciones se guardan en la tabla prediccion_inversion; cada entrenamiento, en modelos_inversion.
"""
import json, os
from datetime import datetime, timezone

import joblib
import numpy as np
import psycopg2.extras

from . import datos, modelo
from ...config import MODELOS
from ...util import log

RUTA = os.path.join(MODELOS, "modelo_inversion.joblib")


def entrenar_y_guardar(conn):
    """Entrena con los datos actuales de la BD, guarda el modelo en el volumen y registra la evaluación."""
    filas = [f for f in datos.leer(conn) if datos.de_entrenamiento(f)]
    if not filas:
        raise RuntimeError("no hay tramos con accidentes, IMD medida e inversión conocida para entrenar")
    paquete = modelo.entrenar(filas)
    os.makedirs(MODELOS, exist_ok=True)
    joblib.dump(paquete, RUTA)
    with conn.cursor() as cur:
        psycopg2.extras.execute_values(cur, """
            INSERT INTO modelos_inversion (entrenamiento, nombre, variables, seleccionado, n_entrenamiento, n_prueba,
                cv_rmse_eur, r2, mae_eur, rmse_eur, mape_pct, coeficientes, nota) VALUES %s""",
            [(paquete["entrenado"], r["nombre"], r["variables"], r["nombre"] == paquete["nombre"], paquete["n_entrenamiento"],
              paquete["n_prueba"], r["cv_rmse_eur"], r["r2"], r["mae_eur"], r["rmse_eur"], r["mape_pct"],
              json.dumps(paquete["ecuacion"]) if r["nombre"] == paquete["nombre"] else None,
              " ".join(paquete["avisos"]) or None) for r in paquete["resultados"]])
    conn.commit()
    sel = next(r for r in paquete["resultados"] if r["nombre"] == paquete["nombre"])
    log(f"modelo de inversión entrenado: {paquete['nombre']} | {paquete['n_total']} tramos ({paquete['n_con_inversion']} con inversión) | "
        f"prueba: R² {sel['r2']:.3f}, MAE {sel['mae_eur']:,.0f} €, RMSE {sel['rmse_eur']:,.0f} €")
    for a in paquete["avisos"]:
        log("  AVISO:", a)
    return paquete


def cargar_modelo():
    """Modelo guardado, o None si no hay ninguno o no se puede leer (p. ej. guardado con otra versión del código)."""
    if not os.path.exists(RUTA):
        return None
    try:
        return joblib.load(RUTA)
    except Exception as e:   # noqa: BLE001 - se reentrena
        log(f"el modelo guardado no se puede leer ({type(e).__name__}: {e}): se volverá a entrenar")
        return None


def predecir_todos(conn, paquete):
    """Predice todos los tramos con datos suficientes y reescribe prediccion_inversion."""
    filas = [f for f in datos.leer(conn) if datos.predecible(f)]
    vs = paquete["variables"]
    X = modelo.matriz(filas, vs)
    p = modelo.predecir(paquete["modelo"], X) if len(filas) else np.array([])
    q10, q90 = paquete["intervalo_residuos"]
    ahora = datetime.now(timezone.utc)
    salida = []
    for f, x, eur_km in zip(filas, X, p):
        km = f["km"]
        hist = f["inversion_historica"]
        est = eur_km * km
        salida.append((f["tramo_id"], paquete["nombre"], paquete["entrenado"], ahora, round(eur_km, 2), round(est, 2),
                       round(max(0.0, eur_km + q10) * km, 2), round(max(0.0, eur_km + q90) * km, 2),
                       modelo.fiabilidad(paquete, x), hist, round(est - hist, 2) if hist is not None else None))
    with conn.cursor() as cur:
        cur.execute("TRUNCATE prediccion_inversion")
        psycopg2.extras.execute_values(cur, """
            INSERT INTO prediccion_inversion (tramo_id, modelo, modelo_entrenado, fecha_calculo, inversion_estimada_eur_km,
                inversion_estimada_eur, intervalo_inf_eur, intervalo_sup_eur, fiabilidad, inversion_historica_eur,
                diferencia_eur) VALUES %s""", salida, page_size=5000)
    conn.commit()
    log(f"prediccion_inversion: {len(salida)} tramos con el modelo {paquete['nombre']}")


def actualizar(conn, reentrenar=False):
    """Predice todos los tramos. Entrena antes si se pide o si aún no hay un modelo guardado."""
    paquete = None if reentrenar else cargar_modelo()
    if paquete is None:
        log("entrenando el modelo de inversión" + ("" if reentrenar else " (no hay ninguno guardado que se pueda usar)"))
        paquete = entrenar_y_guardar(conn)
    predecir_todos(conn, paquete)
    return paquete
