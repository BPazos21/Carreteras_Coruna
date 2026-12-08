# Base de datos

PostgreSQL 16 en el contenedor `db`, con SQL estándar y **sin PostGIS**: no hay columnas `geometry` ni funciones espaciales. El esquema está en `db/` (`01_tablas.sql`, `02_vistas.sql`, `03_inie.sql` y `04_prediccion.sql`, que se ejecutan en ese orden) y lo rellena el contenedor `app` (código de carga en `app/etl/`).

Otros documentos: [índice INIE](indice_inie.md) · [modelo de predicción](modelo_prediccion.md) · [fuentes de datos](fuentes.md) · [README del proyecto](../README.md).

## ¿Y la forma de las carreteras?

La BD no guarda geometrías. Para dibujar una inversión, `app` consulta en la BD qué tramos de 1 km le tocan (`inversion_tramo` → `tramos_definitiva`). Después mira en `tramos_definitiva_ign` de qué trozos del GPKG está hecho cada km y lee su forma del GPKG del IGN por su `fid_gpkg`, que es el identificador de fila en el GPKG.

Lo único con coordenadas en la BD son números normales (`numeric`):
- el centro de cada municipio (`municipios.lat/lon`);
- el inicio y el fin de cada obra de la DGT (`obras_activas.lat_desde…lon_hasta`);
- la posición estimada de cada accidente (`accidentes.lat/lon`), calculada al cargar con su punto kilométrico.

## Conectarse con DBeaver

Nueva conexión → **PostgreSQL**:

| Campo | Valor |
|---|---|
| Host | `localhost` |
| Puerto | `5432` |
| Base de datos | `carreteras` |
| Usuario | `carreteras` |
| Contraseña | la de `POSTGRES_PASSWORD` en `.env` (sin `.env`: `carreteras_local`) |

Las tablas y vistas están en el esquema **`Carreteras_Coruña`**: `carreteras → Schemas → Carreteras_Coruña → Tables`. Para ver el diagrama de relaciones: clic derecho en `Carreteras_Coruña` → *View Diagram*. El `search_path` del usuario `carreteras` apunta a ese esquema, así que las consultas no necesitan escribirlo (`SELECT * FROM municipios`). Si cambias el nombre del esquema, cámbialo también en `db/*.sql` y en `ESQUEMA` de `app/config.py`. Si ya tenías la conexión abierta de antes, haz *Refresh* (F5): las tablas han cambiado.

## Diagrama

Todo cuelga del **tramo de 1 km** (`tramos_definitiva`). Los municipios solo se relacionan con las carreteras, y las carreteras con los tramos. Las inversiones, accidentes, obras y aforos **solo** se relacionan con los tramos: su carretera y su municipio se sacan siempre a través del tramo.

```
 ┌────────────┐        ┌─────────────────────┐        ┌────────────┐
 │ municipios │1──────N│ carretera_municipio │N──────1│ carreteras │
 └────────────┘        │ (rachas de tramos)  │        └────────────┘
                       └─────────────────────┘              │1
                                                            │N
 ┌─────────────┐      ┌─────────────────┐      ┌─────────────────────┐      ┌───────────────────────┐
 │ inversiones │1────N│ inversion_tramo │N────1│  tramos_definitiva  │1────N│ tramos_definitiva_ign │
 └─────────────┘      │ (importe parte) │      │  PK tramo_id (1 km) │      │ (trozos del GPKG)     │
                      └─────────────────┘      │  + IMD del tramo    │      └───────────────────────┘
 ┌───────────────┐    ┌────────────┐           └─────────────────────┘
 │ obras_activas │1──N│ obra_tramo │N─────────1  │1   ▲1     │N
 └───────────────┘    └────────────┘             │    │      │ aforo_id (aforo del que sale la IMD)
                                                 │N   │      ▼1
                                    ┌────────────┐   ┌──┴─────┐
                                    │ accidentes │   │ aforos │  aforos.tramo_id: tramo donde se mide
                                    └────────────┘   └────────┘
```

