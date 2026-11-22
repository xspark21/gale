"""Capa de datos compartida por todas las páginas.

Hoy genera datos simulados. Para producción reemplaza `load_data()` por una lectura
de tu API / base de datos que devuelva un DataFrame con las mismas columnas.
"""
from __future__ import annotations

from datetime import datetime
from functools import lru_cache

import numpy as np
import pandas as pd

from src.aqi import pm25_to_aqi
from src.stats import dew_point

STATIONS = [
    ("Parque O'Higgins", -33.4642, -70.6608), ("Las Condes", -33.3767, -70.5232),
    ("Pudahuel", -33.4378, -70.7506), ("Cerrillos", -33.4997, -70.7153),
    ("El Bosque", -33.5469, -70.6664), ("La Florida", -33.5164, -70.5881),
    ("Puente Alto", -33.5911, -70.5944), ("Quilicura", -33.3653, -70.7486),
    ("Independencia", -33.4222, -70.6511), ("Talagante", -33.6731, -70.9531),
]
DEFAULT_STATION = STATIONS[0][0]

# Variables meteorológicas: clave, nombre, unidad, decimales
CLIMA_ROWS = [
    ("temp", "Temperatura", "°C", 1),
    ("humedad", "Humedad relativa", "%", 0),
    ("rocio", "Punto de rocío", "°C", 1),
    ("viento", "Viento", "km/h", 1),
    ("presion", "Presión", "hPa", 1),
    ("precip", "Precipitación", "mm", 1),
]

NUMERIC = ["temp", "humedad", "rocio", "viento", "precip", "presion", "pm25", "pm10", "o3", "no2", "so2", "co", "aqi"]
HOURS = 48
ALERT_AQI = 100  # ICA sobre el cual una estación se considera en alerta


@lru_cache(maxsize=4)
def load_data(minute_key: str) -> pd.DataFrame:
    """Genera 48 h de mediciones horarias por estación (cacheado por minuto)."""
    now = datetime.fromisoformat(minute_key).replace(minute=0, second=0)
    times = pd.date_range(end=now, periods=HOURS, freq="h")
    hour = times.hour.to_numpy()
    rng = np.random.default_rng(int(now.timestamp()) // 3600)
    frames = []
    for i, (name, lat, lon) in enumerate(STATIONS):
        diurnal = np.sin((hour - 9) / 24 * 2 * np.pi)
        traffic = np.exp(-((hour - 8) ** 2) / 6) + np.exp(-((hour - 20) ** 2) / 8)
        west = 1.0 + (lon < -70.68) * 0.35 + (i % 3) * 0.1
        temp = 16 + 8 * diurnal - (lat + 33.4) * 6 + rng.normal(0, 0.6, HOURS)
        hum = np.clip(62 - 22 * diurnal + rng.normal(0, 3, HOURS), 15, 100)
        wind = np.clip(8 + 7 * diurnal + rng.normal(0, 2, HOURS), 0, None)
        rain = np.where(rng.random(HOURS) > 0.93, rng.gamma(1.5, 1.2, HOURS), 0.0)
        pm25 = np.clip((18 + 30 * traffic) * west - wind * 0.8 + rng.normal(0, 3, HOURS), 2, None)
        frames.append(pd.DataFrame({
            "timestamp": times, "estacion": name, "lat": lat, "lon": lon,
            "temp": temp, "humedad": hum, "viento": wind, "precip": rain,
            "presion": 1013 + 3 * np.cos(hour / 24 * 2 * np.pi) + rng.normal(0, 0.5, HOURS),
            "pm25": pm25,
            "pm10": pm25 * rng.uniform(1.6, 2.1, HOURS),
            "o3": np.clip(40 + 70 * np.clip(diurnal, 0, None) + rng.normal(0, 6, HOURS), 5, None),
            "no2": np.clip(15 + 30 * traffic * west + rng.normal(0, 3, HOURS), 2, None),
            "so2": np.clip(6 + 4 * traffic + rng.normal(0, 1, HOURS), 0.5, None),
            "co": np.clip(0.6 + 1.6 * traffic * west + rng.normal(0, 0.15, HOURS), 0.1, None),
        }))
    df = pd.concat(frames, ignore_index=True)
    df["rocio"] = dew_point(df["temp"], df["humedad"])
    df["aqi"] = df["pm25"].apply(pm25_to_aqi)
    return df


def current_data() -> pd.DataFrame:
    return load_data(datetime.now().replace(second=0, microsecond=0).isoformat())


def latest_rows(df: pd.DataFrame) -> pd.DataFrame:
    return df[df["timestamp"] == df["timestamp"].max()]


def last_hours(df: pd.DataFrame, hours: int = 24) -> pd.DataFrame:
    return df[df["timestamp"] > df["timestamp"].max() - pd.Timedelta(hours=hours)]


def network_hourly(df: pd.DataFrame) -> pd.DataFrame:
    """Promedio horario de toda la red."""
    return df.groupby("timestamp", as_index=False)[NUMERIC].mean()


def rain_24h(df: pd.DataFrame) -> pd.Series:
    return last_hours(df, 24).groupby("estacion")["precip"].sum()
