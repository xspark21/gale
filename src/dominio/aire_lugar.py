from __future__ import annotations

import logging
from datetime import date

import pandas as pd

from src.dominio import clima_comunal, comuna
from src.dominio.gec import clasificar
from src.dominio.hora import ahora_local, hoy_local, inicio_dia
from src.dominio.lugares import PAIS

log = logging.getLogger(__name__)

HORAS_MADRUGADA = 6  # recién empezado el día, la última medición todavía es de ayer


def _vigentes(filas: pd.DataFrame, hoy: date) -> pd.DataFrame:
    if filas.empty:
        return filas
    desde = min(inicio_dia(hoy), pd.Timestamp(ahora_local()).tz_convert("UTC").floor("h") - pd.Timedelta(hours=HORAS_MADRUGADA))
    return filas[filas["timestamp"] >= desde]


def _medido(fila, km: float, desde: str, dia: date | None) -> dict:
    partes = [f"{fila['region'].strip()} · Estación {fila['estacion']}"]
    if km >= 1:
        partes.append(f"a {km:.0f} km del {desde}")
    partes.append(f"promedio del {dia:%d-%m}" if dia else f"promedio de 24 h hasta el {fila['timestamp']:%d-%m %H:%M}")
    return _aire(fila["pm25_24"], fila["pm10_24"], partes)


def _aire(pm25: float, pm10: float, partes: list[str], estimado: bool = False) -> dict:
    return {"pm25": float(pm25), "condicion": clasificar(float(pm10), float(pm25)).condicion, "fuente": " · ".join(partes),
            "estimado": estimado}


def aire_en(coords: tuple[float, float] | None, comuna_entera: str | None = None, dia: date | None = None) -> dict | None:
    """Medido o estimado con la regla de `comuna.estacion_de`; None sin ubicación o si no hay ninguno.

    Hoy es el promedio de 24 h que muestra Inicio; en un `dia` pasado, el promedio de ese día. `comuna_entera` va solo si
    se eligió la comuna por su nombre: un punto, aunque esté en su centro, no hereda una estación lejana.
    """
    hoy = hoy_local()
    if not coords or (dia and dia > hoy):
        return None
    pasado = dia if dia and dia != hoy else None
    try:
        filas = comuna.estaciones_dia(pasado) if pasado else _vigentes(comuna.estaciones_region(PAIS), hoy)
        hallada = comuna.estacion_de(filas, *coords, comuna_entera)
        if hallada:
            return _medido(filas.iloc[hallada[0]], hallada[1], "centro de la comuna" if comuna_entera else "lugar", pasado)
        nombre = comuna_entera or comuna.junto_a(*coords)
        if nombre is None:
            return None
        est = clima_comunal.aire_dia(nombre, pasado) if pasado else clima_comunal.aire_24h(nombre)
        if est is None:
            return None
        cuando = f"promedio del {pasado:%d-%m}" if pasado else "promedio de 24 h"
        return _aire(est["pm25"], est["pm10"], [nombre, f"estimado por el modelo CAMS, {cuando}"], True)
    except Exception:
        log.exception("No se pudo obtener el aire del lugar %s", coords)
        return None