| Relación | Tipo | Cómo |
|---|---|---|
| municipios ↔ carreteras | N:M | `carretera_municipio` (con el rango de tramos de la carretera que cae en el municipio) |
| carreteras → tramos_definitiva | 1:N | `tramos_definitiva.carretera_id` |
| tramos_definitiva → tramos_definitiva_ign | 1:N | `tramos_definitiva_ign.tramo_id` |
| inversiones ↔ tramos_definitiva | N:M | `inversion_tramo` (con la parte del importe de cada tramo) |
| obras_activas ↔ tramos_definitiva | N:M | `obra_tramo` |
| accidentes → tramos_definitiva | N:1 | `accidentes.tramo_id` (vacío si no se ha podido situar) |
| aforos → tramos_definitiva | N:1 | `aforos.tramo_id`: tramo donde se mide (vacío si no se puede situar) |
| tramos_definitiva → aforos | N:1 | `tramos_definitiva.aforo_id`: aforo del que sale la IMD del tramo |

Todas son **claves foráneas reales**. Si se borra un tramo, se borran sus filas de `inversion_tramo`, `obra_tramo` y `tramos_definitiva_ign`, y los accidentes y aforos se quedan sin tramo (`ON DELETE SET NULL`).

**¿Cómo saco el municipio de un tramo?** Con la vista `v_tramo_municipio` (une `tramos_definitiva` con `carretera_municipio` por carretera y `n_tramo`).

## Tablas

### `municipios` (93 filas)

Los 93 concellos de la provincia, sacados de `concellos_centroides.csv`.

| Columna | Tipo | Descripción |
|---|---|---|
| `municipio_id` **PK** | integer | código INE del municipio (15001 = Abegondo, 15030 = A Coruña…) |
| `nombre` | text, único | nombre oficial |
| `lat`, `lon` | numeric | centro de población: mediana de los portales del IGN del municipio. Aquí se dibuja el punto de las inversiones repartidas por municipio |

### `carreteras` (655 filas)

Una fila por carretera con código en `red_viaria.gpkg`. Las carreteras que solo aparecían en algún CSV pero no están en el IGN ya no se crean: no tendrían tramos y nada podría colgar de ellas.

| Columna | Tipo | Descripción |
|---|---|---|
| `carretera_id` **PK** | serial | |
| `codigo` | text, único | DP-7402, AC-552, N-550, AG-11… |
| `titular` | text | titular principal (el que tiene más km de la carretera): Administración General del Estado, Comunidad Autónoma, Diputación Provincial, Ayuntamiento…. Es el único titular de la BD: los tramos usan el de su carretera (red de fondo del mapa de inversión, cobertura de aforos por titular) |
| `clase` | text | Carretera convencional, Autopista libre / autovía, Autopista de peaje… (la de más km) |
| `orden` | text | Principal, Segundo orden, Tercer orden… (el de más km) |
| `longitud_km` | numeric | suma de la longitud de sus tramos **dentro de la provincia**. En autovías y autopistas cuenta las dos calzadas, así que sale aproximadamente el doble que la longitud "por eje" (AG-11: 98,8 km ≈ 2 × 49 km) |
| `n_tramos` | integer | nº de tramos de 1 km |
| `pk_inicio`, `pk_fin` | numeric | primer y último hito kilométrico del IGN en la provincia |

### `carretera_municipio`: municipios ↔ carreteras (1.195 filas)

Por qué municipios pasa cada carretera, y **qué tramos** de la carretera caen en cada uno. Cada fila es una racha de tramos seguidos de una carretera dentro de un municipio. Una carretera que sale de un municipio y vuelve a entrar tiene varias filas con ese municipio (hay 1.074 pares carretera–municipio distintos).

