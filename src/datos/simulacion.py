"""Episodio simulado solo para desarrollo (TC_SIMULAR): escala el MP leído, nunca lo guardado."""
from __future__ import annotations

import os

import pandas as pd

# MP2,5 de 24 h de la estación mediana, a medio camino dentro de cada tramo GEC
OBJETIVO_PM25 = {"alerta": 95.0, "preemergencia": 140.0, "emergencia": 200.0}
PM10_POR_PM25 = 2.0  # relación típica en los episodios de invierno de Santiago
NOMBRE = {"alerta": "Alerta", "preemergencia": "Preemergencia", "emergencia": "Emergencia"}
Parametros = dict[str, tuple[float, float]]  # columna -> (mediana real, objetivo)


def escenario() -> str | None:
    valor = os.environ.get("TC_SIMULAR", "").strip().lower()
    return valor if valor in OBJETIVO_PM25 else None


def parametros_para(crudo: pd.DataFrame, esc: str) -> Parametros:
    objetivo = {"pm25": OBJETIVO_PM25[esc], "pm10": OBJETIVO_PM25[esc] * PM10_POR_PM25}
    out: Parametros = {}
    for c, meta in objetivo.items():
        if c not in crudo or crudo[c].notna().sum() == 0:
            continue
        fin = crudo.loc[crudo[c].notna(), "hora"].max()
        dia = crudo[(crudo["hora"] > fin - pd.Timedelta(hours=24)) & crudo[c].notna()].sort_values("hora")
        out[c] = (max(float(dia.groupby("key")[c].last().median()), 1.0), meta)
    return out


def escalar(df: pd.DataFrame, params: Parametros) -> pd.DataFrame:
    # raíz cuadrada: la estación mediana cae en mitad del tramo y las demás no se dispersan más que en un episodio real
    if df.empty or not params:
        return df
    df = df.copy()
    for c, (mediana, meta) in params.items():
        if c in df:
            df[c] = meta * (df[c].clip(lower=0) / mediana) ** 0.5
    return df
