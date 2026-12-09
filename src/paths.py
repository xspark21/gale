"""Única fuente de rutas del proyecto. Todas son absolutas: la app ya no depende del directorio desde donde se lance.

    data/
      geo/        insumos geográficos estáticos (versionados)      comunas_chile.csv, comunas_chile.geojson
      real/       salida de scripts/ingesta.py (SINCA + Open-Meteo)    observaciones.csv
      simulado/   salida de scripts/simulacion.py (se regenera)     datos_simulados.csv, importancia_variables.csv, metricas.json
      catalogo/   catálogos de configuración (versionados)          escenarios.json
      estado/     lo que la app escribe al funcionar (no se versiona)  estado.json, bitacora.json

Cada ruta de archivo puede sobrescribirse con su variable de entorno (útil en despliegue).
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
DATA = ROOT / "data"

GEO = DATA / "geo"
COMUNAS_CSV = GEO / "comunas_chile.csv"
COMUNAS_GEOJSON = GEO / "comunas_chile.geojson"
COMUNAS_SHP_DIR = GEO / "comunas"            # shapefile original (no se versiona); solo lo leen los scripts

SIMULADO = DATA / "simulado"
DATOS_SIMULADOS_CSV = SIMULADO / "datos_simulados.csv"
IMPORTANCIA_CSV = SIMULADO / "importancia_variables.csv"
METRICAS_JSON = SIMULADO / "metricas.json"

CATALOGO = DATA / "catalogo"
ESCENARIOS_JSON = Path(os.environ.get("ESCENARIOS_PATH", CATALOGO / "escenarios.json"))

ESTADO = DATA / "estado"
ESTADO_JSON = Path(os.environ.get("ESTADO_PATH", ESTADO / "estado.json"))
BITACORA_JSON = Path(os.environ.get("BITACORA_PATH", ESTADO / "bitacora.json"))
REAL = DATA / "real"
OBS_REAL_CSV = REAL / "observaciones.csv"