| Columna | Tipo | Descripción |
|---|---|---|
| `carretera_id` **PK, FK** → `carreteras` | integer | |
| `municipio_id` **FK** → `municipios` | integer | |
| `tramo_desde` **PK**, `tramo_hasta` | integer | los tramos con `n_tramo` entre estos dos números están en el municipio |

Cómo se calcula (`app/etl/red.py`): cada trozo del GPKG toma el municipio del **portal del IGN más cercano** a su punto medio (`rt_portalpk_p`; los 5 primeros dígitos de `id_vial` son el código INE). Cada tramo de 1 km toma el municipio que más metros le aporta. Comprobación: en los 2.184 accidentes situados de los que la DGT da el municipio, el del tramo coincide en el **95 %**. Los que no coinciden están junto a un límite municipal.

### `tramos_definitiva`: carreteras en tramos de 1 km (6.396 filas)

Cada carretera dividida en tramos de **1 km**; el último mide lo que sobre (una carretera de 5,6 km tiene 6 tramos: 5 de 1 km y 1 de 0,6 km). Es la tabla central: de ella cuelgan inversiones, accidentes, obras y aforos. Incluye también el tráfico de cada tramo.

Cómo se corta (`cortar_km` en `app/etl/red.py`, al leer el GPKG): los tramos del IGN de cada carretera se ordenan por `pk_estimado` (los que no tienen PK, al final), se acumula su longitud y se corta cada 1.000 m. Se usa la misma longitud que `carreteras.longitud_km`, así que en autovías también cuenta las dos calzadas.

| Columna | Tipo | Descripción |
|---|---|---|
| `tramo_id` **PK** | serial | |
| `carretera_id` **FK** → `carreteras` | integer | |
| `n_tramo` | integer | 1, 2, 3… dentro de la carretera (único junto con `carretera_id`). El tramo n empieza en el km n − 1 de la carretera |
| `calzada`, `sentido` | text | los del tramo del IGN que más metros aporta a ese km (`Única` / `Duplicada o superior`; `Doble` / `Único`). En autovías cada calzada es un tramo con sentido único: el mapa de calor de tráfico le cuenta la mitad de la IMD |
| `longitud_m` | numeric | 1000, salvo el último tramo de cada carretera |
| `pk_estimado` | numeric | media de los PK de los tramos del IGN que lo forman, ponderada por metros. Vacío si la carretera no tiene hitos kilométricos |
| `aforo_id` **FK** → `aforos` | integer | aforo del que sale la IMD (vacío en `sin aforo` y `media de la carretera`) |
| `imd` | integer | vehículos/día asignados al tramo |
| `nivel` | text | `Muy alto` (≥ 25.000), `Alto` (10.000–25.000), `Medio` (5.000–10.000), `Bajo` (1.000–5.000), `Muy bajo` (< 1.000, o sin aforo) |
| `metodo` | text | cómo se ha obtenido la IMD (ver abajo) |

| `metodo` | Tramos | Cómo se obtiene la IMD |
|---|---|---|
| `aforo en el tramo` | 1.733 | el PK del tramo cae dentro de un tramo del Ministerio, o a menos de 1 km de una estación de la Xunta |
| `aforo más cercano` | 1.257 | aforo más cercano por PK **en la misma carretera** |
| `media de la carretera` | 9 | la carretera tiene aforos, pero el tramo no tiene `pk_estimado` |
| `sin aforo` | 3.397 | la carretera no tiene ningún aforo público. **IMD = 500 veh/día nominal y nivel "Muy bajo"**: es una estimación, no un dato medido |

Cobertura: el 49 % de los km de la red tiene un aforo real (Estado 77 %, Xunta 74 %, Deputación 0 %). Por carreteras, 96 de 655 tienen al menos un aforo: son pocas en número, pero son las de más tráfico.

### `tramos_definitiva_ign`: de qué está hecho cada km (50.230 filas)

