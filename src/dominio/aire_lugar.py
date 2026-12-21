from __future__ import annotations

import logging

import numpy as np

from src.datos import series
from src.datos.geo import haversine_km
from src.dominio.gec import clasificar

log = logging.getLogger(__name__)

PM10_SOBRE_PM25 = 135.0 / 55.0
MAX_KM = 150.0


def region_del_lugar(lat: float, lon: float) -> str | None:
    cat = series.catalogo().dropna(subset=["lat", "lon"])
    d = haversine_km(lat, lon, cat["lat"].to_numpy(float), cat["lon"].to_numpy(float))
    i = int(np.nanargmin(d))
    return str(cat.iloc[i]["region"]) if d[i] <= MAX_KM else None


def aire_en(coords: tuple[float, float] | None, region_respaldo: str) -> dict | None:
    """Sin coordenadas usa la estación con el MP2,5 mediano de la región."""
    try:
        region = (region_del_lugar(*coords) if coords else None) or region_respaldo
        filas = series.latest_rows(series.current_data(region))
        filas = filas[filas["pm25"].notna()]
        if filas.empty:
            return None

        km = None
        if coords:
            d = haversine_km(coords[0], coords[1], filas["lat"].to_numpy(float), filas["lon"].to_numpy(float))
            i = int(np.nanargmin(d))
            fila, km = filas.iloc[i], float(d[i])
        else:
            fila = filas.iloc[int((filas["pm25"] - filas["pm25"].median()).abs().to_numpy().argmin())]

        pm25 = float(fila["pm25"])
        pm10_estimado = bool(np.isnan(fila["pm10"]))
        pm10 = pm25 * PM10_SOBRE_PM25 if pm10_estimado else float(fila["pm10"])

        partes = [f"{region} · Estación {fila['estacion']}"]
        if km is not None and km >= 1:
            partes.append(f"a {km:.0f} km del lugar")
        partes.append(f"medición {fila['timestamp']:%d-%m %H:%M}")
        if pm10_estimado:
            partes.append("MP10 estimado")
        return {"pm25": pm25, "pm10": pm10, "condicion": clasificar(pm10, pm25).condicion, "fuente": " · ".join(partes)}
    except Exception:
        log.exception("No se pudo obtener el aire del lugar (%s, %s)", coords, region_respaldo)
        return None
