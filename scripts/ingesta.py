import http.cookiejar
import json
import urllib.request
from urllib.parse import urlencode

import numpy as np
import pandas as pd

from src.paths import OBS_REAL_CSV

MAPA_URL = "https://sinca.mma.gob.cl/mapainteractivo/index.html?q=1649088011&z=7"
JSON_URL = "https://sinca.mma.gob.cl/index.php/json/listadomapa2k19/"
UA = "Mozilla/5.0 (X11; Linux x86_64; rv:161.0) Gecko/20100101 Firefox/161.0"


def descargar_sinca() -> list[dict]:
    cj = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    op.addheaders = [("User-Agent", UA), ("Accept-Language", "es-CL,es;q=0.9")]
    op.open(MAPA_URL, timeout=15).read()
    req = urllib.request.Request(JSON_URL, headers={"Accept": "*/*", "Referer": MAPA_URL})
    raw = op.open(req, timeout=15).read().decode("utf-8", errors="replace")
    if not raw.lstrip().startswith("["):
        raise RuntimeError(f"Se recibió HTML: {raw[:200]}")
    return json.loads(raw)


def sinca_a_df(datos: list[dict]) -> pd.DataFrame:
    filas, codigos = [], set()
    for est in datos:
        for item in est.get("realtime", []):
            cod = item.get("code")
            codigos.add(cod)
            for row in item.get("info", {}).get("rows", []):
                c = row.get("c", [])
                if len(c) >= 2 and c[0].get("v") is not None and c[1].get("v") is not None:
                    filas.append({
                        "key": est["key"], "estacion": est["nombre"],
                        "comuna": est["comuna"], "region": est["region"],
                        "lat": est["latitud"], "lon": est["longitud"],
                        "hora": c[0]["v"], "code": cod, "valor": c[1]["v"],
                    })
    print("Códigos disponibles en realtime:", sorted(codigos))  # ¿hay TEMP, RHUM, WSPD?
    if not filas:
        raise RuntimeError("SINCA no devolvió mediciones de PM10/PM2,5 (¿cambió el formato del JSON?)")
    df = pd.DataFrame(filas)
    df = df[df["code"].isin(["PM10", "PM25"])].copy()
    if df.empty:
        raise RuntimeError("SINCA no devolvió mediciones de PM10/PM2,5 en realtime.")
    df["hora"] = pd.to_datetime(df["hora"])
    df["valor"] = pd.to_numeric(df["valor"], errors="coerce")
    meta = ["key", "estacion", "comuna", "region", "lat", "lon"]
    ancho = df.pivot_table(index=meta + ["hora"], columns="code", values="valor").reset_index()
    ancho.columns.name = None
    ancho = ancho.rename(columns={"PM10": "pm10", "PM25": "pm25"})
    for c in ("pm10", "pm25"):
        if c not in ancho:
            ancho[c] = np.nan
    return ancho[meta + ["hora", "pm10", "pm25"]]  # solo material particulado (SINCA no trae meteo en este endpoint)


def meteo_open_meteo(est: pd.DataFrame, lote: int = 50) -> pd.DataFrame:
    est = est.drop_duplicates("key")[["key", "lat", "lon"]].reset_index(drop=True)
    hourly = ("temperature_2m,relative_humidity_2m,wind_speed_10m,"
              "wind_direction_10m,precipitation,boundary_layer_height,surface_pressure")
    out = []
    for i in range(0, len(est), lote):
        b = est.iloc[i:i + lote]
        q = urlencode({
            "latitude": ",".join(map(str, b.lat)), "longitude": ",".join(map(str, b.lon)),
            "hourly": hourly, "past_days": 3, "forecast_days": 1,
            "wind_speed_unit": "ms", "timezone": "America/Santiago",
        })
        with urllib.request.urlopen(f"https://api.open-meteo.com/v1/forecast?{q}", timeout=30) as r:
            resp = json.load(r)
        resp = resp if isinstance(resp, list) else [resp]
        for key, loc in zip(b.key, resp):
            d = pd.DataFrame(loc["hourly"])
            d["key"] = key
            out.append(d)
    m = pd.concat(out)
    m["hora"] = pd.to_datetime(m.pop("time"))
    wd = np.deg2rad(m["wind_direction_10m"])
    m["u"] = -m["wind_speed_10m"] * np.sin(wd)   # convención meteorológica
    m["v"] = -m["wind_speed_10m"] * np.cos(wd)
    return m.rename(columns={
        "temperature_2m": "T", "relative_humidity_2m": "RH",
        "wind_speed_10m": "ws", "precipitation": "precip",
        "boundary_layer_height": "blh", "wind_direction_10m": "wd",
        "surface_pressure": "pres",
    })


def main():
    aire = sinca_a_df(descargar_sinca())
    met = meteo_open_meteo(aire)
    nuevo = aire.merge(met, on=["key", "hora"], how="left")
    nuevo["hsin"] = np.sin(2 * np.pi * nuevo["hora"].dt.hour / 24)
    nuevo["hcos"] = np.cos(2 * np.pi * nuevo["hora"].dt.hour / 24)
    nuevo["weekend"] = (nuevo["hora"].dt.dayofweek >= 5).astype(int)

    OBS_REAL_CSV.parent.mkdir(parents=True, exist_ok=True)
    if OBS_REAL_CSV.exists():
        previo = pd.read_csv(OBS_REAL_CSV, parse_dates=["hora"])
        nuevo = pd.concat([previo, nuevo])
    nuevo = (nuevo.drop_duplicates(["key", "hora"], keep="last")
                  .sort_values(["key", "hora"]))
    nuevo.to_csv(OBS_REAL_CSV, index=False)
    print(f"{len(nuevo)} filas, {nuevo.key.nunique()} estaciones")


if __name__ == "__main__":
    main()