Trozos del GPKG (`rt_tramo_vial`) que forman cada tramo de 1 km. **Es necesaria aunque no sea una relación entre datos**: la BD no guarda geometrías, y esta tabla es la única forma de saber qué dibujar para cada tramo. Sin ella el mapa no podría pintar ni los tramos, ni las inversiones, ni el tráfico.

| Columna | Tipo | Descripción |
|---|---|---|
| `tramo_id` **PK, FK** → `tramos_definitiva` | integer | |
| `fid_gpkg` **PK** | bigint | `fid` de la fila en `red_viaria.gpkg` |
| `metros` | numeric | metros de ese trozo que caen en este km |
| `principal` | boolean | un trozo que cruza el límite entre dos km está en los dos; `principal` marca aquel donde tiene más metros. El mapa de tráfico y los accidentes usan el principal |

### `inversiones` (571 filas)

Una fila por actuación. Junta los dos CSV, que comparten casi todas las columnas:

- **Datos oficiales** (8 filas): `obras_contratos_carreteras_interurbanas_acoruna_*.csv` (BOP, BOE, TED…). **Los contratos oficiales que citan un tramo kilométrico (PK) en su objeto no se cargan** (4 en el CSV actual: DP-7402, DP-7804, DP-1103 y la expropiación de la AC-552). Son los de `tipo_fuente = 'Boletín oficial / contratación pública'` (o `'Plataforma de Contratación'` si se añade el CSV de PLACSP).
- **Datos ampliados** (563 filas): `inversiones_prensa_portais_acoruna_*.csv` (Plan Único, plenos, prensa…). Son todos los demás `tipo_fuente`.

| Columna | Descripción |
|---|---|
| `inversion_id` **PK** | serial |
| `tipo_fuente` | tipo de fuente: Portal Plan Único, Acordo de pleno, Nota de prensa, Boletín oficial… (de aquí sale si el dato es oficial o ampliado) |
| `fuente`, `url` | fuente concreta y enlace |
| `fecha` | **date**: fecha de publicación. **Vacía** cuando la fuente solo da el año |
| `ejercicio` | año de la inversión (siempre relleno) |
| `importe_eur` | importe en euros (vacío en las inversiones que no lo publican) |
| `reparto` | cómo se ha repartido entre los tramos (ver `inversion_tramo`). El modelo de predicción lo usa: solo cuenta como inversión del tramo la de reparto `pk` o `carretera` |

La descripción de la obra, el organismo, el estado, etc. no se guardan: están en el CSV y en la página de la fuente (`url`).

La inversión **no** tiene carretera ni municipio: se sacan de sus tramos. Al cargar, los nombres de carretera y de municipio y el texto del objeto del CSV (de donde salen los PK, `PQ 0+000 ao 2+543` → 0.000 – 2.543) solo se usan para elegir esos tramos.

#### Limpieza que hace `app` al cargar

Los CSV no se modifican. La limpieza se hace al meter los datos en la BD (`app/etl/limpieza.py`):

| Columna | Antes (texto de la fuente) | Ahora |
|---|---|---|
| `fecha` | texto: "2026-11-06" o solo "2025" | `date`. Vacía si solo había año (el año ya está en `ejercicio`) |

### `inversion_tramo`: reparto de cada inversión (45.146 filas)

Tramos de 1 km de cada inversión, con **el importe repartido a partes iguales**: 5 M€ en una carretera de 5 tramos son 1 M€ por tramo. Las partes tienen 4 decimales y el último tramo se queda el resto, así que la suma de las partes es exactamente el importe de la inversión.

| Columna | Descripción |
|---|---|
| `inversion_id` **PK, FK** → `inversiones` | |
| `tramo_id` **PK, FK** → `tramos_definitiva` | |
| `importe_eur` | parte del importe que toca a este tramo (vacío si la inversión no publica importe) |

Qué tramos le tocan a cada inversión (`inversiones.reparto`):

