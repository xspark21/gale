import http.cookiejar
import json
import logging
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import numpy as np
import pandas as pd

from src.datos import geo, observaciones, pronostico, relieve
from src.dominio.hora import TZ_LOCAL, TZ_SINCA, ahora_local
from src.paths import DESCARGAS_JSONL
from src.registro import configurar

log = logging.getLogger("tablero.datos")
INTENTOS = 3
# alcanza para el cupo por minuto de Open-Meteo; los de la hora y el día no se esperan
PAUSA_MAX_S = 90
# Horas UTC en que ya está publicada la última corrida: GFS, ICON y ECMWF salen cada 6 h con hasta 7 h de demora, y CAMS
# cada 12 h con 10 h. Pedir antes devuelve el mismo pronóstico y gasta el cupo de Open-Meteo, que cobra por ubicación.
TURNOS_CLIMA = (1.5, 7.5, 13.5, 19.5)
TURNOS_AIRE = (1.5, 13.5)
DIAS = {"past_days": 1, "forecast_days": 4}
OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
AIRE_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
# µg/m³ → ppb a 25 °C y 1 atm: 24,45 / masa molar
PPB_POR_UG = {"o3": 24.45 / 48.00, "no2": 24.45 / 46.01}
NOMBRES = {
    "temperature_2m": "T", "relative_humidity_2m": "RH", "precipitation": "precip", "precipitation_probability": "prob_lluvia",
    "wind_speed_10m": "ws", "wind_direction_10m": "wd", "weather_code": "codigo", "surface_pressure": "pres",
    "pm2_5": "pm25", "ozone": "o3", "nitrogen_dioxide": "no2",
}

MAPA_URL = "https://sinca.mma.gob.cl/mapainteractivo/index.html?q=1649088011&z=7"
JSON_URL = "https://sinca.mma.gob.cl/index.php/json/listadomapa2k19/"
# El gráfico de SINCA codifica 0 = «no disponible» y medición + 10 en el resto.
DESFASE_SINCA = 10
# MP en µg/m³; O₃ y NO₂ en ppbv
CODIGOS = {"PM10": "pm10", "PM25": "pm25", "0008": "o3", "0003": "no2"}
UA = "Mozilla/5.0 (X11; Linux x86_64; rv:161.0) Gecko/20100101 Firefox/161.0"


class SinCupo(RuntimeError):
    def __init__(self, motivo: str, espera_s: int):
        libre = ahora_local() + timedelta(seconds=espera_s)
        super().__init__(f"Open-Meteo no acepta más consultas hasta el {libre:%d/%m a las %H:%M} ({motivo})")
        self.espera_s = espera_s


def con_reintentos(nombre: str, fn, *args, espera: float = 5.0, **kwargs):
    for intento in range(1, INTENTOS + 1):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:  # noqa: BLE001
            pausa = exc.espera_s if isinstance(exc, SinCupo) else espera * intento
            if intento == INTENTOS or pausa > PAUSA_MAX_S:
                raise
            log.warning("%s falló (intento %d/%d): %s", nombre, intento, INTENTOS, exc)
            time.sleep(pausa)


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
    log.debug("Códigos disponibles en realtime: %s", sorted(codigos))
    if not filas:
        raise RuntimeError("SINCA no devolvió mediciones de PM10/PM2,5 (¿cambió el formato del JSON?)")
    df = pd.DataFrame(filas)
    df = df[df["code"].isin(CODIGOS)].copy()
    if not df["code"].isin(["PM10", "PM25"]).any():
        raise RuntimeError("SINCA no devolvió mediciones de PM10/PM2,5 en realtime.")
    df["hora"] = pd.to_datetime(df["hora"]).dt.tz_localize(TZ_SINCA)
    crudo = pd.to_numeric(df["valor"], errors="coerce")
    df["valor"] = crudo.where(crudo >= DESFASE_SINCA) - DESFASE_SINCA
    meta = ["key", "estacion", "comuna", "region", "lat", "lon"]
    ancho = df.pivot_table(index=meta + ["hora"], columns="code", values="valor").reset_index()
    ancho.columns.name = None
    ancho = ancho.rename(columns=CODIGOS)
    for c in CODIGOS.values():
        if c not in ancho:
            ancho[c] = np.nan
    return ancho[meta + ["hora", *CODIGOS.values()]]


