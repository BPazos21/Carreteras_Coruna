"""Entrenamiento, evaluación y selección del modelo de predicción de inversión (scikit-learn).

Candidatos (variable objetivo: inversión histórica en euros por tramo de 1 km = €/km):
  Modelo A  accidentes_mortales, accidentes_graves, accidentes_leves, trafico_imd
  Modelo B  accidentalidad_ponderada, tasa_accidentalidad, trafico_imd
Cada uno en dos formas:
  lineal    regresión lineal múltiple (mínimos cuadrados). Puede dar valores negativos: se recortan a 0.
  poisson   regresión lineal generalizada con enlace logarítmico: inversión = exp(b0 + b1·x1 + ...).
            No puede ser negativa por construcción y admite objetivos 0 (casi todos los tramos), a diferencia de
            un logaritmo de la inversión.
Además, una referencia: predecir siempre la media del entrenamiento. Un modelo que no la mejora no aporta nada.

Sin fugas de información:
  - la inversión del tramo NUNCA es una variable de entrada;
  - la división entrenamiento/prueba (80/20) es POR CARRETERA: una misma inversión se reparte entre tramos contiguos
    de su carretera, y si estos cayeran a ambos lados, la prueba vería tramos casi idénticos a los de entrenamiento;
  - el modelo se elige con validación cruzada (5 particiones, también por carretera) DENTRO del entrenamiento, y la
    prueba se usa una sola vez, al final, para medir el error.
Solo hay un corte temporal por tramo (accidentes 2022-2024 -> inversión 2025-2026), así que no cabe una división por años.
"""
from datetime import datetime, timezone

import numpy as np
from sklearn.compose import TransformedTargetRegressor
from sklearn.linear_model import LinearRegression, PoissonRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

VARIABLES = {
    "A": ["accidentes_mortales", "accidentes_graves", "accidentes_leves", "trafico_imd"],
    "B": ["accidentalidad_ponderada", "tasa_accidentalidad", "trafico_imd"],
}
SEMILLA = 42
MIN_TRAMOS, MIN_CON_INVERSION, MIN_CARRETERAS = 200, 30, 10   # por debajo, se avisa de que hay pocos datos


# el objetivo se ajusta en miles de euros (estabilidad numérica); funciones con nombre para poder guardar el modelo
def _a_miles(y):
    return y / 1000.0


def _a_euros(y):
    return y * 1000.0


def nuevo(forma):
    reg = LinearRegression() if forma == "lineal" else PoissonRegressor(alpha=1e-6, max_iter=5000)
    return TransformedTargetRegressor(regressor=make_pipeline(StandardScaler(), reg),
                                      func=_a_miles, inverse_func=_a_euros, check_inverse=False)


def matriz(filas, variables):
    return np.array([[float(f[v]) for v in variables] for f in filas], dtype=float)


def predecir(est, X):
    """Predicción en €/km, nunca negativa."""
    return np.clip(est.predict(X), 0, None)


def metricas(y, p):
    """R², MAE y RMSE en euros. MAPE solo si ningún objetivo es 0 o casi 0 (si no, no tiene sentido)."""
    m = {"r2": float(r2_score(y, p)) if len(y) > 1 else None,
         "mae_eur": float(mean_absolute_error(y, p)), "rmse_eur": float(np.sqrt(mean_squared_error(y, p))),
         "mape_pct": float(np.mean(np.abs((y - p) / y)) * 100) if np.all(np.abs(y) >= 1.0) else None}
    con = y > 0
    m["mae_con_inversion_eur"] = float(mean_absolute_error(y[con], p[con])) if con.any() else None
    m["mae_sin_inversion_eur"] = float(mean_absolute_error(y[~con], p[~con])) if (~con).any() else None
    return m


def particiones(y, grupos, n=5):
    """Particiones por carretera, equilibrando tramos con y sin inversión."""
    return list(StratifiedGroupKFold(n_splits=n, shuffle=True, random_state=SEMILLA).split(np.zeros(len(y)), y > 0, grupos))


