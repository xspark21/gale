"""Utilidades geográficas sin dependencias del resto de la app."""
from __future__ import annotations

import pandas as pd


def main_body(df: pd.DataFrame) -> pd.Series:
    """Máscara de las comunas del "cuerpo principal" de una región.

    Regiones como Valparaíso incluyen Isla de Pascua y Juan Fernández (a más de 1.000 km): si entran en el cálculo,
    el encuadre abarca medio Pacífico, el centro cae en el mar y se gastan consultas en puntos que nunca se ven.
    Se excluyen los puntos a más de 3 rangos intercuartílicos de la mediana (mínimo 1.5°).
    Solo se aplica a vistas regionales (menos de 100 comunas).
    """
    ok = pd.Series(True, index=df.index)
    if len(df) >= 100:
        return ok
    for col in ("lat", "lon"):
        v = df[col].astype(float)
        q1, q3 = v.quantile([0.25, 0.75])
        fence = max(3 * (q3 - q1), 1.5)
        ok &= (v - v.median()).abs() <= fence
    return ok if ok.sum() >= 2 else pd.Series(True, index=df.index)
