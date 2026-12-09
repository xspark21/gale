#!/usr/bin/env python3
"""Activa un caso del catálogo (data/catalogo/escenarios.json) en una instancia en marcha, vía POST /api/escenarios/<nombre>.

  export TOKEN_ACTUALIZACION="tu-clave"
  python -m scripts.enviar_escenario --lista                          # casos disponibles
  python -m scripts.enviar_escenario alerta
  python -m scripts.enviar_escenario emergencia --inicio 2026-07-10   # fechas dentro del período GEC (1 may - 31 ago)
  python -m scripts.enviar_escenario alerta --real                    # quita el rótulo de demostración
  python -m scripts.enviar_escenario alerta --url https://tu-sitio
"""  # noqa: EXE001
import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("escenario", nargs="?", help="verano, otono, alerta, preemergencia, emergencia (o el que agregues al catálogo)")
ap.add_argument("--url", default="http://127.0.0.1:8050")
ap.add_argument("--inicio", help="fecha del primer día (AAAA-MM-DD); por defecto, hoy")
ap.add_argument("--real", action="store_true", help='quita el rótulo de demostración ("demo": false)')
ap.add_argument("--lista", action="store_true")
a = ap.parse_args()
base = a.url.rstrip("/")


def llamar(req):
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.read().decode()
    except urllib.error.HTTPError as e:
        sys.exit(f"{e.code} {e.read().decode()}")


if a.lista or not a.escenario:
    for k, v in json.loads(llamar(urllib.request.Request(base + "/api/escenarios"))).items():
        print(f"{k:15} {v['nombre']}  ({v['dias']} días)")
    sys.exit(0)

token = os.environ.get("TOKEN_ACTUALIZACION") or sys.exit("Define TOKEN_ACTUALIZACION en el entorno.")
q = {k: v for k, v in (("inicio", a.inicio), ("real", "1" if a.real else None)) if v}
url = f"{base}/api/escenarios/{urllib.parse.quote(a.escenario)}" + (f"?{urllib.parse.urlencode(q)}" if q else "")
print(llamar(urllib.request.Request(url, data=b"", method="POST", headers={"Authorization": f"Bearer {token}"})))
