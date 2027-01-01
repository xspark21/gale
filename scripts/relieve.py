"""Regenera data/geo/relieve.npz: la altura del terreno y los puntos donde se pide la temperatura (`make relieve`).

Altura: Terrain Tiles (Mapzen, AWS Open Data), unos 1 km por píxel. La de los puntos, de Open-Meteo (Copernicus, 90 m), que es
la misma con que ese modelo ajusta la temperatura de cada lugar.
"""
import io
import math
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image

from scripts.datos import _open_meteo, con_reintentos
from src.datos import relieve
from src.datos.geo import comunas, normalizar
from src.dominio.campo import CONTINENTE
from src.paths import RELIEVE

ZOOM = 7
MOSAICO = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
PASO_GRADOS = 0.5


def _mosaico(x: float, y: float) -> np.ndarray:
    with urllib.request.urlopen(MOSAICO.format(z=ZOOM, x=x, y=y), timeout=30) as r:
        p = np.asarray(Image.open(io.BytesIO(r.read())).convert("RGB")).astype(float)
    return p[..., 0] * 256 + p[..., 1] + p[..., 2] / 256 - 32768


def _altura() -> tuple[np.ndarray, tuple[int, int]]:
    lon0, lat0, lon1, lat1 = CONTINENTE
    n = 2**ZOOM
    xs = range(int((lon0 + 180) / 360 * n), int((lon1 + 180) / 360 * n) + 1)
    ys = range(*(int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n) + k for lat, k in ((lat1, 0), (lat0, 1))))
    with ThreadPoolExecutor(8) as ex:
        filas = list(ex.map(lambda y: np.hstack([_mosaico(x, y) for x in xs]), ys))
    return np.vstack(filas), (xs[0] * 256, ys[0] * 256)


def _alturas_de(lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
    out = []
    for i in range(0, len(lat), 100):
        r = con_reintentos("Open-Meteo", _open_meteo, lat[i:i + 100], lon[i:i + 100], hourly="temperature_2m", forecast_days=1)
        out += [lugar["elevation"] for lugar in r]
    return np.array(out, float)


def _guardar(altura: np.ndarray, origen: tuple[int, int], **puntos) -> None:
    np.savez_compressed(RELIEVE, altura=altura.round().astype(np.int16), origen=np.array(origen), zoom=ZOOM, **puntos)
    relieve._archivo.cache_clear()


def main() -> None:
    altura, origen = _altura()
    _guardar(altura, origen)
    chile = frozenset(normalizar(c.nombre) for c in comunas())
    filas, cols = (np.arange(n) + 0.5 for n in altura.shape)
    dentro = relieve.mascara(chile, filas, cols)
    # un margen de mar y cordillera, para que el borde no se mezcle con ceros
    margen = dentro.copy()
    for eje, s in ((0, 2), (0, -2), (1, 2), (1, -2)):
        margen |= np.roll(margen, s, axis=eje)
    altura = np.where(margen, np.maximum(altura, 0), 0)

    lon0, lat0, lon1, lat1 = CONTINENTE
    lat, lon = (m.ravel() for m in np.meshgrid(np.arange(lat0, lat1, PASO_GRADOS), np.arange(lon0, lon1, PASO_GRADOS), indexing="ij"))
    f, c = (np.floor(x).astype(int) for x in relieve.a_pixel(lat, lon))
    ok = (f >= 0) & (c >= 0) & (f < altura.shape[0]) & (c < altura.shape[1])
    ok[ok] = dentro[f[ok], c[ok]]
    lat, lon = lat[ok], lon[ok]
    co = [c for c in comunas() if c.region != "Zona sin demarcar" and lon0 <= c.lon <= lon1]
    punto = np.array([f"{a:.2f},{o:.2f}" for a, o in zip(lat, lon)] + [normalizar(c.nombre) for c in co])
    lat, lon = (np.round(np.r_[a, b], 4) for a, b in ((lat, [c.lat for c in co]), (lon, [c.lon for c in co])))
    _guardar(altura, origen, punto=punto, lat=lat, lon=lon, z=_alturas_de(lat, lon))
    print(f"{len(punto) - len(co)} puntos de la rejilla y {len(co)} comunas → {RELIEVE.name}, {RELIEVE.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
