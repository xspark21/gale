from __future__ import annotations

import threading
import time
from contextlib import closing
from pathlib import Path

import pandas as pd

from src.datos import observaciones as obs_db
from src.datos import simulacion
from src.datos.sqlite import abrir
from src.paths import PRONOSTICO_DB

AIRE = ["pm25", "pm10", "o3", "no2"]
CLIMA = ["T", "RH", "precip", "prob_lluvia", "ws", "wd", "codigo"]
COLUMNAS = ["comuna", "hora", *CLIMA, *AIRE]
METEO_ESTACION = ["T", "RH", "ws", "wd", "precip", "pres"]
_MARCA = {"clima": "descargado", "aire": "descargado_aire", "estaciones": "descargado_estaciones",
          "rejilla": "descargado_rejilla"}
_FORMATO_HORA = "%Y-%m-%d %H:%M:%S"

ESQUEMA = """
CREATE TABLE IF NOT EXISTS pronostico (
    comuna TEXT NOT NULL,
    hora TEXT NOT NULL,
    T REAL,
    RH REAL,
    precip REAL,
    prob_lluvia REAL,
    ws REAL,
    wd REAL,
    codigo INTEGER,
    pm25 REAL,
    pm10 REAL,
    o3 REAL,
    no2 REAL,
    PRIMARY KEY (comuna, hora)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS estaciones (
    key TEXT NOT NULL,
    hora TEXT NOT NULL,
    T REAL,
    RH REAL,
    ws REAL,
    wd REAL,
    precip REAL,
    pres REAL,
    PRIMARY KEY (key, hora)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS rejilla (
    punto TEXT NOT NULL,
    hora TEXT NOT NULL,
    T REAL,
    PRIMARY KEY (hora, punto)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS meta (clave TEXT PRIMARY KEY, valor REAL NOT NULL);
INSERT OR IGNORE INTO meta (clave, valor)
VALUES ('version', 0), ('descargado', 0), ('descargado_aire', 0), ('descargado_estaciones', 0),
       ('descargado_rejilla', 0);
"""

_preparadas: set[Path] = set()
_lock = threading.Lock()


def _agregar_columnas(con) -> None:
    existentes = {r[1] for r in con.execute("PRAGMA table_info(pronostico)")}
    for col in AIRE:
        if col not in existentes:
            con.execute(f"ALTER TABLE pronostico ADD COLUMN {col} REAL")
    con.commit()


def ruta() -> Path:
    return PRONOSTICO_DB


def _conectar() -> closing:
    path = ruta()
    with _lock:
        if path not in _preparadas:
            with closing(abrir(path)) as con:
                con.execute("PRAGMA journal_mode = WAL")
                con.executescript(ESQUEMA)
                _agregar_columnas(con)
            _preparadas.add(path)
    return closing(abrir(path))


def _meta(clave: str) -> float | None:
    if not ruta().exists():
        return None
    with _conectar() as con:
        return con.execute("SELECT valor FROM meta WHERE clave = ?", (clave,)).fetchone()[0]


def version() -> int:
    return int(_meta("version") or 0)


def descargado(fuente: str = "clima") -> float:
    return _meta(_MARCA[fuente]) or 0.0


def descargado_hace(fuente: str = "clima") -> float | None:
    en = descargado(fuente)
    return time.time() - en if en else None


def _filas(df: pd.DataFrame, columnas: list[str]) -> list[tuple]:
    df = df.reindex(columns=columnas).copy()
    df["hora"] = pd.to_datetime(df["hora"]).dt.strftime(_FORMATO_HORA)
    return list(df.astype(object).where(df.notna(), None).itertuples(index=False, name=None))


def _marcar(con, fuente: str) -> None:
    con.execute("UPDATE meta SET valor = ? WHERE clave = ?", (time.time(), _MARCA[fuente]))
    con.execute("UPDATE meta SET valor = valor + 1 WHERE clave = 'version'")


