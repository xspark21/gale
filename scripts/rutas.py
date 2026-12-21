"""Regenera data/catalogo/rutas.geojson: rutas de senderismo de OpenStreetMap con su perfil de altura."""
import json
import sys
import time
from pathlib import Path

import numpy as np
import requests

from src.datos.geo import haversine_km
from src.dominio import comuna
from src.paths import CATALOGO

OVERPASS = ("https://overpass-api.de/api/interpreter", "https://z.overpass-api.de/api/interpreter")
ELEVACION = "https://api.open-meteo.com/v1/elevation"
ZONA = (-33.75, -70.85, -33.15, -70.2)  # sur, oeste, norte, este: Gran Santiago y su precordillera
LARGO_KM = (1.0, 25.0)  # menos de 1 km son fragmentos o paseos que no hacen una salida
PASO_DEM_M = 90.0  # resolución del modelo de terreno: muestrear más fino solo suma ruido como subidas
MUESTRAS = (8, 150)
UMBRAL_M = 10.0
PASO_M = 15.0
CIRCUITO_M = 250.0
AGENTE = {"User-Agent": "gale-tablero/1.0 (rutas de senderismo)"}
OPERADORES = {"ParqueMet": "Parque Metropolitano de Santiago"}
DESTINO = CATALOGO / "rutas.geojson"


def _overpass() -> list[dict]:
    s, o, n, e = ZONA
    consulta = f'[out:json][timeout:120];relation["route"~"^(hiking|foot)$"]["name"]({s},{o},{n},{e});out body geom;'
    for intento in range(6):
        url = OVERPASS[intento % len(OVERPASS)]
        try:
            r = requests.post(url, data={"data": consulta}, headers=AGENTE, timeout=180)
            r.raise_for_status()
            return r.json()["elements"]
        except (requests.RequestException, ValueError) as err:
            print(f"{url}: {err}")
            time.sleep(45)
    raise SystemExit("Overpass no respondió; prueba más tarde.")


def _tramos(rel: dict) -> list[list[tuple[float, float]]]:
    return [[(p["lat"], p["lon"]) for p in m["geometry"]] for m in rel.get("members", [])
            if m.get("type") == "way" and m.get("role") != "platform" and len(m.get("geometry") or []) >= 2]


def _encadenar(tramos: list[list[tuple[float, float]]]) -> list[list[tuple[float, float]]]:
    pendientes = [list(t) for t in tramos]
    cadenas = []
    while pendientes:
        cadena = pendientes.pop(0)
        unido = True
        while unido:
            unido = False
            for i, t in enumerate(pendientes):
                if t[0] == cadena[-1]:
                    cadena += t[1:]
                elif t[-1] == cadena[-1]:
                    cadena += t[-2::-1]
                elif t[-1] == cadena[0]:
                    cadena = t[:-1] + cadena
                elif t[0] == cadena[0]:
                    cadena = t[:0:-1] + cadena
                else:
                    continue
                pendientes.pop(i)
                unido = True
                break
        cadenas.append(cadena)
    return sorted(cadenas, key=_largo_km, reverse=True)


def _largo_km(linea: list[tuple[float, float]]) -> float:
    a = np.asarray(linea, float)
    return float(haversine_km(a[:-1, 0], a[:-1, 1], a[1:, 0], a[1:, 1]).sum()) if len(a) > 1 else 0.0


def _muestrear(linea: list[tuple[float, float]]) -> np.ndarray:
    a = np.asarray(linea, float)
    acum = np.concatenate([[0.0], np.cumsum(haversine_km(a[:-1, 0], a[:-1, 1], a[1:, 0], a[1:, 1]))])
    n = int(np.clip(round(acum[-1] * 1000 / PASO_DEM_M) + 1, *MUESTRAS))
    pos = np.linspace(0.0, acum[-1], n)
    return np.column_stack([np.interp(pos, acum, a[:, 0]), np.interp(pos, acum, a[:, 1])])


def _alturas(puntos: np.ndarray) -> np.ndarray:
    out: list[float] = []
    for i in range(0, len(puntos), 100):
        lote = puntos[i:i + 100]
        params = {"latitude": ",".join(f"{v:.5f}" for v in lote[:, 0]),
                  "longitude": ",".join(f"{v:.5f}" for v in lote[:, 1])}
        for espera in (1, 20, 60, 120):
            time.sleep(espera)
            try:
                r = requests.get(ELEVACION, headers=AGENTE, timeout=60, params=params)
            except requests.Timeout:
                continue
            if r.status_code != 429:
                break
        else:
            raise SystemExit("Open-Meteo no respondió a tiempo; prueba más tarde.")
        r.raise_for_status()
        out += r.json()["elevation"]
    return np.asarray(out, float)


