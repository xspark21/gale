from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd

TZ_LOCAL = ZoneInfo("America/Santiago")
TZ_SINCA = timezone(timedelta(hours=-4))  # SINCA no cambia la hora en verano


def ahora_local() -> datetime:
    return datetime.now(TZ_LOCAL)


def hoy_local() -> date:
    return ahora_local().date()


def inicio_dia(dia: date) -> pd.Timestamp:
    return pd.Timestamp(dia).tz_localize(TZ_LOCAL, nonexistent="shift_forward")  # al adelantar el reloj no hay medianoche


def de_sinca(horas: pd.Series) -> pd.Series:
    """Del reloj de SINCA a la hora de Chile, con zona: sin ella, las dos 23:00 del día en que se atrasa el reloj serían la misma."""
    return horas.dt.tz_localize(TZ_SINCA).dt.tz_convert(TZ_LOCAL)


def a_sinca(horas: pd.Series) -> pd.Series:
    """Al reloj de SINCA, sin zona; las horas que llegan sin zona son de Chile."""
    if horas.dt.tz is None:
        # al atrasar el reloj una hora se repite, y al adelantarlo la medianoche no existe
        horas = horas.dt.tz_localize(TZ_LOCAL, ambiguous=[True] * len(horas), nonexistent="shift_forward")
    return horas.dt.tz_convert(TZ_SINCA).dt.tz_localize(None)
