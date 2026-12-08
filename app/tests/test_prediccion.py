"""Pruebas del modelo de predicción con datos FICTICIOS (no usan la base de datos).

    docker compose exec app python3 -m unittest discover -v -s app/tests -t .

Comprueban el mecanismo (entrenamiento, predicción, unidades, ausencia de fugas), no la calidad del modelo real:
con datos ficticios en los que la inversión SÍ crece con los accidentes y el tráfico, el modelo debe aprenderlo.
Si con los datos reales no lo hace, es porque los datos no lo justifican (no se fuerza ninguna relación).
"""
import unittest

import numpy as np

from ..analitica.prediccion import datos, modelo


def tramo(mortales, graves, leves, imd, km=1.0, carretera=1, inversion=None, tramo_id=0):
    return datos.caracteristicas({"tramo_id": tramo_id, "carretera_id": carretera, "km": km, "km_completo": km == 1.0,
                                  "accidentes_mortales": mortales, "accidentes_graves": graves, "accidentes_leves": leves,
                                  "trafico_imd": imd, "inversion_historica": inversion})


def datos_ficticios(n_carreteras=60, por_carretera=30, semilla=1):
    """Inversión (€/km) que crece con los accidentes graves/mortales y con la IMD, con ruido y muchos ceros."""
    rng = np.random.default_rng(semilla)
    filas, i = [], 0
    for c in range(n_carreteras):
        imd_carretera = rng.lognormal(8.5, 0.8)
        for _ in range(por_carretera):
            m, g, l = rng.poisson(0.05), rng.poisson(0.15), rng.poisson(0.8)
            imd = max(100.0, imd_carretera * rng.lognormal(0, 0.2))
            esperado = np.exp(7 + 0.9 * m + 0.4 * g + 0.05 * l + 0.4 * np.log(imd / 1000))
            inv = float(esperado * rng.gamma(2, 0.5)) if rng.random() < 0.4 else 0.0
            filas.append(tramo(int(m), int(g), int(l), float(imd), carretera=c, inversion=inv, tramo_id=i))
            i += 1
    return filas


def prediccion(paquete, **x):
    f = tramo(**x)
    return float(modelo.predecir(paquete["modelo"], modelo.matriz([f], paquete["variables"]))[0])


class PruebasModelo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.filas = datos_ficticios()
        cls.paquete = modelo.entrenar(cls.filas)

    def test_mas_accidentes_graves_o_mortales_mas_prediccion(self):
        base = dict(mortales=0, graves=0, leves=1, imd=5000)
        p0 = prediccion(self.paquete, **base)
        self.assertGreater(prediccion(self.paquete, **dict(base, mortales=1)), p0)
        self.assertGreater(prediccion(self.paquete, **dict(base, graves=1)), p0)
        self.assertGreater(prediccion(self.paquete, **dict(base, mortales=2)), prediccion(self.paquete, **dict(base, mortales=1)))

    def test_el_trafico_influye(self):
        base = dict(mortales=0, graves=1, leves=1)
        bajo, alto = prediccion(self.paquete, imd=1000, **base), prediccion(self.paquete, imd=20000, **base)
        self.assertNotAlmostEqual(bajo, alto, delta=1.0)
        self.assertGreater(alto, bajo)   # en estos datos ficticios la inversión crece con la IMD

    def test_predicciones_no_negativas(self):
        rng = np.random.default_rng(7)
        casos = [tramo(int(rng.integers(0, 5)), int(rng.integers(0, 10)), int(rng.integers(0, 30)), float(rng.uniform(1, 200000)))
                 for _ in range(2000)] + [tramo(0, 0, 0, 1.0), tramo(50, 50, 50, 1.0)]
        for nombre, forma in (("elegido", None), ("lineal", "lineal")):
            est = self.paquete["modelo"] if forma is None else None
            vs = self.paquete["variables"]
            if forma:   # una regresión lineal con pendiente negativa daría negativos sin el recorte
                vs = modelo.VARIABLES["A"]
                y = np.array([1e5 - 5e4 * f["accidentes_mortales"] for f in self.filas])
                est = modelo.nuevo("lineal").fit(modelo.matriz(self.filas, vs), y)
            p = modelo.predecir(est, modelo.matriz(casos, vs))
            self.assertTrue(np.all(p >= 0), nombre)

    def test_unidades_euros_por_km(self):
        # se entrena solo con tramos de 1 km completos: el objetivo (€ del tramo) es €/km
        self.assertFalse(datos.de_entrenamiento(tramo(0, 0, 1, 5000, km=0.4, inversion=1000.0)))
        self.assertTrue(datos.de_entrenamiento(tramo(0, 0, 1, 5000, km=1.0, inversion=1000.0)))
        # la escala de la predicción es la del objetivo, en euros (no en miles, aunque se ajuste en miles)
        y = np.array([f["inversion_historica"] for f in self.filas])
        p = modelo.predecir(self.paquete["modelo"], modelo.matriz(self.filas, self.paquete["variables"]))
        self.assertAlmostEqual(p.mean() / y.mean(), 1.0, delta=0.25)

    def test_no_usa_la_inversion_del_tramo(self):
        for vs in modelo.VARIABLES.values():
            self.assertNotIn("inversion_historica", vs)
            self.assertNotIn("inversion_total", vs)
        a = tramo(1, 1, 1, 8000, inversion=0.0)
        b = tramo(1, 1, 1, 8000, inversion=9e9)
        X = modelo.matriz([a, b], self.paquete["variables"])
        pa, pb = modelo.predecir(self.paquete["modelo"], X)
        self.assertEqual(pa, pb)

    def test_sin_fuga_entre_entrenamiento_y_prueba(self):
        y = np.array([f["inversion_historica"] for f in self.filas])
        g = np.array([f["carretera_id"] for f in self.filas])
        tr, te = modelo.particiones(y, g)[0]
        self.assertFalse(set(g[tr]) & set(g[te]), "una carretera en entrenamiento y en prueba")
        self.assertFalse(set(tr) & set(te))
        self.assertAlmostEqual(len(te) / len(y), 0.2, delta=0.05)
        for a, b in modelo.particiones(y[tr], g[tr]):     # validación cruzada: también por carretera
            self.assertFalse(set(g[tr][a]) & set(g[tr][b]))
        self.assertEqual(self.paquete["n_entrenamiento"] + self.paquete["n_prueba"], len(self.filas))

    def test_datos_ausentes_no_son_cero(self):
        sin_imd = tramo(0, 0, 1, None)
        self.assertIsNone(sin_imd["tasa_accidentalidad"])
        self.assertFalse(datos.predecible(sin_imd))
        sin_accidentes = tramo(None, None, None, 5000)
        self.assertIsNone(sin_accidentes["accidentalidad_ponderada"])
        self.assertFalse(datos.predecible(sin_accidentes))
        self.assertIsNone(tramo(1, 0, 0, 0)["tasa_accidentalidad"])     # IMD 0: sin división por cero
        self.assertFalse(datos.de_entrenamiento(tramo(0, 0, 1, 5000, inversion=None)))

    def test_formulas_de_las_caracteristicas(self):
        f = tramo(1, 2, 3, 10000)
        self.assertEqual(f["accidentalidad_ponderada"], 10 * 1 + 5 * 2 + 2 * 3)
        self.assertAlmostEqual(f["tasa_accidentalidad"], 26 / (10000 * 365) * 1e8)


if __name__ == "__main__":
    unittest.main()
