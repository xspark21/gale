from __future__ import annotations

import json
import os
import threading
import time
import urllib.parse
import urllib.request
from functools import lru_cache

from src.datos.geo import compacto, comunas, haversine_km
from src.paths import CATALOGO

LUGARES_JSON = CATALOGO / "lugares.json"
NOMINATIM_URL = os.environ.get("NOMINATIM_URL", "https://nominatim.openstreetmap.org/search")
# La política de Nominatim exige identificar la app con un contacto real: defínelo en NOMINATIM_UA al desplegar.
USER_AGENT = os.environ.get("NOMINATIM_UA", "Gale-Bitacora/1.0")
TIMEOUT_S = 3.0
DEBOUNCE_S = 0.45
INTERVALO_S = 1.1  # Nominatim permite 1 consulta por segundo
MIN_OSM = 3
LIMITE = 8


REGIONES_ORDEN = [
    ("arica", "Arica y Parinacota"), ("tarapaca", "Tarapacá"), ("antofagasta", "Antofagasta"),
    ("atacama", "Atacama"), ("coquimbo", "Coquimbo"), ("valparaiso", "Valparaíso"),
    ("metropolitana", "Metropolitana de Santiago"), ("ohiggins", "O'Higgins"), ("maule", "Maule"),
    ("nuble", "Ñuble"), ("biobio", "Biobío"), ("araucania", "La Araucanía"), ("losrios", "Los Ríos"),
    ("loslagos", "Los Lagos"), ("aysen", "Aysén"), ("magallanes", "Magallanes y la Antártica Chilena"),
]
NOMBRE_REGION = dict(REGIONES_ORDEN)
PAIS = "chile"  # hace de región en el mapa


def region_de(valor) -> str | None:
    if valor is None:
        return None
    t = compacto(valor)
    return next((k for k, _ in REGIONES_ORDEN if k in t), None)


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
    out += [{"nombre": c.nombre, "tipo": "Comuna", "lat": c.lat, "lon": c.lon, "fuente": "comuna",
             "region": region_de(c.region)} for c in comunas()]
    return tuple(out)


def _de_region(l: dict, region: str | None) -> bool:
    return not region or not l.get("region") or l["region"] == region


def populares(n: int = 12, region: str | None = None) -> list[dict]:
    cat = [l for l in _locales() if l["fuente"] == "catalogo" and _de_region(l, region)]
    if cat or not region:
        return cat[:n]
    de_la_region = sorted((l for l in _locales() if l["fuente"] == "comuna" and l["region"] == region),
                          key=lambda l: l["nombre"])
    return de_la_region[:n]


def buscar_locales(consulta: str, limite: int = LIMITE, region: str | None = None) -> list[dict]:
    palabras = [compacto(p) for p in consulta.split() if compacto(p)]
    if not palabras:
        return []
    hallados = []
    for l in _locales():
        texto = compacto(f"{l['nombre']} {l['tipo']}")
        if all(p in texto for p in palabras):
            empieza = compacto(l["nombre"]).startswith(palabras[0])
            hallados.append((bool(region) and l.get("region") != region, not empieza, len(l["nombre"]), l))
    hallados.sort(key=lambda t: t[:3])
    return [l for *_, l in hallados[:limite]]


_lock = threading.Lock()
_lock_token = threading.Lock()
_token = 0
_ultimo = 0.0
_cache: dict[str, list[dict]] = {}

_TIPOS_OSM = {
    "peak": "Cerro", "hill": "Cerro", "ridge": "Cordón", "saddle": "Portezuelo", "volcano": "Volcán",
    "valley": "Valle", "glacier": "Glaciar", "waterfall": "Cascada", "viewpoint": "Mirador",
    "water": "Laguna", "lake": "Laguna", "river": "Río", "stream": "Estero", "beach": "Playa",
    "park": "Parque", "garden": "Jardín", "nature_reserve": "Reserva", "national_park": "Parque nacional",
    "protected_area": "Área protegida", "square": "Plaza", "stadium": "Estadio", "pitch": "Cancha",
    "sports_centre": "Centro deportivo", "track": "Sendero", "path": "Sendero", "footway": "Sendero",
    "cycleway": "Ciclovía", "pedestrian": "Paseo", "residential": "Calle", "living_street": "Calle",
    "primary": "Avenida", "secondary": "Avenida", "tertiary": "Calle", "unclassified": "Camino",
    "camp_site": "Camping", "alpine_hut": "Refugio", "shelter": "Refugio", "administrative": "Zona administrativa",
    "city": "Ciudad", "town": "Ciudad", "village": "Pueblo", "hamlet": "Caserío", "suburb": "Barrio",
    "neighbourhood": "Barrio", "quarter": "Barrio",
}


