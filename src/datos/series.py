"""Capa de datos: estaciones reales (columnas E) + comunas modeladas por IDW.

Estrategia de asignación de estaciones:
1. Se intenta respetar STATION_HINTS (comuna -> columna E), comparando
   nombres de forma tolerante a tildes y mayúsculas.
2. Para cualquier región que quede sin estaciones, se asignan las primeras
   comunas a columnas E que sí existan en el CSV (así ninguna región queda
   completamente vacía).
3. Las comunas sin estación se estiman por IDW desde las estaciones de la
   región, con corrección por viento (dispersa) y lluvia (lava la atmósfera).
"""
from __future__ import annotations

import json
import logging
import os
import time
import unicodedata
import zlib
from datetime import datetime
from functools import lru_cache

import numpy as np
import pandas as pd
import requests

from src.datos import viento as _wind
from src.datos.geo import main_body
from src.dominio.aqi import pm25_to_aqi
from src.dominio.stats import dew_point
from src.paths import COMUNAS_CSV, DATOS_SIMULADOS_CSV

CSV_PATH = DATOS_SIMULADOS_CSV  # rutas centralizadas en src/paths.py

_FALLBACK_COMUNAS = [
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
    ("Concepción", "Región del Biobío", -36.8201, -73.0444),
    ("Talcahuano", "Región del Biobío", -36.7249, -73.1168),
    ("Coronel", "Región del Biobío", -37.0298, -73.1429),
    ("Los Ángeles", "Región del Biobío", -37.4689, -72.3527),
    ("Temuco", "Región de La Araucanía", -38.7359, -72.5904),
    ("Padre Las Casas", "Región de La Araucanía", -38.7667, -72.6000),
    ("Villarrica", "Región de La Araucanía", -39.2857, -72.2279),
    ("Puerto Montt", "Región de Los Lagos", -41.4693, -72.9424),
    ("Osorno", "Región de Los Lagos", -40.5739, -73.1335),
    ("Castro", "Región de Los Lagos", -42.4824, -73.7643),
]

# Pistas: comuna preferida -> columna E. Solo se respetan si el nombre existe
# en el catálogo Y la columna existe en el CSV. El resto se asigna posicionalmente.
STATION_HINTS = {
    "Valparaíso": "E1", "Viña del Mar": "E2", "Quintero": "E3", "San Antonio": "E4",
    "Santiago": "E5", "Las Condes": "E6", "Pudahuel": "E7", "Puente Alto": "E8",
    "Concepción": "E9", "Los Ángeles": "E10",
    "Temuco": "E11", "Villarrica": "E12",
    "Puerto Montt": "E13", "Castro": "E14",
}

# Coeficientes del modelo IDW con corrección meteorológica (calibrables).
WIND_DECAY = 0.25
WIND_REF_KMH = 30.0
RAIN_DECAY = 0.20
RAIN_REF_MM = 5.0
IDW_POWER = 2

NUMERIC = ["temp", "humedad", "rocio", "viento", "precip", "presion",
           "pm25", "pm10", "o3", "no2", "so2", "co", "aqi"]

_EMPTY_COLS = ["timestamp", "estacion", "region", "lat", "lon",
               "temp", "humedad", "viento", "viento_dir", "precip", "presion",
               "pm25", "pm10", "o3", "no2", "so2", "co",
               "rocio", "aqi", "has_station", "nearest_station", "nearest_km",
               "sim_col", "escala", "lat_offset"]

HOURS = 48
ALERT_AQI = 100

CLIMA_ROWS = [
    ("temp", "Temperatura", "°C", 1),
    ("humedad", "Humedad relativa", "%", 0),
    ("rocio", "Punto de rocío", "°C", 1),
    ("viento", "Viento", "km/h", 1),
    ("presion", "Presión", "hPa", 1),
    ("precip", "Precipitación", "mm", 1),
]


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------
def _normalize_name(s) -> str:
    """Minúsculas, sin tildes, espacios colapsados."""
    s = unicodedata.normalize("NFD", str(s))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return " ".join(s.lower().split())


