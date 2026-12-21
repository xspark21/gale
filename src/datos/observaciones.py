from __future__ import annotations

import logging
import threading
from contextlib import closing
from functools import lru_cache
from pathlib import Path

import pandas as pd

from src.datos import simulacion
from src.datos.sqlite import abrir
from src.paths import OBS_DB

log = logging.getLogger(__name__)

COLUMNAS = ["key", "hora", "estacion", "comuna", "region", "lat", "lon",
            "pm10", "pm25", "o3", "no2", "T", "RH", "ws", "wd", "precip", "pres"]
_METEO = {"T", "RH", "ws", "wd", "precip", "pres"}
_FORMATO_HORA = "%Y-%m-%d %H:%M:%S"

ESQUEMA = """
CREATE TABLE IF NOT EXISTS observaciones (
    key TEXT NOT NULL,
    hora TEXT NOT NULL,
    estacion TEXT NOT NULL,
    comuna TEXT,
    region TEXT NOT NULL,
    lat REAL,
    lon REAL,
    pm10 REAL,
    pm25 REAL,
    T REAL,
    RH REAL,
    ws REAL,
    wd REAL,
    precip REAL,
    pres REAL,
    o3 REAL,
    no2 REAL,
    PRIMARY KEY (key, hora)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS observaciones_hora ON observaciones(hora);
CREATE TABLE IF NOT EXISTS meta (clave TEXT PRIMARY KEY, valor INTEGER NOT NULL);
INSERT OR IGNORE INTO meta (clave, valor) VALUES ('version', 0);
"""

_preparadas: set[Path] = set()
_lock = threading.Lock()


def ruta() -> Path:
    return OBS_DB


def _conectar() -> closing:
    path = ruta()
    with _lock:
        if path not in _preparadas:
            with closing(abrir(path)) as con:
                con.execute("PRAGMA journal_mode = WAL")
                con.executescript(ESQUEMA)
                _agregar_columnas(con)
                _migrar_csv(con, path.with_suffix(".csv"))
                _corregir_desfase_sinca(con)
            _preparadas.add(path)
    return closing(abrir(path))


def existe() -> bool:
    return ruta().exists() or ruta().with_suffix(".csv").exists()


def version() -> int:
    with _conectar() as con:
        return con.execute("SELECT valor FROM meta WHERE clave = 'version'").fetchone()[0]


def ultima_hora(con=None) -> pd.Timestamp | None:
    if con is None:
        with _conectar() as con:
            return ultima_hora(con)
    v = con.execute("SELECT max(hora) FROM observaciones").fetchone()[0]
    return pd.Timestamp(v) if v else None


def antes_del_ultimo_mp25(horas: float) -> pd.DataFrame:
    df = _crudo_antes_del_ultimo_mp25(horas)
    esc = simulacion.escenario()
    return simulacion.escalar(df, parametros_simulados(version())) if esc else df


@lru_cache(maxsize=2)
def parametros_simulados(_version: int) -> simulacion.Parametros:
    esc = simulacion.escenario()
    return simulacion.parametros_para(_crudo_antes_del_ultimo_mp25(24), esc) if esc else {}


def _crudo_antes_del_ultimo_mp25(horas: float) -> pd.DataFrame:
    with _conectar() as con:
        fin = con.execute("SELECT max(hora) FROM observaciones WHERE pm25 IS NOT NULL").fetchone()[0]
        if fin is None:
            return pd.DataFrame(columns=COLUMNAS)
        corte = (pd.Timestamp(fin) - pd.Timedelta(hours=horas)).strftime(_FORMATO_HORA)
        df = pd.read_sql_query("SELECT * FROM observaciones WHERE hora > ?", con, params=(corte,))
    df["hora"] = pd.to_datetime(df["hora"])
    return df