def _parsear_osm(datos) -> list[dict]:
    out, vistos = [], set()
    for it in datos if isinstance(datos, list) else []:
        try:
            lat, lon = float(it["lat"]), float(it["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        todas = [p.strip() for p in (it.get("display_name") or "").split(",") if p.strip()]
        region = next((region_de(p) for p in todas if p.startswith(("Región", "Region"))), None)
        partes = [p for p in todas if not p.startswith(("Provincia de", "Región", "Region")) and p != "Chile"
                  and not p.replace(" ", "").isdigit()]
        nombre = ", ".join(partes[:3]) or it.get("name") or ""
        tipo = _TIPOS_OSM.get(it.get("type"), "Lugar")
        if not nombre or (nombre, tipo) in vistos:
            continue
        vistos.add((nombre, tipo))
        out.append({"nombre": nombre, "tipo": tipo, "lat": lat, "lon": lon, "fuente": "osm", "region": region})
    return out


def _consultar_osm(consulta: str) -> list[dict] | None:
    global _token, _ultimo
    clave = compacto(consulta)
    if clave in _cache:
        return _cache[clave]
    with _lock_token:
        _token += 1
        mio = _token
    time.sleep(DEBOUNCE_S)
    if mio != _token:  # el usuario siguió escribiendo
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
        except (OSError, ValueError):  # URLError y los timeouts son OSError
            return None
    res = _parsear_osm(datos)
    if len(_cache) > 500:
        _cache.clear()
    _cache[clave] = res
    return res


def buscar(consulta: str, region: str | None = None, limite: int = LIMITE) -> tuple[list[dict], str]:
    """estado_osm: ok, sin_conexion u omitido."""
    q = (consulta or "").strip()
    if len(compacto(q)) < 2:
        return populares(region=region), "omitido"
    res = buscar_locales(q, limite, region)
    estado = "omitido"
    if len(q) >= MIN_OSM and len(res) < 5:
        osm = _consultar_osm(q)
        if osm is None:
            estado = "sin_conexion"
        else:
            estado = "ok"
            vistos = {compacto(l["nombre"]) for l in res}
            res += [l for l in osm if compacto(l["nombre"]) not in vistos]
    if region:
        res.sort(key=lambda l: l.get("region") != region)
    return res[:limite], estado


@lru_cache(maxsize=1)
def _centros_comunas() -> dict[str, tuple[float, float]]:
    return {compacto(c.nombre): (c.lat, c.lon) for c in comunas()}


def _del_catalogo(clave: str) -> dict | None:
    """«Cerro San Cristóbal» o «Subida al Cerro Manquehue» calzan con su lugar del catálogo."""
    for l in sorted((l for l in _locales() if l["fuente"] == "catalogo"), key=lambda l: -len(l["nombre"])):
        nombre = compacto(l["nombre"].split(",")[0])
        if (len(clave) >= 10 and compacto(l["nombre"]).startswith(clave)) or nombre in clave:
            return l
    return None


def coordenadas(texto: str | None) -> tuple[float, float] | None:
    clave = compacto(texto)
    if not clave:
        return None
    # antes que las comunas: «Parque O'Higgins» contiene el nombre de una comuna de Aysén
    lugar = _del_catalogo(clave)
    if lugar:
        return lugar["lat"], lugar["lon"]
    centros = _centros_comunas()
    if clave in centros:
        return centros[clave]
    # «Cerro Pochoco, Lo Barnechea» calza con «lobarnechea»; gana el nombre más largo
    nombre = next((n for n in sorted(centros, key=len, reverse=True) if len(n) >= 4 and n in clave), None)
    return centros[nombre] if nombre else None


def del_catalogo_cerca(lat: float, lon: float, max_km: float = 1.5) -> dict | None:
    cat = [l for l in _locales() if l["fuente"] == "catalogo"]
    if not cat:
        return None
    d = [float(haversine_km(lat, lon, l["lat"], l["lon"])) for l in cat]
    i = min(range(len(cat)), key=d.__getitem__)
    return cat[i] if d[i] <= max_km else None


def detalle_region(lugar: dict) -> str:
    return NOMBRE_REGION.get(lugar.get("region") or "", "")


def codificar(lugar: dict) -> str:
    d = {"n": lugar["nombre"]}
    if lugar.get("lat") is not None and lugar.get("lon") is not None:
        d["lat"], d["lon"] = round(float(lugar["lat"]), 5), round(float(lugar["lon"]), 5)
    return json.dumps(d, ensure_ascii=False, separators=(",", ":"))


def decodificar(valor) -> dict:
    """Acepta también texto plano de registros antiguos."""
    if isinstance(valor, str) and valor.startswith("{"):
        try:
            d = json.loads(valor)
            return {"nombre": str(d.get("n", "")).strip(), "lat": d.get("lat"), "lon": d.get("lon")}
        except ValueError:
            pass
    return {"nombre": str(valor or "").strip(), "lat": None, "lon": None}