| `reparto` | Inversiones | Tramos |
|---|---|---|
| `pk` | 30 | los de su carretera entre los PK que cita el objeto (los PK no se guardan) |
| `carretera` | 17 | todos los de su carretera (no cita PK, o no se puede recortar) |
| `municipio` | 521 | no nombra ninguna carretera del IGN (obras municipales del Plan Único…): **todos los tramos de carretera de sus municipios** |
| `ninguno` | 3 | contratos estatales supraprovinciales o sin carretera ni municipio reconocible: no se reparten |

### `obras_activas` (20 filas) y `obra_tramo` (299 filas): incidencias

Obras activas de la DGT, del CSV `datos/fuentes/dgt/dgt_obras_carreteras_acoruna_*.csv` (el más reciente). Todas son obras (`roadworks`) en estado activo. Su carretera y sus municipios se sacan de sus tramos (`obra_tramo`: los tramos de su carretera entre `pk_desde` y `pk_hasta`). Si un registro DATEX II (`registro_id` del CSV) sale repetido, se carga una sola vez; el id no se guarda en la BD.

| Columna | Descripción |
|---|---|
| `obra_id` **PK** | serial |
| `pk_desde`, `pk_hasta` | km de inicio y fin (km). Su orden da el sentido de la obra: con él se ordenan el municipio de inicio y el de fin |
| `lat_desde`, `lon_desde`, `lat_hasta`, `lon_hasta` | coordenadas de inicio y fin que da la DGT (el mapa pone el punto en medio) |
| `inicio`, `fin` | timestamptz |

### `accidentes` (5.257 filas): incidencias