def _filas(df: pd.DataFrame) -> list[tuple]:
    df = df.reindex(columns=COLUMNAS).copy()
    df["key"] = df["key"].astype(str)
    df["hora"] = pd.to_datetime(df["hora"]).dt.strftime(_FORMATO_HORA)
    df = df.astype(object).where(df.notna(), None)
    return list(df.itertuples(index=False, name=None))


def _insertar(con, df: pd.DataFrame) -> None:
    # sin Open-Meteo la fila llega sin meteorología: no debe borrar la que ya estaba guardada
    cambios = ", ".join(f"{c} = coalesce(excluded.{c}, {c})" if c in _METEO else f"{c} = excluded.{c}"
                        for c in COLUMNAS if c not in ("key", "hora"))
    con.executemany(
        f"INSERT INTO observaciones ({', '.join(COLUMNAS)}) VALUES ({', '.join('?' * len(COLUMNAS))}) "
        f"ON CONFLICT (key, hora) DO UPDATE SET {cambios}",
        _filas(df),
    )
    con.execute("UPDATE meta SET valor = valor + 1 WHERE clave = 'version'")


def guardar(df: pd.DataFrame) -> dict:
    with _conectar() as con:
        con.execute("BEGIN IMMEDIATE")
        previas = con.execute("SELECT count(*) FROM observaciones").fetchone()[0]
        _insertar(con, df)
        total = con.execute("SELECT count(*) FROM observaciones").fetchone()[0]
        semana = (pd.Timestamp(df["hora"].max()) - pd.Timedelta(days=7)).strftime(_FORMATO_HORA)
        recientes = {r[0] for r in con.execute("SELECT DISTINCT key FROM observaciones WHERE hora > ?", (semana,))}
        con.commit()
    activas = set(df.loc[df["pm25"].notna() | df["pm10"].notna(), "key"].astype(str))
    return {
        "filas_nuevas": total - previas,
        "filas_total": total,
        "estaciones_activas": len(activas),
        "estaciones_caidas": sorted(recientes - activas),
        "ultima_hora": str(df["hora"].max()),
    }


def _migrar_csv(con, origen: Path) -> None:
    con.execute("BEGIN IMMEDIATE")
    if not origen.exists() or con.execute("SELECT 1 FROM observaciones LIMIT 1").fetchone():
        con.rollback()
        return
    try:
        df = pd.read_csv(origen, dtype={"key": str})
    except (OSError, ValueError):
        con.rollback()
        log.exception("No se pudo leer %s para migrarlo", origen)
        return
    _insertar(con, df)
    con.commit()
    destino = origen.with_suffix(".csv.migrado")
    origen.replace(destino)
    log.info("Observaciones migradas desde CSV: %d filas. El original quedó en %s", len(df), destino)


def _corregir_desfase_sinca(con) -> None:
    """Hasta 2026-12-17 se guardó el valor crudo de SINCA: medición + 10, y 0 para «no disponible»."""
    con.execute("BEGIN IMMEDIATE")
    if con.execute("SELECT 1 FROM meta WHERE clave = 'desfase_sinca'").fetchone():
        con.rollback()
        return
    corregidas = 0
    for col in ("pm10", "pm25"):
        corregidas += con.execute(
            f"UPDATE observaciones SET {col} = CASE WHEN {col} >= 10 THEN {col} - 10 END WHERE {col} IS NOT NULL"
        ).rowcount
    con.execute("INSERT INTO meta (clave, valor) VALUES ('desfase_sinca', 1)")
    con.execute("UPDATE meta SET valor = valor + 1 WHERE clave = 'version'")
    con.commit()
    if corregidas:
        log.info("Corregido el desfase de SINCA en %d valores de MP", corregidas)


def _agregar_columnas(con) -> None:
    existentes = {r[1] for r in con.execute("PRAGMA table_info(observaciones)")}
    for col in ("o3", "no2"):
        if col not in existentes:
            con.execute(f"ALTER TABLE observaciones ADD COLUMN {col} REAL")
    con.commit()
