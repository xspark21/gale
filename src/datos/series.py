from __future__ import annotations

import logging
from functools import lru_cache

import numpy as np
import pandas as pd

from src.datos import observaciones as obs_db
from src.datos.geo import normalizar
from src.dominio.escalas import ica_epa
from src.dominio.stats import dew_point

log = logging.getLogger(__name__)

SERIES_HOURS = 48
MAX_PM25_AGE_H = 24
MAX_HUECO_METEO_H = 3
ALERT_AQI = 100
_METEO = ["T", "RH", "ws", "wd", "pres", "precip"]

def data_key() -> str:
    return str(obs_db.version()) if obs_db.existe() else "sin-datos"


def _leer() -> pd.DataFrame:
    if not obs_db.existe():
        raise FileNotFoundError(f"No hay observaciones en {obs_db.ruta()}. Descárgalas con:  make datos")
    return obs_db.antes_del_ultimo_mp25(SERIES_HOURS + MAX_PM25_AGE_H)


def _normalizar(raw: pd.DataFrame) -> pd.DataFrame:
    raw = raw.sort_values(["key", "hora"]).copy()
    for c in ["pm10", "pm25", "o3", "no2", *_METEO]:
        if c not in raw:
            raw[c] = np.nan

    # cada serie termina en su último MP2,5: así «ahora» siempre tiene dato
    ult = raw.loc[raw["pm25"].notna()].groupby("key")["hora"].max()
    if ult.empty:
        raise RuntimeError("La base de observaciones no tiene ningún MP2,5. Vuelve a correr:  make datos")
    vigentes = ult[ult >= ult.max() - pd.Timedelta(hours=MAX_PM25_AGE_H)]
    if len(vigentes) < len(ult):
        log.info("%d estaciones sin MP2,5 en las últimas %d h: no se muestran", len(ult) - len(vigentes), MAX_PM25_AGE_H)
    fin = raw["key"].map(vigentes)
    raw = raw[(raw["hora"] <= fin) & (raw["hora"] > fin - pd.Timedelta(hours=SERIES_HOURS))]

    nombres = raw.drop_duplicates("key").set_index("key")["estacion"]
    dup = nombres.duplicated(keep=False)
    nombres = nombres.where(~dup, nombres + " (" + nombres.index.astype(str) + ")")
    raw["estacion"] = raw["key"].map(nombres)

    raw[_METEO] = raw.groupby("key")[_METEO].transform(lambda x: x.interpolate(limit=MAX_HUECO_METEO_H, limit_direction="both"))

    df = pd.DataFrame({
        "timestamp": raw["hora"], "estacion": raw["estacion"], "region": raw["region"], "comuna": raw["comuna"],
        "lat": raw["lat"], "lon": raw["lon"],
        "temp": raw["T"], "humedad": raw["RH"], "viento": raw["ws"] * 3.6, "viento_dir": raw["wd"],
        "precip": raw["precip"], "presion": raw["pres"],
        "pm25": raw["pm25"].clip(lower=0), "pm10": raw["pm10"].clip(lower=0),
        "o3": raw["o3"].clip(lower=0), "no2": raw["no2"].clip(lower=0),
    })
    df["rocio"] = dew_point(df["temp"], df["humedad"])
    df["aqi"] = df["pm25"].map(lambda v: ica_epa(v, "pm25")[0] if pd.notna(v) else np.nan)
    return df.reset_index(drop=True)


@lru_cache(maxsize=2)
def _observaciones(key: str) -> pd.DataFrame:
    return _normalizar(_leer())


def hay_datos() -> bool:
    return obs_db.existe()


def observaciones() -> pd.DataFrame:
    return _observaciones(data_key())


@lru_cache(maxsize=2)
def _catalogo(key: str) -> pd.DataFrame:
    return (_observaciones(key).drop_duplicates("estacion")
            [["estacion", "region", "lat", "lon", "comuna"]].reset_index(drop=True))


def catalogo() -> pd.DataFrame:
    return _catalogo(data_key())


def regiones() -> list[str]:
    return sorted(catalogo()["region"].unique().tolist())


def region_por_defecto() -> str:
    rm = [r for r in regiones() if "metropolitana" in normalizar(r)]
    return rm[0] if rm else catalogo()["region"].value_counts().idxmax()


def default_station_for(region: str | None = None) -> str:
    cat = catalogo()
    sub = cat[cat["region"] == (region or region_por_defecto())]
    return (sub if not sub.empty else cat)["estacion"].iloc[0]


def serie_de(df: pd.DataFrame, estacion: str | None, region: str) -> tuple[str, pd.DataFrame]:
    if estacion not in set(df["estacion"]):
        estacion = default_station_for(region)
    return estacion, df[df["estacion"] == estacion]


def current_data(region: str | None = None) -> pd.DataFrame:
    obs = observaciones()
    sub = obs[obs["region"] == region]
    return (sub if not sub.empty else obs[obs["region"] == region_por_defecto()]).reset_index(drop=True)


def latest_rows(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    return df.loc[df.groupby("estacion", sort=False)["timestamp"].idxmax()]

