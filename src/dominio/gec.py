"""Escala GEC 2026: manda el peor de MP10 y MP2,5. La OMS y la EPA se comparan en escalas.py."""
from __future__ import annotations

import math
from dataclasses import dataclass

import pandas as pd

HORAS_VIGENTE = 6  # una media de hace 6 h todavía incluye 18 de las últimas 24
CONDICIONES = ("Bueno", "Regular", "Alerta", "Preemergencia", "Emergencia")


@dataclass(frozen=True)
class Umbral:
    condicion: str
    pm10: float
    pm25: float
    icap: int


UMBRALES = (  # de mayor a menor: categoria_de toma el primero que se alcanza
    Umbral("Emergencia", 330, 170, 500),
    Umbral("Preemergencia", 230, 110, 300),
    Umbral("Alerta", 180, 80, 200),
    Umbral("Regular", 130, 50, 100),
)

@dataclass(frozen=True)
class Clasificacion:
    condicion: str
    cond_pm10: str | None
    cond_pm25: str | None
    determinante: str

    @property
    def nivel(self) -> int:
        return CONDICIONES.index(self.condicion)


def _medido(v) -> bool:
    return v is not None and not (isinstance(v, float) and math.isnan(v))


def categoria_de(valor: float, contaminante: str) -> str:
    for u in UMBRALES:
        if valor >= getattr(u, contaminante):
            return u.condicion
    return "Bueno"


def clasificar(pm10: float | None, pm25: float | None) -> Clasificacion:
    c10 = categoria_de(pm10, "pm10") if _medido(pm10) else None
    c25 = categoria_de(pm25, "pm25") if _medido(pm25) else None
    r10 = CONDICIONES.index(c10) if c10 else -1
    r25 = CONDICIONES.index(c25) if c25 else -1
    if r10 == r25:
        det = "MP10 y MP2,5"
    else:
        det = "MP10" if r10 > r25 else "MP2,5"
    return Clasificacion(CONDICIONES[max(r10, r25, 0)], c10, c25, det)


def condiciones_24h(df: pd.DataFrame) -> pd.DataFrame:
    """El último MP10 y MP2,5 de cada estación: SINCA ya los publica como media móvil de 24 h, así que no se promedian.

    `timestamp` es la hora del más nuevo de los dos. Sin un MP2,5 vigente la estación no tiene condición.
    """
    mp = df[df[["pm10", "pm25"]].notna().any(axis=1)]
    fin = mp.groupby("estacion")["timestamp"].transform("max")
    w = mp[mp["timestamp"] >= fin - pd.Timedelta(hours=HORAS_VIGENTE)].sort_values("timestamp")
    m = w.groupby("estacion")[["timestamp", "pm10", "pm25"]].last().dropna(subset=["pm25"])
    clas = [clasificar(a, b) for a, b in zip(m["pm10"], m["pm25"])]
    m["nivel"] = [c.nivel for c in clas]
    m["cond"] = [c.condicion for c in clas]
    m["det"] = [c.determinante for c in clas]
    return m


def ranking(latest: pd.DataFrame, cond24: pd.DataFrame) -> pd.DataFrame:
    """Última medición con sus medias de 24 h (pm10_24, pm25_24), de la peor estación a la mejor."""
    promedios = cond24[["pm10", "pm25", "nivel", "cond"]].rename(columns={"pm10": "pm10_24", "pm25": "pm25_24"})
    return (latest.merge(promedios, left_on="estacion", right_index=True, how="inner")
            .sort_values(["nivel", "pm25_24"], ascending=False))
