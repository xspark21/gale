from __future__ import annotations

import logging
import os
import threading
import time
from datetime import date

import pandas as pd
import requests

log = logging.getLogger("tablero.wind")

WIND_MODE = os.getenv("TC_WIND", "openmeteo").strip().lower()
API_URL = os.getenv("TC_WIND_URL", "https://api.open-meteo.com/v1/forecast")
GRID_DEG = float(os.getenv("TC_WIND_GRID", "0.2"))
# el plan gratuito permite 10.000 ubicaciones al día
DAILY_BUDGET = int(os.getenv("TC_WIND_DAILY_BUDGET", "8000"))
TIMEOUT = (float(os.getenv("TC_WIND_CONNECT_TIMEOUT", "2")), float(os.getenv("TC_WIND_TIMEOUT", "6")))
RETRY_AFTER_FAILURE_S = 120
STALE_FALLBACK_S = 6 * 3600
POINTS_PER_REQUEST = 100
COLUMNS = ["lat", "lon", "speed_kmh", "dir_deg", "time_utc"]

_lock = threading.Lock()
_cache: dict[str, dict] = {}
_state = {"down_until": 0.0, "spent_day": None, "spent": 0, "warned_budget": False}


def cells(latlon: pd.DataFrame) -> list[tuple[float, float]]:
    g = GRID_DEG
    la = ((latlon["lat"].astype(float) / g).round() * g).round(3)
    lo = ((latlon["lon"].astype(float) / g).round() * g).round(3)
    return sorted(set(zip(la.tolist(), lo.tolist())))


def _request(points: list[tuple[float, float]]) -> pd.DataFrame:
    rows = []
    for i in range(0, len(points), POINTS_PER_REQUEST):
        chunk = points[i:i + POINTS_PER_REQUEST]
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
        items = data if isinstance(data, list) else [data]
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
    if WIND_MODE == "off" or latlon.empty:
        return None
    with _lock:
        entry = _cache.get(region)
        if entry and entry["key"] == key:
            return entry["df"]
        stale = entry["df"] if entry and time.monotonic() - entry["at"] < STALE_FALLBACK_S else None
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
            _state["down_until"] = time.monotonic() + RETRY_AFTER_FAILURE_S
            log.warning("Viento no disponible (%s). %s", exc,
                        "Se usa el último valor guardado." if stale is not None else "Sin flechas por ahora.")
            return stale
        _cache[region] = {"key": key, "df": df, "at": time.monotonic()}
        log.info("Viento de %s: %d celdas en 1 petición (%d ubicaciones usadas hoy)", region, len(df), _state["spent"])
        return df
