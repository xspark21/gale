from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.datos import pronostico, series
from src.datos.geo import comuna_en, comunas, haversine_km, normalizar
from src.dominio import clima_comunal, gases
from src.dominio.condicion import Dia, condicion_de_region
from src.dominio.escalas import Escalas, comparar
from src.dominio.gec import condiciones_24h
from src.dominio.lugares import NOMBRE_REGION, PAIS, REGIONES_ORDEN, region_de

POR_DEFECTO = "Santiago"
# más allá de esto la estación más cercana ya no describe bien el aire de la comuna
KM_REPRESENTATIVA = 25.0


@dataclass(frozen=True)
class Estado:
    comuna: str
    region: str
    lat: float
    lon: float
    dia: Dia | None
    distancia_km: float | None
    ahora: dict | None
    dias: pd.DataFrame
    o3: float | None
    no2: float | None
    estimado: dict | None = None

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


def estacion_cercana(region: str, lat: float, lon: float) -> tuple[str, float] | None:
    filas = series.latest_rows(series.current_data(region))
    filas = filas[filas["pm25"].notna()].dropna(subset=["lat", "lon"])
    if filas.empty:
        return None
    d = haversine_km(lat, lon, filas["lat"].to_numpy(float), filas["lon"].to_numpy(float))
    i = int(np.nanargmin(d))
    return str(filas.iloc[i]["estacion"]), float(d[i])


def estado(nombre: str | None) -> Estado | None:
    c = buscar(nombre) or buscar(POR_DEFECTO)
    if c is None:
        return None
    region = region_mapa(c.region)
    dia, km, o3, no2 = None, None, None, None
    cercana = estacion_cercana(region, c.lat, c.lon) if region in series.regiones() else None
    if cercana:
        estacion, km = cercana
        dia = condicion_de_region(region, estacion)
        g = gases.recientes(series.current_data(region)).set_index("estacion").loc[estacion]
        o3 = None if pd.isna(g["o3"]) else float(g["o3"])
        no2 = None if pd.isna(g["no2"]) else float(g["no2"])

    horas = clima_comunal.horas(c.nombre, atras_h=0)
    ahora = horas.iloc[0].to_dict() if not horas.empty else None
    return Estado(c.nombre, region, c.lat, c.lon, dia, km, ahora, clima_comunal.dias(c.nombre), o3, no2,
                  clima_comunal.aire_24h(c.nombre))


def mediciones(region: str) -> pd.DataFrame:
    """Observaciones de una región o de todo el país; vacío si no hay estaciones."""
    if region == PAIS:
        return series.observaciones()
    return series.current_data(region) if region in series.regiones() else pd.DataFrame()


def estaciones_region(region: str) -> pd.DataFrame:
    df = mediciones(region)
    if df.empty:
        return pd.DataFrame()
    c24 = condiciones_24h(df)[["pm10", "pm25", "n_horas", "cond", "det"]].rename(
        columns={"pm10": "pm10_24", "pm25": "pm25_24"})
    ultimas = series.latest_rows(df)[["estacion", "comuna", "lat", "lon", "timestamp", "temp", "humedad"]]
    return (ultimas.merge(c24, left_on="estacion", right_index=True, how="left")
            .merge(gases.recientes(df)[["estacion", "o3", "no2"]], on="estacion", how="left"))


def comunas_region(region: str, estaciones: pd.DataFrame) -> pd.DataFrame:
    co = clima_comunal.ahora(region)
    if co.empty or "T" not in co:
        return pd.DataFrame()
    co = co.drop(columns=pronostico.AIRE, errors="ignore").merge(clima_comunal.aire_region(region), on="comuna",
                                                                 how="left")
    medidas = estaciones.dropna(subset=["cond", "lat", "lon"]) if not estaciones.empty else estaciones
    if medidas.empty:
        return co.assign(estacion=None, cond=None, pm25_24=np.nan, pm10_24=np.nan, o3=np.nan, no2=np.nan, km=np.nan)
    elat, elon = medidas["lat"].to_numpy(float), medidas["lon"].to_numpy(float)
    cerca = [int(np.nanargmin(haversine_km(la, lo, elat, elon))) for la, lo in zip(co["lat"], co["lon"])]
    km = [float(haversine_km(la, lo, elat[i:i + 1], elon[i:i + 1])[0]) for la, lo, i in zip(co["lat"], co["lon"], cerca)]
    datos = medidas.iloc[cerca][["estacion", "cond", "pm25_24", "pm10_24", "o3", "no2"]].reset_index(drop=True)
    return pd.concat([co.reset_index(drop=True), datos], axis=1).assign(km=km)


def en_punto(lat: float, lon: float) -> str | None:
    clave = comuna_en(lat, lon)
    c = buscar(clave) if clave else None
    return c.nombre if c else None


def mas_cercana(lat: float, lon: float) -> tuple[str, float] | None:
    validas = [c for c in comunas() if region_de(c.region)]
    if not validas:
        return None
    d = haversine_km(lat, lon, np.array([c.lat for c in validas]), np.array([c.lon for c in validas]))
    i = int(np.nanargmin(d))
    return validas[i].nombre, float(d[i])
