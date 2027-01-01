from __future__ import annotations

from datetime import date

import pandas as pd

from src.datos import pronostico
from src.datos.geo import comunas, normalizar
from src.dominio import gec
from src.dominio.hora import ahora_local
from src.dominio.lugares import PAIS, region_de

NOTA_MODELO_AIRE = (
    "Aire estimado: modelo CAMS de Copernicus vía Open-Meteo, en el centro de cada comuna, con celdas de 10 a 40 km. "
    "Comparado con las estaciones SINCA en diciembre de 2026, sigue bien la forma diaria del ozono (r = 0,70) pero "
    "lo sobreestima en ~11 ppb, y acierta poco en el material particulado de 24 h (r = 0,40 en MP2,5). Por eso se "
    "usa solo para la condición del día donde no hay estación cerca y para los próximos días, nunca en lugar de una "
    "medición. No capta episodios locales como el humo de leña en invierno."
)
DIAS_PRONOSTICO = 3
MIN_HORAS = 18  # de 24, para que un promedio represente el día
DIAS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]


def cielo_wmo(codigo) -> str:
    if pd.isna(codigo):
        return "Parcialmente nublado"
    c = int(codigo)
    if c in (71, 73, 75, 77, 85, 86):
        return "Nieve"
    if c >= 51:
        return "Lluvia"
    if c >= 3:
        return "Nublado"
    return "Parcialmente nublado" if c == 2 else "Despejado"


def hora_actual() -> pd.Timestamp:
    return pd.Timestamp(ahora_local().replace(tzinfo=None)).floor("h")


def comunas_de(region: str | None) -> pd.DataFrame:
    clave = region_de(region)
    filas = [(c.nombre, c.lat, c.lon) for c in comunas() if (clave and region_de(c.region) == clave) or (region == PAIS and region_de(c.region))]
    return pd.DataFrame(filas, columns=["comuna", "lat", "lon"]).sort_values("comuna", key=lambda s: s.map(normalizar))


def ahora(region: str | None) -> pd.DataFrame:
    de_region = comunas_de(region)
    if de_region.empty:
        return de_region
    actual = pronostico.en_hora(hora_actual())
    return de_region.merge(actual.drop(columns="hora"), on="comuna")


def horas(comuna: str, atras_h: int = 6) -> pd.DataFrame:
    df = pronostico.de_comuna(comuna, hora_actual() - pd.Timedelta(hours=atras_h))
    return df[df["hora"] < hora_actual().normalize() + pd.Timedelta(days=DIAS_PRONOSTICO)]


def dias(comuna: str) -> pd.DataFrame:
    df = pronostico.de_comuna(comuna, hora_actual().normalize())
    if df.empty:
        return pd.DataFrame(columns=["fecha", "etiqueta", "tmin", "tmax", "lluvia_mm", "prob_lluvia", "viento_max", "cielo",
                                     "pm25", "pm10", "aire"])
    df["fecha"] = df["hora"].dt.date
    out = df.groupby("fecha").agg(tmin=("T", "min"), tmax=("T", "max"), lluvia_mm=("precip", "sum"),
                                  prob_lluvia=("prob_lluvia", "max"), codigo=("codigo", "max"),
                                  viento_max=("ws", "max"), pm25=("pm25", "mean"), pm10=("pm10", "mean"),
                                  horas=("T", "size")).reset_index()
    out = out[out["horas"] >= 12].head(DIAS_PRONOSTICO)
    out["etiqueta"] = [f"{DIAS[f.weekday()]} {f.day:02d}" for f in out["fecha"]]
    out["cielo"] = out["codigo"].map(cielo_wmo)
    out.loc[(out["cielo"] == "Lluvia") & (out["lluvia_mm"] < 1), "cielo"] = "Nublado"
    out["aire"] = [aire_estimado(a, b) for a, b in zip(out["pm10"], out["pm25"])]
    return out.drop(columns=["codigo", "horas"])


def aire_estimado(pm10, pm25) -> str | None:
    return None if pd.isna(pm25) and pd.isna(pm10) else gec.clasificar(pm10, pm25).condicion


def aire_region(region: str | None) -> pd.DataFrame:
    fin = hora_actual()
    df = pronostico.entre(fin - pd.Timedelta(hours=23), fin)
    df = df[df["comuna"].isin(comunas_de(region)["comuna"])]
    if df.empty or "pm25" not in df:
        return pd.DataFrame(columns=["comuna", "est_pm25", "est_pm10", "est_cond"])
    g = df.groupby("comuna").agg(est_pm25=("pm25", "mean"), est_pm10=("pm10", "mean"), n=("pm25", "count"),
                                n10=("pm10", "count"))
    g["est_pm10"] = g["est_pm10"].where(g["n10"] >= MIN_HORAS)
    g = g[g["n"] >= MIN_HORAS].drop(columns=["n", "n10"]).reset_index()
    g["est_cond"] = [aire_estimado(a, b) for a, b in zip(g["est_pm10"], g["est_pm25"])]
    return g


def aire_24h(comuna: str) -> dict | None:
    return _aire_entre(comuna, hora_actual() - pd.Timedelta(hours=23), hora_actual())


def aire_dia(comuna: str, dia: date) -> dict | None:
    inicio = pd.Timestamp(dia)
    return _aire_entre(comuna, inicio, inicio + pd.Timedelta(hours=23))


def _aire_entre(comuna: str, desde: pd.Timestamp, hasta: pd.Timestamp) -> dict | None:
    df = pronostico.de_comuna(comuna, desde)
    df = df[df["hora"] <= hasta]
    if "pm25" not in df or df["pm25"].count() < MIN_HORAS:
        return None
    pm25, pm10 = df["pm25"].mean(), df["pm10"].mean() if df["pm10"].count() >= MIN_HORAS else float("nan")
    return {"pm25": pm25, "pm10": pm10, "o3": df["o3"].tail(8).mean(), "no2": df["no2"].tail(8).mean(),
            "cond": aire_estimado(pm10, pm25)}


def comuna_cercana(region: str | None, lat: float, lon: float) -> str | None:
    de_region = comunas_de(region)
    if de_region.empty:
        return None
    d = (de_region["lat"] - lat) ** 2 + ((de_region["lon"] - lon) * 0.83) ** 2
    return str(de_region.loc[d.idxmin(), "comuna"])
