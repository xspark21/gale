"""Servidor de datos: el PC que COMPUTA.

    python -m scripts.data_server                 # escucha en 0.0.0.0:8100

Calcula (simulación + IDW) las 17 regiones al arrancar y las vuelve a calcular al cambiar la hora, en un hilo
aparte. Cada región queda ya serializada y comprimida en memoria, así que atender una petición del dashboard es
solo entregar bytes. El PC de visualización lo consume con:

    TC_DATA_SOURCE=remote TC_DATA_URL=http://<ip-de-este-pc>:8100 python main.py

Endpoints:
    GET /api/health          {"ok": true, "key": "<hora vigente>", ...}
    GET /api/regions         lista de regiones
    GET /api/data?region=X   DataFrame de la región (JSON por columnas, gzip). Cabecera X-Data-Key.
    GET /api/wind?region=X   Viento real de Open-Meteo (consulta bajo demanda, caché por hora). 204 si no hay.

Sin autenticación: pensado para una red local de demo. No exponerlo a internet.
"""
import os

os.environ["TC_DATA_SOURCE"] = "local"   # este proceso calcula; nunca debe pedirle datos a otro

import gzip
import logging
import threading
import time
from datetime import datetime

from flask import Flask, Response, jsonify, request

from src.datos import viento as wind
from src.datos.series import (
    REGIONES,
    compute_region,
    df_to_payload,
    local_key,
    region_points,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("data_server")

app = Flask(__name__)
_lock = threading.Lock()
_state: dict = {"key": None, "payloads": {}, "built_at": None, "build_seconds": None}


def build_all() -> None:
    """Calcula y serializa todas las regiones; recién al terminar reemplaza el estado (nunca se sirve a medias)."""
    key = local_key()
    t0 = time.perf_counter()
    payloads = {}
    for region in REGIONES:
        df = compute_region(key, region)
        payloads[region] = gzip.compress(df_to_payload(df).encode("utf-8"), compresslevel=5)
    secs = time.perf_counter() - t0
    with _lock:
        _state.update(key=key, payloads=payloads, built_at=datetime.now().isoformat(timespec="seconds"),
                      build_seconds=round(secs, 2))
    size = sum(len(v) for v in payloads.values()) / 1024
    log.info("Datos de %s listos: %d regiones, %.0f KB comprimidos, %.1f s", key, len(payloads), size, secs)


def _refresher() -> None:
    while True:
        time.sleep(15)
        try:
            if local_key() != _state["key"]:
                build_all()
        except Exception:
            log.exception("Falló la actualización horaria; se sigue sirviendo la hora anterior")


@app.get("/api/health")
def health():
    with _lock:
        return jsonify(ok=_state["key"] is not None, key=_state["key"], regions=len(_state["payloads"]),
                       built_at=_state["built_at"], build_seconds=_state["build_seconds"], wind=wind.status())


@app.get("/api/regions")
def regions():
    return jsonify(REGIONES)


@app.get("/api/data")
def data():
    region = request.args.get("region", "")
    with _lock:
        payload, key = _state["payloads"].get(region), _state["key"]
    if payload is None:
        return jsonify(error=f"región desconocida: {region!r}", regiones=REGIONES), 404
    return Response(payload, mimetype="application/json",
                    headers={"Content-Encoding": "gzip", "X-Data-Key": key, "Cache-Control": "no-store"})


@app.get("/api/wind")
def wind_api():
    region = request.args.get("region", "")
    if region not in REGIONES:
        return jsonify(error=f"región desconocida: {region!r}", regiones=REGIONES), 404
    df = wind.get_wind(region, local_key(), region_points(region))
    if df is None or df.empty:
        return "", 204
    return jsonify(key=local_key(), source=wind.API_URL, points=df.to_dict("records"))


if __name__ == "__main__":
    build_all()
    threading.Thread(target=_refresher, daemon=True).start()
    host, port = os.getenv("TC_DATA_HOST", "0.0.0.0"), int(os.getenv("TC_DATA_PORT", "8100"))
    log.info("Sirviendo datos en http://%s:%s", host, port)
    app.run(host=host, port=port, threaded=True)
