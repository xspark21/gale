from __future__ import annotations

import pandas as pd


def main_body(df: pd.DataFrame) -> pd.Series:
    """Descarta islas lejanas (Rapa Nui, Juan Fernández) que llevarían el encuadre al Pacífico."""
    ok = pd.Series(True, index=df.index)
    if len(df) >= 100:
        return ok
    for col in ("lat", "lon"):
        v = df[col].astype(float)
        q1, q3 = v.quantile([0.25, 0.75])
        fence = max(3 * (q3 - q1), 1.5)
        ok &= (v - v.median()).abs() <= fence
    return ok if ok.sum() >= 2 else pd.Series(True, index=df.index)
