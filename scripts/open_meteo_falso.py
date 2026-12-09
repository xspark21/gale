"""Open-Meteo FALSO: imita /v1/forecast (solo `current` de viento) con un campo de viento inventado y suave.

Sirve para (1) probar la app sin gastar cuota, y (2) hacer demos SIN INTERNET con viento "simulado":

    python tools/open_meteo_falso.py                       # escucha en 127.0.0.1:8200
    TC_WIND_URL=http://127.0.0.1:8200/v1/forecast python data_server.py     # (o main.py en modo local)

Respeta el formato real: una ubicación -> objeto; varias -> lista de objetos, en el mismo orden pedido.
"""
import math
import os
from datetime import datetime, timezone

from flask import Flask, jsonify, request

app = Flask(__name__)


def _wind(lat: float, lon: float, hour: int) -> tuple[float, float]:
    speed = 14 + 9 * math.sin(lat * 2.1 + hour / 4) + 5 * math.cos(lon * 3.3)
    direction = (210 + 70 * math.sin(lon * 1.7 - hour / 9) + 35 * math.cos(lat * 2.9)) % 360
    return round(max(speed, 0.5), 1), round(direction)


@app.get("/v1/forecast")
def forecast():
    lats = [float(x) for x in request.args.get("latitude", "").split(",") if x]
    lons = [float(x) for x in request.args.get("longitude", "").split(",") if x]
    if not lats or len(lats) != len(lons):
        return jsonify(error=True, reason="latitude y longitude deben tener la misma cantidad de valores"), 400
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    out = []
    for la, lo in zip(lats, lons):
        s, d = _wind(la, lo, now.hour)
        out.append({"latitude": la, "longitude": lo, "utc_offset_seconds": 0, "timezone": "GMT",
                    "current_units": {"wind_speed_10m": "km/h", "wind_direction_10m": "°"},
                    "current": {"time": now.strftime("%Y-%m-%dT%H:%M"), "interval": 900,
                                "wind_speed_10m": s, "wind_direction_10m": d}})
    return jsonify(out if len(out) > 1 else out[0])


if __name__ == "__main__":
    app.run(host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8200")))