def haversine_km(lat1, lon1, lat2, lon2):
    R = 6371.0
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = np.sin(dlat / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin(dlon / 2) ** 2
    return 2 * R * np.arcsin(np.sqrt(a))


def _load_catalog() -> pd.DataFrame:
    if COMUNAS_CSV.exists():
        return pd.read_csv(COMUNAS_CSV)
    return pd.DataFrame(_FALLBACK_COMUNAS, columns=["estacion", "region", "lat", "lon"])


CATALOG_DF = _load_catalog()
REGIONES = sorted(CATALOG_DF["region"].unique().tolist())
DEFAULT_REGION = "Región de Valparaíso" if "Región de Valparaíso" in REGIONES else REGIONES[0]


# ---------------------------------------------------------------------------
# Construcción del mapa de estaciones activas
# ---------------------------------------------------------------------------
def _available_e_columns() -> list[str]:
    """Columnas E1..En presentes en el CSV, ordenadas por número."""
    try:
        cols = pd.read_csv(CSV_PATH, nrows=0).columns.tolist()
    except Exception:  # noqa: BLE001
        return []
    return sorted(
        [c for c in cols if isinstance(c, str) and c.startswith("E") and c[1:].isdigit()],
        key=lambda c: int(c[1:]),
    )


def _build_station_map() -> dict[str, str]:
    """Comuna (nombre exacto del catálogo) -> columna E."""
    e_cols = _available_e_columns()
    if not e_cols:
        return {}

    catalog_norm = {_normalize_name(n): n for n in CATALOG_DF["estacion"].tolist()}

    assignment: dict[str, str] = {}
    used: set[str] = set()

    # Pass 1: pistas explícitas (tolerantes a tildes)
    for hint, e_col in STATION_HINTS.items():
        real = catalog_norm.get(_normalize_name(hint))
        if real is None or e_col not in e_cols or real in assignment:
            continue
        assignment[real] = e_col
        used.add(e_col)

    # Pass 2: garantizar >=2 estaciones por región (o todas si tiene <2)
    free = [c for c in e_cols if c not in used] or list(e_cols)
    fi = 0
    for region in CATALOG_DF["region"].unique().tolist():
        communes = CATALOG_DF[CATALOG_DF["region"] == region]["estacion"].tolist()
        n_have = sum(1 for c in communes if c in assignment)
        need = max(0, min(2, len(communes)) - n_have)
        if need == 0:
            continue
        targets = [c for c in communes if c not in assignment][:need]
        for commune in targets:
            assignment[commune] = free[fi % len(free)]
            fi += 1

    return assignment


STATION_MAP = _build_station_map()


def has_station(comuna: str) -> bool:
    return comuna in STATION_MAP


def _first_with_station(region: str) -> str:
    sub = CATALOG_DF[CATALOG_DF["region"] == region]
    if sub.empty:
        sub = CATALOG_DF
    with_st = sub[sub["estacion"].isin(STATION_MAP.keys())]
    if not with_st.empty:
        return with_st["estacion"].iloc[0]
    return sub["estacion"].iloc[0]


DEFAULT_STATION = _first_with_station(DEFAULT_REGION)


def default_station_for(region: str) -> str:
    return _first_with_station(region)


STATIONS = [
    (row["estacion"], row["lat"], row["lon"])
    for _, row in CATALOG_DF[CATALOG_DF["region"] == DEFAULT_REGION].iterrows()
]


# ---------------------------------------------------------------------------
# Generación de datos
# ---------------------------------------------------------------------------
def _empty_df() -> pd.DataFrame:
    return pd.DataFrame(columns=_EMPTY_COLS)


# ---------------------------------------------------------------------------
# Origen de los datos: "local" (este proceso los calcula) o "remote" (los pide al PC de cómputo)
# ---------------------------------------------------------------------------
# PC de cómputo:        python data_server.py                       (calcula y sirve /api/...)
# PC de visualización:  TC_DATA_SOURCE=remote TC_DATA_URL=http://IP:8100 python main.py
log = logging.getLogger("tablero.data")
DATA_SOURCE = os.getenv("TC_DATA_SOURCE", "local").strip().lower()      # local | remote
DATA_URL = os.getenv("TC_DATA_URL", "http://127.0.0.1:8100").rstrip("/")
REMOTE_TIMEOUT = float(os.getenv("TC_REMOTE_TIMEOUT", "8"))           # s por petición de datos
REMOTE_FALLBACK = os.getenv("TC_DATA_FALLBACK", "1") != "0"           # si el remoto cae, calcular local
_REMOTE_RETRY_S = 30        # tras un fallo no se reintenta durante este tiempo (evita esperar el timeout en cada callback)
_REMOTE_KEY_TTL_S = 20      # cada cuánto se pregunta al remoto cuál es la clave horaria vigente
_remote = {"key": None, "checked": 0.0, "down_until": 0.0}


def local_key() -> str:
    """Clave horaria según el reloj de este equipo. Las series se anclan a la hora en punto: solo cambian cada hora."""
    return datetime.now().replace(minute=0, second=0, microsecond=0).isoformat()


def _remote_down() -> bool:
    return time.monotonic() < _remote["down_until"]


def _mark_remote_down(exc: Exception) -> None:
    _remote["down_until"] = time.monotonic() + _REMOTE_RETRY_S
    log.warning("Servidor de datos %s no responde (%s). %s", DATA_URL, exc,
                "Se calcula localmente." if REMOTE_FALLBACK else "Sin respaldo local: los callbacks fallarán.")


def data_key() -> str:
    """Clave de caché de los datos.

    En modo remoto manda el reloj del PC de cómputo (no el de este equipo), así los dos PCs nunca discrepan
    de hora ni de zona horaria. Si el remoto no responde se usa la última clave conocida o la local.
    """
    if DATA_SOURCE != "remote":
        return local_key()
    now = time.monotonic()
    if (_remote["key"] is None or now - _remote["checked"] > _REMOTE_KEY_TTL_S) and not _remote_down():
        try:
            r = requests.get(f"{DATA_URL}/api/health", timeout=2)
            r.raise_for_status()
            _remote.update(key=r.json()["key"], checked=now)
        except Exception as exc:  # noqa: BLE001
            _mark_remote_down(exc)
    return _remote["key"] or local_key()


def data_source_label() -> str:
    """Texto corto para el navbar."""
    if DATA_SOURCE != "remote":
        return "Datos simulados"
    host = DATA_URL.split("://", 1)[-1]
    return f"Datos simulados · remoto {host}" + (" (sin conexión: cálculo local)" if _remote_down() else "")


# Transporte DataFrame <-> JSON (lo usan data_server.py y el cliente remoto; mismo formato en ambos lados).
# Se usa `json` de Python y no DataFrame.to_json porque este último limita a 15 cifras y cambiaría el último dígito.
def df_to_payload(df: pd.DataFrame) -> str:
    cols = {}
    for c in df.columns:
        if c == "timestamp":
            cols[c] = df[c].dt.strftime("%Y-%m-%dT%H:%M:%S").tolist()
        else:  # NaN no existe en JSON estándar: se envía como null
            cols[c] = [None if isinstance(v, float) and v != v else v for v in df[c].tolist()]  # noqa: PLR0124
    return json.dumps(cols, separators=(",", ":"))


def df_from_payload(text: str) -> pd.DataFrame:
    df = pd.DataFrame(json.loads(text))
    # mismo tipo (y resolución) que produce date_range al calcular localmente, para que ambos modos sean idénticos
    df["timestamp"] = pd.to_datetime(df["timestamp"], format="%Y-%m-%dT%H:%M:%S").astype(
        pd.date_range("2000-01-01", periods=1, freq="h").dtype)
    return df


@lru_cache(maxsize=2 * len(REGIONES) + 2)
def compute_region(minute_key: str, region: str = DEFAULT_REGION) -> pd.DataFrame:
    """Simula y modela (IDW) los datos de una región. Es la parte cara: en modo remoto solo corre en el PC de cómputo."""
    now = datetime.fromisoformat(minute_key).replace(minute=0, second=0, microsecond=0)
    raw = pd.read_csv(CSV_PATH).tail(HOURS).copy()
    times = pd.date_range(end=now, periods=len(raw), freq="h")
    hour = times.hour.to_numpy()
    diurnal = np.sin((hour - 9) / 24 * 2 * np.pi)

    subset = CATALOG_DF[CATALOG_DF["region"] == region].reset_index(drop=True)
    if subset.empty:
        subset = CATALOG_DF[CATALOG_DF["region"] == DEFAULT_REGION].reset_index(drop=True)

    # crc32 y no hash(): hash() de un str cambia en cada proceso (PYTHONHASHSEED) y los datos no serían reproducibles
    rng = np.random.default_rng(zlib.crc32(region.encode("utf-8")))
    frames = []

    # --- Estaciones reales ---
    for _, row in subset.iterrows():
        if not has_station(row["estacion"]):
            continue
        col_sim = STATION_MAP[row["estacion"]]
        if col_sim not in raw.columns:
            continue

        spatial = ((sum(ord(c) for c in row["estacion"]) % 100) / 100.0) - 0.5

        local_scale = rng.uniform(0.85, 1.20)
        pm25 = np.clip(raw[col_sim].to_numpy() * local_scale, 2, None)
        lat_offset = (row["lat"] + 33.0) * 0.45
        temp = raw["T"].to_numpy() + lat_offset + rng.normal(0, 0.3, len(raw))
        hum = np.clip(raw["RH"].to_numpy() - lat_offset * 1.5 + rng.normal(0, 1.5, len(raw)), 15, 100)

        lat_grad = (row["lat"] + 33.0) * 0.5
        lon_grad = (row["lon"] + 71.0) * 0.3
        wind = np.clip(
            raw["ws"].to_numpy() * 3.6 * (1 + 0.35 * spatial)
            + lat_grad + lon_grad
            + rng.normal(0, 1.5, len(raw)),
            0, None,
        )
        viento_dir = (
            240 + 30 * np.sin(hour / 24 * 2 * np.pi)
            + 45 * spatial
            + lat_grad * 3
            + rng.normal(0, 25, len(raw))
        ) % 360
        rain = raw["precip"].to_numpy()

        frames.append(pd.DataFrame({
            "timestamp": times,
            "estacion": row["estacion"],
            "region": row["region"],
            "lat": row["lat"], "lon": row["lon"],
            "temp": temp, "humedad": hum,
            "viento": wind, "viento_dir": viento_dir, "precip": rain,
            "presion": 1013 + 3 * np.cos(hour / 24 * 2 * np.pi) + rng.normal(0, 0.5, len(raw)),
            "pm25": pm25,
            "pm10": pm25 * rng.uniform(1.55, 1.95, len(raw)),
            "o3": np.clip(35 + 65 * np.clip(diurnal, 0, None) + rng.normal(0, 5, len(raw)), 5, None),
            "no2": np.clip(12 + 0.45 * pm25 + rng.normal(0, 3, len(raw)), 2, None),
            "so2": np.clip(5 + 0.08 * pm25 + rng.normal(0, 1, len(raw)), 0.5, None),
            "co": np.clip(0.4 + 0.02 * pm25 + rng.normal(0, 0.1, len(raw)), 0.1, None),
            # --- trazabilidad ---
            "sim_col": col_sim,
            "escala": float(local_scale),
            "lat_offset": float(lat_offset),
            # --- metadatos de origen ---
            "has_station": True,
            "nearest_station": row["estacion"],
            "nearest_km": 0.0,
        }))

    stations_df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()

    # --- Comunas sin estación: IDW + viento/lluvia ---
    if not stations_df.empty:
        st_names = stations_df["estacion"].unique().tolist()
        st_coords = (stations_df[stations_df["timestamp"] == times[0]]
                     .set_index("estacion")
                     .loc[st_names, ["lat", "lon"]]
                     .to_numpy())

        def _pivot(var):
            return (stations_df
                    .pivot(index="timestamp", columns="estacion", values=var)[st_names]
                    .to_numpy())

        pm25_mat = _pivot("pm25")
        wind_mat = _pivot("viento")
        wd_mat = _pivot("viento_dir")
        rain_mat = _pivot("precip")
        temp_mat = _pivot("temp")
        hum_mat = _pivot("humedad")
        pres_mat = _pivot("presion")
        o3_mat = _pivot("o3")

        for _, row in subset.iterrows():
            if has_station(row["estacion"]):
                continue
            d_km = haversine_km(row["lat"], row["lon"], st_coords[:, 0], st_coords[:, 1])
            w = 1.0 / (d_km ** IDW_POWER + 1e-6)
            w = w / w.sum()
            nearest_idx = int(np.argmin(d_km))

            pm25_idw = pm25_mat @ w
            wind_idw = wind_mat @ w
            rain_idw = rain_mat @ w

            f_wind = 1.0 - WIND_DECAY * np.clip(wind_idw / WIND_REF_KMH, 0, 1)
            f_rain = 1.0 - RAIN_DECAY * np.clip(rain_idw / RAIN_REF_MM, 0, 1)
            pm25_mod = np.clip(pm25_idw * f_wind * f_rain, 2, None)

            sin_m = np.sum(w * np.sin(np.radians(wd_mat)), axis=-1)
            cos_m = np.sum(w * np.cos(np.radians(wd_mat)), axis=-1)
            viento_dir_idw = (np.degrees(np.arctan2(sin_m, cos_m)) + 360) % 360

            lat_offset = (row["lat"] + 33.0) * 0.45

            frames.append(pd.DataFrame({
                "timestamp": times,
                "estacion": row["estacion"],
                "region": row["region"],
                "lat": row["lat"], "lon": row["lon"],
                "temp": temp_mat @ w, "humedad": hum_mat @ w,
                "viento": wind_idw, "viento_dir": viento_dir_idw,
                "precip": rain_idw, "presion": pres_mat @ w,
                "pm25": pm25_mod,
                "pm10": pm25_mod * 1.75,
                "o3": o3_mat @ w,
                "no2": np.clip(12 + 0.45 * pm25_mod, 2, None),
                "so2": np.clip(5 + 0.08 * pm25_mod, 0.5, None),
                "co": np.clip(0.4 + 0.02 * pm25_mod, 0.1, None),
                # --- trazabilidad ---
                "sim_col": "IDW",
                "escala": 1.0,
                "lat_offset": float(lat_offset),
                # --- metadatos de origen ---
                "has_station": False,
                "nearest_station": st_names[nearest_idx],
                "nearest_km": float(d_km[nearest_idx]),
            }))

    if not frames:
        return _empty_df()

    df = pd.concat(frames, ignore_index=True)
    df["rocio"] = dew_point(df["temp"], df["humedad"])
    df["aqi"] = df["pm25"].apply(pm25_to_aqi)
    return df
@lru_cache(maxsize=2 * len(REGIONES) + 2)
def _fetch_remote(key: str, region: str) -> pd.DataFrame:
    """Pide la región al PC de cómputo. Si falla lanza excepción y lru_cache no guarda el fallo."""
    r = requests.get(f"{DATA_URL}/api/data", params={"region": region}, timeout=REMOTE_TIMEOUT)
    r.raise_for_status()
    return df_from_payload(r.text)


def load_data(key: str, region: str = DEFAULT_REGION) -> pd.DataFrame:
    """Datos de una región para la clave horaria `key`, venga de este proceso o del PC de cómputo."""
    if DATA_SOURCE == "remote":
        if not _remote_down():
            try:
                return _fetch_remote(key, region)
            except Exception as exc:  # noqa: BLE001
                _mark_remote_down(exc)
        if not REMOTE_FALLBACK:
            raise RuntimeError(f"Servidor de datos {DATA_URL} no disponible y TC_DATA_FALLBACK=0")
    return compute_region(key, region)


# ---------------------------------------------------------------------------
# Viento real (Open-Meteo). Es OPCIONAL: sin red o con TC_WIND=off devuelve None y el mapa no dibuja flechas.
# En modo remoto la consulta la hace el PC de cómputo (/api/wind); el dashboard solo recibe los puntos.
# ---------------------------------------------------------------------------
def region_points(region: str) -> pd.DataFrame:
    """Coordenadas de las comunas continentales de la región (sin islas lejanas que gastarían consultas)."""
    cat = CATALOG_DF.loc[CATALOG_DF["region"] == region, ["lat", "lon"]]
    return cat[main_body(cat)]


_remote_wind: dict[str, tuple[str, pd.DataFrame | None, float]] = {}   # región -> (key, df|None, cuándo)
_REMOTE_WIND_NEG_TTL_S = 120   # un "sin viento" del remoto se recuerda poco para no preguntar en cada render


def _fetch_remote_wind(key: str, region: str) -> pd.DataFrame | None:
    hit = _remote_wind.get(region)
    if hit and hit[0] == key and (hit[1] is not None or time.monotonic() - hit[2] < _REMOTE_WIND_NEG_TTL_S):
        return hit[1]
    r = requests.get(f"{DATA_URL}/api/wind", params={"region": region}, timeout=REMOTE_TIMEOUT)
    if r.status_code == 204:
        df = None
    else:
        r.raise_for_status()
        df = pd.DataFrame(r.json()["points"], columns=_wind.COLUMNS)
    _remote_wind[region] = (key, df, time.monotonic())
    return df


def load_wind(key: str, region: str = DEFAULT_REGION) -> pd.DataFrame | None:
    """Puntos de viento (lat, lon, speed_kmh, dir_deg, time_utc) de la región, o None. Nunca lanza excepciones."""
    if _wind.WIND_MODE == "off":
        return None
    try:
        if DATA_SOURCE == "remote":
            if not _remote_down():
                try:
                    return _fetch_remote_wind(key, region)
                except Exception as exc:  # noqa: BLE001
                    _mark_remote_down(exc)
            if not REMOTE_FALLBACK:
                return None
        return _wind.get_wind(region, key, region_points(region))
    except Exception:
        log.exception("Falló la carga de viento; el mapa se dibuja sin flechas")
        return None


def current_wind(region: str = DEFAULT_REGION) -> pd.DataFrame | None:
    return load_wind(data_key(), region)


def current_data(region: str = DEFAULT_REGION) -> pd.DataFrame:
    return load_data(data_key(), region=region)


# PAIS-OFF: vista nacional desactivada (reunir las 16 regiones costaba ~0,7 s y 1,8 MB de mapa)
# @lru_cache(maxsize=2)
# def country_data(key: str) -> pd.DataFrame:
#     """Todas las regiones concatenadas (misma clave horaria que `load_data`, así reutiliza su caché)."""
#     frames = [df for df in (load_data(key, region=r) for r in REGIONES) if not df.empty]
#     return pd.concat(frames, ignore_index=True) if frames else _empty_df()
#
#
# def current_country() -> pd.DataFrame:
#     return country_data(data_key())


def latest_rows(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty or "timestamp" not in df.columns:
        return df
    return df[df["timestamp"] == df["timestamp"].max()]


def last_hours(df: pd.DataFrame, hours: int = 24) -> pd.DataFrame:
    if df.empty or "timestamp" not in df.columns:
        return df
    return df[df["timestamp"] > df["timestamp"].max() - pd.Timedelta(hours=hours)]


def network_hourly(df: pd.DataFrame) -> pd.DataFrame:
    return df.groupby("timestamp", as_index=False)[NUMERIC].mean()


def rain_24h(df: pd.DataFrame) -> pd.Series:
    return last_hours(df, 24).groupby("estacion")["precip"].sum()