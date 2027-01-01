import argparse
import json
import logging
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

from src.datos import observaciones, pronostico
from src.paths import DESCARGAS_JSONL
from src.registro import configurar

log = logging.getLogger("tablero.salud")


def problemas(max_datos_h: float, max_descarga_h: float, max_pronostico_h: float = 12) -> list[str]:
    out = []
    # el aire se pide cada 12 h y lo demás cada 6
    for fuente, nombre, limite in (("clima", "El pronóstico por comuna", max_pronostico_h),
                                   ("aire", "El aire estimado", 2 * max_pronostico_h),
                                   ("rejilla", "La temperatura del mapa", max_pronostico_h)):
        hace = pronostico.descargado_hace(fuente)
        if hace is None or hace > limite * 3600:
            out.append(f"{nombre} no se actualiza hace más de {limite:g} h.")
    ultima = observaciones.ultima_hora() if observaciones.existe() else None
    if ultima is None:
        out.append(f"No hay observaciones en {observaciones.ruta()}.")
    else:
        edad = datetime.now(timezone.utc) - ultima
        if edad > timedelta(hours=max_datos_h):
            out.append(f"La medición más nueva es del {ultima:%d/%m a las %H:%M} ({edad.total_seconds() / 3600:.0f} h).")

    corridas = [json.loads(l) for l in DESCARGAS_JSONL.read_text().splitlines() if l.strip()] if DESCARGAS_JSONL.exists() else []
    if not corridas:
        out.append("No hay registro de descargas.")
    else:
        ultima = corridas[-1]
        if not ultima.get("ok"):
            out.append(f"La última descarga falló: {ultima.get('error', 'sin detalle')}.")
        exitosas = [c for c in corridas if c.get("ok")]
        if not exitosas or datetime.now(timezone.utc) - datetime.fromisoformat(exitosas[-1]["fin"]) > timedelta(hours=max_descarga_h):
            out.append(f"No hay una descarga exitosa en las últimas {max_descarga_h:g} h.")
    return out


def avisar(lineas: list[str]) -> None:
    url = os.environ.get("TC_ALERTA_URL")
    if not url:
        return
    texto = "tablero-clima: " + " ".join(lineas)
    req = urllib.request.Request(url, data=json.dumps({"text": texto, "content": texto}).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=10).read()
    except Exception:  # noqa: BLE001
        log.exception("No se pudo enviar la alerta")


if __name__ == "__main__":
    configurar()
    p = argparse.ArgumentParser(description="Revisa que los datos estén al día.")
    p.add_argument("--max-datos-h", type=float, default=6)
    p.add_argument("--max-descarga-h", type=float, default=3)
    args = p.parse_args()
    malos = problemas(args.max_datos_h, args.max_descarga_h)
    for m in malos:
        log.error(m)
    if malos:
        avisar(malos)
        sys.exit(1)
    log.info("Datos al día.")
