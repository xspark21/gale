"""Modo de datos de la app: REAL (SINCA + Open-Meteo) por defecto; simulado solo con TABLERO_MODO=simulado."""
import os

import pandas as pd

from src.paths import OBS_REAL_CSV


def modo() -> str:
    return "simulado" if os.getenv("TABLERO_MODO", "real").strip().lower() == "simulado" else "real"


def cargar_real() -> pd.DataFrame:
    """Observaciones acumuladas por scripts/ingesta.py. Sin ese archivo no se inventa nada: se avisa."""
    if not OBS_REAL_CSV.exists():
        raise FileNotFoundError(
            f"No hay datos reales en {OBS_REAL_CSV}.\n"
            "  Descárgalos con:   uv run python -m scripts.ingesta\n"
            "  o usa los simulados: TABLERO_MODO=simulado uv run main.py"
        )
    return pd.read_csv(OBS_REAL_CSV, parse_dates=["hora"])
