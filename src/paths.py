import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

GEO = DATA / "geo"
COMUNAS_CSV = GEO / "comunas_chile.csv"
COMUNAS_GEOJSON = GEO / "comunas_chile.geojson"
COMUNAS_SHP_DIR = GEO / "comunas"

CATALOGO = DATA / "catalogo"
OBS_REAL_CSV = DATA / "real" / "observaciones.csv"

ESTADO = DATA / "estado"
BITACORA_JSON = Path(os.environ.get("BITACORA_PATH", ESTADO / "bitacora.json"))
SECRET_KEY_FILE = ESTADO / "secret_key"
