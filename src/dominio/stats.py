"""Medidas de resumen sobre series horarias."""
from __future__ import annotations

import numpy as np
import pandas as pd


def dew_point(temp, rh):
    """Punto de rocío (°C) con la aproximación de Magnus."""
    a, b = 17.62, 243.12
    g = a * temp / (b + temp) + np.log(np.clip(rh, 1, 100) / 100)
    return b * g / (a - g)


def summarize(s: pd.Series, hours: int = 24, trend_hours: int = 6) -> dict:
    """Valor actual, variación horaria y estadísticos de la ventana de `hours` horas."""
    w = s.iloc[-hours:]
    t = s.iloc[-trend_hours:].dropna()   # los datos reales pueden traer huecos
    slope = float(np.polyfit(np.arange(len(t)), t.to_numpy(dtype=float), 1)[0]) if len(t) >= 2 else float("nan")
    return {
        "actual": float(s.iloc[-1]),
        "delta": float(s.iloc[-1] - s.iloc[-2]) if len(s) >= 2 else float("nan"),
        "min": float(w.min()),
        "max": float(w.max()),
        "mean": float(w.mean()),
        "median": float(w.median()),
        "std": float(w.std(ddof=1)),
        "p95": float(w.quantile(0.95)),
        "slope": slope,
    }
