from __future__ import annotations

import pandas as pd

from src.dominio.aqi import POLLUTANTS

GUIA_O3 = POLLUTANTS["o3"][1]


def recientes(df: pd.DataFrame, horas: int = 8) -> pd.DataFrame:
    """Media de O₃ y NO₂ en las últimas `horas` de cada estación; NaN si no los mide."""
    ultimas = df.sort_values("timestamp").groupby("estacion").tail(horas)
    medias = ultimas.groupby("estacion")[["o3", "no2"]].mean()
    lugar = df.drop_duplicates("estacion", keep="last").set_index("estacion")[["lat", "lon", "comuna"]]
    return lugar.join(medias).reset_index()
