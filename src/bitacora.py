"""Persistencia local y lógica de cuentas y registros de actividad al aire libre."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import tempfile
import uuid
from datetime import date, datetime, timezone

from src.exposicion import PERFILES_ACTIVIDAD, estimar_exposicion

ACTIVIDADES = tuple(PERFILES_ACTIVIDAD.keys())

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BITACORA_PATH = os.environ.get("BITACORA_PATH", os.path.join(BASE_DIR, "data", "bitacora.json"))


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