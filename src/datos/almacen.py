from __future__ import annotations

import json
import logging
import sqlite3
import threading
from contextlib import closing, contextmanager
from pathlib import Path

from src.datos.sqlite import abrir
from src.paths import BITACORA_DB

log = logging.getLogger(__name__)

ESQUEMA = """
CREATE TABLE IF NOT EXISTS usuarios (
    usuario TEXT PRIMARY KEY,
    nombre TEXT NOT NULL,
    salt TEXT NOT NULL,
    hash TEXT NOT NULL,
    creado TEXT NOT NULL,
    foto TEXT
);
CREATE TABLE IF NOT EXISTS salidas (
    id TEXT PRIMARY KEY,
    usuario TEXT NOT NULL REFERENCES usuarios(usuario) ON DELETE CASCADE,
    fecha TEXT NOT NULL,
    actividad TEXT NOT NULL,
    comuna_lugar TEXT NOT NULL,
    notas TEXT NOT NULL DEFAULT '',
    duracion_min REAL,
    distancia_km REAL,
    altitud_m REAL,
    pureza_relativa_pct REAL,  -- esta y las dos siguientes ya no se escriben: conservan lo de salidas antiguas
    pm25_inhalado_ug REAL,
    pm10_inhalado_ug REAL,
    pm25_aire REAL,
    condicion_aire TEXT,
    fuente_aire TEXT,
    aire_origen TEXT,
    lat REAL,
    lon REAL,
    lugar_entero INTEGER,
    creado TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS salidas_usuario_fecha ON salidas(usuario, fecha);
"""

COLUMNAS_SALIDA = (
    "id", "usuario", "fecha", "actividad", "comuna_lugar", "notas", "duracion_min", "distancia_km", "altitud_m",
    "pureza_relativa_pct", "pm25_inhalado_ug", "pm10_inhalado_ug", "pm25_aire", "condicion_aire", "fuente_aire",
    "aire_origen", "lat", "lon", "lugar_entero", "creado",
)

_preparadas: set[Path] = set()
_lock = threading.Lock()


def ruta() -> Path:
    return BITACORA_DB


def _preparar(path: Path) -> None:
    with _lock:
        if path in _preparadas:
            return
        with closing(abrir(path)) as con:
            con.execute("PRAGMA journal_mode = WAL")
            con.executescript(ESQUEMA)
            if "foto" not in {c["name"] for c in con.execute("PRAGMA table_info(usuarios)")}:
                con.execute("ALTER TABLE usuarios ADD COLUMN foto TEXT")
            salidas = {c["name"] for c in con.execute("PRAGMA table_info(salidas)")}
            for columna, tipo in (("pm25_aire", "REAL"), ("lugar_entero", "INTEGER"), ("aire_origen", "TEXT")):
                if columna not in salidas:
                    con.execute(f"ALTER TABLE salidas ADD COLUMN {columna} {tipo}")
            _migrar_json(con, path.with_suffix(".json"))
            con.commit()
        _preparadas.add(path)


@contextmanager
def conexion():
    path = ruta()
    _preparar(path)
    with closing(abrir(path)) as con, con:
        yield con


def _migrar_json(con: sqlite3.Connection, origen: Path) -> None:
    # BEGIN IMMEDIATE serializa a los workers que arrancan a la vez: solo uno migra
    con.execute("BEGIN IMMEDIATE")
    try:
        data = json.loads(origen.read_text(encoding="utf-8"))
    except FileNotFoundError:
        con.rollback()
        return
    except (OSError, ValueError):
        con.rollback()
        log.exception("No se pudo leer %s para migrarlo", origen)
        return
    usuarios = data.get("usuarios", {}) if isinstance(data, dict) else {}
    registros = data.get("registros", {}) if isinstance(data, dict) else {}
    for u, info in usuarios.items():
        con.execute(
            "INSERT OR IGNORE INTO usuarios (usuario, nombre, salt, hash, creado) VALUES (?, ?, ?, ?, ?)",
            (u, info.get("nombre") or u, info["salt"], info["hash"], info.get("creado", "")),
        )
    n = 0
    huerfanas = sum(len(regs) for u, regs in registros.items() if u not in usuarios)
    if huerfanas:
        log.warning("%d salidas de usuarios sin cuenta no se migran; siguen en el JSON original", huerfanas)
    for u, regs in registros.items():
        if u not in usuarios:
            continue
        for r in regs:
            fila = {c: r.get(c) for c in COLUMNAS_SALIDA} | {"usuario": u, "notas": r.get("notas") or ""}
            cur = con.execute(
                f"INSERT OR IGNORE INTO salidas ({', '.join(COLUMNAS_SALIDA)}) "
                f"VALUES ({', '.join('?' * len(COLUMNAS_SALIDA))})",
                [fila[c] for c in COLUMNAS_SALIDA],
            )
            n += cur.rowcount
    con.commit()
    destino = origen.with_suffix(origen.suffix + ".migrado")
    origen.replace(destino)
    log.info("Bitácora migrada desde JSON: %d usuarios, %d salidas. El original quedó en %s", len(usuarios), n, destino)


def respaldar(destino: Path) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    with conexion() as con, closing(sqlite3.connect(destino)) as copia:
        con.backup(copia)
