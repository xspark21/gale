"""Viento real desde Open-Meteo (https://open-meteo.com/en/docs).

Diseño para gastar lo mínimo de la API gratuita (600/min, 5.000/h, 10.000/día, solo uso no comercial):
  * UNA petición por región con todas las ubicaciones separadas por coma (la API acepta varias coordenadas).
  * Solo las 2 variables necesarias (`current=wind_speed_10m,wind_direction_10m`), no una serie horaria.
  * Se pide una grilla de GRID_DEG grados y no una consulta por comuna: en Chile Open-Meteo usa modelos globales
    de 9-25 km, así que comunas vecinas darían la misma celda. Menos puntos = menos consultas y flechas más limpias.
  * Bajo demanda y con caché por hora: solo se consulta una región cuando alguien la mira, y 1 vez por hora.
  * Si la API falla: se reutiliza el último valor bueno (hasta 6 h) y no se reintenta durante RETRY_S.
  * Tope diario de ubicaciones (DAILY_BUDGET) como seguro contra agotar la cuota.
Nunca lanza excepciones hacia la app: sin viento simplemente no se dibujan flechas.

Dirección: Open-Meteo entrega la dirección desde la que sopla el viento (convención meteorológica, 0° = norte).

Variables de entorno: TC_WIND (openmeteo|off), TC_WIND_URL, TC_WIND_GRID, TC_WIND_DAILY_BUDGET,
TC_WIND_CONNECT_TIMEOUT, TC_WIND_TIMEOUT.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from datetime import date

import pandas as pd
import requests

log = logging.getLogger("tablero.wind")

WIND_MODE = os.getenv("TC_WIND", "openmeteo").strip().lower()          # openmeteo | off
API_URL = os.getenv("TC_WIND_URL", "https://api.open-meteo.com/v1/forecast")
GRID_DEG = float(os.getenv("TC_WIND_GRID", "0.2"))                     # tamaño de celda (≈22 km)
DAILY_BUDGET = int(os.getenv("TC_WIND_DAILY_BUDGET", "8000"))          # ubicaciones/día (el plan gratis permite 10.000; ver todas las regiones cada hora cuesta 6.768)
TIMEOUT = (float(os.getenv("TC_WIND_CONNECT_TIMEOUT", "2")), float(os.getenv("TC_WIND_TIMEOUT", "6")))
RETRY_S = 120          # tras un fallo no se reintenta durante este tiempo
MAX_STALE_S = 6 * 3600  # un valor viejo sirve como respaldo hasta este tiempo
BATCH = 100            # ubicaciones por petición (mantiene corta la URL)
COLUMNS = ["lat", "lon", "speed_kmh", "dir_deg", "time_utc"]

_lock = threading.Lock()
_cache: dict[str, dict] = {}                 # región -> {"key", "df", "at"}
_state = {"down_until": 0.0, "spent_day": None, "spent": 0, "warned_budget": False}


def cells(latlon: pd.DataFrame) -> list[tuple[float, float]]:
    """Puntos únicos de la grilla de GRID_DEG que cubren las comunas dadas."""
    g = GRID_DEG
    la = ((latlon["lat"].astype(float) / g).round() * g).round(3)
    lo = ((latlon["lon"].astype(float) / g).round() * g).round(3)
    return sorted(set(zip(la.tolist(), lo.tolist())))


def _request(points: list[tuple[float, float]]) -> pd.DataFrame:
    rows = []
    for i in range(0, len(points), BATCH):
        chunk = points[i:i + BATCH]
        r = requests.get(API_URL, params={
            "latitude": ",".join(f"{p[0]:.3f}" for p in chunk),
            "longitude": ",".join(f"{p[1]:.3f}" for p in chunk),
            "current": "wind_speed_10m,wind_direction_10m",
            "wind_speed_unit": "kmh",
            "timezone": "GMT",
        }, timeout=TIMEOUT, headers={"User-Agent": "tablero-clima/0.1"})
        if r.status_code >= 400:
            try:
                reason = r.json().get("reason", "")
            except ValueError:
                reason = ""
            raise RuntimeError(f"Open-Meteo HTTP {r.status_code} {reason}".strip())
        data = r.json()
        items = data if isinstance(data, list) else [data]   # varias ubicaciones -> lista; una sola -> objeto
        if len(items) != len(chunk):
            raise ValueError(f"Open-Meteo devolvió {len(items)} ubicaciones, se pidieron {len(chunk)}")
        for (la, lo), item in zip(chunk, items):
            cur = item.get("current") or {}
            speed, direction = cur.get("wind_speed_10m"), cur.get("wind_direction_10m")
            if speed is None or direction is None:
                continue
            rows.append({"lat": la, "lon": lo, "speed_kmh": float(speed), "dir_deg": float(direction) % 360,
                         "time_utc": cur.get("time")})
    return pd.DataFrame(rows, columns=COLUMNS)


def _budget_ok(n: int) -> bool:
    today = date.today()
    if _state["spent_day"] != today:
        _state.update(spent_day=today, spent=0, warned_budget=False)
    if _state["spent"] + n > DAILY_BUDGET:
        if not _state["warned_budget"]:
            log.warning("Tope diario de viento alcanzado (%d/%d ubicaciones): se usa el último valor guardado",
                        _state["spent"], DAILY_BUDGET)
            _state["warned_budget"] = True
        return False
    _state["spent"] += n
    return True


def get_wind(region: str, key: str, latlon: pd.DataFrame) -> pd.DataFrame | None:
    """Viento de la región para la clave horaria `key`, o None si no hay (apagado, sin red, tope diario)."""
    if WIND_MODE == "off" or latlon.empty:
        return None
    with _lock:
        entry = _cache.get(region)
        if entry and entry["key"] == key:
            return entry["df"]
        stale = entry["df"] if entry and time.monotonic() - entry["at"] < MAX_STALE_S else None
        if time.monotonic() < _state["down_until"]:
            return stale
        points = cells(latlon)
        if not _budget_ok(len(points)):
            return stale
        try:
            df = _request(points)
            if df.empty:
                raise ValueError("respuesta sin datos de viento")
        except Exception as exc:  # noqa: BLE001
            _state["down_until"] = time.monotonic() + RETRY_S
            log.warning("Viento no disponible (%s). %s", exc,
                        "Se usa el último valor guardado." if stale is not None else "Sin flechas por ahora.")
            return stale
        _cache[region] = {"key": key, "df": df, "at": time.monotonic()}
        log.info("Viento de %s: %d celdas en 1 petición (%d ubicaciones usadas hoy)", region, len(df), _state["spent"])
        return df


def status() -> dict:
    return {"mode": WIND_MODE, "url": API_URL, "grid_deg": GRID_DEG, "spent_today": _state["spent"],
            "daily_budget": DAILY_BUDGET, "cached_regions": sorted(_cache),
            "retry_in_s": max(0, round(_state["down_until"] - time.monotonic()))}