def _reemplazar(tabla: str, clave: str, df: pd.DataFrame, columnas: list[str], fuente: str) -> int:
    filas = _filas(df, [clave, "hora", *columnas])
    with _conectar() as con:
        con.execute("BEGIN IMMEDIATE")
        con.execute(f"DELETE FROM {tabla} WHERE hora < ?", (min(f[1] for f in filas),))
        con.executemany(
            f"INSERT INTO {tabla} ({clave}, hora, {', '.join(columnas)}) VALUES (?, ?{', ?' * len(columnas)}) "
            f"ON CONFLICT ({clave}, hora) DO UPDATE SET {', '.join(f'{c} = excluded.{c}' for c in columnas)}",
            filas,
        )
        _marcar(con, fuente)
        con.commit()
    return len(filas)


def guardar_clima(df: pd.DataFrame) -> int:
    return _reemplazar("pronostico", "comuna", df, CLIMA, "clima")


def guardar_estaciones(df: pd.DataFrame) -> int:
    return _reemplazar("estaciones", "key", df, METEO_ESTACION, "estaciones")


def guardar_rejilla(df: pd.DataFrame) -> int:
    return _reemplazar("rejilla", "punto", df, ["T"], "rejilla")


def guardar_aire(df: pd.DataFrame) -> int:
    # solo completa horas que ya tienen clima: una fila con aire y sin temperatura se vería como dato en blanco
    filas = [(*f[2:], *f[:2]) for f in _filas(df, ["comuna", "hora", *AIRE])]
    with _conectar() as con:
        con.execute("BEGIN IMMEDIATE")
        n = con.executemany(
            f"UPDATE pronostico SET {', '.join(f'{c} = ?' for c in AIRE)} WHERE comuna = ? AND hora = ?", filas).rowcount
        if n:
            _marcar(con, "aire")
        con.commit()
    return n


def de_estaciones(desde: pd.Timestamp) -> pd.DataFrame:
    with _conectar() as con:
        df = pd.read_sql_query("SELECT * FROM estaciones WHERE hora >= ?", con, params=(desde.strftime(_FORMATO_HORA),))
    df["hora"] = pd.to_datetime(df["hora"])
    return df


def rejilla_en(hora: pd.Timestamp) -> pd.DataFrame:
    return _en("rejilla", "punto, T", hora)


def estaciones_en(hora: pd.Timestamp) -> pd.DataFrame:
    return _en("estaciones", "key, T, RH", hora)


def _en(tabla: str, columnas: str, hora: pd.Timestamp) -> pd.DataFrame:
    if not ruta().exists():
        return pd.DataFrame(columns=columnas.split(", "))
    with _conectar() as con:
        return pd.read_sql_query(f"SELECT {columnas} FROM {tabla} WHERE hora = ? AND T IS NOT NULL", con,
                                 params=(hora.strftime(_FORMATO_HORA),))


def _leer(sql: str, params: tuple) -> pd.DataFrame:
    if not ruta().exists():
        return pd.DataFrame(columns=COLUMNAS)
    with _conectar() as con:
        df = pd.read_sql_query(sql, con, params=params)
    df["hora"] = pd.to_datetime(df["hora"])
    if simulacion.escenario() and obs_db.existe():
        df = simulacion.escalar(df, obs_db.parametros_simulados(obs_db.version()))
    return df


def en_hora(hora: pd.Timestamp) -> pd.DataFrame:
    return _leer("SELECT * FROM pronostico WHERE hora = ?", (hora.strftime(_FORMATO_HORA),))


def entre(desde: pd.Timestamp, hasta: pd.Timestamp) -> pd.DataFrame:
    return _leer("SELECT * FROM pronostico WHERE hora >= ? AND hora <= ?",
                 (desde.strftime(_FORMATO_HORA), hasta.strftime(_FORMATO_HORA)))


def de_comuna(comuna: str, desde: pd.Timestamp) -> pd.DataFrame:
    return _leer("SELECT * FROM pronostico WHERE comuna = ? AND hora >= ? ORDER BY hora",
                 (comuna, desde.strftime(_FORMATO_HORA)))