Accidentes con víctimas de la provincia en 2022–2024, de los microdatos de la DGT (`datos/fuentes/dgt/accidentes_dgt_acoruna_*.csv`; fuente y extracción en [fuentes.md](fuentes.md#dgt-accidentes-y-obras)).

| Columna | Descripción |
|---|---|
| `accidente_id` **PK** | serial |
| `id_dgt`, `anio` (únicos juntos) | número del accidente en el fichero de la DGT de ese año |
| `anio`, `mes`, `dia_semana`, `hora` | cuándo. **La DGT no publica el día del mes** |
| `tramo_id` **FK** → `tramos_definitiva` | tramo de 1 km donde cae. Su única relación: carretera y municipio se sacan del tramo |
| `via_dgt` | vía según la DGT: código de carretera ("AC-552") o calle / "No inventariada". Es texto, no una relación; sirve para saber qué vía era en los accidentes sin tramo |
| `km` | punto kilométrico |
| `lat`, `lon` | posición estimada en el mapa (ver abajo); vacíos si no se puede situar |
| `tipo_accidente` | Fronto-lateral, Por alcance, Salida de la vía…, Atropello… |
| `fallecidos`, `heridos_graves`, `heridos_leves` | víctimas **a 30 días** |
| `vehiculos` | vehículos implicados |

**Cómo se sitúan en el mapa.** La DGT no da coordenadas. Para cada accidente con carretera y PK, `app` (en `app/etl/accidentes.py`) hace dos pasos:
1. Interpola el PK entre los dos hitos kilométricos del IGN que lo rodean.
2. Ajusta el punto a la línea de la carretera: toma el trozo del GPKG de esa carretera más cercano, a menos de 1 km, y guarda su tramo de 1 km.

Resultado: 2.713 accidentes situados en un tramo. **2.544 no tienen tramo** y por tanto no tienen ninguna relación: 2.400 son de calles y vías no inventariadas (no son carreteras de la red) y 144 de carreteras sin hitos kilométricos en el IGN. Siguen en la tabla, con `tramo_id` y `lat` vacíos y la vía en `via_dgt`.

La **gravedad** no se guarda porque se deduce de las víctimas: *Mortal* si hay fallecidos, *Grave* si hay heridos graves y *Leve* en otro caso.

### `aforos`: datos de tráfico publicados (341 filas)

Datos de `datos/fuentes/trafico` (fuentes y extracción en [fuentes.md](fuentes.md#tráfico-imd)). La **IMD** es la intensidad media diaria: vehículos al día, sumando los dos sentidos.

| Fuente | Filas | Qué es |
|---|---|---|
| Ministerio de Transportes, 2022 | 201 | tramos de la Red del Estado con su IMD, de un PK a otro (`pk_inicio` < `pk_fin`) |
| Xunta de Galicia, 2025 | 140 | estaciones de aforo de la Rede Autonómica (`pk_inicio` = `pk_fin`). Se descartan 48 estaciones de autovías AG/CG/VG de otras provincias, porque su PK queda fuera del tramo coruñés |
| Deputación da Coruña | 0 | **no publica aforos** de sus carreteras DP- |

| Columna | Descripción |
|---|---|
| `aforo_id` **PK** | serial |
| `tramo_id` **FK** → `tramos_definitiva` | tramo de 1 km donde se mide: el de su carretera con el PK más cercano al centro del aforo. **Vacío en 7 aforos** cuya carretera no tiene hitos kilométricos en el IGN (no se puede saber en qué km están; su IMD sí se usa, como `media de la carretera`) |
| `fuente`, `anio` | `Ministerio de Transportes` 2022 o `Xunta de Galicia` 2025 |
| `pk_inicio`, `pk_fin` | tramo del Ministerio; en las estaciones de la Xunta los dos son el PK de la estación |
| `imd` | vehículos/día |
| `pct_pesados` | % de camiones y autobuses (vehículos pesados/día = `imd · pct_pesados / 100`) |

## Vistas

| Vista | Qué muestra |
|---|---|
| `v_tramo_municipio` | municipio de cada tramo (a través de `carretera_municipio`) |
| `v_tramo_indicadores` | por tramo de 1 km: carretera, municipio, IMD, inversión repartida, nº de inversiones, accidentes y víctimas, obras activas. Es la tabla para analizar |
| `v_tramo_inie` | **Índice de Necesidad de Intervención Estatal** de cada tramo (0–100) con sus componentes. Ver [indice_inie.md](indice_inie.md) |
| `v_inversion_por_carretera` | por carretera: nº de inversiones, importe (suma de las partes de sus tramos) y €/km |
| `v_inversion_por_municipio` | por municipio: nº de inversiones e importe (suma de las partes de sus tramos) |
| `v_accidentes_por_carretera` | por carretera: accidentes, mortales, víctimas, accidentes por km e IMD media |
| `v_trafico_por_carretera` | por carretera: IMD media (veh/día, ponderada por longitud), IMD máxima y % de km con aforo real |

Las vistas por carretera no llevan el titular: está en `carreteras.titular` (únelas por `carretera_id`).

### Tablas del modelo de predicción

`modelos_inversion` y `prediccion_inversion`: ver [modelo_prediccion.md](modelo_prediccion.md).

## Consultas de ejemplo

```sql
-- Predicción frente a inversión registrada: dónde más falta según el modelo
SELECT c.codigo, t.n_tramo, p.inversion_estimada_eur, p.inversion_historica_eur, p.diferencia_eur, p.fiabilidad
FROM prediccion_inversion p JOIN tramos_definitiva t USING (tramo_id) JOIN carreteras c USING (carretera_id)
ORDER BY p.diferencia_eur DESC NULLS LAST LIMIT 20;

-- Tramos con más necesidad de intervención
SELECT carretera, n_tramo, inie, prioridad, s_accidentalidad, s_trafico, s_inversion, calidad_dato
FROM v_tramo_inie WHERE inie IS NOT NULL ORDER BY inie DESC LIMIT 20;

-- Indicadores por tramo de 1 km: dónde hay accidentes y cuánto se invierte
SELECT carretera, n_tramo, municipio, imd, round(inversion_eur) AS inversion_eur, accidentes, fallecidos
FROM v_tramo_indicadores
WHERE accidentes > 0
ORDER BY accidentes DESC, inversion_eur
LIMIT 20;

-- Inversiones de un municipio (las que tienen algún tramo en él) y la parte que le toca
SELECT i.inversion_id, i.fuente, i.url, i.importe_eur, round(sum(it.importe_eur), 2) AS parte_en_el_municipio
FROM inversiones i
JOIN inversion_tramo it   USING (inversion_id)
JOIN v_tramo_municipio tm USING (tramo_id)
JOIN municipios m         USING (municipio_id)
WHERE m.nombre = 'Carballo'
GROUP BY i.inversion_id ORDER BY parte_en_el_municipio DESC;

-- Tramos de una carretera con su inversión, tráfico y accidentes
SELECT n_tramo, municipio, pk_estimado, imd, round(inversion_eur) AS inversion_eur, accidentes
FROM v_tramo_indicadores WHERE carretera = 'AC-552' ORDER BY n_tramo;

-- Municipios por los que pasa una carretera y cuántos km tiene en cada uno
SELECT m.nombre, sum(cm.tramo_hasta - cm.tramo_desde + 1) AS tramos
FROM carretera_municipio cm JOIN carreteras c USING (carretera_id) JOIN municipios m USING (municipio_id)
WHERE c.codigo = 'AC-552' GROUP BY m.nombre ORDER BY tramos DESC;

-- Km de red e inversión por titular
SELECT c.titular, round(sum(c.longitud_km)) AS km_red, round(sum(v.importe_eur)) AS importe_eur
FROM carreteras c
LEFT JOIN v_inversion_por_carretera v USING (carretera_id)
GROUP BY c.titular ORDER BY km_red DESC NULLS LAST;

-- Tráfico frente a inversión: euros invertidos por cada 1.000 vehículos/día
SELECT t.codigo, t.imd_media, v.importe_eur, round(v.importe_eur / (t.imd_media / 1000)) AS eur_por_mil_veh
FROM v_trafico_por_carretera t
JOIN v_inversion_por_carretera v USING (carretera_id)
WHERE t.pct_km_con_aforo > 0
ORDER BY eur_por_mil_veh DESC;

-- Carreteras con más accidentes y su tráfico
SELECT codigo, accidentes, mortales, fallecidos, imd_media FROM v_accidentes_por_carretera LIMIT 10;
```

## Limitaciones conocidas

- La forma de los tramos depende del GPKG: `tramos_definitiva_ign.fid_gpkg` es el `fid` de `red_viaria.gpkg`. Si se sustituye el GPKG por otra versión, hay que recargar (`/api/recargar`).
- Los tramos de 1 km se cortan siguiendo el orden de los PK; en autovías mezclan las dos calzadas y en las carreteras sin hitos kilométricos el orden es aproximado.
- El municipio de cada tramo se estima con el portal del IGN más cercano (95 % de acierto frente al municipio de la DGT); falla en algunos tramos junto a un límite municipal.
- Las inversiones repartidas por municipio se reparten entre **todos** los tramos de carretera del municipio, aunque la obra real sea en una calle o un camino que no está en la red. Es un reparto, no su ubicación real.
- Los hitos kilométricos (`rt_portalpk_p`) no están en la BD. `app` los usa al cargar y guarda en `carreteras` solo el primero y el último.
- `carreteras.longitud_km` suma las dos calzadas en autovías y autopistas (ver arriba).
- Accidentes: solo los que tienen víctimas, sin día del mes y con la posición estimada por el PK (no es la coordenada real). Los 2.544 sin tramo no tienen ninguna relación. Tampoco se guarda ya el municipio que daba la DGT: el municipio sale del tramo.
- Tráfico: los años no coinciden (Estado 2022, Xunta 2025), y la IMD de una estación se extiende a los tramos cercanos de su misma carretera. Los 500 veh/día de las carreteras `sin aforo` son una estimación de "tráfico muy bajo", no un dato medido.
- Las credenciales de `.env` son de desarrollo. El puerto 5432 solo se abre en `127.0.0.1`.
