"""Búsqueda de lugares para la bitácora: comunas (GeoJSON), catálogo propio y OpenStreetMap.

Orden: primero lo local (rápido y sin internet); OpenStreetMap solo como respaldo cuando lo
local da pocos resultados. Si no hay conexión, la búsqueda sigue funcionando con lo local.
La región activa (la del selector de la barra superior) solo prioriza: sus lugares salen primero,
pero se puede registrar una salida en cualquier parte de Chile.
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.parse
import urllib.request
from functools import lru_cache

from src.dominio.bitacora import _bbox_centro, _norm, _resolver_coords
from src.paths import CATALOGO, COMUNAS_GEOJSON

LUGARES_JSON = CATALOGO / "lugares.json"
NOMINATIM_URL = os.environ.get("NOMINATIM_URL", "https://nominatim.openstreetmap.org/search")
# La política de Nominatim exige identificar la app. Pon aquí un contacto real (o usa la variable de entorno).
USER_AGENT = os.environ.get("NOMINATIM_UA", "AireRM-Bitacora/1.0 (contacto: tu-correo@ejemplo.cl)")
TIMEOUT_S = 3.0
DEBOUNCE_S = 0.45      # espera a que el usuario deje de teclear antes de consultar
INTERVALO_S = 1.1      # Nominatim permite como máximo 1 consulta por segundo
MIN_OSM = 3            # caracteres mínimos para consultar OSM
LIMITE = 8

# ───────────── regiones ─────────────

REGIONES_ORDEN = [  # de norte a sur: (clave, nombre)
    ("arica", "Arica y Parinacota"), ("tarapaca", "Tarapacá"), ("antofagasta", "Antofagasta"),
    ("atacama", "Atacama"), ("coquimbo", "Coquimbo"), ("valparaiso", "Valparaíso"),
    ("metropolitana", "Metropolitana de Santiago"), ("ohiggins", "O'Higgins"), ("maule", "Maule"),
    ("nuble", "Ñuble"), ("biobio", "Biobío"), ("araucania", "La Araucanía"), ("losrios", "Los Ríos"),
    ("loslagos", "Los Lagos"), ("aysen", "Aysén"), ("magallanes", "Magallanes y la Antártica Chilena"),
]
NOMBRE_REGION = dict(REGIONES_ORDEN)
_CODIGOS = {"15": "arica", "1": "tarapaca", "2": "antofagasta", "3": "atacama", "4": "coquimbo",
            "5": "valparaiso", "13": "metropolitana", "6": "ohiggins", "7": "maule", "16": "nuble",
            "8": "biobio", "9": "araucania", "14": "losrios", "10": "loslagos", "11": "aysen",
            "12": "magallanes"}
_CLAVES_REGION = ("region", "nom_reg", "nombre_region", "nom_region", "reg", "cod_reg", "codregion",
                  "cod_region", "region_cod")
_CLAVES_NOMBRE = ("comuna", "nom_com", "nombre_comuna", "nom_comuna", "nombre", "name")


def region_de(valor) -> str | None:
    """Clave de región a partir de un nombre ('Región de Valparaíso') o un código CUT (5)."""
    if valor is None:
        return None
    crudo = str(valor).strip()
    if crudo.isdigit():
        return _CODIGOS.get(crudo.lstrip("0"))
    t = _norm(crudo)
    return next((k for k, _ in REGIONES_ORDEN if k in t), None)


def _prop(props: dict, claves) -> object:
    bajas = {k.lower(): v for k, v in props.items()}
    return next((bajas[c] for c in claves if bajas.get(c) not in (None, "")), None)


# ───────────── local ─────────────

@lru_cache(maxsize=1)
def _locales() -> tuple[dict, ...]:
    out: list[dict] = []
    try:
        with open(LUGARES_JSON, encoding="utf-8") as f:
            for it in json.load(f):
                out.append({
                    "nombre": f"{it['nombre']}, {it['comuna']}", "tipo": it.get("tipo", "Lugar"),
                    "lat": float(it["lat"]), "lon": float(it["lon"]), "fuente": "catalogo",
                    "region": it.get("region"),
                })
    except (OSError, ValueError, KeyError):
        pass
    try:
        with open(COMUNAS_GEOJSON, encoding="utf-8") as f:
            for ft in json.load(f).get("features", []):
                props = ft.get("properties") or {}
                nombre = _prop(props, _CLAVES_NOMBRE)
                centro = _bbox_centro((ft.get("geometry") or {}).get("coordinates"))
                if isinstance(nombre, str) and centro:
                    out.append({"nombre": nombre, "tipo": "Comuna", "lat": centro[0], "lon": centro[1],
                                "fuente": "comuna", "region": region_de(_prop(props, _CLAVES_REGION))})
    except (OSError, ValueError):
        pass
    return tuple(out)


def comunas_con_region() -> bool:
    """False si el GeoJSON no trae una propiedad de región reconocible (no se puede filtrar comunas)."""
    return any(l["fuente"] == "comuna" and l["region"] for l in _locales())


def _de_region(l: dict, region: str | None) -> bool:
    return not region or not l.get("region") or l["region"] == region


def populares(n: int = 12, region: str | None = None) -> list[dict]:
    cat = [l for l in _locales() if l["fuente"] == "catalogo" and _de_region(l, region)]
    if cat or not region:
        return cat[:n]
    comunas = sorted((l for l in _locales() if l["fuente"] == "comuna" and l["region"] == region),
                     key=lambda l: l["nombre"])
    return comunas[:n]


def buscar_locales(consulta: str, limite: int = LIMITE, region: str | None = None) -> list[dict]:
    """Coincidencias locales; si hay `region`, los lugares de esa región van primero."""
    palabras = [_norm(p) for p in consulta.split() if _norm(p)]
    if not palabras:
        return []
    hallados = []
    for l in _locales():
        texto = _norm(f"{l['nombre']} {l['tipo']}")
        if all(p in texto for p in palabras):
            empieza = _norm(l["nombre"]).startswith(palabras[0])
            hallados.append((bool(region) and l.get("region") != region, not empieza, len(l["nombre"]), l))
    hallados.sort(key=lambda t: t[:3])
    return [l for *_, l in hallados[:limite]]


# ───────────── OpenStreetMap (Nominatim) ─────────────

_lock = threading.Lock()
_lock_token = threading.Lock()
_token = 0
_ultimo = 0.0
_cache: dict[str, list[dict]] = {}

_TIPOS_OSM = {"peak": "Cerro", "hill": "Cerro", "volcano": "Volcán", "park": "Parque",
              "nature_reserve": "Reserva", "national_park": "Parque", "administrative": "Zona administrativa",
              "city": "Ciudad", "suburb": "Barrio"}


def _parsear_osm(datos) -> list[dict]:
    out = []
    for it in datos if isinstance(datos, list) else []:
        try:
            lat, lon = float(it["lat"]), float(it["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        todas = [p.strip() for p in (it.get("display_name") or "").split(",") if p.strip()]
        region = next((region_de(p) for p in todas if p.startswith(("Región", "Region"))), None)
        partes = [p for p in todas if not p.startswith(("Provincia de", "Región", "Region")) and p != "Chile"]
        nombre = ", ".join(partes[:3]) or it.get("name") or ""
        if not nombre:
            continue
        tipo = _TIPOS_OSM.get(it.get("type"), (it.get("type") or "Lugar").replace("_", " ").capitalize())
        out.append({"nombre": nombre, "tipo": tipo, "lat": lat, "lon": lon, "fuente": "osm", "region": region})
    return out


def _consultar_osm(consulta: str) -> list[dict] | None:
    """Lista de lugares de todo Chile; None si no hay conexión o el servicio falló."""
    global _token, _ultimo
    clave = _norm(consulta)
    if clave in _cache:
        return _cache[clave]
    with _lock_token:
        _token += 1
        mio = _token
    time.sleep(DEBOUNCE_S)
    if mio != _token:          # el usuario siguió escribiendo: esta consulta ya no sirve
        return []
    with _lock:
        espera = INTERVALO_S - (time.monotonic() - _ultimo)
        if espera > 0:
            time.sleep(espera)
        if mio != _token:
            return []
        _ultimo = time.monotonic()
        url = NOMINATIM_URL + "?" + urllib.parse.urlencode({
            "q": consulta, "format": "jsonv2", "countrycodes": "cl", "limit": 10,
            "accept-language": "es", "addressdetails": 0,
        })
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
                datos = json.loads(resp.read().decode("utf-8"))
        except (OSError, ValueError):   # URLError y timeouts son OSError
            return None
    res = _parsear_osm(datos)
    if len(_cache) > 500:
        _cache.clear()
    _cache[clave] = res
    return res


# ───────────── API pública ─────────────

def buscar(consulta: str, region: str | None = None, limite: int = LIMITE) -> tuple[list[dict], str]:
    """(lugares, estado_osm). estado_osm: 'ok' | 'sin_conexion' | 'omitido'."""
    q = (consulta or "").strip()
    if len(_norm(q)) < 2:
        return populares(region=region), "omitido"
    res = buscar_locales(q, limite, region)
    estado = "omitido"
    if len(q) >= MIN_OSM and len(res) < 5:
        osm = _consultar_osm(q)
        if osm is None:
            estado = "sin_conexion"
        else:
            estado = "ok"
            vistos = {_norm(l["nombre"]) for l in res}
            res += [l for l in osm if _norm(l["nombre"]) not in vistos]
    if region:  # orden estable: primero la región activa
        res.sort(key=lambda l: l.get("region") != region)
    return res[:limite], estado


def detalle_region(lugar: dict) -> str:
    return NOMBRE_REGION.get(lugar.get("region") or "", "")


# Rectángulo aproximado de la Región Metropolitana (solo para avisar que la referencia de aire es de la RM).
_RM = (-34.35, -32.85, -71.75, -69.75)


def fuera_de_rm(sel: dict) -> bool:
    """True si el lugar elegido está claramente fuera de la RM (False si no se puede ubicar)."""
    lat, lon = sel.get("lat"), sel.get("lon")
    if lat is None or lon is None:
        c = _resolver_coords({"comuna_lugar": sel.get("nombre", "")})
        if not c:
            return False
        lat, lon = c
    return not (_RM[0] <= lat <= _RM[1] and _RM[2] <= lon <= _RM[3])


def codificar(lugar: dict) -> str:
    """Valor para el Dropdown: texto JSON con nombre y coordenadas."""
    d = {"n": lugar["nombre"]}
    if lugar.get("lat") is not None and lugar.get("lon") is not None:
        d["lat"], d["lon"] = round(float(lugar["lat"]), 5), round(float(lugar["lon"]), 5)
    return json.dumps(d, ensure_ascii=False, separators=(",", ":"))


def decodificar(valor) -> dict:
    """{'nombre', 'lat', 'lon'}; acepta también texto plano (registros o valores antiguos)."""
    if isinstance(valor, str) and valor.startswith("{"):
        try:
            d = json.loads(valor)
            return {"nombre": str(d.get("n", "")).strip(), "lat": d.get("lat"), "lon": d.get("lon")}
        except ValueError:
            pass
    return {"nombre": str(valor or "").strip(), "lat": None, "lon": None}
