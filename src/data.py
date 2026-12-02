"""Capa de datos compartida por todas las páginas.

Lee los datos generados por `src/models/simulacion.py` y los adapta al esquema del tablero,
filtrando dinámicamente por región para evitar sobrecarga de memoria en el renderizado.
"""
from __future__ import annotations

from datetime import datetime
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from src.aqi import pm25_to_aqi
from src.stats import dew_point

CSV_PATH = Path("data/datos_simulados.csv")
COMUNAS_CSV = Path("data/comunas_chile.csv")

# Catálogo base (se usa automáticamente si aún no extraes data/comunas_chile.csv de tu .shp)
_FALLBACK_COMUNAS = [
    # Región de Valparaíso
    ("Valparaíso", "Región de Valparaíso", -33.0472, -71.6127),
    ("Viña del Mar", "Región de Valparaíso", -33.0245, -71.5518),
    ("Concón", "Región de Valparaíso", -32.9288, -71.5227),
    ("Quilpué", "Región de Valparaíso", -33.0475, -71.4425),
    ("Villa Alemana", "Región de Valparaíso", -33.0422, -71.3733),
    ("Limache", "Región de Valparaíso", -33.0167, -71.2667),
    ("Quintero", "Región de Valparaíso", -32.7833, -71.5333),
    ("Puchuncaví", "Región de Valparaíso", -32.7269, -71.4147),
    ("Quillota", "Región de Valparaíso", -32.8833, -71.2500),
    ("San Antonio", "Región de Valparaíso", -33.5933, -71.6125),
    # Región Metropolitana
    ("Santiago", "Región Metropolitana", -33.4489, -70.6693),
    ("Las Condes", "Región Metropolitana", -33.3767, -70.5232),
    ("Pudahuel", "Región Metropolitana", -33.4378, -70.7506),
    ("Cerrillos", "Región Metropolitana", -33.4997, -70.7153),
    ("El Bosque", "Región Metropolitana", -33.5469, -70.6664),
    ("La Florida", "Región Metropolitana", -33.5164, -70.5881),
    ("Puente Alto", "Región Metropolitana", -33.5911, -70.5944),
    ("Quilicura", "Región Metropolitana", -33.3653, -70.7486),
    ("Independencia", "Región Metropolitana", -33.4222, -70.6511),
    ("Talagante", "Región Metropolitana", -33.6731, -70.9531),
    # Región del Biobío
    ("Concepción", "Región del Biobío", -36.8201, -73.0444),
    ("Talcahuano", "Región del Biobío", -36.7249, -73.1168),
    ("Coronel", "Región del Biobío", -37.0298, -73.1429),
    ("Los Ángeles", "Región del Biobío", -37.4689, -72.3527),
    # Región de La Araucanía
    ("Temuco", "Región de La Araucanía", -38.7359, -72.5904),
    ("Padre Las Casas", "Región de La Araucanía", -38.7667, -72.6000),
    ("Villarrica", "Región de La Araucanía", -39.2857, -72.2279),
    # Región de Los Lagos
    ("Puerto Montt", "Región de Los Lagos", -41.4693, -72.9424),
    ("Osorno", "Región de Los Lagos", -40.5739, -73.1335),
    ("Castro", "Región de Los Lagos", -42.4824, -73.7643),
]


def _load_catalog() -> pd.DataFrame:
    """Carga el catálogo liviano de coordenadas (sin polígonos)."""
    if COMUNAS_CSV.exists():
        return pd.read_csv(COMUNAS_CSV)
    return pd.DataFrame(_FALLBACK_COMUNAS, columns=["estacion", "region", "lat", "lon"])


CATALOG_DF = _load_catalog()
REGIONES = sorted(CATALOG_DF["region"].unique().tolist())
DEFAULT_REGION = "Región de Valparaíso" if "Región de Valparaíso" in REGIONES else REGIONES[0]
DEFAULT_STATION = CATALOG_DF[CATALOG_DF["region"] == DEFAULT_REGION]["estacion"].iloc[0]

# Compatibilidad con páginas que importan STATIONS (lista de tuplas: nombre, lat, lon)
STATIONS = [
    (row["estacion"], row["lat"], row["lon"])
    for _, row in CATALOG_DF[CATALOG_DF["region"] == DEFAULT_REGION].iterrows()
]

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
ALERT_AQI = 100


