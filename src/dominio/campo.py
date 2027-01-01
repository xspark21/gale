"""Campos continuos del mapa: la temperatura en todo el territorio y el MP2,5 cerca de las estaciones."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import pandas as pd

from src.datos import pronostico, relieve
from src.datos.geo import haversine_km, normalizar
from src.datos.relieve import Ventana
from src.datos.series import data_key
from src.dominio import clima_comunal, comuna
from src.dominio.lugares import PAIS

LADO_PX = 560
CONTINENTE = (-76.0, -56.0, -66.3, -17.4)
MALLA_PX = 8  # basta una malla gruesa: el detalle lo pone el relieve
SUAVE_T_KM = 8.0
RADIO_GRADIENTE_KM = 40.0
GRADIENTE_MAX = (-12.0, 6.0)  # °C por km de altura; positivo, en una inversión
SUAVE_AIRE_KM = 3.0
BORDE_KM = 5.0


@dataclass(frozen=True)
class Campo:
    valores: np.ndarray
    alfa: np.ndarray  # 0 a 1
    caja: tuple[float, float, float, float]  # lon0, lat0, lon1, lat1


@dataclass(frozen=True)
class _Lienzo:
    """Los píxeles de la imagen de una región, en coordenadas del relieve."""
    ventana: Ventana
    filas: np.ndarray
    cols: np.ndarray
    dentro: np.ndarray
    caja: tuple[float, float, float, float]


@lru_cache(maxsize=20)
def _lienzo(region: str) -> _Lienzo | None:
    claves = frozenset(clima_comunal.comunas_de(region)["comuna"].map(normalizar))
    bordes = [a for a in relieve.anillos(claves) if a[:, 0].max() > CONTINENTE[0]]
    if not bordes:
        return None
    x0, y0 = np.min([a.min(axis=0) for a in bordes], axis=0)
    x1, y1 = np.max([a.max(axis=0) for a in bordes], axis=0)
    v = relieve.ventana(max(x0, CONTINENTE[0]), max(y0, CONTINENTE[1]), min(x1, CONTINENTE[2]), min(y1, CONTINENTE[3]))
    if v is None:
        return None
    alto, ancho = v.forma
    paso = 3.0 if max(v.forma) > 3 * LADO_PX else 1 / np.clip(round(LADO_PX / max(v.forma)), 1, 3)
    filas = v.fila0 + (np.arange(int(alto / paso)) + 0.5) * paso
    cols = v.col0 + (np.arange(int(ancho / paso)) + 0.5) * paso
    lat, lon = relieve.a_grados([v.fila0 + len(filas) * paso, v.fila0], [v.col0, v.col0 + len(cols) * paso])
    return _Lienzo(v, filas, cols, relieve.mascara(claves, filas, cols), (float(lon[0]), float(lat[0]), float(lon[1]), float(lat[1])))


def _muestrear(m: np.ndarray, filas: np.ndarray, cols: np.ndarray) -> np.ndarray:
    """Interpolación lineal de `m` en filas × cols."""
    for eje, pos in ((0, filas), (1, cols)):
        pos = np.clip(pos, 0, m.shape[eje] - 1)
        i = np.minimum(pos.astype(int), m.shape[eje] - 2)
        t = np.expand_dims(pos - i, 1 - eje)
        m = np.take(m, i, axis=eje) * (1 - t) + np.take(m, i + 1, axis=eje) * t
    return m


def interpolar(puntos: pd.DataFrame, lat: np.ndarray, lon: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """La temperatura llevada al nivel del mar y su cambio por km de altura, en cada (lat, lon).

    El gradiente sale de los puntos a unos RADIO_GRADIENTE_KM, no de un valor fijo: de noche los valles pueden estar más
    fríos que los cerros.
    """
    d2 = haversine_km(lat[:, None], lon[:, None], puntos["lat"].to_numpy()[None], puntos["lon"].to_numpy()[None]) ** 2
    t, z = puntos["T"].to_numpy(float), puntos["z"].to_numpy(float) / 1000
    w = np.exp(-d2 / (2 * RADIO_GRADIENTE_KM**2)) + 1e-9
    w /= w.sum(axis=1, keepdims=True)
    mz, mt = w @ z, w @ t
    # el término de más evita gradientes enormes donde todo está a la misma altura
    gradiente = np.clip((w @ (z * t) - mz * mt) / (w @ z**2 - mz**2 + 0.02), *GRADIENTE_MAX)
    w = 1 / (d2 + SUAVE_T_KM**2) ** 2
    w /= w.sum(axis=1, keepdims=True)
    return w @ t - gradiente * (w @ z), gradiente


def _puntos(hora: pd.Timestamp) -> pd.DataFrame:
    """Temperatura y altura de los puntos de la rejilla y de las comunas en esa hora."""
    comunas = pronostico.en_hora(hora)[["comuna", "T"]]
    t = pd.concat([pronostico.rejilla_en(hora), comunas.assign(punto=comunas["comuna"].map(normalizar))[["punto", "T"]]])
    return relieve.puntos().merge(t.dropna(subset=["T"]), on="punto")


def hay_temperatura() -> bool:
    return relieve.hay() and not pronostico.rejilla_en(clima_comunal.hora_actual()).empty


# pocas a la vez: la de Magallanes ocupa 7 MB, y pintarla de nuevo sale de la caché de imágenes
@lru_cache(maxsize=6)
def _temperatura(region: str, hora: pd.Timestamp, _pronostico: int) -> Campo | None:
    lz = _lienzo(region)
    puntos = _puntos(hora)
    if lz is None or puntos.empty:
        return None
    v = lz.ventana
    nf = np.arange(v.fila0 // MALLA_PX, v.fila1 // MALLA_PX + 2)
    nc = np.arange(v.col0 // MALLA_PX, v.col1 // MALLA_PX + 2)
    f, c = (m.ravel() for m in np.meshgrid(nf, nc, indexing="ij"))
    lat, lon = relieve.a_grados(f * MALLA_PX, c * MALLA_PX)
    base, gradiente = np.zeros(len(f)), np.zeros(len(f))
    util = _cerca_de(lz, f * MALLA_PX, c * MALLA_PX)
    for bloque in np.array_split(np.flatnonzero(util), max(util.sum() // 2000, 1)):
        base[bloque], gradiente[bloque] = interpolar(puntos, lat[bloque], lon[bloque])
    en_malla = lz.filas / MALLA_PX - nf[0], lz.cols / MALLA_PX - nc[0]
    forma = len(nf), len(nc)
    # los píxeles del relieve están centrados en .5
    z = _muestrear(relieve.altura(v), lz.filas - v.fila0 - 0.5, lz.cols - v.col0 - 0.5) / 1000
    t = _muestrear(base.reshape(forma), *en_malla) + _muestrear(gradiente.reshape(forma), *en_malla) * z
    return Campo(t.astype(np.float32), lz.dentro.astype(np.float32), lz.caja)


def _cerca_de(lz: _Lienzo, filas: np.ndarray, cols: np.ndarray) -> np.ndarray:
    """Los nodos de la malla que alguno de los píxeles de la región usa; en todo Chile son pocos."""
    paso = lz.filas[1] - lz.filas[0]
    acumulado = np.pad(lz.dentro.astype(int), ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    def lim(x, origen, n):
        return np.clip(np.round((x - origen) / paso), 0, n).astype(int)
    a, b = (lim(filas + s * MALLA_PX, lz.ventana.fila0, len(lz.filas)) for s in (-1, 1))
    p, q = (lim(cols + s * MALLA_PX, lz.ventana.col0, len(lz.cols)) for s in (-1, 1))
    return acumulado[b, q] - acumulado[a, q] - acumulado[b, p] + acumulado[a, p] > 0


def temperatura(region: str) -> Campo | None:
    return _temperatura(region, clima_comunal.hora_actual(), pronostico.version()) if hay_temperatura() else None


@lru_cache(maxsize=6)
def _mp25(region: str, _datos: str) -> Campo | None:
    lz = _lienzo(region)
    est = comuna.estaciones_region(PAIS).dropna(subset=["lat", "lon", "pm25_24"])
    if lz is None or est.empty:
        return None
    radio = comuna.KM_REPRESENTATIVA
    suma, peso = np.zeros(lz.dentro.shape), np.zeros(lz.dentro.shape)
    minima = np.full(lz.dentro.shape, np.inf)
    filas, cols = relieve.a_pixel(est["lat"].to_numpy(float), est["lon"].to_numpy(float))
    for f, c, lat, valor in zip(filas, cols, est["lat"], est["pm25_24"]):
        km_px = relieve.km_por_pixel(lat)
        i = slice(*np.searchsorted(lz.filas, (f - radio / km_px, f + radio / km_px)))
        j = slice(*np.searchsorted(lz.cols, (c - radio / km_px, c + radio / km_px)))
        d = np.hypot(lz.filas[i, None] - f, lz.cols[None, j] - c) * km_px
        # el peso llega a cero en el límite: sin eso, cada estación dejaría un escalón al salir
        w = np.clip((radio - d) / BORDE_KM, 0, 1) / (d**2 + SUAVE_AIRE_KM**2)
        suma[i, j] += w * valor
        peso[i, j] += w
        minima[i, j] = np.minimum(minima[i, j], d)
    alfa = np.clip((radio - minima) / BORDE_KM, 0, 1) * lz.dentro
    valores = np.divide(suma, peso, out=np.zeros_like(suma), where=peso > 0)
    return Campo(valores.astype(np.float32), alfa.astype(np.float32), lz.caja)


def mp25(region: str) -> Campo | None:
    return _mp25(region, data_key()) if relieve.hay() else None


CAMPOS = {"temp": temperatura, "pm25": mp25}


def version(cual: str) -> str:
    """Cambia cuando cambia la imagen: va en su URL para que el navegador la guarde."""
    if cual == "pm25":
        return data_key()
    return f"{pronostico.version()}-{clima_comunal.hora_actual():%Y%m%d%H}"
