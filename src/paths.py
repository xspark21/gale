import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

GEO = DATA / "geo"
COMUNAS_CSV = GEO / "comunas_chile.csv"
COMUNAS_GEOJSON = GEO / "comunas_chile.geojson"
PAIS_GEOJSON = GEO / "comunas_chile_pais.geojson"
RELIEVE = GEO / "relieve.npz"
COMUNAS_SHP_DIR = GEO / "comunas"

CATALOGO = DATA / "catalogo"
OBS_DB = Path(os.environ.get("TC_OBS_DB", DATA / "real" / "observaciones.sqlite3"))
PRONOSTICO_DB = Path(os.environ.get("TC_PRONOSTICO_DB", DATA / "real" / "pronostico.sqlite3"))

ESTADO = DATA / "estado"
BITACORA_DB = Path(os.environ.get("TC_BITACORA_DB", ESTADO / "bitacora.sqlite3"))
RESPALDOS = DATA / "respaldos"
SECRET_KEY_FILE = ESTADO / "secret_key"
DESCARGAS_JSONL = ESTADO / "descargas.jsonl"
