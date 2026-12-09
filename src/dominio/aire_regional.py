"""Aire observado por región (datos de src.datos.series) para estimar la dosis de salidas fuera de la RM."""
from __future__ import annotations

import logging

import numpy as np

log = logging.getLogger(__name__)

PM10_SOBRE_PM25 = 135.0 / 55.0   # misma razón de referencia que usa la bitácora cuando falta un dato
MAX_KM_CATALOGO = 150.0          # más lejos que esto de cualquier comuna del catálogo: no se asigna región


def region_del_lugar(lat: float, lon: float) -> str | None:
    """Región (tal como la nombra series.REGIONES) de la comuna del catálogo más cercana al punto."""
    try:
        from src.datos import series

        cat = series.CATALOG_DF.dropna(subset=["lat", "lon"])
        if cat.empty:
            return None
        d = series.haversine_km(lat, lon, cat["lat"].to_numpy(float), cat["lon"].to_numpy(float))
        i = int(np.nanargmin(d))
        return str(cat.iloc[i]["region"]) if d[i] <= MAX_KM_CATALOGO else None
    except Exception:  # noqa: BLE001
        log.exception("No se pudo asignar región al lugar")
        return None


def contexto(region: str, coords: tuple[float, float] | None) -> dict | None:
    """MP2,5/MP10 más recientes de la estación (o punto modelado) más cercana al lugar dentro de la región.

    Sin coordenadas usa el valor central de la región. None si no hay datos.
    """
    try:
        from src.boletin.prototipo import clasificar
        from src.datos import series

        filas = series.latest_rows(series.current_data(region))
        if filas is None or filas.empty or "pm25" not in filas.columns:
            return None
        filas = filas[filas["pm25"].notna()]
        if filas.empty:
            return None

        km = None
        con_pos = filas.dropna(subset=["lat", "lon"]) if coords else filas.iloc[0:0]
        if coords and not con_pos.empty:
            d = series.haversine_km(coords[0], coords[1], con_pos["lat"].to_numpy(float), con_pos["lon"].to_numpy(float))
            i = int(np.nanargmin(d))
            fila, km = con_pos.iloc[i], float(d[i])
        else:
            medio = filas["pm25"].median()
            fila = filas.iloc[int((filas["pm25"] - medio).abs().to_numpy().argmin())]

        pm25 = float(fila["pm25"])
        pm10_crudo = fila.get("pm10")
        pm10_estimado = pm10_crudo is None or bool(np.isnan(float(pm10_crudo)))
        pm10 = pm25 * PM10_SOBRE_PM25 if pm10_estimado else float(pm10_crudo)

        tiene = bool(fila.get("has_station", True))
        partes = [f"{region} · {'Estación' if tiene else 'Estimación'} {fila['estacion']}"]
        if km is not None and km >= 1:
            partes.append(f"a {km:.0f} km del lugar")
        try:
            partes.append(f"medición {fila['timestamp']:%d-%m %H:%M}")
        except (KeyError, TypeError, ValueError):
            pass
        if pm10_estimado:
            partes.append("MP10 estimado")
        return {
            "pm25": pm25, "pm10": pm10, "condicion": clasificar(pm10, pm25).condicion,
            "fuente": " · ".join(partes),
        }
    except Exception:  # noqa: BLE001
        log.exception("No se pudo obtener el aire de la región %s", region)
        return None
