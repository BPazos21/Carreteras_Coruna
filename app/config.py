"""Configuración: rutas de entrada (montadas por docker compose), conexión y constantes."""
import os
from datetime import date

# ---- conexión y arranque
DSN = os.environ.get("DATABASE_URL")                 # la define docker-compose.yml; util.conectar() avisa si falta
RECARGAR = os.environ.get("RECARGAR", "0") == "1"   # 1 = vaciar las tablas y volver a cargar al arrancar
ESQUEMA = "Carreteras_Coruña"                       # esquema de PostgreSQL con las tablas (lo crea db/01_tablas.sql)

# ---- ficheros de entrada (solo lectura)
# datos/fuentes del proyecto, montada en /fuentes (ver docker-compose.yml y docs/fuentes.md)
FUENTES = "/fuentes"
GPKG = f"{FUENTES}/ign/red_viaria.gpkg"             # red viaria IGN-CNIG
CENTROIDES = f"{FUENTES}/ign/concellos_centroides.csv"   # código INE y centro de población de cada concello
INVERSION = f"{FUENTES}/inversion"                  # inversiones (oficiales y ampliadas)
TRAFICO = f"{FUENTES}/trafico"                      # aforos de tráfico
INCIDENCIAS = f"{FUENTES}/dgt"                      # accidentes con víctimas y obras activas (DGT)
MODELOS = "/modelos"                                # modelo de predicción entrenado (volumen persistente)

# ---- antigüedad máxima de los datos
# Solo se cargan datos de los últimos 5 años. Cada registro se compara por el INICIO de su periodo
# (fecha exacta si la hay; si no, el 1 de su mes o el 1 de enero de su año), así nada es más antiguo que el límite.
ANTIGUEDAD_MAX_ANIOS = 5


def fecha_minima(hoy=None):
    """Fecha más antigua admitida: hoy menos ANTIGUEDAD_MAX_ANIOS años (el 29 de febrero pasa al 28)."""
    hoy = hoy or date.today()
    try:
        return hoy.replace(year=hoy.year - ANTIGUEDAD_MAX_ANIOS)
    except ValueError:
        return hoy.replace(year=hoy.year - ANTIGUEDAD_MAX_ANIOS, day=28)


# ---- base de datos
TABLAS = ("municipios", "carreteras", "carretera_municipio", "tramos_definitiva", "tramos_definitiva_ign",
          "inversiones", "inversion_tramo", "obras_activas", "obra_tramo", "accidentes", "aforos",
          "prediccion_inversion")

# ---- red viaria
FILTRO_CODIGO = "nombre GLOB '[A-Z]*-[0-9]*'"       # tramos del IGN con código de carretera
TITULARES_RED_BASE = ("Administración General del Estado", "Comunidad Autónoma", "Diputación Provincial")

# ---- inversiones
# tipo_fuente de los datos "oficiales" (el resto son datos ampliados)
TIPOS_FUENTE_OFICIAL = ("Boletín oficial / contratación pública", "Plataforma de Contratación")

# ---- tráfico
IMD_SIN_AFORO = 500          # veh/día nominal para carreteras sin ningún aforo público (dato estimado, no medido)
DIST_AFORO_EN_TRAMO = 1.0    # km: una estación a menos de esta distancia (en PK) se considera "en el tramo"
NIVELES = [(25000, "Muy alto"), (10000, "Alto"), (5000, "Medio"), (1000, "Bajo"), (0, "Muy bajo")]
CELDA = 0.002                # grados (~200 m) de las celdas del mapa de calor de tráfico