def _motivo(exc: urllib.error.HTTPError) -> str:
    try:
        return json.load(exc)["reason"]
    except (ValueError, KeyError, TypeError):
        return str(exc)


def _open_meteo(lats: list[float], lons: list[float], url: str = OPEN_METEO_URL, **params) -> list[dict]:
    q = urlencode({"latitude": ",".join(map(str, lats)), "longitude": ",".join(map(str, lons)),
                   "timezone": "America/Santiago", **params})
    try:
        with urllib.request.urlopen(f"{url}?{q}", timeout=60) as r:
            resp = json.load(r)
    except urllib.error.HTTPError as exc:
        espera = exc.headers.get("Retry-After", "")
        if exc.code != 429 or not espera.isdigit():
            raise
        raise SinCupo(_motivo(exc), int(espera)) from None
    return resp if isinstance(resp, list) else [resp]


def _por_ubicacion(sitios: list[tuple], clave: str, url: str, lote: int = 100, **params) -> pd.DataFrame:
    out = []
    for i in range(0, len(sitios), lote):
        b = sitios[i:i + lote]
        for (nombre, _, _), loc in zip(b, _open_meteo([s[1] for s in b], [s[2] for s in b], url, **DIAS, **params)):
            out.append(pd.DataFrame(loc["hourly"]).assign(**{clave: nombre}))
    m = pd.concat(out)
    m["hora"] = pd.to_datetime(m.pop("time"))
    return m


def _comunas() -> list[tuple]:
    return [(c.nombre, c.lat, c.lon) for c in geo.comunas() if c.region != "Zona sin demarcar"]


def _avisar(que: str, exc: Exception) -> None:
    log.error("%s: %s", que, exc, exc_info=None if isinstance(exc, SinCupo) else exc)


def clima_estaciones(aire: pd.DataFrame) -> pd.DataFrame:
    sitios = list(aire.drop_duplicates("key")[["key", "lat", "lon"]].itertuples(index=False, name=None))
    return _por_ubicacion(
        sitios, "key", OPEN_METEO_URL, wind_speed_unit="ms",
        hourly="temperature_2m,relative_humidity_2m,wind_speed_10m,wind_direction_10m,precipitation,surface_pressure",
    ).rename(columns=NOMBRES)


def clima_comunas() -> pd.DataFrame:
    return _por_ubicacion(
        _comunas(), "comuna", OPEN_METEO_URL,
        hourly="temperature_2m,relative_humidity_2m,precipitation,precipitation_probability,"
               "wind_speed_10m,wind_direction_10m,weather_code",
    ).rename(columns=NOMBRES)


def clima_rejilla() -> pd.DataFrame:
    sitios = list(relieve.rejilla()[["punto", "lat", "lon"]].itertuples(index=False, name=None))
    return _por_ubicacion(sitios, "punto", OPEN_METEO_URL, hourly="temperature_2m").rename(columns=NOMBRES)


def aire_comunas() -> pd.DataFrame:
    m = _por_ubicacion(_comunas(), "comuna", AIRE_URL, hourly="pm2_5,pm10,ozone,nitrogen_dioxide").rename(columns=NOMBRES)
    for gas, factor in PPB_POR_UG.items():
        m[gas] = m[gas] * factor
    return m


def _registrar(metricas: dict) -> None:
    DESCARGAS_JSONL.parent.mkdir(parents=True, exist_ok=True)
    with DESCARGAS_JSONL.open("a", encoding="utf-8") as f:
        f.write(json.dumps(metricas, ensure_ascii=False, default=str) + "\n")


