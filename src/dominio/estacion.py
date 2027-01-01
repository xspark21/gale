from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache

import pandas as pd

from src.datos import observaciones as obs_db
from src.datos import series
from src.dominio.gec import HORAS_VIGENTE
from src.dominio.hora import ahora_local

VARIABLES = (("pm25", "MP2,5"), ("pm10", "MP10"), ("o3", "O₃"), ("no2", "NO₂"), ("T", "Temperatura"))
HORAS = 24
# SINCA publica con una o dos horas de desfase: hasta eso la estación sigue «al día»
ATRASO_TOLERADO_H = 2


@dataclass(frozen=True)
class Transmision:
    estacion: str
    comuna: str
    region: str
    lat: float
    lon: float
    ultimo: datetime | None
    atraso_h: float | None
    estado: str
    horas: list[datetime]
    tiras: dict[str, list[bool]]


def a_local(ts) -> datetime | None:
    return None if ts is None or pd.isna(ts) else pd.Timestamp(ts).to_pydatetime()


@lru_cache(maxsize=2)
def _crudas(key: str) -> pd.DataFrame:
    """Observaciones sin recortar: la serie descarta las estaciones que llevan un día sin MP2,5; la red no."""
    if not obs_db.existe():
        return pd.DataFrame()
    raw = obs_db.antes_del_ultimo_mp25(series.SERIES_HOURS + series.MAX_PM25_AGE_H)
    if raw.empty:
        return raw
    nombres = raw.drop_duplicates("key").set_index("key")["estacion"]
    dup = nombres.duplicated(keep=False)
    raw["estacion"] = raw["key"].map(nombres.where(~dup, nombres + " (" + nombres.index.astype(str) + ")"))
    medidas = [v for v, _ in VARIABLES if v in raw]
    raw["medida"] = raw[medidas].notna().any(axis=1)
    return raw


def _obs() -> pd.DataFrame:
    return _crudas(series.data_key())


def _fin(raw: pd.DataFrame) -> pd.Timestamp:
    return raw.loc[raw["medida"], "hora"].max()


def red_hasta() -> datetime | None:
    raw = _obs()
    return a_local(_fin(raw)) if not raw.empty else None


@lru_cache(maxsize=2)
def _mp10(key: str) -> pd.DataFrame:
    raw = _crudas(key)
    if raw.empty:
        return pd.DataFrame(columns=["key", "estacion", "comuna", "pm10"])
    vigentes = raw[raw["pm10"].notna() & (raw["hora"] >= _fin(raw) - pd.Timedelta(hours=HORAS_VIGENTE))]
    return vigentes.sort_values("hora").drop_duplicates("key", keep="last")[["key", "estacion", "comuna", "pm10"]]


def mp10() -> pd.DataFrame:
    """Último MP10 de cada estación que lo midió en las últimas horas de la red, tenga o no MP2,5."""
    return _mp10(series.data_key())


def _estado(atraso_h: float | None) -> str:
    if atraso_h is None or atraso_h >= HORAS:
        return "sin datos"
    return "al día" if atraso_h <= ATRASO_TOLERADO_H else "atrasada"


def red() -> pd.DataFrame:
    """Una fila por estación con su último dato y cuánto se atrasa respecto del resto de la red."""
    raw = _obs()
    if raw.empty:
        return pd.DataFrame()
    fin = _fin(raw)
    medidas = raw[raw["medida"]]
    recientes = medidas[medidas["hora"] > fin - pd.Timedelta(hours=HORAS)]
    out = raw.sort_values("hora").drop_duplicates("estacion", keep="last")[["estacion", "region", "lat", "lon", "comuna"]]
    out = out.assign(ultimo=out["estacion"].map(medidas.groupby("estacion")["hora"].max()),
                     horas=out["estacion"].map(recientes.groupby("estacion")["hora"].nunique()).fillna(0).astype(int))
    out["atraso_h"] = (fin - out["ultimo"]).dt.total_seconds() / 3600
    out["estado"] = [_estado(None if pd.isna(a) else a) for a in out["atraso_h"]]
    return out.reset_index(drop=True)


def transmision(estacion: str) -> Transmision | None:
    raw = _obs()
    st = raw[raw["estacion"] == estacion] if not raw.empty else raw
    if st.empty:
        return None
    f = st.sort_values("hora").iloc[-1]
    fin = _fin(raw)
    horas = list(pd.date_range(fin - pd.Timedelta(hours=HORAS - 1), fin, freq="h"))
    st = st.drop_duplicates("hora").set_index("hora")
    tiras = {}
    for var, _ in VARIABLES:
        if var not in st or st[var].isna().all():
            continue
        presentes = set(st.index[st[var].notna()])
        tiras[var] = [h in presentes for h in horas]
    medidas = st[st["medida"]]
    ultimo = medidas.index.max() if not medidas.empty else None
    atraso = None if ultimo is None else (fin - ultimo).total_seconds() / 3600
    return Transmision(estacion, f["comuna"], f["region"], float(f["lat"]), float(f["lon"]), a_local(ultimo), atraso,
                       _estado(atraso), [a_local(h) for h in horas], tiras)


def hace(momento: datetime | None) -> str:
    if momento is None:
        return "sin datos"
    minutos = max(0, int((ahora_local().timestamp() - momento.timestamp()) // 60))
    if minutos < 60:
        return f"hace {minutos} min"
    h, m = divmod(minutos, 60)
    if h < 24:
        return f"hace {h} h {m:02d} min" if m else f"hace {h} h"
    return f"hace {h // 24} d"
