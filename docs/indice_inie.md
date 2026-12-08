# Índice de Necesidad de Intervención Estatal (INIE)

Vista `v_tramo_inie`: una puntuación de 0 a 100 por tramo de 1 km. **Cuanto más alta, más prioridad de intervención.** Es una vista, así que se recalcula sola si cambian los datos. Los parámetros (pesos, percentil) están al principio de la vista, en el CTE `p`.

**1. Accidentalidad ponderada** (accidentes situados en el tramo; gravedad como en el resto de la BD):

`A = 10 · mortales + 5 · graves + 2 · leves`

**2. Tasa por 100 millones de vehículos·km:**

`R = A / (IMD · 365 · longitud_km) · 10⁸`

Se usa la longitud real del tramo: casi todos miden 1 km, pero el último de cada carretera es más corto (655 tramos). Con 1 km fijo, la tasa de esos tramos saldría más baja de lo real.

**3. Normalización con el percentil 95** de todos los tramos que tienen el dato. Se usa el percentil y no el máximo para que los valores extremos no aplasten al resto:

| Puntuación | Fórmula | P95 actual |
|---|---|---|
| Accidentalidad | `S_A = 100 · min(1, R / P95_R)` | 499,6 por 10⁸ veh·km |
| Tráfico | `S_T = 100 · min(1, IMD / P95_T)` | 30.247 veh/día |
| Falta de inversión | `S_I = 100 · (1 − min(1, inversión / P95_I))` | 117.569 € |

Si un percentil es 0 se usa el máximo. Si también es 0, ningún tramo destaca: S_A = S_T = 0 y S_I = 100, porque nadie ha recibido inversión.

**4. Índice:** `INIE = 0,50 · S_A + 0,30 · S_T + 0,20 · S_I`. Pesa más la seguridad vial, después los usuarios afectados y por último la inversión ya recibida.

**5. Prioridad** (umbrales provisionales): Muy alta ≥ 80 · Alta ≥ 60 · Media ≥ 40 · Baja ≥ 20 · Muy baja < 20.

**Datos que faltan.** No se convierten en cero:

| Caso | Tramos | Qué se hace |
|---|---|---|
| IMD no medida: carretera sin aforos (500 veh/día nominales) | 3.397 | sin INIE. La IMD nominal no es un dato medido, y dividir por ella dispararía la tasa de accidentalidad. Con `usar_imd_estimada = true` en el CTE `p` se incluyen |
| Carretera sin hitos kilométricos: sus accidentes no se pueden situar | 631 | sin INIE. "0 accidentes" sería falso |
| Alguna inversión del tramo sin importe publicado | 221 con INIE | S_I nulo. El INIE se calcula con S_A y S_T, repartiendo su peso (0,50/0,80 y 0,30/0,80). `calidad_dato` lo indica |
| Tramo sin ninguna inversión | 0 | inversión = 0 €. Es un dato real: no consta ninguna inversión |

Hoy tienen INIE **2.990 tramos** (2.769 completos y 221 parciales), con valores entre 1 y 75,3. La columna `calidad_dato` dice en cada tramo si el índice es completo, parcial o por qué no se ha calculado.

**Dónde está.** La vista está en `db/03_inie.sql`. La pestaña **Índice** de la web la dibuja: por carretera (media ponderada por longitud) y, desde el zoom 12, por tramo. Los datos de la pestaña los genera `app/exportar/indice.py`.
