"""Rutas de senderismo de OpenStreetMap ordenadas por el MP2,5 que se respiraría en ellas ahora."""
from __future__ import annotations

import json
from functools import lru_cache

from src.dominio.aire_lugar import aire_en
from src.dominio.exposicion import estimar_exposicion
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


def evaluar(r: dict, region_respaldo: str) -> dict:
    # mismos datos que guardaría la bitácora al registrarla: aire junto al inicio y altura máxima de la ruta
    p = plan(r)
    aire = aire_en(r["inicio"], region_respaldo)
    exp = None
    if aire is not None:
        exp = estimar_exposicion(p["actividad"], aire["pm25"], aire["pm10"], aire["condicion"],
                                 duracion_min=p["minutos"], distancia_km=p["km"], altitud_m=r["cota_max"],
                                 comuna_lugar=r["nombre"])
    return {**r, **p, "aire": aire, "exp": exp}


def sugeridas(region_respaldo: str) -> list[dict]:
    """Primero las de aire más limpio en la ruta; a igual aire, la que deja menos MP2,5 en total."""
    evaluadas = [evaluar(r, region_respaldo) for r in catalogo()]
    return sorted(evaluadas, key=lambda s: (s["exp"] is None,
                                            s["exp"].pm25_efectivo if s["exp"] else 0.0,
                                            s["exp"].pm25_inhalado_ug if s["exp"] else 0.0,
                                            s["nombre"]))