def default_station_for(region: str) -> str:
    """Devuelve la primera comuna disponible de una región."""
    sub = CATALOG_DF[CATALOG_DF["region"] == region]
    return sub["estacion"].iloc[0] if not sub.empty else DEFAULT_STATION


@lru_cache(maxsize=16)
def load_data(minute_key: str, region: str = DEFAULT_REGION) -> pd.DataFrame:
    """Genera las últimas 48 h SOLO para las comunas de la región seleccionada."""
    now = datetime.fromisoformat(minute_key).replace(minute=0, second=0)
    raw = pd.read_csv(CSV_PATH).tail(HOURS).copy()
    times = pd.date_range(end=now, periods=len(raw), freq="h")
    hour = times.hour.to_numpy()
    diurnal = np.sin((hour - 9) / 24 * 2 * np.pi)

    subset = CATALOG_DF[CATALOG_DF["region"] == region].reset_index(drop=True)
    if subset.empty:
        subset = CATALOG_DF[CATALOG_DF["region"] == DEFAULT_REGION].reset_index(drop=True)

    # Semilla determinista por región para mantener consistencia al cambiar de vista
    rng = np.random.default_rng(abs(hash(region)) % (2**32))
    frames = []

    for i, row in subset.iterrows():
        # Asigna cíclicamente las 14 estaciones simuladas (E1..E14) con variación espacial por comuna
        col_sim = f"E{(i % 14) + 1}"
        local_scale = rng.uniform(0.85, 1.20)
        pm25 = np.clip(raw[col_sim].to_numpy() * local_scale, 2, None)

        # Ajuste térmico leve por latitud (más frío hacia el sur)
        lat_offset = (row["lat"] + 33.0) * 0.45
        temp = raw["T"].to_numpy() + lat_offset + rng.normal(0, 0.3, len(raw))
        hum = np.clip(raw["RH"].to_numpy() - lat_offset * 1.5 + rng.normal(0, 1.5, len(raw)), 15, 100)
        wind = np.clip(raw["ws"].to_numpy() * 3.6 + rng.normal(0, 0.8, len(raw)), 0, None)
        rain = raw["precip"].to_numpy()

        frames.append(pd.DataFrame({
            "timestamp": times,
            "estacion": row["estacion"],
            "region": row["region"],
            "lat": row["lat"],
            "lon": row["lon"],
            "temp": temp,
            "humedad": hum,
            "viento": wind,
            "precip": rain,
            "presion": 1013 + 3 * np.cos(hour / 24 * 2 * np.pi) + rng.normal(0, 0.5, len(raw)),
            "pm25": pm25,
            "pm10": pm25 * rng.uniform(1.55, 1.95, len(raw)),
            "o3": np.clip(35 + 65 * np.clip(diurnal, 0, None) + rng.normal(0, 5, len(raw)), 5, None),
            "no2": np.clip(12 + 0.45 * pm25 + rng.normal(0, 3, len(raw)), 2, None),
            "so2": np.clip(5 + 0.08 * pm25 + rng.normal(0, 1, len(raw)), 0.5, None),
            "co": np.clip(0.4 + 0.02 * pm25 + rng.normal(0, 0.1, len(raw)), 0.1, None),
        }))

    df = pd.concat(frames, ignore_index=True)
    df["rocio"] = dew_point(df["temp"], df["humedad"])
    df["aqi"] = df["pm25"].apply(pm25_to_aqi)
    return df


def current_data(region: str = DEFAULT_REGION) -> pd.DataFrame:
    return load_data(datetime.now().replace(second=0, microsecond=0).isoformat(), region=region)


def latest_rows(df: pd.DataFrame) -> pd.DataFrame:
    return df[df["timestamp"] == df["timestamp"].max()]


def last_hours(df: pd.DataFrame, hours: int = 24) -> pd.DataFrame:
    return df[df["timestamp"] > df["timestamp"].max() - pd.Timedelta(hours=hours)]


def network_hourly(df: pd.DataFrame) -> pd.DataFrame:
    """Promedio horario de toda la red."""
    return df.groupby("timestamp", as_index=False)[NUMERIC].mean()


def rain_24h(df: pd.DataFrame) -> pd.Series:
    return last_hours(df, 24).groupby("estacion")["precip"].sum()
