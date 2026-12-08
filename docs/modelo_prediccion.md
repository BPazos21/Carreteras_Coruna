# Predicción de inversión (modelo de Machine Learning)

Independiente del INIE. Código en `app/analitica/prediccion/` (Python + scikit-learn). Estima la inversión de cada tramo, en **€ por tramo de 1 km**, a partir de sus accidentes y su IMD.

**Qué predice.** Aprende de la inversión **registrada** (2025–2026), así que lo que predice es la **inversión histórica esperada** para un tramo con esos accidentes y ese tráfico. **No es la inversión técnicamente necesaria**: no hay datos de necesidades técnicas ni de presupuestos de rehabilitación de los que aprenderla.

**Datos** (`app/analitica/prediccion/datos.py`):

| Variable | De dónde sale | Ausente si… |
|---|---|---|
| `accidentes_mortales/graves/leves` | accidentes 2022–2024 situados en el tramo (`v_tramo_inie`) | la carretera no tiene hitos kilométricos |
| `trafico_imd` (veh/día) | `tramos_definitiva.imd` | no está medida (`sin aforo`: los 500 nominales **no** se usan) |
| `accidentalidad_ponderada` | 10·mortales + 5·graves + 2·leves | falta algún recuento |
| `tasa_accidentalidad` | ponderada / (IMD · 365 · km) · 10⁸ | IMD ausente o 0 |
| objetivo: inversión (€) | `inversion_tramo` de las inversiones con reparto `pk` o `carretera` | alguna sin importe publicado |

Las inversiones repartidas por municipio **no** son objetivo: ese reparto es un supuesto, no una correspondencia fiable entre tramo e inversión. 0 € significa que no consta ninguna inversión en su carretera. Solo se entrena con tramos de 1 km completos (2.857, de los que 806 tienen inversión), y se predice para todos los que tienen los datos (2.990).

**Modelos.** A (mortales, graves, leves, IMD) y B (ponderada, tasa, IMD), cada uno como regresión lineal múltiple (los negativos se recortan a 0) y como regresión lineal generalizada de Poisson, `inversión = exp(b0 + Σ bi·xi)`. La de Poisson no puede ser negativa por construcción y admite objetivos 0, a diferencia de tomar el logaritmo de la inversión. La referencia es predecir siempre la media.

**Sin fugas.** La inversión del tramo nunca es una entrada. La división 80/20 es **por carretera** (`StratifiedGroupKFold`): una misma obra se reparte entre tramos contiguos, y no pueden quedar a ambos lados. El modelo se elige con validación cruzada (5 particiones por carretera) **dentro** del entrenamiento, y la prueba se usa una sola vez. Las variables (2022–2024) son anteriores al objetivo (2025–2026). Solo hay un corte temporal, así que no cabe una división por años.

**Resultado actual (entrenamiento del 7/12/2026).** Gana A · lineal, pero **no mejora a la referencia** en la validación cruzada (RMSE 20.633 € frente a 20.403 €). En la prueba (554 tramos de 14 carreteras no vistas) da R² = −0,88, MAE = 5.093 € y RMSE = 6.614 € por tramo. El MAPE no se calcula, porque la mayoría de los objetivos son 0. Conclusión: **los accidentes y la IMD no explican dónde se ha registrado inversión**, y las predicciones no son fiables tramo a tramo. Los coeficientes de accidentes graves, mortales e IMD salen negativos: la inversión registrada se concentra en carreteras de tráfico medio. No se fuerza ninguna relación.

## Tabla `modelos_inversion`

Una fila por candidato y entrenamiento, con su evaluación: `entrenamiento` (fecha), `nombre`, `variables`, `seleccionado`, `n_entrenamiento`, `n_prueba`, `cv_rmse_eur` (con él se elige), `r2`, `mae_eur`, `rmse_eur`, `mape_pct` (vacío si no es válido), `coeficientes` (la ecuación del elegido) y `nota` (avisos). No se vacía al recargar los datos: es el historial.

## Tabla `prediccion_inversion`

Una fila por tramo con predicción: `tramo_id` (**PK, FK** → `tramos_definitiva`), `modelo`, `modelo_entrenado`, `fecha_calculo`, `inversion_estimada_eur_km`, `inversion_estimada_eur` (€/km · longitud), `intervalo_inf_eur`/`intervalo_sup_eur` (intervalo del 80 % según los errores de validación), `fiabilidad` (`baja`/`media`/`alta` según el R² de prueba, o `extrapolación` si el tramo sale del rango visto al entrenar), `inversion_historica_eur` (la registrada en su carretera, **solo para comparar**) y `diferencia_eur` (estimada − registrada: > 0 falta, < 0 sobra).

**Uso.** El modelo entrenado se guarda en `/modelos/modelo_inversion.joblib` (volumen Docker `modelos`) y no se reentrena al arrancar: solo predice. Para reentrenar con datos nuevos: `curl -X POST http://localhost:8080/api/reentrenar` o `docker compose exec app python3 -m app.analitica.prediccion entrenar`, y después `/api/recalcular`. Pruebas con datos ficticios: `docker compose exec app python3 -m unittest discover -v -s app/tests -t .`.

**Dónde está.** Código en `app/analitica/prediccion/`, tablas en `db/04_prediccion.sql`, pruebas en `app/tests/test_prediccion.py`. La pestaña **Predicción (orientativo)** de la web la dibuja con los datos de `app/exportar/prediccion.py`.
