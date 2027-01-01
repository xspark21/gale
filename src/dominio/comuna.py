from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from functools import lru_cache

import numpy as np
import pandas as pd

from src.datos import observaciones, pronostico, series
from src.datos.geo import comuna_en, comuna_junto_a, comunas, haversine_km, normalizar
from src.dominio import clima_comunal, estacion, gases
from src.dominio.condicion import Dia, dia_de
from src.dominio.escalas import Escalas, comparar
from src.dominio.gec import CONDICIONES, clasificar, condiciones_24h
from src.dominio.lugares import NOMBRE_REGION, PAIS, REGIONES_ORDEN, region_de

POR_DEFECTO = "Santiago"
# más allá de esto la estación más cercana ya no describe bien el aire de la comuna
KM_REPRESENTATIVA = 25.0
KM_BORDE = 1.0  # playas y rendijas que los polígonos simplificados dejan fuera; nada que ver con las estaciones
ALERTA = CONDICIONES.index("Alerta")


@dataclass(frozen=True)
class Estado:
    comuna: str
    region: str
    lat: float
    lon: float
    dia: Dia | None
    distancia_km: float | None  # a la estación usada o, si ninguna sirve, a la más cercana
    ahora: dict | None
    dias: pd.DataFrame
    o3: float | None
    no2: float | None
    estimado: dict | None = None
    episodio: tuple[str, str, bool] | None = None  # (estación, condición, sin MP2,5) de otra de la comuna en alerta y peor

    @property
    def representativa(self) -> bool:
        return self.distancia_km is not None and self.distancia_km <= KM_REPRESENTATIVA

    @property
    def escalas(self) -> Escalas | None:
        if self.dia:
            return comparar(self.dia.pm25, self.dia.pm10, self.o3)
        # sin el ozono del modelo: CAMS lo sobreestima (ver NOTA_MODELO_AIRE)
        return comparar(self.estimado["pm25"], self.estimado["pm10"]) if self.estimado else None


def opciones() -> list[dict]:
    return [{"comuna": c.nombre, "region": NOMBRE_REGION.get(region_de(c.region), c.region)}
            for c in sorted(comunas(), key=lambda c: normalizar(c.nombre)) if region_de(c.region)]


def buscar(nombre: str | None):
    clave = normalizar(nombre)
    return next((c for c in comunas() if normalizar(c.nombre) == clave), None)


def region_sinca(region_comuna: str) -> str | None:
    clave = region_de(region_comuna)
    return next((r for r in series.regiones() if region_de(r) == clave), None)


def region_mapa(region_comuna: str) -> str:
    """Nombre SINCA si la región tiene estaciones; si no, el nombre corto (Arica y Parinacota no tiene)."""
    return region_sinca(region_comuna) or NOMBRE_REGION.get(region_de(region_comuna), region_comuna)


def regiones_mapa() -> list[tuple[str, str]]:
    """(región del mapa, nombre corto), de norte a sur."""
    return [(region_mapa(nombre), nombre) for _, nombre in REGIONES_ORDEN]


def de_estacion(region: str, estacion: str) -> str | None:
    fila = series.catalogo().set_index("estacion").loc[estacion]
    c = buscar(fila["comuna"])
    return c.nombre if c else clima_comunal.comuna_cercana(region, fila["lat"], fila["lon"])


def estacion_de(estaciones: pd.DataFrame, lat: float, lon: float, nombre: str | None = None) -> tuple[int, float] | None:
    """(posición, km) de la estación que describe el aire de un lugar; None si hay que usar el modelo.

    Es la única regla de selección: la usan Inicio, Mapa y la bitácora. Vale la más cercana hasta KM_REPRESENTATIVA, de
    cualquier región. Con `nombre` vale además una estación de esa comuna: las extensas tienen el centro lejos de su ciudad.
    """
    if estaciones.empty:
        return None
    d = haversine_km(lat, lon, estaciones["lat"].to_numpy(float), estaciones["lon"].to_numpy(float))
    i = int(np.nanargmin(d))
    if d[i] <= KM_REPRESENTATIVA:
        return i, float(d[i])
    propias = np.flatnonzero(estaciones["clave"] == normalizar(nombre)) if nombre else []
    if not len(propias):
        return None
    i = int(propias[np.nanargmin(d[propias])])
    return i, float(d[i])


def _alertas(est: pd.DataFrame) -> pd.DataFrame:
    """Estaciones en alerta o peor. Las que no tienen MP2,5 entran por su MP10: el que falta solo podría empeorarlas."""
    otras = estacion.mp10()
    otras = otras[~otras["key"].isin(est["key"])]
    clas = [clasificar(v, None) for v in otras["pm10"]]
    otras = otras.assign(clave=otras["comuna"].map(normalizar), nivel=[c.nivel for c in clas], cond=[c.condicion for c in clas])
    columnas = ["estacion", "clave", "nivel", "cond", "sin_mp25"]
    todas = pd.concat([est.assign(sin_mp25=False)[columnas], otras.assign(sin_mp25=True)[columnas]], ignore_index=True)
    return todas[todas["nivel"] >= ALERTA]


def _episodio(alertas: pd.DataFrame, clave: str, nivel: int = -1) -> tuple[str, str, bool] | None:
    """La peor de la comuna, si supera el `nivel` de la estación que se muestra; con aire estimado, cualquiera en alerta."""
    peores = alertas[(alertas["clave"] == clave) & (alertas["nivel"] > nivel)]
    if peores.empty:
        return None
    peor = peores.loc[peores["nivel"].idxmax()]
    return peor["estacion"], peor["cond"], bool(peor["sin_mp25"])