def ecuacion(est, variables, forma):
    """Coeficientes en las unidades originales (euros y variables sin escalar)."""
    pipe = est.regressor_
    esc, reg = pipe[0], pipe[-1]
    b = reg.coef_ / esc.scale_
    b0 = float(reg.intercept_ - np.sum(reg.coef_ * esc.mean_ / esc.scale_))
    if forma == "lineal":   # inversión(€) = b0 + Σ bi·xi
        return {"forma": "inversion = b0 + Σ bi·xi (€/km; negativos recortados a 0)",
                "b0": b0 * 1000, **{v: float(c) * 1000 for v, c in zip(variables, b)}}
    # log(inversión en miles) = b0 + Σ bi·xi  ->  inversión(€) = exp(b0 + ln 1000 + Σ bi·xi)
    return {"forma": "inversion = exp(b0 + Σ bi·xi) (€/km)", "b0": b0 + float(np.log(1000)),
            **{v: float(c) for v, c in zip(variables, b)}}


def efectos(est, variables, filas):
    """Predicción para un tramo típico (medianas) y al cambiar una variable, el resto igual (para explicar el modelo)."""
    base = {v: float(np.median([f[v] for f in filas])) for v in variables}
    if "tasa_accidentalidad" in variables:   # la tasa del tramo típico, coherente con su accidentalidad e IMD
        base["tasa_accidentalidad"] = base["accidentalidad_ponderada"] / (base["trafico_imd"] * 365) * 1e8
    p0 = float(predecir(est, np.array([[base[v] for v in variables]]))[0])
    out = {"tramo_tipico": base, "prediccion_tipica_eur": p0, "cambios": {}}
    cambios = {"+1 accidente mortal": {"accidentes_mortales": 1}, "+1 accidente grave": {"accidentes_graves": 1},
               "+1 accidente leve": {"accidentes_leves": 1}, "+10 de accidentalidad ponderada": {"accidentalidad_ponderada": 10},
               "IMD x2": {"trafico_imd": "x2"}}
    for nombre, cambio in cambios.items():
        if not set(cambio) <= set(variables):
            continue
        x = dict(base)
        for v, d in cambio.items():
            x[v] = x[v] * 2 if d == "x2" else x[v] + d
        if "trafico_imd" in variables and "tasa_accidentalidad" in variables:   # la tasa depende de los otros dos
            x["tasa_accidentalidad"] = x["accidentalidad_ponderada"] / (x["trafico_imd"] * 365) * 1e8
        out["cambios"][nombre] = float(predecir(est, np.array([[x[v] for v in variables]]))[0]) - p0
    return out


