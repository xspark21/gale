from __future__ import annotations

import pandas as pd


def vectores(comunas: pd.DataFrame) -> list[list[float]]:
    """[lon, lat, km/h, rumbo] de cada comuna; el rumbo es hacia dónde va el viento, no de dónde viene."""
    if "ws" not in comunas:
        return []
    c = comunas.dropna(subset=["lat", "lon", "ws", "wd"])
    return [[round(float(lon), 3), round(float(lat), 3), round(float(ws), 1), round((float(wd) + 180) % 360)]
            for lon, lat, ws, wd in zip(c["lon"], c["lat"], c["ws"], c["wd"])]
