"""Rutas de senderismo de OpenStreetMap ordenadas por el MP2,5 de las últimas 24 h junto a su inicio."""
from __future__ import annotations

import json
from functools import lru_cache

from src.dominio.aire_lugar import aire_en
from src.paths import CATALOGO

ARCHIVO = CATALOGO / "rutas.geojson"
KM_H = 5.0  # regla de Naismith: 5 km/h y una hora más por cada 600 m de subida
SUBIDA_M_H = 600.0
DESNIVEL_TREKKING_M = 150.0


@lru_cache(maxsize=1)
def _archivo() -> dict:
    try:
        return json.loads(ARCHIVO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def fuente() -> str:
    return _archivo().get("fuente", "© colaboradores de OpenStreetMap")


@lru_cache(maxsize=1)
def catalogo() -> tuple[dict, ...]:
    out = []
    for f in _archivo().get("features", []):
        r = dict(f["properties"])
        r["lineas"] = [[(lat, lon) for lon, lat in linea] for linea in f["geometry"]["coordinates"]]
        r["inicio"] = tuple(r["inicio"])
        out.append(r)
    return tuple(out)


def por_id(ruta_id: str | None) -> dict | None:
    return next((r for r in catalogo() if r["id"] == ruta_id), None)


def plan(r: dict) -> dict:
    """Ida y vuelta, salvo en los circuitos: a la vuelta se sube lo que a la ida se bajó."""
    km = r["largo_km"] * (1 if r["circuito"] else 2)
    sube = r["sube_m"] if r["circuito"] else r["sube_m"] + r["baja_m"]
    minutos = max(5, round((km / KM_H + sube / SUBIDA_M_H) * 12) * 5)
    actividad = "Trekking" if r["cota_max"] - r["cota_min"] >= DESNIVEL_TREKKING_M else "Caminata"
    return {"km": round(km, 1), "sube_total_m": sube, "minutos": minutos, "actividad": actividad}


def evaluar(r: dict) -> dict:
    return {**r, **plan(r), "aire": aire_en(r["inicio"])}


def sugeridas() -> list[dict]:
    """Primero las de aire más limpio; a igual aire (muchas comparten estación), la más corta."""
    evaluadas = [evaluar(r) for r in catalogo()]
    return sorted(evaluadas, key=lambda s: (s["aire"] is None, round(s["aire"]["pm25"], 1) if s["aire"] else 0.0,
                                            s["minutos"], s["nombre"]))