def entrenar(filas):
    """Entrena y evalúa los candidatos, elige el mejor y lo reentrena con todos los datos.

    filas: tramos de entrenamiento (datos.de_entrenamiento). Devuelve el paquete a guardar."""
    y = np.array([float(f["inversion_historica"]) for f in filas])
    grupos = np.array([f["carretera_id"] for f in filas])
    tr, te = particiones(y, grupos)[0]                     # 80 % / 20 % de las carreteras
    assert not set(grupos[tr]) & set(grupos[te]), "fuga: una carretera en entrenamiento y prueba"
    cv = particiones(y[tr], grupos[tr])                    # validación cruzada dentro del entrenamiento
    avisos = []
    n_con = int((y > 0).sum())
    if len(y) < MIN_TRAMOS or n_con < MIN_CON_INVERSION or len(set(grupos[y > 0])) < MIN_CARRETERAS:
        avisos.append(f"Pocos datos: {len(y)} tramos, {n_con} con inversión, en {len(set(grupos[y > 0]))} carreteras.")

    resultados = []
    candidatos = [(f"{letra}_{forma}", letra, forma) for letra in VARIABLES for forma in ("lineal", "poisson")]
    for nombre, letra, forma in candidatos:
        vs = VARIABLES[letra]
        X = matriz(filas, vs)
        residuos, rmse_cv = [], []
        for a, b in cv:                                    # índices dentro de tr
            est = nuevo(forma).fit(X[tr][a], y[tr][a])
            p = predecir(est, X[tr][b])
            rmse_cv.append(float(np.sqrt(mean_squared_error(y[tr][b], p))))
            residuos.extend(y[tr][b] - p)
        est = nuevo(forma).fit(X[tr], y[tr])
        p = predecir(est, X[te])
        resultados.append({"nombre": nombre, "variables": vs, "forma": forma, "cv_rmse_eur": float(np.mean(rmse_cv)),
                           "negativos_recortados_prueba": int((est.predict(X[te]) < 0).sum()),
                           "residuos_cv": np.array(residuos), **metricas(y[te], p)})
    # referencia: la media del entrenamiento
    media = float(y[tr].mean())
    resultados.append({"nombre": "referencia_media", "variables": [], "forma": "constante",
                       "cv_rmse_eur": float(np.mean([np.sqrt(np.mean((y[tr][b] - y[tr][a].mean()) ** 2)) for a, b in cv])),
                       "negativos_recortados_prueba": 0, "residuos_cv": None, **metricas(y[te], np.full(len(te), media))})

    elegido = min((r for r in resultados if r["nombre"] != "referencia_media"), key=lambda r: r["cv_rmse_eur"])
    ref = next(r for r in resultados if r["nombre"] == "referencia_media")
    if elegido["cv_rmse_eur"] >= ref["cv_rmse_eur"] or elegido["rmse_eur"] >= ref["rmse_eur"]:
        donde = " y ".join(d for d, malo in (("la validación cruzada", elegido["cv_rmse_eur"] >= ref["cv_rmse_eur"]),
                                             ("la prueba", elegido["rmse_eur"] >= ref["rmse_eur"])) if malo)
        avisos.append(f"El modelo elegido no mejora a la referencia (predecir siempre la media) en {donde}: "
                      "los accidentes y la IMD apenas explican dónde se ha registrado inversión.")
    if elegido["r2"] is not None and elegido["r2"] < 0.1:
        avisos.append(f"R² en prueba = {elegido['r2']:.3f}: las predicciones NO son fiables tramo a tramo.")

    # modelo final: el elegido, reentrenado con todos los tramos (entrenamiento + prueba)
    vs = elegido["variables"]
    X = matriz(filas, vs)
    final = nuevo(elegido["forma"]).fit(X, y)
    q10, q90 = np.quantile(elegido["residuos_cv"], [0.10, 0.90])   # intervalo del 80 % por los errores de validación
    for r in resultados:
        r.pop("residuos_cv")
    return {
        "modelo": final, "nombre": elegido["nombre"], "variables": vs, "forma": elegido["forma"],
        "entrenado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "n_entrenamiento": int(len(tr)), "n_prueba": int(len(te)), "n_total": int(len(y)), "n_con_inversion": n_con,
        "carreteras_entrenamiento": int(len(set(grupos[tr]))), "carreteras_prueba": int(len(set(grupos[te]))),
        "resultados": resultados, "ecuacion": ecuacion(final, vs, elegido["forma"]),
        "efectos": efectos(final, vs, filas), "intervalo_residuos": [float(q10), float(q90)],
        "rango": {v: [float(X[:, i].min()), float(X[:, i].max())] for i, v in enumerate(vs)},
        "avisos": avisos,
    }


def fiabilidad(paquete, x):
    """Fiabilidad de una predicción: 'extrapolación' si sale del rango visto al entrenar; si no, según el R² de prueba."""
    for v, valor in zip(paquete["variables"], x):
        lo, hi = paquete["rango"][v]
        if valor < lo or valor > hi:
            return "extrapolación (fuera del rango de entrenamiento)"
    r2 = next(r["r2"] for r in paquete["resultados"] if r["nombre"] == paquete["nombre"])
    return "baja" if r2 is None or r2 < 0.1 else "media" if r2 < 0.5 else "alta"
