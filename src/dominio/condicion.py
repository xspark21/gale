from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

import pandas as pd

from src.datos.series import current_data, default_station_for, latest_rows
from src.dominio import gec
from src.dominio.hora import TZ_LOCAL, hoy_local

DIRECCIONES = ("N", "NE", "E", "SE", "S", "SO", "O", "NO")
_DIAS = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")


@dataclass(frozen=True)
class Meteo:
    cielo: str
    t_min: float
    t_max: float
    viento_ms: float
    viento_dir: str
    humedad: float
    lluvia_mm: float
    ventilacion: str


@dataclass(frozen=True)
class Dia:
    region: str
    estacion: str
    medido: datetime
    pm10: float
    pm25: float
    n_horas: int
    meteo: Meteo

    @property
    def clas(self) -> gec.Clasificacion:
        return gec.clasificar(self.pm10, self.pm25)

    @property
    def etiqueta(self) -> str:
        d, hoy = self.medido.date(), hoy_local()
        nombre = "Hoy" if d == hoy else "Ayer" if d == hoy - timedelta(days=1) else _DIAS[d.weekday()]
        return f"{nombre} {d:%d/%m}"


def numero(v, defecto: float = 0.0) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return defecto
    return defecto if math.isnan(f) or math.isinf(f) else f


def cielo_estimado(humedad: float, lluvia_mm: float) -> str:
    if lluvia_mm >= 1.0:
        return "Lluvia"
    if humedad >= 75:
        return "Nublado"
    if humedad >= 55:
        return "Parcialmente nublado"
    return "Despejado"


def ventilacion_por_viento(v_ms: float) -> str:
    return "Buena" if v_ms >= 3.5 else "Regular" if v_ms >= 1.5 else "Mala"


def rumbo(grados: float) -> str:
    return DIRECCIONES[round(numero(grados) % 360 / 45) % 8]


def comunas_limpias(region: str, n: int = 3) -> list[str]:
    latest = latest_rows(current_data(region))
    return [] if latest.empty else latest.nsmallest(n, "pm25")["estacion"].tolist()


def condicion_de_region(region: str, estacion: str | None = None) -> Dia:
    df = current_data(region)
    if df.empty:
        raise ValueError(f"Sin datos para {region}.")
    if estacion not in set(df["estacion"]):
        estacion = default_station_for(region)
    serie = df[df["estacion"] == estacion].sort_values("timestamp")
    if serie.empty:
        raise ValueError(f"Sin mediciones de estación en {region}.")

    fila = serie.iloc[-1]
    ventana = serie[serie["timestamp"] > fila["timestamp"] - pd.Timedelta(hours=24)]
    g = gec.condiciones_24h(serie).iloc[0]
    viento_ms = numero(fila["viento"]) / 3.6
    humedad = numero(fila["humedad"])
    lluvia = numero(ventana["precip"].sum())
    medido = fila["timestamp"].to_pydatetime()
    if medido.tzinfo is None:  # la ingesta guarda hora de Chile sin zona
        medido = medido.replace(tzinfo=TZ_LOCAL)

    return Dia(
        region=region, estacion=estacion, medido=medido,
        pm10=float(g["pm10"]), pm25=float(g["pm25"]), n_horas=int(g["n_horas"]),
        meteo=Meteo(
            cielo=cielo_estimado(humedad, lluvia),
            t_min=numero(ventana["temp"].min()), t_max=numero(ventana["temp"].max()),
            viento_ms=viento_ms, viento_dir=rumbo(fila["viento_dir"]), humedad=humedad,
            lluvia_mm=lluvia, ventilacion=ventilacion_por_viento(viento_ms),
        ),
    )
