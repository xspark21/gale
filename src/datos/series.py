from __future__ import annotations

import logging
import unicodedata
from functools import lru_cache

import numpy as np
import pandas as pd

from src.datos import viento
from src.datos.geo import main_body
from src.dominio.aqi import pm25_to_aqi
from src.dominio.stats import dew_point
from src.paths import OBS_REAL_CSV

log = logging.getLogger(__name__)

SERIES_HOURS = 48
MAX_PM25_AGE_H = 24
ALERT_AQI = 100
_METEO = ["T", "RH", "ws", "wd", "pres", "precip"]

NUMERIC = ["temp", "humedad", "rocio", "viento", "precip", "presion", "pm25", "pm10", "aqi"]

CLIMA_ROWS = [
    ("temp", "Temperatura", "°C", 1),
    ("humedad", "Humedad relativa", "%", 0),
    ("rocio", "Punto de rocío", "°C", 1),
    ("viento", "Viento", "km/h", 1),
    ("presion", "Presión", "hPa", 1),
    ("precip", "Precipitación", "mm", 1),
]


def data_key() -> str:
    return str(OBS_REAL_CSV.stat().st_mtime_ns) if OBS_REAL_CSV.exists() else "sin-datos"


def _leer() -> pd.DataFrame:
    if not OBS_REAL_CSV.exists():
        raise FileNotFoundError(f"No hay observaciones en {OBS_REAL_CSV}. Descárgalas con:  make ingesta")
    return pd.read_csv(OBS_REAL_CSV, parse_dates=["hora"])


def _normalizar(raw: pd.DataFrame) -> pd.DataFrame:
    raw = raw.sort_values(["key", "hora"]).copy()
    for c in ["pm10", "pm25", "u", "v", *_METEO]:
        if c not in raw:
            raw[c] = np.nan

    # cada serie termina en su último MP2,5: así «ahora» siempre tiene dato
    ult = raw.loc[raw["pm25"].notna()].groupby("key")["hora"].max()
    if ult.empty:
        raise RuntimeError("observaciones.csv no tiene ningún MP2,5. Vuelve a correr la ingesta.")
    vigentes = ult[ult >= ult.max() - pd.Timedelta(hours=MAX_PM25_AGE_H)]
    if len(vigentes) < len(ult):
        log.info("%d estaciones sin MP2,5 en las últimas %d h: no se muestran", len(ult) - len(vigentes), MAX_PM25_AGE_H)
    fin = raw["key"].map(vigentes)
    raw = raw[(raw["hora"] <= fin) & (raw["hora"] > fin - pd.Timedelta(hours=SERIES_HOURS))]

    nombres = raw.drop_duplicates("key").set_index("key")["estacion"]
    dup = nombres.duplicated(keep=False)
    nombres = nombres.where(~dup, nombres + " (" + nombres.index.astype(str) + ")")
    raw["estacion"] = raw["key"].map(nombres)

    raw["wd"] = raw["wd"].fillna(np.degrees(np.arctan2(-raw["u"], -raw["v"])) % 360)
    raw[_METEO] = raw.groupby("key")[_METEO].transform(lambda x: x.interpolate(limit_direction="both"))

    df = pd.DataFrame({
        "timestamp": raw["hora"], "estacion": raw["estacion"], "region": raw["region"], "comuna": raw["comuna"],
        "lat": raw["lat"], "lon": raw["lon"],
        "temp": raw["T"], "humedad": raw["RH"], "viento": raw["ws"] * 3.6, "viento_dir": raw["wd"],
        "precip": raw["precip"], "presion": raw["pres"],
        "pm25": raw["pm25"].clip(lower=0), "pm10": raw["pm10"].clip(lower=0),
    })
    df["rocio"] = dew_point(df["temp"], df["humedad"])
    df["aqi"] = df["pm25"].map(lambda v: pm25_to_aqi(v) if pd.notna(v) else np.nan)
    return df.reset_index(drop=True)


@lru_cache(maxsize=2)
def _observaciones(key: str) -> pd.DataFrame:
    return _normalizar(_leer())


def _normalize_name(s) -> str:
    s = unicodedata.normalize("NFD", str(s))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return " ".join(s.lower().split())


def haversine_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * np.arcsin(np.sqrt(a))


CATALOG_DF = (_observaciones(data_key()).drop_duplicates("estacion")
              [["estacion", "region", "lat", "lon", "comuna"]].reset_index(drop=True))
REGIONES = sorted(CATALOG_DF["region"].unique().tolist())
_rm = [r for r in REGIONES if "metropolitana" in _normalize_name(r)]
DEFAULT_REGION = _rm[0] if _rm else CATALOG_DF["region"].value_counts().idxmax()


def default_station_for(region: str) -> str:
    sub = CATALOG_DF[CATALOG_DF["region"] == region]
    return (sub if not sub.empty else CATALOG_DF)["estacion"].iloc[0]


DEFAULT_STATION = default_station_for(DEFAULT_REGION)


def data_source_label() -> str:
    return "SINCA (preliminar) · meteorología Open-Meteo"


def current_data(region: str = DEFAULT_REGION) -> pd.DataFrame:
    obs = _observaciones(data_key())
    sub = obs[obs["region"] == region]
    return (sub if not sub.empty else obs[obs["region"] == DEFAULT_REGION]).reset_index(drop=True)


def current_wind(region: str = DEFAULT_REGION) -> pd.DataFrame | None:
    try:
        cat = CATALOG_DF.loc[CATALOG_DF["region"] == region, ["lat", "lon"]]
        return viento.get_wind(region, data_key(), cat[main_body(cat)])
    except Exception:
        log.exception("Falló la carga de viento; el mapa se dibuja sin flechas")
        return None


def latest_rows(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    return df.loc[df.groupby("estacion", sort=False)["timestamp"].idxmax()]


def last_hours(df: pd.DataFrame, hours: int = 24) -> pd.DataFrame:
    if df.empty:
        return df
    return df[df["timestamp"] > df["timestamp"].max() - pd.Timedelta(hours=hours)]


def network_hourly(df: pd.DataFrame) -> pd.DataFrame:
    return df.groupby("timestamp", as_index=False)[NUMERIC].mean()


def rain_24h(df: pd.DataFrame) -> pd.Series:
    return last_hours(df, 24).groupby("estacion")["precip"].sum()
