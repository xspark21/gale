from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import secrets
import sqlite3
import uuid
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone

from src.datos import almacen, simulacion
from src.datos.geo import compacto
from src.dominio import lugares
from src.dominio.exposicion import PERFILES_ACTIVIDAD, estimar_exposicion
from src.dominio.hora import hoy_local

ACTIVIDADES = tuple(PERFILES_ACTIVIDAD.keys())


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

    salt_hex, hash_hex = _hash_password(pwd)
    try:
        with almacen.conexion() as con:
            con.execute(
                "INSERT INTO usuarios (usuario, nombre, salt, hash, creado) VALUES (?, ?, ?, ?, ?)",
                (u, nom, salt_hex, hash_hex, datetime.now(timezone.utc).isoformat()),
            )
    except sqlite3.IntegrityError:
        return False, f"El usuario «{u}» ya existe. Elige otro o inicia sesión."
    return True, "Cuenta creada."


def autenticar_usuario(usuario: str | None, password: str | None) -> tuple[bool, str, dict | None]:
    u = (usuario or "").strip().lower()
    pwd = password or ""
    if not u or not pwd:
        return False, "Ingresa tu usuario y contraseña.", None

    with almacen.conexion() as con:
        info = con.execute("SELECT nombre, salt, hash FROM usuarios WHERE usuario = ?", (u,)).fetchone()
    if not info:
        return False, "Usuario o contraseña incorrectos.", None

    _, hash_check = _hash_password(pwd, info["salt"])
    if not hmac.compare_digest(hash_check, info["hash"]):
        return False, "Usuario o contraseña incorrectos.", None

    return True, "Sesión iniciada.", {"usuario": u, "nombre": info["nombre"] or u}


FOTO_PREFIJO = "data:image/jpeg;base64,"
FOTO_MAX = 200_000


def guardar_foto(usuario: str, foto: str | None) -> tuple[bool, str]:
    """foto None la quita. Llega ya recortada y comprimida por el navegador (256 px, JPEG)."""
    u = (usuario or "").strip().lower()
    if foto is not None:
        if not isinstance(foto, str) or not foto.startswith(FOTO_PREFIJO) or len(foto) > FOTO_MAX:
            return False, "La foto debe ser una imagen JPEG de menos de 150 KB."
        try:
            crudo = base64.b64decode(foto[len(FOTO_PREFIJO):], validate=True)
        except (binascii.Error, ValueError):
            return False, "La foto llegó dañada. Prueba con otra imagen."
        if not crudo.startswith(b"\xff\xd8\xff"):
            return False, "La foto debe ser una imagen JPEG de menos de 150 KB."
    with almacen.conexion() as con:
        n = con.execute("UPDATE usuarios SET foto = ? WHERE usuario = ?", (foto, u)).rowcount
    if not n:
        return False, "Tu sesión ya no es válida. Vuelve a iniciar sesión."
    return True, "Foto actualizada." if foto else "Quitaste tu foto."


def foto_de(usuario: str) -> str | None:
    u = (usuario or "").strip().lower()
    with almacen.conexion() as con:
        fila = con.execute("SELECT foto FROM usuarios WHERE usuario = ?", (u,)).fetchone()
    return fila["foto"] if fila else None


