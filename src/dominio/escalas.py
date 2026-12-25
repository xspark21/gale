"""Comparación del aire con la guía de la OMS (2021) y el ICA de la EPA (2024), junto a la escala GEC."""
from __future__ import annotations

import math
from dataclasses import dataclass

import pandas as pd

from src.dominio.aqi import POLLUTANTS

EPA_CATEGORIAS = ("Bueno", "Moderado", "Dañino para grupos sensibles", "Dañino", "Muy dañino", "Peligroso")
EPA_SENSIBLES = 2
_ICA = ((0, 50), (51, 100), (101, 150), (151, 200), (201, 300), (301, 500))
# 40 CFR 58, apéndice G: último valor de cada tramo. MP de 24 h en µg/m³; O₃ de 8 h en ppb
EPA_CORTES = {
    "pm25": (9.0, 35.4, 55.4, 125.4, 225.4, 325.4),
    "pm10": (54, 154, 254, 354, 424, 604),
    "o3": (54, 70, 85, 105, 200),
}
_DECIMALES = {"pm25": 1, "pm10": 0, "o3": 0}


@dataclass(frozen=True)
class Epa:
    ica: int
    nivel: int
    determinante: str

    @property
    def categoria(self) -> str:
        return EPA_CATEGORIAS[self.nivel]


@dataclass(frozen=True)
class Oms:
    veces: float
    determinante: str

    @property
    def supera(self) -> bool:
        return self.veces > 1


@dataclass(frozen=True)
class Escalas:
    epa: Epa
    oms: Oms


def ica_epa(valor: float, contaminante: str) -> tuple[int, int]:
    """(ICA, nivel). La norma trunca la concentración antes de buscar el tramo."""
    d = _DECIMALES[contaminante]
    v = math.floor(round(max(float(valor), 0.0) * 10**d, 6)) / 10**d
    desde = 0.0
    for nivel, hasta in enumerate(EPA_CORTES[contaminante]):
        if v <= hasta:
            i0, i1 = _ICA[nivel]
            return math.floor((i1 - i0) / (hasta - desde) * (v - desde) + i0 + 0.5), nivel
        desde = hasta + 10**-d
    # con O₃ de 8 h la EPA no define índices sobre 300: ahí solo se sabe la categoría
    return (301 if contaminante == "o3" else 500), 5


def comparar(pm25=None, pm10=None, o3=None) -> Escalas | None:
    """Cada escala toma el peor contaminante disponible."""
    medidos = {k: float(v) for k, v in (("pm25", pm25), ("pm10", pm10), ("o3", o3)) if pd.notna(v)}
    if not medidos:
        return None
    ica = {k: ica_epa(v, k) for k, v in medidos.items()}
    peor = max(ica, key=lambda k: ica[k])
    veces = {k: v / POLLUTANTS[k][1] for k, v in medidos.items()}
    lejos = max(veces, key=lambda k: veces[k])
    return Escalas(Epa(*ica[peor], POLLUTANTS[peor][0]), Oms(veces[lejos], POLLUTANTS[lejos][0]))