def _ultimo_turno(horas: tuple[float, ...], ahora: float) -> float:
    hoy = ahora // 86400 * 86400
    return max(t for dia in (hoy - 86400, hoy) for h in horas if (t := dia + h * 3600) <= ahora)


def _vigente(fuente: str, turnos: tuple[float, ...]) -> bool:
    return pronostico.descargado(fuente) >= _ultimo_turno(turnos, time.time())


def _renovar(fuente: str, turnos: tuple[float, ...], bajar, guardar, metricas: dict, forzar: bool) -> None:
    if not forzar and _vigente(fuente, turnos):
        return
    try:
        t0 = time.monotonic()
        filas = guardar(con_reintentos(f"Open-Meteo, {fuente}", bajar))
        metricas |= {f"{fuente}_filas": filas, f"{fuente}_s": round(time.monotonic() - t0, 2)}
        log.info("Pronóstico de %s: %d filas en %.1f s", fuente, filas, metricas[f"{fuente}_s"])
    except Exception as exc:  # noqa: BLE001
        metricas[f"{fuente}_error"] = f"{type(exc).__name__}: {exc}"
        _avisar(f"No se renovó el pronóstico de {fuente}; sigue el anterior", exc)


def _con_meteorologia(aire: pd.DataFrame) -> pd.DataFrame:
    chile = aire["hora"].dt.tz_convert(TZ_LOCAL).dt.tz_localize(None)
    meteo = pronostico.de_estaciones(chile.min()).rename(columns={"hora": "chile"})
    return aire.astype({"key": str}).assign(chile=chile).merge(meteo, on=["key", "chile"], how="left").drop(columns="chile")


def _observaciones(metricas: dict, forzar: bool = False) -> bool:
    try:
        t0 = time.monotonic()
        aire = sinca_a_df(con_reintentos("SINCA", descargar_sinca))
        metricas["sinca_s"] = round(time.monotonic() - t0, 2)
        _renovar("estaciones", TURNOS_CLIMA, lambda: clima_estaciones(aire), pronostico.guardar_estaciones, metricas, forzar)
        resumen = observaciones.guardar(_con_meteorologia(aire))
        metricas |= resumen | {"ok": True}
        log.info("Observaciones: %d filas nuevas, %d estaciones activas, %d sin datos; última hora %s",
                 resumen["filas_nuevas"], resumen["estaciones_activas"], len(resumen["estaciones_caidas"]),
                 resumen["ultima_hora"])
        return True
    except Exception as exc:  # noqa: BLE001
        metricas["error"] = f"{type(exc).__name__}: {exc}"
        log.exception("No se guardaron observaciones")
        return False


def _pronostico(metricas: dict, forzar: bool = False) -> None:
    _renovar("clima", TURNOS_CLIMA, clima_comunas, pronostico.guardar_clima, metricas, forzar)
    # el aire se guarda sobre las horas del clima: con uno atrasado, los días nuevos quedarían sin aire hasta el otro turno
    if _vigente("clima", TURNOS_CLIMA):
        _renovar("aire", TURNOS_AIRE, aire_comunas, pronostico.guardar_aire, metricas, forzar)
    # al final: con las anteriores puede pasar las 600 ubicaciones por minuto que acepta Open-Meteo y tener que esperar
    _renovar("rejilla", TURNOS_CLIMA, clima_rejilla, pronostico.guardar_rejilla, metricas, forzar)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    forzar = "--pronostico" in argv
    metricas: dict = {"inicio": datetime.now(timezone.utc).isoformat(), "ok": False}
    ok = _observaciones(metricas, forzar)
    _pronostico(metricas, forzar)
    metricas["fin"] = datetime.now(timezone.utc).isoformat()
    _registrar(metricas)
    return 0 if ok else 1


if __name__ == "__main__":
    configurar()
    sys.exit(main())