def listar_registros(usuario: str) -> list[dict]:
    u = (usuario or "").strip().lower()
    with almacen.conexion() as con:
        filas = con.execute(
            "SELECT * FROM salidas WHERE usuario = ? ORDER BY fecha DESC, creado DESC", (u,)
        ).fetchall()
    return [dict(f) for f in filas]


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
    pm25_ref: float,
    pm10_ref: float,
    condicion_ref: str,
    fuente_aire: str,
    lat: float | None = None,
    lon: float | None = None,
) -> tuple[bool, str]:
    u = (usuario or "").strip().lower()
    lugar = (comuna_lugar or "").strip()
    act = actividad if actividad in ACTIVIDADES else "Caminata"

    if simulacion.escenario():
        return False, "Hay una simulación activa (TC_SIMULAR): las salidas no se guardan con aire inventado."
    if not lugar:
        return False, "Indica la comuna, parque o cerro donde realizaste la actividad."

    fecha_str = (fecha or "").strip()[:10]
    try:
        dia = date.fromisoformat(fecha_str)
    except ValueError:
        return False, "Fecha inválida. Usa el formato AAAA-MM-DD."
    if dia > hoy_local():
        return False, "La fecha no puede ser futura."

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
        "usuario": u,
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
        "pm25_aire": exp.pm25_base,
        "condicion_aire": condicion_ref,
        "fuente_aire": fuente_aire,
        "creado": datetime.now(timezone.utc).isoformat(),
        "lat": None,
        "lon": None,
    }

    try:
        if lat is not None and lon is not None and -90 <= float(lat) <= 90 and -180 <= float(lon) <= 180:
            registro["lat"], registro["lon"] = round(float(lat), 5), round(float(lon), 5)
    except (TypeError, ValueError):
        pass

    cols = almacen.COLUMNAS_SALIDA
    try:
        with almacen.conexion() as con:
            con.execute(f"INSERT INTO salidas ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                        [registro[c] for c in cols])
    except sqlite3.IntegrityError:
        return False, "Tu sesión ya no es válida. Vuelve a iniciar sesión."
    return True, registro["id"]


def eliminar_registro(usuario: str, registro_id: str) -> dict | None:
    u = (usuario or "").strip().lower()
    with almacen.conexion() as con:
        fila = con.execute("SELECT * FROM salidas WHERE usuario = ? AND id = ?", (u, registro_id)).fetchone()
        if fila is None:
            return None
        con.execute("DELETE FROM salidas WHERE usuario = ? AND id = ?", (u, registro_id))
    return dict(fila)


def restaurar_registro(usuario: str, registro: dict) -> bool:
    u = (usuario or "").strip().lower()
    if not isinstance(registro, dict) or registro.get("usuario") != u:
        return False
    cols = almacen.COLUMNAS_SALIDA
    try:
        with almacen.conexion() as con:
            con.execute(f"INSERT OR IGNORE INTO salidas ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                        [registro.get(c) for c in cols])
    except sqlite3.Error:
        return False
    return True


def registro(usuario: str, registro_id: str) -> dict | None:
    u = (usuario or "").strip().lower()
    with almacen.conexion() as con:
        fila = con.execute("SELECT * FROM salidas WHERE usuario = ? AND id = ?", (u, registro_id)).fetchone()
    return dict(fila) if fila else None


def clave_lugar(nombre: str | None) -> str:
    return compacto(nombre or "")


def evitado_ug(r: dict) -> float:
    """MP2,5 que la altura descontó: lo que se habría inhalado en el valle menos lo inhalado."""
    p, u = r.get("pureza_relativa_pct") or 0.0, r.get("pm25_inhalado_ug") or 0.0
    return u * p / (100.0 - p) if 0 < p < 100 else 0.0


def del_mes(regs: list[dict], año: int, mes: int) -> list[dict]:
    prefijo = f"{año:04d}-{mes:02d}-"
    return [r for r in regs if (r.get("fecha") or "").startswith(prefijo)]


def datos_calendario(regs: list[dict], año: int, mes: int) -> dict[int, dict]:
    dias: dict[int, dict] = defaultdict(lambda: {"n": 0, "pm25": 0.0, "km": 0.0, "min": 0.0})
    for r in del_mes(regs, año, mes):
        d = dias[int(r["fecha"][8:10])]
        d["n"] += 1
        d["pm25"] += r.get("pm25_inhalado_ug") or 0.0
        d["km"] += r.get("distancia_km") or 0.0
        d["min"] += r.get("duracion_min") or 0.0
    return dict(dias)


def _fechas(regs: list[dict]) -> set[date]:
    out = set()
    for r in regs:
        try:
            out.add(date.fromisoformat(r.get("fecha") or ""))
        except ValueError:
            pass
    return out


def racha_actual(regs: list[dict], hoy: date | None = None) -> int:
    fechas = _fechas(regs)
    dia = hoy or hoy_local()
    if dia not in fechas:  # la racha sigue viva hasta que termina el día
        dia -= timedelta(days=1)
    n = 0
    while dia in fechas:
        n += 1
        dia -= timedelta(days=1)
    return n


def mejor_racha(regs: list[dict]) -> int:
    fechas = _fechas(regs)
    mejor = 0
    for f in fechas:
        if f - timedelta(days=1) in fechas:
            continue
        n = 1
        while f + timedelta(days=n) in fechas:
            n += 1
        mejor = max(mejor, n)
    return mejor


def resumen(regs: list[dict]) -> dict:
    con_km = [r["distancia_km"] for r in regs if r.get("distancia_km")]
    pm25 = sum(r.get("pm25_inhalado_ug") or 0.0 for r in regs)
    return {
        "n": len(regs),
        "dias": len(_fechas(regs)),
        "minutos": sum(r.get("duracion_min") or 0.0 for r in regs),
        "km": sum(con_km),
        "con_km": len(con_km),
        "pm25": pm25,
        "evitado": sum(evitado_ug(r) for r in regs),
        "actividades": Counter(r.get("actividad") for r in regs),
    }


def coordenadas_de(r: dict) -> tuple[float, float] | None:
    if r.get("lat") is not None and r.get("lon") is not None:
        return float(r["lat"]), float(r["lon"])
    return lugares.coordenadas(r.get("comuna_lugar"))


def lugares_registrados(regs: list[dict]) -> tuple[list[dict], list[str]]:
    agrupado: dict[str, dict] = {}
    sin_ubicar: list[str] = []
    for r in regs:
        lugar = r.get("comuna_lugar", "")
        coords = coordenadas_de(r)
        if not coords:
            if lugar and lugar not in sin_ubicar:
                sin_ubicar.append(lugar)
            continue
        p = agrupado.setdefault(clave_lugar(lugar), {
            "clave": clave_lugar(lugar), "lugar": lugar, "lat": coords[0], "lon": coords[1],
            "visitas": 0, "ultima": r.get("fecha", ""), "actividades": set(), "pm25": 0.0, "altitud": 0.0,
        })
        p["visitas"] += 1
        p["actividades"].add(r.get("actividad", ""))
        p["pm25"] += r.get("pm25_inhalado_ug") or 0.0
        p["altitud"] = max(p["altitud"], r.get("altitud_m") or 0.0)
        p["ultima"] = max(p["ultima"], r.get("fecha", ""))
    puntos = [{**p, "actividades": ", ".join(sorted(p["actividades"]))} for p in agrupado.values()]
    return puntos, sin_ubicar
