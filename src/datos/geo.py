from __future__ import annotations

import hashlib
import json
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import pandas as pd

from src.paths import COMUNAS_CSV, COMUNAS_GEOJSON, PAIS_GEOJSON


def normalizar(texto) -> str:
    sin_tildes = "".join(c for c in unicodedata.normalize("NFD", str(texto or "")) if unicodedata.category(c) != "Mn")
    return " ".join(sin_tildes.lower().split())


def compacto(texto) -> str:
    return "".join(c for c in normalizar(texto) if c.isalnum())


def haversine_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * np.arcsin(np.sqrt(a))


@dataclass(frozen=True)
class Comuna:
    nombre: str
    region: str
    lat: float
    lon: float


@lru_cache(maxsize=1)
def comunas() -> tuple[Comuna, ...]:
    if not COMUNAS_CSV.exists():
        return ()
    df = pd.read_csv(COMUNAS_CSV)
    return tuple(Comuna(r.comuna, r.region, float(r.lat), float(r.lon)) for r in df.itertuples())


@lru_cache(maxsize=1)
def _poligonos() -> dict[str, dict]:
    if not COMUNAS_GEOJSON.exists():
        return {}
    features = json.loads(COMUNAS_GEOJSON.read_text(encoding="utf-8"))["features"]
    return {normalizar(f["properties"]["Comuna"]): f["geometry"] for f in features}


@lru_cache(maxsize=2)
def version_poligonos(pais: bool = False) -> str:
    archivo = PAIS_GEOJSON if pais else COMUNAS_GEOJSON
    return hashlib.sha256(archivo.read_bytes()).hexdigest()[:10] if archivo.exists() else "0"


@lru_cache(maxsize=1)
def geojson_pais() -> str:
    """Todo Chile con los bordes más gruesos: el detalle de las regiones pesaría 7 MB."""
    features = json.loads(PAIS_GEOJSON.read_text(encoding="utf-8"))["features"]
    return json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "id": normalizar(f["properties"]["Comuna"]), "properties": {}, "geometry": f["geometry"]}
        for f in features]}, separators=(",", ":"))


@lru_cache(maxsize=32)
def geojson_de(claves: frozenset[str]) -> str:
    """FeatureCollection con `id` = nombre normalizado de la comuna."""
    poligonos = _poligonos()
    return json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "id": k, "properties": {}, "geometry": poligonos[k]}
        for k in sorted(claves) if k in poligonos
    ]}, separators=(",", ":"))


@lru_cache(maxsize=1)
def _indice() -> tuple:
    out = []
    for k, g in _poligonos().items():
        partes = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        anillos = [[np.asarray(r, float) for r in parte] for parte in partes]
        todos = np.concatenate([a[0] for a in anillos])
        out.append((k, *todos.min(axis=0), *todos.max(axis=0), anillos))
    return tuple(out)


def anillos(claves: frozenset[str]) -> list[np.ndarray]:
    """Todos los bordes (lon, lat) de esas comunas, incluidos los de sus agujeros."""
    return [a for k, *_, partes in _indice() if k in claves for parte in partes for a in parte]


def _dentro(x: float, y: float, anillo: np.ndarray) -> bool:
    xi, yi = anillo[:, 0], anillo[:, 1]
    xj, yj = np.roll(xi, 1), np.roll(yi, 1)
    with np.errstate(divide="ignore", invalid="ignore"):
        cruza = ((yi > y) != (yj > y)) & (x < (xj - xi) * (y - yi) / (yj - yi) + xi)
    return bool(np.count_nonzero(cruza) % 2)


def _km_al_borde(lat: float, lon: float, anillo: np.ndarray) -> float:
    escala = np.array([111.2 * np.cos(np.radians(lat)), 111.2])
    a = (anillo - (lon, lat)) * escala
    ab = np.roll(a, -1, axis=0) - a
    largo2 = (ab**2).sum(axis=1)
    t = np.clip(-(a * ab).sum(axis=1) / np.where(largo2 > 0, largo2, 1), 0, 1)
    return float(np.hypot(*(a + t[:, None] * ab).T).min())


def comuna_junto_a(lat: float, lon: float, km: float) -> str | None:
    """La comuna que contiene el punto o, si cae fuera de todas, la de borde más cercano a no más de `km`."""
    dentro = comuna_en(lat, lon)
    if dentro:
        return dentro
    margen_lat, margen_lon = km / 111.2, km / (111.2 * np.cos(np.radians(lat)))
    cerca = [(min(_km_al_borde(lat, lon, anillos[0]) for anillos in partes), k)
             for k, x0, y0, x1, y1, partes in _indice()
             if x0 - margen_lon <= lon <= x1 + margen_lon and y0 - margen_lat <= lat <= y1 + margen_lat]
    return min(cerca)[1] if cerca and min(cerca)[0] <= km else None


def comuna_en(lat: float, lon: float) -> str | None:
    """Clave normalizada de la comuna cuyo polígono contiene el punto."""
    for k, x0, y0, x1, y1, partes in _indice():
        if x0 <= lon <= x1 and y0 <= lat <= y1:
            for anillos in partes:
                if _dentro(lon, lat, anillos[0]) and not any(_dentro(lon, lat, h) for h in anillos[1:]):
                    return k
    return None


def main_body(df: pd.DataFrame) -> pd.Series:
    """Descarta islas lejanas (Rapa Nui, Juan Fernández) que llevarían el encuadre al Pacífico."""
    ok = pd.Series(True, index=df.index)
    if len(df) >= 100:
        return ok
    for col in ("lat", "lon"):
        v = df[col].astype(float)
        q1, q3 = v.quantile([0.25, 0.75])
        fence = max(3 * (q3 - q1), 1.5)
        ok &= (v - v.median()).abs() <= fence
    return ok if ok.sum() >= 2 else pd.Series(True, index=df.index)


def encuadre(lat, lon, zoom_min: float = 4.0, zoom_max: float = 11.0) -> tuple[dict, float]:
    puntos = pd.DataFrame({"lat": lat, "lon": lon}).astype(float).dropna()
    puntos = puntos[main_body(puntos)]
    y0, y1 = puntos["lat"].min(), puntos["lat"].max()
    x0, x1 = puntos["lon"].min(), puntos["lon"].max()
    centro_lat = (y0 + y1) / 2
    ancho, alto = max(x1 - x0, 0.12), max(y1 - y0, 0.12)
    zoom = min(np.log2(360 / ancho), np.log2(260 * np.cos(np.radians(centro_lat)) / alto)) - 0.5
    return {"lat": float(centro_lat), "lon": float((x0 + x1) / 2)}, float(np.clip(zoom, zoom_min, zoom_max))