def estado(nombre: str | None) -> Estado | None:
    c = buscar(nombre) or buscar(POR_DEFECTO)
    if c is None:
        return None
    dia, km, o3, no2 = None, None, None, None
    est = estaciones_region(PAIS)
    hallada = estacion_de(est, c.lat, c.lon, c.nombre)
    if hallada:
        i, km = hallada
        fila = est.iloc[i]
        dia = dia_de(fila)
        o3 = None if pd.isna(fila["o3"]) else float(fila["o3"])
        no2 = None if pd.isna(fila["no2"]) else float(fila["no2"])
    elif not est.empty:
        km = float(np.nanmin(haversine_km(c.lat, c.lon, est["lat"].to_numpy(float), est["lon"].to_numpy(float))))

    episodio = _episodio(_alertas(est), normalizar(c.nombre), dia.clas.nivel if dia else -1)
    horas = clima_comunal.horas(c.nombre, atras_h=0)
    ahora = horas.iloc[0].to_dict() if not horas.empty else None
    return Estado(c.nombre, region_mapa(c.region), c.lat, c.lon, dia, km, ahora, clima_comunal.dias(c.nombre), o3, no2,
                  clima_comunal.aire_24h(c.nombre), episodio)


def mediciones(region: str) -> pd.DataFrame:
    """Observaciones de una región o de todo el país; vacío si no hay estaciones."""
    return series.observaciones() if region == PAIS else series.current_data(region)


def con_temperatura(estaciones: pd.DataFrame) -> pd.DataFrame:
    """Cambia `temp` y `humedad` por las que el modelo calcula ahora en cada estación: las guardadas son de su última medición."""
    return estaciones.drop(columns=["temp", "humedad"]).merge(
        pronostico.estaciones_en(clima_comunal.hora_actual()).rename(columns={"T": "temp", "RH": "humedad"}), on="key", how="left")


@lru_cache(maxsize=2)
def _estaciones(_datos: str) -> pd.DataFrame:
    df = series.observaciones()
    c24 = condiciones_24h(df).rename(columns={"pm10": "pm10_24", "pm25": "pm25_24"})
    ultimas = series.latest_rows(df)[["key", "estacion", "region", "comuna", "lat", "lon", "temp", "humedad"]].dropna(subset=["lat", "lon"])
    return (ultimas.assign(clave=ultimas["comuna"].map(normalizar))
            .merge(c24, left_on="estacion", right_index=True)
            .merge(gases.recientes(df)[["estacion", "o3", "no2"]], on="estacion", how="left"))


def estaciones_region(region: str) -> pd.DataFrame:
    """Cada estación con sus promedios (pm25_24, pm10_24, o3, no2), su condición y la hora de la última medición de MP."""
    est = _estaciones(series.data_key())
    return est if region == PAIS else est[est["region"] == region].reset_index(drop=True)


@lru_cache(maxsize=8)
def _estaciones_dia(_datos: str, dia: date) -> pd.DataFrame:
    df = observaciones.promedios_dia(dia, clima_comunal.MIN_HORAS)
    return df.assign(clave=df["comuna"].map(normalizar))


def estaciones_dia(dia: date) -> pd.DataFrame:
    """Las del país con datos suficientes ese día, con las columnas que usan `estacion_de` y el aire de una salida."""
    return _estaciones_dia(series.data_key(), dia) if series.hay_datos() else pd.DataFrame()


def aire_comunas(region: str) -> pd.DataFrame:
    """Cada comuna con el aire de su estación (`estacion` y sus promedios), el estimado por el modelo (`est_*`) y `episodio`."""
    co = clima_comunal.comunas_de(region).merge(clima_comunal.aire_region(region), on="comuna", how="left")
    est = estaciones_region(PAIS)
    halladas = [estacion_de(est, r.lat, r.lon, r.comuna) for r in co.itertuples()]
    alertas = _alertas(est)
    datos = est.reindex([h[0] if h else -1 for h in halladas])[["estacion", "cond", "pm25_24", "pm10_24", "o3", "no2"]]
    return pd.concat([co.reset_index(drop=True), datos.reset_index(drop=True)], axis=1).assign(
        km=[h[1] if h else np.nan for h in halladas],
        episodio=[None if alertas.empty else _episodio(alertas, normalizar(c), est["nivel"].iloc[h[0]] if h else -1)
                  for h, c in zip(halladas, co["comuna"])])


def comunas_region(region: str) -> pd.DataFrame:
    co = clima_comunal.ahora(region)
    if co.empty or "T" not in co:
        return pd.DataFrame()
    return co.drop(columns=pronostico.AIRE, errors="ignore").merge(aire_comunas(region).drop(columns=["lat", "lon"]),
                                                                   on="comuna", how="left")


def en_punto(lat: float, lon: float) -> str | None:
    clave = comuna_en(lat, lon)
    c = buscar(clave) if clave else None
    return c.nombre if c else None


def junto_a(lat: float, lon: float) -> str | None:
    """Como `en_punto`, con KM_BORDE de tolerancia."""
    clave = comuna_junto_a(lat, lon, KM_BORDE)
    c = buscar(clave) if clave else None
    return c.nombre if c else None


def mas_cercana(lat: float, lon: float) -> tuple[str, float] | None:
    validas = [c for c in comunas() if region_de(c.region)]
    if not validas:
        return None
    d = haversine_km(lat, lon, np.array([c.lat for c in validas]), np.array([c.lon for c in validas]))
    i = int(np.nanargmin(d))
    return validas[i].nombre, float(d[i])