def _aligerar(linea: list[tuple[float, float]]) -> list[list[float]]:
    out = [linea[0]]
    for p in linea[1:-1]:
        if haversine_km(out[-1][0], out[-1][1], p[0], p[1]) * 1000 >= PASO_M:
            out.append(p)
    out.append(linea[-1])
    return [[round(lon, 5), round(lat, 5)] for lat, lon in out]


def _trazado(rel: dict) -> tuple[list, float] | None:
    cadenas = _encadenar(_tramos(rel))
    largo = sum(_largo_km(c) for c in cadenas)
    return (cadenas, largo) if cadenas and LARGO_KM[0] <= largo <= LARGO_KM[1] else None


def _desnivel(perfil: np.ndarray) -> tuple[float, float]:
    """Subida y bajada acumuladas, contando solo cambios de más de UMBRAL_M desde el último punto contado."""
    sube = baja = 0.0
    ref = perfil[0]
    for h in perfil[1:]:
        if h - ref >= UMBRAL_M:
            sube, ref = sube + h - ref, h
        elif ref - h >= UMBRAL_M:
            baja, ref = baja + ref - h, h
    return sube, baja


def _comuna(lat: float, lon: float) -> str:
    # los polígonos simplificados no siempre cubren la precordillera: ahí vale la comuna más cercana
    return comuna.en_punto(lat, lon) or (comuna.mas_cercana(lat, lon) or ("",))[0]


def _ruta(rel: dict, cadenas: list, largo: float, muestras: np.ndarray, perfil: np.ndarray) -> dict:
    sube, baja = _desnivel(perfil)
    ini, fin = cadenas[0][0], cadenas[0][-1]
    circuito = haversine_km(ini[0], ini[1], fin[0], fin[1]) * 1000 <= CIRCUITO_M
    inicio = muestras[int(np.argmin(perfil))] if circuito else muestras[0 if perfil[0] <= perfil[-1] else -1]
    t = rel["tags"]
    return {
        "type": "Feature",
        "properties": {
            "id": f"osm-{rel['id']}",
            "nombre": t["name"].strip(),
            "operador": OPERADORES.get(t.get("operator", ""), t.get("operator", "")),
            "comuna": _comuna(float(inicio[0]), float(inicio[1])),
            "largo_km": round(largo, 2),
            "circuito": bool(circuito),
            "cota_min": round(float(perfil.min())),
            "cota_max": round(float(perfil.max())),
            "sube_m": round(sube),
            "baja_m": round(baja),
            "inicio": [round(float(inicio[0]), 5), round(float(inicio[1]), 5)],
            "osm": f"https://www.openstreetmap.org/relation/{rel['id']}",
        },
        "geometry": {"type": "MultiLineString", "coordinates": [_aligerar(c) for c in cadenas]},
    }


def main() -> None:
    # `python -m scripts.rutas respuesta.json` reutiliza una respuesta de Overpass guardada
    relaciones = json.loads(Path(sys.argv[1]).read_text())["elements"] if len(sys.argv) > 1 else _overpass()
    validas, descartes = [], []
    for rel in relaciones:
        t = _trazado(rel)
        if t:
            validas.append((rel, *t, _muestrear(t[0][0])))
        else:
            descartes.append(rel["tags"].get("name"))
    # el perfil sale de la cadena más larga: las variantes cortas no cambian la cota ni el desnivel principal
    cortes = np.cumsum([len(m) for *_, m in validas])[:-1]
    perfiles = np.split(_alturas(np.vstack([m for *_, m in validas])), cortes)
    rutas = [_ruta(rel, cadenas, largo, m, perfil) for (rel, cadenas, largo, m), perfil in zip(validas, perfiles)]
    vistos: dict[str, dict] = {}
    for r in sorted(rutas, key=lambda r: -r["properties"]["largo_km"]):
        vistos.setdefault(r["properties"]["nombre"].casefold(), r)  # mismo nombre: queda la versión más larga
    final = sorted(vistos.values(), key=lambda r: r["properties"]["nombre"])
    DESTINO.write_text(json.dumps({
        "type": "FeatureCollection",
        "fuente": "© colaboradores de OpenStreetMap (ODbL) · alturas: Open-Meteo (Copernicus DEM 90 m)",
        "generado": time.strftime("%Y-%m-%d"),
        "features": final,
    }, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(final)} rutas → {DESTINO.name} · fuera por largo o sin trazado: {', '.join(map(str, descartes))}")


if __name__ == "__main__":
    main()
