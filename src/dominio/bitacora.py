"""Persistencia local y lógica de cuentas y registros de actividad al aire libre."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import tempfile
import unicodedata
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache

from src.dominio.exposicion import PERFILES_ACTIVIDAD, estimar_exposicion
from src.paths import BITACORA_JSON, COMUNAS_CSV, COMUNAS_GEOJSON

ACTIVIDADES = tuple(PERFILES_ACTIVIDAD.keys())

BITACORA_PATH = str(BITACORA_JSON)  # src/paths.py (admite BITACORA_PATH en el entorno)


def _leer_db() -> dict:
    if not os.path.exists(BITACORA_PATH):
        return {"usuarios": {}, "registros": {}}
    try:
        with open(BITACORA_PATH, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {"usuarios": {}, "registros": {}}
        data.setdefault("usuarios", {})
        data.setdefault("registros", {})
        return data
    except (OSError, ValueError):
        return {"usuarios": {}, "registros": {}}


def _guardar_db(data: dict) -> None:
    carpeta = os.path.dirname(os.path.abspath(BITACORA_PATH))
    os.makedirs(carpeta, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=carpeta, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, BITACORA_PATH)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _hash_password(password: str, salt_hex: str | None = None) -> tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return salt.hex(), dk.hex()


def registrar_usuario(usuario: str | None, nombre: str | None, password: str | None) -> tuple[bool, str]:
    u = (usuario or "").strip().lower()
    nom = (nombre or "").strip() or u
    pwd = password or ""

    if len(u) < 3 or not u.isalnum():
        return False, "El usuario debe tener al menos 3 caracteres alfanuméricos (sin espacios)."
    if len(pwd) < 4:
        return False, "La contraseña debe tener al menos 4 caracteres."

    db = _leer_db()
    if u in db["usuarios"]:
        return False, f"El usuario «{u}» ya existe. Elige otro o inicia sesión."

    salt_hex, hash_hex = _hash_password(pwd)
    db["usuarios"][u] = {
        "usuario": u,
        "nombre": nom,
        "salt": salt_hex,
        "hash": hash_hex,
        "creado": datetime.now(timezone.utc).isoformat(),
    }
    db["registros"].setdefault(u, [])
    _guardar_db(db)
    return True, "Cuenta creada."


def autenticar_usuario(usuario: str | None, password: str | None) -> tuple[bool, str, dict | None]:
    u = (usuario or "").strip().lower()
    pwd = password or ""
    if not u or not pwd:
        return False, "Ingresa tu usuario y contraseña.", None

    db = _leer_db()
    info = db["usuarios"].get(u)
    if not info:
        return False, "Usuario o contraseña incorrectos.", None

    _, hash_check = _hash_password(pwd, info.get("salt"))
    if not hmac.compare_digest(hash_check, info.get("hash", "")):
        return False, "Usuario o contraseña incorrectos.", None

    return True, "Sesión iniciada.", {"usuario": u, "nombre": info.get("nombre", u)}


def listar_registros(usuario: str) -> list[dict]:
    u = (usuario or "").strip().lower()
    db = _leer_db()
    regs = db["registros"].get(u, [])
    return sorted(regs, key=lambda r: (r.get("fecha", ""), r.get("creado", "")), reverse=True)


def agregar_registro(
    usuario: str,
    fecha: str | None,
    comuna_lugar: str | None,
    actividad: str | None,
    notas: str | None = "",
    *,
    duracion_min: float | None = None,
    distancia_km: float | None = None,
    altitud_m: float | None = None,
    pm25_ref: float = 55.0,
    pm10_ref: float = 135.0,
    condicion_ref: str = "Regular",
    fuente_aire: str = "",
    lat: float | None = None,
    lon: float | None = None,
) -> tuple[bool, str]:
    u = (usuario or "").strip().lower()
    lugar = (comuna_lugar or "").strip()
    act = actividad if actividad in ACTIVIDADES else "Caminata"

    if not lugar:
        return False, "Indica la comuna, parque o cerro donde realizaste la actividad."

    fecha_str = (fecha or "").strip()[:10]
    try:
        date.fromisoformat(fecha_str)
    except ValueError:
        return False, "Fecha inválida. Usa el formato AAAA-MM-DD."

    exp = estimar_exposicion(
        actividad=act,
        pm25_base=float(pm25_ref),
        pm10_base=float(pm10_ref),
        condicion=condicion_ref,
        duracion_min=float(duracion_min) if duracion_min else None,
        distancia_km=float(distancia_km) if distancia_km else None,
        altitud_m=float(altitud_m) if altitud_m else None,
        comuna_lugar=lugar,
    )

    registro = {
        "id": uuid.uuid4().hex[:10],
        "fecha": fecha_str,
        "actividad": act,
        "comuna_lugar": lugar,
        "notas": (notas or "").strip(),
        "duracion_min": exp.duracion_min,
        "distancia_km": float(distancia_km) if distancia_km else None,
        "altitud_m": exp.altitud_m,
        "pureza_relativa_pct": exp.pureza_relativa_pct,
        "pm25_inhalado_ug": exp.pm25_inhalado_ug,
        "pm10_inhalado_ug": exp.pm10_inhalado_ug,
        "condicion_aire": condicion_ref,
        "fuente_aire": fuente_aire,
        "creado": datetime.now(timezone.utc).isoformat(),
    }

    try:  # punto exacto elegido en el buscador de lugares (si lo hay)
        if lat is not None and lon is not None and -90 <= float(lat) <= 90 and -180 <= float(lon) <= 180:
            registro["lat"], registro["lon"] = round(float(lat), 5), round(float(lon), 5)
    except (TypeError, ValueError):
        pass

    db = _leer_db()
    db["registros"].setdefault(u, []).append(registro)
    _guardar_db(db)
    return True, f"Estimación: {exp.pm25_inhalado_ug:g} µg MP2,5 inhalados."


def eliminar_registro(usuario: str, registro_id: str) -> bool:
    u = (usuario or "").strip().lower()
    db = _leer_db()
    antes = db["registros"].get(u, [])
    despues = [r for r in antes if r.get("id") != registro_id]
    if len(antes) == len(despues):
        return False
    db["registros"][u] = despues
    _guardar_db(db)
    return True


# ───────────────────────── Calendario y mapa ─────────────────────────

def hoy_chile() -> date:
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/Santiago")).date()
    except Exception:  # noqa: BLE001  (sin tzdata)
        return date.today()


def _norm(s: str | None) -> str:
    s = unicodedata.normalize("NFD", (s or "").lower())
    return "".join(c for c in s if c.isalnum())


def _bbox_centro(coords) -> tuple[float, float] | None:
    """Centro del rectángulo envolvente de un (Multi)Polygon de GeoJSON, como (lat, lon)."""
    xs, ys = [], []

    def rec(c):
        if c and isinstance(c[0], (int, float)):
            xs.append(c[0]); ys.append(c[1])
        else:
            for x in c:
                rec(x)

    rec(coords)
    if not xs:
        return None
    return (min(ys) + max(ys)) / 2, (min(xs) + max(xs)) / 2


_CLAVES_NOMBRE = ("comuna", "nom_com", "nombre_comuna", "nom_comuna", "nombre", "name", "estacion")


def _clave_nombre(propiedades: dict) -> str | None:
    bajas = {k.lower(): k for k in propiedades}
    for c in _CLAVES_NOMBRE:
        if c in bajas and isinstance(propiedades[bajas[c]], str):
            return propiedades[bajas[c]]
    return None


@lru_cache(maxsize=1)
def _coords_conocidas() -> dict[str, tuple[float, float]]:
    """{nombre normalizado: (lat, lon)}.

    Base: centro de cada comuna en comunas_chile.geojson. Encima, las filas del CSV
    (si el nombre coincide, el CSV manda por ser un punto explícito).
    """
    import csv

    out: dict[str, tuple[float, float]] = {}
    try:
        with open(COMUNAS_GEOJSON, encoding="utf-8") as f:
            for ft in json.load(f).get("features", []):
                nombre = _clave_nombre(ft.get("properties") or {})
                centro = _bbox_centro((ft.get("geometry") or {}).get("coordinates"))
                if nombre and centro:
                    out[_norm(nombre)] = centro
    except (OSError, ValueError):
        pass
    try:
        with open(COMUNAS_CSV, encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                fila = {(k or "").strip().lower(): v for k, v in row.items()}
                nombre = next((fila[c] for c in _CLAVES_NOMBRE if fila.get(c)), "")
                lat, lon = fila.get("lat") or fila.get("latitud"), fila.get("lon") or fila.get("lng") or fila.get("longitud")
                if nombre and lat and lon:
                    try:
                        out[_norm(nombre)] = (float(lat), float(lon))
                    except ValueError:
                        continue
    except OSError:
        pass
    return out


def _resolver_coords(r: dict) -> tuple[float, float] | None:
    if r.get("lat") is not None and r.get("lon") is not None:
        return float(r["lat"]), float(r["lon"])
    texto = _norm(r.get("comuna_lugar"))
    if not texto:
        return None
    conocidas = _coords_conocidas()
    if texto in conocidas:
        return conocidas[texto]
    # "Cerro Pochoco, Lo Barnechea" -> contiene "lobarnechea". Gana el nombre más largo.
    for clave in sorted(conocidas, key=len, reverse=True):
        if len(clave) >= 4 and clave in texto:
            return conocidas[clave]
    return None


def datos_calendario(usuario: str, anio: int, mes: int) -> dict[int, dict]:
    """{día: {"n": salidas, "pm25": µg, "km": km}} solo para días con registros."""
    prefijo = f"{anio:04d}-{mes:02d}-"
    dias: dict[int, dict] = defaultdict(lambda: {"n": 0, "pm25": 0.0, "km": 0.0})
    for r in listar_registros(usuario):
        f = r.get("fecha", "")
        if f.startswith(prefijo):
            d = dias[int(f[8:10])]
            d["n"] += 1
            d["pm25"] += r.get("pm25_inhalado_ug") or 0.0
            d["km"] += r.get("distancia_km") or 0.0
    return dict(dias)


def racha_actual(usuario: str) -> int:
    fechas = {r["fecha"] for r in listar_registros(usuario) if r.get("fecha")}
    dia = hoy_chile()
    if dia.isoformat() not in fechas:  # la racha sigue viva hasta que termina el día
        dia -= timedelta(days=1)
    n = 0
    while dia.isoformat() in fechas:
        n += 1
        dia -= timedelta(days=1)
    return n


def lugares_registrados(usuario: str) -> tuple[list[dict], list[str]]:
    """(puntos, sin_ubicar). Un punto por lugar, con visitas y última fecha."""
    agrupado: dict[str, dict] = {}
    sin_ubicar: list[str] = []
    for r in listar_registros(usuario):  # de más reciente a más antiguo
        lugar = r.get("comuna_lugar", "")
        coords = _resolver_coords(r)
        if not coords:
            if lugar and lugar not in sin_ubicar:
                sin_ubicar.append(lugar)
            continue
        p = agrupado.setdefault(_norm(lugar), {
            "lugar": lugar, "lat": coords[0], "lon": coords[1],
            "visitas": 0, "ultima": r.get("fecha", ""), "actividades": set(),
        })
        p["visitas"] += 1
        p["actividades"].add(r.get("actividad", ""))
    puntos = [{**p, "actividades": ", ".join(sorted(p["actividades"]))} for p in agrupado.values()]
    return puntos, sin_ubicar
