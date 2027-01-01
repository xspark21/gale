"""Relieve de Chile continental en la grilla Web Mercator de los mapas, y los puntos donde se pide la temperatura."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import pandas as pd

from src.datos.geo import anillos
from src.paths import RELIEVE


@dataclass(frozen=True)
class Ventana:
    """Píxeles del relieve [fila0, fila1) × [col0, col1)."""
    fila0: int
    fila1: int
    col0: int
    col1: int

    @property
    def forma(self) -> tuple[int, int]:
        return self.fila1 - self.fila0, self.col1 - self.col0


@lru_cache(maxsize=1)
def _archivo() -> dict:
    with np.load(RELIEVE) as f:
        return {k: f[k] for k in f.files}


def hay() -> bool:
    return RELIEVE.exists()


@lru_cache(maxsize=1)
def puntos() -> pd.DataFrame:
    """`punto`, `lat`, `lon` y `z` (m): la rejilla y el centro de cada comuna, que se llama como ella (normalizada)."""
    a = _archivo()
    return pd.DataFrame({k: a[k] for k in ("punto", "lat", "lon", "z")})


def rejilla() -> pd.DataFrame:
    p = puntos()
    return p[p["punto"].str.contains(",", regex=False)]


def a_pixel(lat, lon) -> tuple[np.ndarray, np.ndarray]:
    """Fila y columna, con decimales."""
    a = _archivo()
    total = 256 * 2 ** int(a["zoom"])
    y = (1 - np.arcsinh(np.tan(np.radians(lat))) / np.pi) / 2 * total
    return y - a["origen"][1], (np.asarray(lon) + 180) / 360 * total - a["origen"][0]


def a_grados(fila, col) -> tuple[np.ndarray, np.ndarray]:
    a = _archivo()
    total = 256 * 2 ** int(a["zoom"])
    lat = np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * (np.asarray(fila) + a["origen"][1]) / total))))
    return lat, (np.asarray(col) + a["origen"][0]) / total * 360 - 180


def altura(v: Ventana) -> np.ndarray:
    return _archivo()["altura"][v.fila0:v.fila1, v.col0:v.col1].astype(float)


def ventana(lon0: float, lat0: float, lon1: float, lat1: float) -> Ventana | None:
    """La parte del relieve que cubre esa caja; None si queda entera fuera (las islas del Pacífico)."""
    alto, ancho = _archivo()["altura"].shape
    f0, c0 = a_pixel(lat1, lon0)
    f1, c1 = a_pixel(lat0, lon1)
    v = Ventana(max(int(np.floor(f0)), 0), min(int(np.ceil(f1)), alto), max(int(np.floor(c0)), 0), min(int(np.ceil(c1)), ancho))
    return v if min(v.forma) > 0 else None



def mascara(claves: frozenset[str], filas: np.ndarray, cols: np.ndarray) -> np.ndarray:
    """Qué puntos de filas × cols (píxeles equiespaciados) caen dentro de esas comunas.

    Cuenta cruces de todos los bordes a la vez: el que comparten dos comunas vecinas se anula solo.
    """
    alto, ancho = len(filas), len(cols)
    paso_f, paso_c = filas[1] - filas[0], cols[1] - cols[0]
    cuenta = np.zeros(alto * (ancho + 1), np.int64)
    for anillo in anillos(claves):
        f, c = a_pixel(anillo[:, 1], anillo[:, 0])
        y, x = (f - filas[0]) / paso_f, (c - cols[0]) / paso_c
        y0, x0, y1, x1 = y[:-1], x[:-1], y[1:], x[1:]
        desde = np.clip(np.ceil(np.minimum(y0, y1)), 0, alto).astype(int)
        n = np.clip(np.ceil(np.maximum(y0, y1)), 0, alto).astype(int) - desde
        k = np.repeat(np.arange(len(n)), n)
        if not len(k):
            continue
        r = desde[k] + np.arange(len(k)) - np.repeat(np.cumsum(n) - n, n)
        cruce = x0[k] + (r - y0[k]) * (x1[k] - x0[k]) / (y1[k] - y0[k])
        cuenta += np.bincount(r * (ancho + 1) + np.clip(np.ceil(cruce), 0, ancho).astype(int), minlength=len(cuenta))
    return (np.cumsum(cuenta.reshape(alto, ancho + 1), axis=1)[:, :-1] % 2).astype(bool)


def km_por_pixel(lat: float) -> float:
    return 40075.017 * float(np.cos(np.radians(lat))) / (256 * 2 ** int(_archivo()["zoom"]))
