# Imagen con GDAL (para leer el GPKG del IGN) + el driver de PostgreSQL para Python + scikit-learn (modelo de predicción)
FROM ghcr.io/osgeo/gdal:ubuntu-small-3.9.2

RUN apt-get update \
 && apt-get install -y --no-install-recommends python3-psycopg2 python3-sklearn \
 && rm -rf /var/lib/apt/lists/*

# el código es el paquete "app": /srv/app/{servidor.py, config.py, util.py, etl/, analitica/, exportar/, tests/}
WORKDIR /srv
COPY . app/

EXPOSE 8000
CMD ["python3", "-m", "app"]
